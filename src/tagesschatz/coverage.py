"""How much of a text the learner knows.

coverage = known content tokens / content tokens

Content tokens exclude punctuation, numbers, symbols and proper nouns. Function words
(articles, pronouns, ...) always count as known. A token is known if its lemma or its
surface form is a studied lemma (whole-word match, case-insensitive). The one exception:
a hyphenated word ("Welt-Krieg") is known if every part is.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field

from tagesschatz.languages import Tok

# Universal POS tags that are never scored
EXCLUDED_POS = frozenset({"PUNCT", "NUM", "PROPN", "SYM", "SPACE", "X"})


@dataclass
class Report:
    content_tokens: int = 0
    known_tokens: int = 0
    # lemma -> count, for content tokens that are not known
    in_deck_unstudied: Counter[str] = field(default_factory=Counter)
    not_in_deck: Counter[str] = field(default_factory=Counter)
    # studied lemmas that appeared, with counts (e.g. to spot today's due words)
    seen: Counter[str] = field(default_factory=Counter)

    @property
    def coverage(self) -> float:
        return self.known_tokens / self.content_tokens if self.content_tokens else 1.0


def is_content(tok: Tok) -> bool:
    return tok.pos not in EXCLUDED_POS and any(ch.isalpha() for ch in tok.text)


def _hyphen_parts_known(
    tok: Tok, known: set[str], part_forms: Callable[[str], set[str]]
) -> list[str] | None:
    """The matched form of each part if every part of a hyphenated word is known."""
    word = tok.lemma if "-" in tok.lemma else tok.text
    parts = [p for p in word.split("-") if p]
    if len(parts) < 2:
        return None
    matched = []
    for part in parts:
        hits = part_forms(part) & known
        if not hits:
            return None
        matched.append(min(hits))
    return matched


def score(
    tokens: list[Tok],
    known: set[str],
    function_words: frozenset[str] = frozenset(),
    deck: set[str] = frozenset(),
    part_forms: Callable[[str], set[str]] = lambda part: {part.lower()},
) -> Report:
    """Score `tokens` against `known` (lowercased lemmas).

    `deck` (all lowercased lemmas in the deck, studied or not) only splits the unknown
    words into "in your deck, not studied yet" and "not in your deck".
    """
    report = Report()
    known_or_function = known | function_words  # hyphen parts may be either
    for tok in tokens:
        if not is_content(tok):
            continue
        report.content_tokens += 1
        lemma, form = tok.lemma.lower(), tok.text.lower()
        if lemma in function_words or form in function_words:
            report.known_tokens += 1
        elif lemma in known or form in known:
            report.known_tokens += 1
            report.seen[lemma if lemma in known else form] += 1
        elif parts := _hyphen_parts_known(tok, known_or_function, part_forms):
            report.known_tokens += 1
            report.seen.update(p for p in parts if p not in function_words)
        elif lemma in deck or form in deck:
            report.in_deck_unstudied[lemma if lemma in deck else form] += 1
        else:
            report.not_in_deck[tok.lemma] += 1
    return report
