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
        create table revlog (id integer, cid integer);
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
    conn.executemany("insert into revlog values (?, ?)", revlog)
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


def test_pick_targets_overdue_first_then_new_then_due_today(tmp_path):
    conn = make_collection(
        tmp_path / "c.anki2",
        [
            ("heute", DECK, 2, 2, 10, TODAY),  # due today, not overdue
            ("etwas", DECK, 2, 2, 10, TODAY - 3),  # 3 days overdue
            ("sehr", DECK, 2, 2, 10, TODAY - 9),  # 9 days overdue
            ("neu", DECK, 0, 0, 0, 1),  # new today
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
        "neu",
        "heute",
    ]
    assert [c.lemma for c in anki.pick_targets(cards, 2)] == ["sehr", "etwas"]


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
