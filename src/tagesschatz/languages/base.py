"""The few things that differ between target languages.

Everything outside `languages/` works through a `Language` and must not import a specific
language module directly.
"""

from __future__ import annotations

import html
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

from spacy.tokens import Doc


@dataclass(frozen=True)
class Tok:
    """One word of a text after lemmatization (and any language-specific merging)."""

    text: str
    lemma: str
    pos: str  # Universal POS tag from spaCy, e.g. "NOUN", "PROPN", "PUNCT"
    idx: int = -1  # character offset in the original text (for highlighting)


_TAG_RE = re.compile(r"<[^>]+>")
_SOUND_RE = re.compile(r"\[sound:[^\]]*\]")


def clean_field(text: str) -> str:
    """Strip HTML tags, Anki sound tags and entities from an Anki field."""
    text = _SOUND_RE.sub(" ", text)
    text = _TAG_RE.sub(" ", text)
    text = html.unescape(text).replace("\xa0", " ")
    return " ".join(text.split())


def default_normalize(text: str) -> str:
    return clean_field(text)


def default_lemma_keys(lemma: str) -> set[str]:
    return {lemma.lower()}


def default_part_forms(part: str) -> set[str]:
    return {part.lower()}


def default_long_date(day: date) -> str:
    return day.isoformat()


def default_merge(doc: Doc) -> list[Tok]:
    return [Tok(t.text, t.lemma_, t.pos_, t.idx) for t in doc if not t.is_space]


@dataclass(frozen=True)
class Language:
    code: str  # e.g. "de"
    name: str  # e.g. "German"; used in prompts
    spacy_model: str
    # Anki field text -> lemma, e.g. "der Hund, -e" -> "Hund"
    normalize_card_entry: Callable[[str], str] = default_normalize
    # Deck lemma -> lowercased forms to match in text (to bridge deck vs spaCy conventions)
    lemma_keys: Callable[[str], set[str]] = default_lemma_keys
    # One part of a hyphenated word -> lowercased forms to look up ("Regierungs-Chef")
    hyphen_part_forms: Callable[[str], set[str]] = default_part_forms
    # Language-specific token fixes before lemma lookup (e.g. German separable verbs)
    merge_tokens: Callable[[Doc], list[Tok]] = default_merge
    # Lowercased lemmas/forms that always count as known (articles, pronouns, ...)
    function_words: frozenset[str] = field(default_factory=frozenset)
    # topic -> RSS feed URLs (topics are named in config, e.g. "domestic")
    feeds: dict[str, list[str]] = field(default_factory=dict)
    # CEFR level -> grammar guidance for the article prompt
    level_notes: dict[str, str] = field(default_factory=dict)
    # Labels on the reader page, in the target language (keys: see templates/day.html.j2)
    ui: dict[str, str] = field(default_factory=dict)
    # The date as written in the masthead, e.g. "Sonntag, 13. Dezember 2026"
    long_date: Callable[[date], str] = default_long_date
