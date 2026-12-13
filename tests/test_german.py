import pytest

from tagesschatz.languages.de import GERMAN, lemma_keys, normalize_card_entry


@pytest.mark.parametrize(
    ("entry", "lemma"),
    [
        ("die Entdeckung, -en", "Entdeckung"),
        ("das Wetter, -", "Wetter"),
        ("die Altstadt, -̈e", "Altstadt"),
        ("anfangen, fängt an, fing an, hat angefangen", "anfangen"),
        ("erholen (sich), erholt, erholte, hat erholt", "erholen"),
        ("andere (r, s)", "andere"),
        ("final (er, e, es)", "final"),
        ("EU (Europäische Union)", "EU"),
        ("lediglich", "lediglich"),
        ("die E-Mail, -s", "E-Mail"),
        ("<b>der Hund</b>, -e [sound:hund.mp3]", "Hund"),
        ("das&nbsp;Haus, -̈er", "Haus"),
    ],
)
def test_normalize_card_entry(entry, lemma):
    assert normalize_card_entry(entry) == lemma


def test_lemma_keys_adds_spacy_adjective_form():
    assert lemma_keys("andere") == {"andere", "anderer"}
    assert lemma_keys("viel") == {"viel", "vieler"}
    assert lemma_keys("Hund") == {"hund"}  # nouns unchanged


@pytest.fixture(scope="module")
def lemmatizer():
    from tagesschatz.lemma import Lemmatizer

    return Lemmatizer(GERMAN)


def test_separable_verb_is_rejoined(lemmatizer):
    toks = lemmatizer.tokens("Ich rufe dich morgen an.")
    lemmas = [t.lemma for t in toks]
    assert "anrufen" in lemmas
    assert "an" not in lemmas  # the detached prefix is dropped


def test_non_separable_text_unchanged(lemmatizer):
    lemmas = [t.lemma for t in lemmatizer.tokens("Er hat angefangen.")]
    assert "anfangen" in lemmas
