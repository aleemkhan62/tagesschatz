"""German. All German-specific strings and rules live in this file."""

from __future__ import annotations

import re
from datetime import date

from spacy.tokens import Doc

from tagesschatz.languages.base import Language, Tok, clean_field

_ARTICLE_RE = re.compile(r"^(der|die|das)\s+", re.IGNORECASE)
_PAREN_RE = re.compile(r"\([^)]*\)")


def normalize_card_entry(text: str) -> str:
    """Turn the deck's German field into a lemma spaCy will also produce.

    Examples from the frequency deck:
      "die Entdeckung, -en"                       -> "Entdeckung"
      "anfangen, fängt an, fing an, hat angefangen" -> "anfangen"
      "erholen (sich), erholt, ..."               -> "erholen"
      "andere (r, s)"                             -> "andere"
      "final (er, e, es)"                         -> "final"
      "EU (Europäische Union)"                    -> "EU"
    """
    text = clean_field(text)
    text = _PAREN_RE.sub("", text)
    text = text.split(",")[0].strip()
    text = _ARTICLE_RE.sub("", text)
    return " ".join(text.split())


def lemma_keys(lemma: str) -> set[str]:
    """spaCy lemmatizes adjectives and determiners to an -er form ("viele" -> "vieler",
    "anderen" -> "anderer"), while the deck lists "viel" / "andere". Match both.
    Extra keys for non-adjectives ("fahrener") are harmless: they never occur.
    """
    key = lemma.lower()
    if lemma != key or " " in key:  # nouns are capitalized
        return {key}
    return {key, key + "r" if key.endswith("e") else key + "er"}


def hyphen_part_forms(part: str) -> set[str]:
    """Easy-German news hyphenates compounds ("Regierungs-Chef", "Welt-Krieg").
    A first part may carry a linking -s ("Regierungs" -> "Regierung")."""
    key = part.lower()
    forms = {key}
    if key.endswith("s") and len(key) > 4:
        forms.add(key[:-1])
    return forms


def merge_tokens(doc: Doc) -> list[Tok]:
    """Rejoin separable verbs: "Ich rufe dich an" -> lemma "anrufen" on "rufe".

    spaCy's German parser marks the detached prefix with the dependency label "svp".
    """
    prefixes: dict[int, str] = {}
    for t in doc:
        if t.dep_ == "svp" and t.head.i != t.i:
            prefixes[t.head.i] = t.text.lower()

    out: list[Tok] = []
    for t in doc:
        if t.is_space or (t.dep_ == "svp" and t.head.i != t.i):
            continue
        lemma = t.lemma_
        if t.i in prefixes and not lemma.lower().startswith(prefixes[t.i]):
            lemma = prefixes[t.i] + lemma
        out.append(Tok(t.text, lemma, t.pos_, t.idx))
    return out


# Lowercased; matched against both the lemma and the surface form of each token.
_FUNCTION_WORDS_TEXT = """
    der die das den dem des ein eine einen einem einer eines kein keine keinen keinem
    keiner keines
    ich du er sie es wir ihr mich dich sich uns euch mir dir ihm ihn ihnen
    mein meine meinen meinem meiner meines dein deine deinen deinem deiner deines
    sein seine seinen seinem seiner seines ihre ihren ihrem ihrer ihres
    unser unsere unseren unserem unserer euer eure euren eurem eurer
    dieser diese dieses diesen diesem man wer was welcher welche welches welchen
    welchem
    und oder aber denn sondern doch dass ob weil wenn als wie da damit
    in an auf aus bei mit nach von zu zum zur im am ins ans vom beim um für gegen ohne
    durch über unter vor hinter neben zwischen seit bis
    alle aller
    nicht auch noch schon nur so sehr ja nein
    sein bin bist ist sind seid war waren gewesen haben habe hast hat habt hatte
    hatten werden wird wurde wurden geworden
"""
FUNCTION_WORDS = frozenset(_FUNCTION_WORDS_TEXT.split())


FEEDS = {
    "domestic": ["https://www.tagesschau.de/inland/index~rss2.xml"],
    "world": ["https://www.tagesschau.de/ausland/index~rss2.xml"],
    "culture": [
        "https://www.tagesschau.de/kultur/index~rss2.xml",
        "https://www.sportschau.de/index~rss2.xml",
    ],
}

LEVEL_NOTES = {
    "A2": (
        "Short main clauses. Present tense and Perfekt only (Präteritum only for sein, "
        "haben and modal verbs). Simple weil/dass clauses at most. No Passiv, no "
        "Konjunktiv, no Genitiv."
    ),
    "B1": (
        "Mostly present tense and Perfekt; Präteritum only for sein, haben and modal "
        "verbs. Simple Nebensätze (weil, dass, wenn, obwohl, relative clauses) are fine. "
        "Avoid Konjunktiv I (indirect speech: write 'sagt, dass ...' with indicative "
        "instead), heavy Passiv, long noun chains and the formal news style."
    ),
    "B2": (
        "Normal written German, including Präteritum and Passiv. Prefer clear sentences "
        "over the dense formal news style; avoid stacked Genitiv and Nominalstil."
    ),
}

UI = {
    "tagline": "Die Nachrichten von heute, in deinen Wörtern",
    "questions": "Fragen zum Text",
    "glossary": "Neue Wörter",
    "source": "Quelle",
    "known": "bekannt",
    "todays_words": "Deine Wörter heute",
    "archive": "Alle Ausgaben",
    "legend_target": "Anki-Wort von heute",
    "legend_gloss": "neues Wort",
    "legend_hint": "Tippe auf ein Wort für die Bedeutung.",
    "topic_domestic": "Inland",
    "topic_world": "Ausland",
    "topic_culture": "Kultur & Sport",
}

_WEEKDAYS = [
    "Montag",
    "Dienstag",
    "Mittwoch",
    "Donnerstag",
    "Freitag",
    "Samstag",
    "Sonntag",
]
_MONTHS = [
    "Januar",
    "Februar",
    "März",
    "April",
    "Mai",
    "Juni",
    "Juli",
    "August",
    "September",
    "Oktober",
    "November",
    "Dezember",
]


def long_date(day: date) -> str:
    return f"{_WEEKDAYS[day.weekday()]}, {day.day}. {_MONTHS[day.month - 1]} {day.year}"


GERMAN = Language(
    code="de",
    name="German",
    spacy_model="de_core_news_md",
    normalize_card_entry=normalize_card_entry,
    lemma_keys=lemma_keys,
    hyphen_part_forms=hyphen_part_forms,
    merge_tokens=merge_tokens,
    function_words=FUNCTION_WORDS,
    feeds=FEEDS,
    level_notes=LEVEL_NOTES,
    ui=UI,
    long_date=long_date,
)
