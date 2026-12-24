from datetime import date

import pytest

from tagesschatz.languages import get_language
from tagesschatz.languages.es import (
    SPANISH,
    lemma_keys,
    long_date,
    normalize_card_entry,
)


@pytest.mark.parametrize(
    ("entry", "lemma"),
    [
        ("casa (nf)", "casa"),
        ("autor (nm/f)", "autor"),
        ("tomar (v)", "tomar"),
        ("cualquier (adj, pron)", "cualquier"),
        ("dentro (adv) [also adentro]", "dentro"),
        ("acuerdo (nm); de acuerdo", "acuerdo"),
        ("debido: debido a (adj)", "debido"),
        ("éste, ésta (pron)", "éste"),
        ("el perro, -s", "perro"),
        ("la casa", "casa"),
        ("niño/a", "niño"),
        ("profesor/a", "profesor"),
        ("la (pron)", "la"),
        ("un (art)", "un"),
        ("<b>el árbol</b> [sound:arbol.mp3]", "árbol"),
        ("¿cómo?", "cómo"),
    ],
)
def test_normalize_card_entry(entry, lemma):
    assert normalize_card_entry(entry) == lemma


def test_lemma_keys_handles_reflexive_and_or_feminine():
    assert lemma_keys("apurarse") == {"apurarse", "apurar"}
    assert lemma_keys("sentirse") == {"sentirse", "sentir"}
    assert lemma_keys("profesor") == {"profesor", "profesora"}
    assert lemma_keys("director") == {"director", "directora"}
    # Avoid false -o -> -a collisions (e.g. caso != casa)
    assert lemma_keys("caso") == {"caso"}


def test_long_date_and_registry():
    assert get_language("es") is SPANISH
    assert long_date(date(2026, 12, 24)) == "Jueves, 24 de diciembre de 2026"


@pytest.fixture(scope="module")
def lemmatizer():
    from tagesschatz.lemma import Lemmatizer

    return Lemmatizer(SPANISH)


def test_enclitic_pronouns_are_stripped_from_verb_lemmas(lemmatizer):
    toks = lemmatizer.tokens("Ella quiere levantarse y hacerlo pronto.")
    lemmas = [t.lemma for t in toks]
    assert "levantar" in lemmas
    assert "hacer" in lemmas
    assert not any(" " in lemma for lemma in lemmas)


def test_conjugated_verbs_and_plurals_lemmatize(lemmatizer):
    lemmas = {
        t.lemma for t in lemmatizer.tokens("Las directoras explicaron los casos.")
    }
    assert {"directora", "explicar", "caso"} <= lemmas
