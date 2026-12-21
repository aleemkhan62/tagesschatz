"""Read the learner's state from a *copy* of their Anki collection.

Never opens the live collection for writing: it is opened read-only once, copied with the
sqlite backup API (which includes WAL contents), and all queries run on the copy.
"""

from __future__ import annotations

import math
import sqlite3
import sys
import time
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from tagesschatz.languages import Language
from tagesschatz.languages.base import clean_field

# Buckets, from most to least familiar
KNOWN = "known"  # review card with interval >= known_interval days
YOUNG = "young"  # review card with a shorter interval, or in (re)learning
DUE = "due"  # a review or learning step that is due today
NEW_TODAY = "new_today"  # an unseen card Anki will introduce today
NEW = "new"  # not introduced yet: treated as unknown

# Buckets whose words count as known when scoring a text
STUDIED = frozenset({KNOWN, YOUNG, DUE, NEW_TODAY})


@dataclass(frozen=True)
class Card:
    card_id: int
    note_id: int
    word: str  # the raw (cleaned) German field, e.g. "die Entdeckung, -en"
    lemma: str  # normalized, e.g. "Entdeckung"
    back: str  # the meaning, e.g. "discovery"
    bucket: str
    interval: int  # days; 0 for new cards
    overdue: int = 0  # days past due (reviews only); 0 if due today or not due
    rank: int | None = None  # frequency rank from `rank_field`, if configured
    due_in: int | None = None  # days until due (<=0 due, 1 tomorrow, None if inactive)
    lapsed_days_ago: int | None = None  # Anki days since last "Again" within lookback
    recent_lapses: int = 0  # count of "Again" presses within lookback
    lapsed_review: bool = False  # True for review/relearn lapse, False for learn miss


def default_collection_path(profile: str) -> Path:
    if sys.platform == "darwin":
        base = Path.home() / "Library/Application Support/Anki2"
    elif sys.platform == "win32":
        import os

        base = Path(os.environ["APPDATA"]) / "Anki2"
    else:
        base = Path.home() / ".local/share/Anki2"
    return base / profile / "collection.anki2"


def copy_collection(src: Path, dst: Path) -> Path:
    """Copy the live collection to `dst`, opening the source read-only."""
    if not src.exists():
        raise SystemExit(f"Anki collection not found: {src}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    source = sqlite3.connect(src.resolve().as_uri() + "?mode=ro", uri=True)
    target = sqlite3.connect(dst)
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()
    return dst


def _unicase(a: str, b: str) -> int:
    a, b = a.lower(), b.lower()
    return (a > b) - (a < b)


def connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.create_collation("unicase", _unicase)  # Anki's custom collation
    return conn


def deck_ids(conn: sqlite3.Connection, deck: str) -> list[int]:
    """The deck's id plus its subdecks' (Anki joins deck path parts with \\x1f)."""
    rows = conn.execute("select id, name from decks").fetchall()
    wanted = deck.replace("::", "\x1f")
    ids = [i for i, name in rows if name == wanted or name.startswith(wanted + "\x1f")]
    if not ids:
        names = sorted(name.replace("\x1f", "::") for _, name in rows)
        raise SystemExit(f"Deck {deck!r} not found. Decks:\n  " + "\n  ".join(names))
    return ids


def today_number(conn: sqlite3.Connection, now: float | None = None) -> tuple[int, int]:
    """Anki's day number for today, and the unix time when today ends.

    `col.crt` is the collection's creation time at the day rollover hour, so whole days
    since then give Anki's "today". (Off by an hour around DST changes; fine here.)
    """
    now = time.time() if now is None else now
    (crt,) = conn.execute("select crt from col").fetchone()
    today = int((now - crt) // 86400)
    return today, crt + (today + 1) * 86400


def day_start(conn: sqlite3.Connection, day: date) -> float:
    """Unix time when the Anki day that begins on calendar date `day` starts.

    Anki's day starts at the rollover hour (default 4 AM), so a paper made at midnight
    should use the Anki day that starts later that morning, not the one still running.
    """
    (crt,) = conn.execute("select crt from col").fetchone()
    midnight = datetime(day.year, day.month, day.day).timestamp()  # local time
    return crt + math.ceil((midnight - crt) / 86400) * 86400


def last_review_ms(conn: sqlite3.Connection, deck: str) -> int:
    """Time (ms) of the most recent review in the deck: changes whenever you study it."""
    dids = deck_ids(conn, deck)
    marks = ",".join("?" * len(dids))
    (last,) = conn.execute(
        f"""select max(r.id) from revlog r join cards c on c.id = r.cid
            where c.did in ({marks}) or c.odid in ({marks})""",
        dids + dids,
    ).fetchone()
    return last or 0


def _field_ords(conn: sqlite3.Connection, name: str) -> dict[int, int]:
    """notetype id -> index of the field called `name`."""
    rows = conn.execute("select ntid, ord from fields where name = ?", (name,))
    return dict(rows.fetchall())


def _overdue_days(queue: int, due: int, today: int) -> int:
    return max(0, today - due) if queue in (2, 3) else 0


def _rank(text: str) -> int | None:
    text = text.strip()
    return int(text) if text.isdigit() else None


def _due_in(queue: int, due: int, today: int, day_end: int) -> int | None:
    if queue == 1:  # intraday learning: `due` is a unix timestamp
        if due < day_end:
            return 0
        return int((due - (day_end - 86400)) // 86400)
    if queue in (2, 3):  # review / interday learning: `due` is a day number
        return due - today
    return None


def _is_due(queue: int, due: int, today: int, day_end: int) -> bool:
    due_in = _due_in(queue, due, today, day_end)
    return due_in is not None and due_in <= 0


def load_cards(
    conn: sqlite3.Connection,
    language: Language,
    deck: str,
    word_field: str,
    back_field: str,
    rank_field: str | None = None,
    known_interval: int = 21,
    new_per_day: int = 20,
    now: float | None = None,
    lapse_lookback_days: int = 7,
) -> list[Card]:
    dids = deck_ids(conn, deck)
    word_ords = _field_ords(conn, word_field)
    back_ords = _field_ords(conn, back_field)
    rank_ords = _field_ords(conn, rank_field) if rank_field else {}
    today, day_end = today_number(conn, now)
    day_end_ms = day_end * 1000
    day_start_ms = (day_end - 86400) * 1000
    lookback_start_ms = day_start_ms - lapse_lookback_days * 86_400_000

    marks = ",".join("?" * len(dids))
    rows = conn.execute(
        f"""select c.id, c.nid, n.mid, n.flds, c.type, c.queue, c.ivl, c.due
            from cards c join notes n on n.id = c.nid
            where c.did in ({marks}) or c.odid in ({marks})
            order by c.due, c.ord""",
        dids + dids,
    ).fetchall()

    # How many new cards were already introduced today (their first review is today)
    (introduced_today,) = conn.execute(
        f"""select count(*) from (
              select r.cid from revlog r join cards c on c.id = r.cid
              where c.did in ({marks}) or c.odid in ({marks})
              group by r.cid having min(r.id) >= ?)""",
        dids + dids + [day_start_ms],
    ).fetchone()
    new_slots = max(0, new_per_day - introduced_today)

    # Recent "Again" (ease=1) presses, split into review/relearn lapses (type 1, 2)
    # vs initial-learning misses (type 0). Review/relearn lapses take precedence.
    lapse_rows = conn.execute(
        f"""select r.cid, r.type in (1, 2) as is_review, max(r.id), count(*)
            from revlog r join cards c on c.id = r.cid
            where (c.did in ({marks}) or c.odid in ({marks}))
              and r.ease = 1
              and r.type in (0, 1, 2)
              and r.id >= ? and r.id < ?
            group by r.cid, is_review""",
        dids + dids + [lookback_start_ms, day_end_ms],
    ).fetchall()
    lapses: dict[int, tuple[int, int, bool]] = {}
    for cid, is_review, last_ms, cnt in lapse_rows:
        is_rev = bool(is_review)
        days_ago = max(0, math.ceil((day_start_ms - last_ms) / 86_400_000))
        prev = lapses.get(cid)
        if prev is None or (is_rev and not prev[2]):
            lapses[cid] = (days_ago, cnt, is_rev)

    skipped_notetypes: set[int] = set()
    cards: list[Card] = []
    for cid, nid, mid, flds, ctype, queue, ivl, due in rows:
        if mid not in word_ords:
            skipped_notetypes.add(mid)
            continue
        fields = flds.split("\x1f")
        word = clean_field(fields[word_ords[mid]])
        back = clean_field(fields[back_ords[mid]]) if mid in back_ords else ""
        lemma = language.normalize_card_entry(word)
        if not lemma:
            continue

        due_in = None if ctype == 0 else _due_in(queue, due, today, day_end)
        if ctype == 0:  # new
            if queue == 0 and new_slots > 0:
                bucket, new_slots = NEW_TODAY, new_slots - 1
            else:
                bucket = NEW
        elif due_in is not None and due_in <= 0:
            bucket = DUE
        elif ctype == 2 and ivl >= known_interval:
            bucket = KNOWN
        else:
            bucket = YOUNG
        rank = _rank(fields[rank_ords[mid]]) if mid in rank_ords else None
        overdue = _overdue_days(queue, due, today) if bucket == DUE else 0
        lapsed_days_ago, recent_lapses, lapsed_review = lapses.get(
            cid, (None, 0, False)
        )
        cards.append(
            Card(
                cid,
                nid,
                word,
                lemma,
                back,
                bucket,
                max(ivl, 0),
                overdue,
                rank,
                due_in,
                lapsed_days_ago,
                recent_lapses,
                lapsed_review,
            )
        )

    if skipped_notetypes:
        print(
            f"Note: skipped cards from {len(skipped_notetypes)} note type(s) without a "
            f"{word_field!r} field.",
            file=sys.stderr,
        )
    return cards


def bucket_counts(cards: list[Card]) -> Counter[str]:
    return Counter(c.bucket for c in cards)


def studied_lemmas(cards: list[Card], language: Language) -> set[str]:
    """Lowercased forms of words the learner has studied (or meets today): these count
    as known."""
    return {
        k for c in cards if c.bucket in STUDIED for k in language.lemma_keys(c.lemma)
    }


def deck_lemmas(cards: list[Card], language: Language) -> set[str]:
    return {k for c in cards for k in language.lemma_keys(c.lemma)}


def is_upcoming_lapse(card: Card, due_window: int = 2) -> bool:
    """True if the card was recently answered Again and is due within `due_window` days."""
    return (
        card.lapsed_days_ago is not None
        and card.due_in is not None
        and card.due_in <= due_window
    )


def pick_targets(cards: list[Card], n: int, due_window: int = 2) -> list[Card]:
    """Today's words to work into articles, most urgent first, one card per lemma.

    1. Review/relearn lapses from yesterday (or today), due within `due_window` days.
    2. Initial-learning misses from yesterday (or today), due within `due_window` days.
    3. Older recent review/relearn lapses, due within `due_window` days.
    4. Older recent initial-learning misses, due within `due_window` days.
    5. Overdue reviews: most overdue first, then most frequent (lowest rank).
    6. Reviews due exactly today, most frequent first.
    7. Today's new cards (last-resort fallback), in Anki's order.
    """

    def priority(card: Card) -> tuple:
        rank = card.rank if card.rank is not None else float("inf")
        if is_upcoming_lapse(card, due_window):
            assert card.lapsed_days_ago is not None and card.due_in is not None
            recent = card.lapsed_days_ago <= 1
            if recent and card.lapsed_review:
                tier = 0
            elif recent:
                tier = 1
            elif card.lapsed_review:
                tier = 2
            else:
                tier = 3
            return (
                tier,
                max(card.due_in, 0),  # due today/overdue before tomorrow before day+2
                card.lapsed_days_ago,
                -card.recent_lapses,
                rank,
            )
        if card.bucket == DUE and card.overdue > 0:
            return (4, -card.overdue, 0, 0, rank)
        if card.bucket == DUE:
            return (5, 0, 0, 0, rank)
        return (6, 0, 0, 0, 0)  # NEW_TODAY: sorted() is stable, keeps Anki's order

    candidates = [
        c
        for c in cards
        if is_upcoming_lapse(c, due_window) or c.bucket in (DUE, NEW_TODAY)
    ]
    picked: list[Card] = []
    seen: set[str] = set()
    for card in sorted(candidates, key=priority):
        if card.lemma.lower() not in seen:
            seen.add(card.lemma.lower())
            picked.append(card)
        if len(picked) == n:
            break
    return picked
