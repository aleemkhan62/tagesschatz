"""Bucketing on a tiny hand-built collection with the same columns Anki uses."""

import sqlite3

import pytest

from tagesschatz import anki
from tagesschatz.languages.de import GERMAN

CRT = 1_700_000_000
TODAY = 10
NOW = CRT + TODAY * 86400 + 3600  # one hour into Anki-day 10
DAY_START_MS = (CRT + TODAY * 86400) * 1000
DECK = 100
NOTETYPE = 7


def make_collection(path, cards, revlog=()):
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        create table col (crt integer);
        create table decks (id integer, name text);
        create table fields (ntid integer, ord integer, name text);
        create table notes (id integer, mid integer, flds text);
        create table cards (id integer, nid integer, did integer, odid integer, ord integer,
                            type integer, queue integer, ivl integer, due integer);
        create table revlog (id integer, cid integer, ease integer, type integer);
        """
    )
    conn.execute("insert into col values (?)", (CRT,))
    conn.executemany(
        "insert into decks values (?, ?)",
        [(DECK, "Deutsch"), (DECK + 1, "Deutsch\x1fExtra"), (200, "Spanish")],
    )
    conn.executemany(
        "insert into fields values (?, ?, ?)",
        [(NOTETYPE, 0, "Rank"), (NOTETYPE, 1, "Word"), (NOTETYPE, 2, "Definition 1")],
    )
    for i, (word, did, ctype, queue, ivl, due) in enumerate(cards, start=1):
        conn.execute(
            "insert into notes values (?, ?, ?)",
            (i, NOTETYPE, f"{i}\x1f{word}\x1fmeaning {i}"),
        )
        conn.execute(
            "insert into cards values (?, ?, ?, 0, 0, ?, ?, ?, ?)",
            (i, i, did, ctype, queue, ivl, due),
        )
    normalized_revlog = [
        row if len(row) == 4 else (row[0], row[1], 3, 1) for row in revlog
    ]
    conn.executemany("insert into revlog values (?, ?, ?, ?)", normalized_revlog)
    conn.commit()
    return conn


def load(conn, new_per_day=2):
    cards = anki.load_cards(
        conn,
        GERMAN,
        deck="Deutsch",
        word_field="Word",
        back_field="Definition 1",
        known_interval=21,
        new_per_day=new_per_day,
        now=NOW,
    )
    return {c.lemma: c.bucket for c in cards}


@pytest.fixture
def conn(tmp_path):
    return make_collection(
        tmp_path / "c.anki2",
        [
            # word, deck, type, queue, ivl, due
            ("der Hund, -e", DECK, 2, 2, 30, TODAY + 5),  # mature, not due
            ("die Katze, -n", DECK, 2, 2, 5, TODAY + 1),  # young, not due
            ("laufen, läuft", DECK, 2, 2, 40, TODAY),  # review due today
            ("alt", DECK, 2, 2, 40, TODAY - 50),  # overdue
            ("neu", DECK, 1, 1, 0, NOW + 600),  # learning, due later today
            ("schnell", DECK + 1, 2, 2, 30, TODAY + 3),  # subdeck counts
            ("erste", DECK, 0, 0, 0, 1),  # next new cards, in due order
            ("zweite", DECK, 0, 0, 0, 2),
            ("dritte", DECK, 0, 0, 0, 3),
            ("gesperrt", DECK, 0, -1, 0, 0),  # suspended new: never "today"
            ("el perro", 200, 2, 2, 30, TODAY),  # other deck: ignored
        ],
    )


def test_buckets(conn):
    buckets = load(conn)
    assert buckets["Hund"] == anki.KNOWN
    assert buckets["Katze"] == anki.YOUNG
    assert buckets["laufen"] == anki.DUE
    assert buckets["alt"] == anki.DUE
    assert buckets["neu"] == anki.DUE
    assert buckets["schnell"] == anki.KNOWN
    assert buckets["erste"] == anki.NEW_TODAY
    assert buckets["zweite"] == anki.NEW_TODAY
    assert buckets["dritte"] == anki.NEW
    assert buckets["gesperrt"] == anki.NEW
    assert "el perro" not in buckets


def test_new_cards_already_introduced_today_use_up_the_limit(tmp_path):
    conn = make_collection(
        tmp_path / "c.anki2",
        [
            ("heute", DECK, 1, 1, 0, NOW + 60),  # first seen today
            ("erste", DECK, 0, 0, 0, 1),
            ("zweite", DECK, 0, 0, 0, 2),
        ],
        revlog=[(DAY_START_MS + 1000, 1)],
    )
    buckets = load(conn, new_per_day=2)
    assert buckets["erste"] == anki.NEW_TODAY
    assert buckets["zweite"] == anki.NEW


def test_studied_lemmas_excludes_unstarted(conn):
    cards = anki.load_cards(
        conn,
        GERMAN,
        deck="Deutsch",
        word_field="Word",
        back_field="Definition 1",
        new_per_day=2,
        now=NOW,
    )
    known = anki.studied_lemmas(cards, GERMAN)
    assert {"hund", "laufen", "erste"} <= known
    assert "dritte" not in known


def test_unknown_deck_lists_decks(conn):
    with pytest.raises(SystemExit, match="Spanish"):
        anki.load_cards(conn, GERMAN, deck="Nope", word_field="Word", back_field="x")


def test_copy_collection_reads_source_readonly(tmp_path):
    src = tmp_path / "live.anki2"
    make_collection(src, [("der Hund", DECK, 2, 2, 30, 0)]).close()
    before = src.read_bytes()
    dst = anki.copy_collection(src, tmp_path / "data" / "copy.anki2")
    assert src.read_bytes() == before
    assert sqlite3.connect(dst).execute("select count(*) from cards").fetchone() == (1,)


def test_pick_targets_fallback_overdue_then_due_today_then_new(tmp_path):
    conn = make_collection(
        tmp_path / "c.anki2",
        [
            ("heute", DECK, 2, 2, 10, TODAY),  # due today, not overdue
            ("etwas", DECK, 2, 2, 10, TODAY - 3),  # 3 days overdue
            ("sehr", DECK, 2, 2, 10, TODAY - 9),  # 9 days overdue
            ("neu", DECK, 0, 0, 0, 1),  # new today (last-resort fallback)
        ],
    )
    cards = anki.load_cards(
        conn,
        GERMAN,
        deck="Deutsch",
        word_field="Word",
        back_field="Definition 1",
        new_per_day=5,
        now=NOW,
    )
    assert [c.lemma for c in anki.pick_targets(cards, 10)] == [
        "sehr",
        "etwas",
        "heute",
        "neu",
    ]
    assert [c.lemma for c in anki.pick_targets(cards, 2)] == ["sehr", "etwas"]


def test_pick_targets_prioritizes_recent_lapses_due_soon(tmp_path):
    day_ms = 86_400_000
    yday = DAY_START_MS - 3_600_000  # 1 hour before today's rollover
    three_days_ago = DAY_START_MS - 2 * day_ms - 3_600_000
    conn = make_collection(
        tmp_path / "c.anki2",
        [
            # 1: review lapse yesterday, due tomorrow
            ("morgen", DECK, 2, 2, 2, TODAY + 1),
            # 2: review lapse yesterday, due today
            ("heute", DECK, 2, 2, 1, TODAY),
            # 3: relearn lapse yesterday, due in 2 days
            ("uebermorgen", DECK, 2, 2, 3, TODAY + 2),
            # 4: review lapse yesterday, due in 3 days (outside default window)
            ("spaeter", DECK, 2, 2, 4, TODAY + 3),
            # 5: initial-learning miss yesterday, due today (below review lapses)
            ("lernen", DECK, 1, 1, 0, NOW + 600),
            # 6: older review lapse (3d ago), due today
            ("aelter", DECK, 2, 2, 3, TODAY),
            # 7: suspended card missed yesterday (must be ignored)
            ("gesperrt", DECK, 2, -1, 1, TODAY),
            # 8: answered Good yesterday, due today (not a lapse)
            ("richtig", DECK, 2, 2, 5, TODAY),
            # 9: overdue review, no recent lapse
            ("ueberfaellig", DECK, 2, 2, 20, TODAY - 10),
            # 10: brand-new card today (last-resort fallback)
            ("neu", DECK, 0, 0, 0, 1),
        ],
        revlog=[
            (yday, 1, 1, 1),  # review Again yesterday
            (yday, 2, 1, 1),  # review Again yesterday
            (yday, 3, 1, 2),  # relearn Again yesterday
            (yday, 4, 1, 1),  # review Again yesterday, due +3d
            (yday, 5, 1, 0),  # initial learning Again yesterday
            (three_days_ago, 6, 1, 1),  # review Again 3d ago
            (yday, 7, 1, 1),  # suspended card
            (yday, 8, 3, 1),  # Good (ease=3), not a lapse
        ],
    )
    cards = anki.load_cards(
        conn,
        GERMAN,
        deck="Deutsch",
        word_field="Word",
        back_field="Definition 1",
        new_per_day=5,
        now=NOW,
    )
    assert [c.lemma for c in anki.pick_targets(cards, 20)] == [
        "heute",  # Tier 0: review lapse yesterday, due today
        "morgen",  # Tier 0: review lapse yesterday, due tomorrow
        "uebermorgen",  # Tier 0: relearn lapse yesterday, due in 2d
        "lernen",  # Tier 1: initial-learning miss yesterday, due today
        "aelter",  # Tier 2: review lapse 3d ago, due today
        "ueberfaellig",  # Tier 4: overdue fallback
        "richtig",  # Tier 5: due today fallback
        "neu",  # Tier 6: new card last-resort fallback
    ]


def test_pick_targets_breaks_lapse_ties_by_count_then_rank(tmp_path):
    yday = DAY_START_MS - 3_600_000
    conn = make_collection(
        tmp_path / "c.anki2",
        [
            ("einmal", DECK, 2, 2, 1, TODAY),  # rank 1, missed once
            ("dreimal", DECK, 2, 2, 1, TODAY),  # rank 2, missed 3 times
            ("zweimal", DECK, 2, 2, 1, TODAY),  # rank 3, missed twice
        ],
        revlog=[
            (yday, 1, 1, 1),
            (yday - 2000, 2, 1, 1),
            (yday - 1000, 2, 1, 2),
            (yday, 2, 1, 2),
            (yday - 1000, 3, 1, 1),
            (yday, 3, 1, 2),
        ],
    )
    cards = anki.load_cards(
        conn,
        GERMAN,
        deck="Deutsch",
        word_field="Word",
        back_field="Definition 1",
        rank_field="Rank",
        now=NOW,
    )
    assert [c.lemma for c in anki.pick_targets(cards, 3)] == [
        "dreimal",
        "zweimal",
        "einmal",
    ]


def test_day_plan_count_basis_lapses_vs_due(tmp_path):
    from dataclasses import replace

    from tagesschatz import cli, config

    yday = DAY_START_MS - 3_600_000
    # 5 lapsed cards + 30 overdue cards -> 35 total candidates
    card_specs = [(f"missed{i}", DECK, 2, 2, 1, TODAY) for i in range(5)] + [
        (f"overdue{i}", DECK, 2, 2, 10, TODAY - 5) for i in range(30)
    ]
    revlog = [(yday, i + 1, 1, 1) for i in range(5)]
    conn = make_collection(tmp_path / "c.anki2", card_specs, revlog=revlog)
    cards = anki.load_cards(
        conn,
        GERMAN,
        deck="Deutsch",
        word_field="Word",
        back_field="Definition 1",
        now=NOW,
    )
    base_cfg = config.Config(
        language="de",
        level="B1",
        anki=config.AnkiConfig("User 1", "Deutsch", "Word", "Definition 1"),
        words_per_article=8,
        min_articles=3,
        max_articles=6,
        topics=["domestic"],
        feeds={},
        max_rounds=3,
        provider="gemini",
        model="gemini-4-neon",
        coverage_threshold=0.95,
        data_dir=tmp_path,
        out_dir=tmp_path,
        count_basis="lapses",
    )

    n_lapses, targets_lapses = cli.day_plan(base_cfg, cards)
    assert n_lapses == 3  # 5 lapses -> min_articles (3), padded with overdue fallbacks
    assert len(targets_lapses) == 24
    assert [c.lemma for c in targets_lapses[:5]] == [f"missed{i}" for i in range(5)]

    due_cfg = replace(base_cfg, count_basis="due")
    n_due, targets_due = cli.day_plan(due_cfg, cards)
    assert n_due == 5  # 35 due cards -> ceil(35/8) = 5 articles
    assert len(targets_due) == 35


def test_pick_targets_breaks_ties_by_frequency_rank(tmp_path):
    # make_collection puts the card's position in the "Rank" field: 1, 2, 3
    conn = make_collection(
        tmp_path / "c.anki2",
        [
            ("selten", DECK, 2, 2, 10, TODAY - 5),
            ("oft", DECK, 2, 2, 10, TODAY - 5),
            ("mittel", DECK, 2, 2, 10, TODAY - 5),
        ],
    )
    conn.execute(
        "update notes set flds = replace(flds, '1\x1fselten', '900\x1fselten')"
    )
    cards = anki.load_cards(
        conn,
        GERMAN,
        deck="Deutsch",
        word_field="Word",
        back_field="Definition 1",
        rank_field="Rank",
        now=NOW,
    )
    assert [c.lemma for c in anki.pick_targets(cards, 3)] == ["oft", "mittel", "selten"]


def test_pick_targets_one_card_per_lemma(tmp_path):
    conn = make_collection(
        tmp_path / "c.anki2",
        [("laut", DECK, 2, 2, 10, TODAY - 2), ("laut", DECK, 2, 2, 10, TODAY - 1)],
    )
    cards = anki.load_cards(
        conn,
        GERMAN,
        deck="Deutsch",
        word_field="Word",
        back_field="Definition 1",
        now=NOW,
    )
    assert len(anki.pick_targets(cards, 5)) == 1


def test_article_count_fits_due_words_within_bounds():
    from tagesschatz.cli import article_count

    assert article_count(0, 8, 3, 6) == 3  # quiet day: still a paper
    assert article_count(30, 8, 3, 6) == 4  # 30 words need 4 articles
    assert article_count(2000, 8, 3, 6) == 6  # backlog: capped
