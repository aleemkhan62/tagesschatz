"""Spanish. All Spanish-specific strings and rules live in this file."""

from __future__ import annotations

import re
from datetime import date

from spacy.tokens import Doc

from tagesschatz.languages.base import Language, Tok, clean_field

_ARTICLE_RE = re.compile(r"^(el|la|los|las|un|una)\s+(?=\S)", re.IGNORECASE)
_PAREN_RE = re.compile(r"\([^)]*\)")
_BRACKET_RE = re.compile(r"\[[^\]]*\]")
_HEAD_SPLIT_RE = re.compile(r"[;,:]")
_GENDER_SLASH_RE = re.compile(r"/[ao]$", re.IGNORECASE)


def normalize_card_entry(text: str) -> str:
    """Turn a Spanish Anki field into a lemma spaCy will also produce.

    Handles common frequency-deck conventions:
      "casa (nf)"                       -> "casa"
      "autor (nm/f)"                    -> "autor"
      "dentro (adv) [also adentro]"     -> "dentro"
      "acuerdo (nm); de acuerdo"        -> "acuerdo"
      "debido: debido a (adj)"          -> "debido"
      "éste, ésta (pron)"               -> "éste"
      "el perro, -s"                    -> "perro"
      "niño/a"                          -> "niño"
      "la (pron)"                       -> "la"
    """
    text = clean_field(text)
    text = _BRACKET_RE.sub("", text)
    text = _PAREN_RE.sub("", text)
    text = _HEAD_SPLIT_RE.split(text)[0].strip()
    text = _ARTICLE_RE.sub("", text)
    text = _GENDER_SLASH_RE.sub("", text)
    text = text.strip("¡¿!? ")
    return " ".join(text.split())


def lemma_keys(lemma: str) -> set[str]:
    """Deck lemma -> lowercased match keys to bridge deck vs spaCy conventions.

    - Reflexive verbs listed as "-arse/-erse/-irse" match their base infinitive when
      conjugated ("Se apuró" -> spaCy lemma "apurar").
    - Masculine "-or" nouns/adjectives ("profesor", "director", "trabajador") also
      match feminine "-ora" lemmas that spaCy leaves un-masculinized.
    """
    key = lemma.lower()
    keys = {key}
    if " " in key:
        return keys
    if len(key) > 4 and key.endswith(("arse", "erse", "irse")):
        keys.add(key[:-2])
    if len(key) > 4 and key.endswith("or"):
        keys.add(key + "a")
    return keys


def merge_tokens(doc: Doc) -> list[Tok]:
    """Normalize enclitic-pronoun verb lemmas from spaCy's Spanish pipeline.

    spaCy lemmatizes verbs with attached clitics as two space-separated lemmas
    ("levantarme" -> "levantar yo", "hacerlo" -> "hacer él", "sentarse" -> "sentar él").
    Strip the trailing pronoun lemma so the token matches the verb in the deck.
    """
    out: list[Tok] = []
    for t in doc:
        if t.is_space:
            continue
        lemma = t.lemma_
        if t.pos_ in ("VERB", "AUX") and " " in lemma:
            lemma = lemma.split()[0]
        out.append(Tok(t.text, lemma, t.pos_, t.idx))
    return out


# Lowercased; matched against both the lemma and the surface form of each token.
_FUNCTION_WORDS_TEXT = """
    el la los las lo un una unos unas al del
    yo tú vos usted él ella ello nosotros nosotras vosotros vosotras ustedes ellos ellas
    me te se nos os le les la las lo los mí ti sí conmigo contigo consigo
    mi mis tu tus su sus nuestro nuestra nuestros nuestras vuestro vuestra vuestros
    vuestras mío mía míos mías tuyo tuya tuyos tuyas suyo suya suyos suyas
    este esta estos estas esto ese esa esos esas eso aquel aquella aquellos aquellas
    aquello éste ésta éstos éstas ése ésa ésos ésas
    que quien quienes cual cuales cuyo cuya cuyos cuyas donde cuando como cuanto
    qué quién quiénes cuál cuáles dónde cuándo cómo cuánto cuánta cuántos cuántas
    y e o u pero sino ni aunque porque pues mientras si como
    a ante bajo con contra de desde durante en entre hacia hasta mediante para por
    según sin sobre tras
    no sí también tampoco muy más menos ya aún todavía solo sólo tan tanto todo toda
    todos todas cada otro otra otros otras mismo misma mismos mismas algo alguien
    nada nadie algún alguno alguna algunos algunas ningún ninguno ninguna
    ser soy eres es somos sois son era eras éramos eran fui fuiste fue fuimos fueron
    sido siendo sea seas seamos sean será serán sería serían
    estar estoy estás está estamos estáis están estaba estaban estuve estuvo estado
    estando esté estén estará estarán estaría estarían
    haber he has ha hay hemos habéis han había habían hubo habido habiendo haya hayan
    habrá habrán habría habrían
    ir voy vas va vamos vais van iba iban ido yendo vaya vayan irá irán
"""
FUNCTION_WORDS = frozenset(_FUNCTION_WORDS_TEXT.split())


FEEDS = {
    "domestic": [
        "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/section/espana/portada",
    ],
    "world": [
        "https://feeds.bbci.co.uk/mundo/rss.xml",
        "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/section/internacional/portada",
    ],
    "culture": [
        "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/section/cultura/portada",
        "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/section/deportes/portada",
    ],
}

LEVEL_NOTES = {
    "A2": (
        "Short, clear sentences. Present tense, pretérito perfecto (ha dicho), "
        "ir a + infinitivo, and simple pretérito indefinido for common verbs. "
        "Avoid subjunctive (subjuntivo) and passive voice."
    ),
    "B1": (
        "Present tense, pretérito indefinido, imperfecto, pretérito perfecto, and simple "
        "future. Simple subordinate clauses (que, porque, cuando, aunque, si) and light "
        "present subjunctive after common triggers (esperar que, querer que) are fine. "
        "Avoid literary past tenses, heavy pasiva perifrástica, and dense formal news style."
    ),
    "B2": (
        "Natural written Spanish, including subjunctive, conditional, and pasiva refleja "
        "(se dice). Prefer clear, direct sentences over dense formal journalism."
    ),
}

UI = {
    "tagline": "Las noticias de hoy, con tus palabras",
    "questions": "Preguntas sobre el texto",
    "glossary": "Palabras nuevas",
    "source": "Fuente",
    "known": "conocido",
    "todays_words": "Tus palabras de hoy",
    "archive": "Todas las ediciones",
    "legend_target": "Palabra de Anki hoy",
    "legend_gloss": "palabra nueva",
    "legend_hint": "Toca una palabra para ver su significado.",
    "topic_domestic": "España",
    "topic_world": "Mundo",
    "topic_culture": "Cultura y Deporte",
}

_WEEKDAYS = [
    "Lunes",
    "Martes",
    "Miércoles",
    "Jueves",
    "Viernes",
    "Sábado",
    "Domingo",
]
_MONTHS = [
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
]


def long_date(day: date) -> str:
    return f"{_WEEKDAYS[day.weekday()]}, {day.day} de {_MONTHS[day.month - 1]} de {day.year}"


SPANISH = Language(
    code="es",
    name="Spanish",
    spacy_model="es_core_news_md",
    normalize_card_entry=normalize_card_entry,
    lemma_keys=lemma_keys,
    merge_tokens=merge_tokens,
    function_words=FUNCTION_WORDS,
    feeds=FEEDS,
    level_notes=LEVEL_NOTES,
    ui=UI,
    long_date=long_date,
)
