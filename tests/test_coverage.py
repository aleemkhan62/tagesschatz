from tagesschatz.coverage import score
from tagesschatz.languages import Tok


def toks(*specs):
    """("Hunde", "Hund", "NOUN"), ... -> list[Tok]"""
    return [Tok(*s) for s in specs]


TEXT = toks(
    ("Die", "der", "DET"),
    ("Hunde", "Hund", "NOUN"),
    ("von", "von", "ADP"),
    ("Merz", "Merz", "PROPN"),  # proper noun: not scored
    ("bellen", "bellen", "VERB"),
    ("3", "3", "NUM"),  # number: not scored
    ("laut", "laut", "ADJ"),
    (".", "--", "PUNCT"),  # punctuation: not scored
)


def test_coverage_counts_only_content_tokens():
    r = score(TEXT, known={"hund"}, function_words=frozenset({"der", "von"}))
    assert r.content_tokens == 5  # Die Hunde von bellen laut
    assert r.known_tokens == 3  # Die (function), Hunde, von (function)
    assert r.coverage == 3 / 5


def test_unknown_split_by_deck():
    r = score(
        TEXT, known={"hund"}, function_words=frozenset({"der", "von"}), deck={"laut"}
    )
    assert r.in_deck_unstudied == {"laut": 1}
    assert r.not_in_deck == {"bellen": 1}


def test_surface_form_matches_when_lemma_does_not():
    r = score(toks(("lediglich", "ledig", "ADV")), known={"lediglich"})
    assert r.coverage == 1.0


def test_whole_word_matching_only():
    # A compound is unknown even if its parts are known
    r = score(
        toks(("Bundesregierung", "Bundesregierung", "NOUN")),
        known={"bund", "regierung"},
    )
    assert r.coverage == 0.0


def test_empty_text_is_fully_covered():
    assert score([], known=set()).coverage == 1.0


def test_seen_records_studied_words():
    r = score(toks(("Hunde", "Hund", "NOUN"), ("Hund", "Hund", "NOUN")), known={"hund"})
    assert r.seen == {"hund": 2}


def test_hyphenated_word_known_if_every_part_is():
    r = score(toks(("Welt-Krieg", "Welt-Krieg", "NOUN")), known={"welt", "krieg"})
    assert r.coverage == 1.0
    assert r.seen == {"welt": 1, "krieg": 1}


def test_hyphenated_word_unknown_if_a_part_is_not():
    r = score(toks(("Pflege-Heim", "Pflege-Heim", "NOUN")), known={"heim"})
    assert r.coverage == 0.0
    assert r.not_in_deck == {"Pflege-Heim": 1}


def test_hyphen_part_forms_hook():
    from tagesschatz.languages.de import hyphen_part_forms

    r = score(
        toks(("Regierungs-Chef", "Regierungs-Chef", "NOUN")),
        known={"regierung", "chef"},
        part_forms=hyphen_part_forms,
    )
    assert r.coverage == 1.0
