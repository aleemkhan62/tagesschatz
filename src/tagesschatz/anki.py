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


def _is_due(queue: int, due: int, today: int, day_end: int) -> bool:
    if queue == 1:  # intraday learning: `due` is a unix timestamp
        return due < day_end
    if queue in (2, 3):  # review / interday learning: `due` is a day number
        return due <= today
    return False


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
) -> list[Card]:
    dids = deck_ids(conn, deck)
    word_ords = _field_ords(conn, word_field)
    back_ords = _field_ords(conn, back_field)
    rank_ords = _field_ords(conn, rank_field) if rank_field else {}
    today, day_end = today_number(conn, now)
    day_start_ms = (day_end - 86400) * 1000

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

        if ctype == 0:  # new
            if queue == 0 and new_slots > 0:
                bucket, new_slots = NEW_TODAY, new_slots - 1
            else:
                bucket = NEW
        elif _is_due(queue, due, today, day_end):
            bucket = DUE
        elif ctype == 2 and ivl >= known_interval:
            bucket = KNOWN
        else:
            bucket = YOUNG
        rank = _rank(fields[rank_ords[mid]]) if mid in rank_ords else None
        overdue = _overdue_days(queue, due, today) if bucket == DUE else 0
        cards.append(
            Card(cid, nid, word, lemma, back, bucket, max(ivl, 0), overdue, rank)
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


def pick_targets(cards: list[Card], n: int) -> list[Card]:
    """Today's words to work into articles, most urgent first, one card per lemma.

    1. Overdue reviews: most overdue first, then most frequent (lowest rank).
    2. Today's new cards, in Anki's order.
    3. Reviews due exactly today, most frequent first.

    While there is a backlog, (1) fills every slot; once it is cleared, new words lead.
    """

    def priority(card: Card) -> tuple:
        rank = card.rank if card.rank is not None else float("inf")
        if card.bucket == DUE and card.overdue > 0:
            return (0, -card.overdue, rank)
        if card.bucket == NEW_TODAY:
            return (1, 0, 0)  # sorted() is stable: keeps Anki's new-card order
        return (2, 0, rank)

    candidates = [c for c in cards if c.bucket in (DUE, NEW_TODAY)]
    picked: list[Card] = []
    seen: set[str] = set()
    for card in sorted(candidates, key=priority):
        if card.lemma.lower() not in seen:
            seen.add(card.lemma.lower())
            picked.append(card)
        if len(picked) == n:
            break
    return picked
