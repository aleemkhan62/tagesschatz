"""How much of a text the learner knows.

coverage = known content tokens / content tokens

Content tokens exclude punctuation, numbers, symbols and proper nouns. Function words
(articles, pronouns, ...) always count as known. A token is known if its lemma or its
surface form is a studied lemma (whole-word match, case-insensitive).
"""

from __future__ import annotations

from collections import Counter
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


def score(
    tokens: list[Tok],
    known: set[str],
    function_words: frozenset[str] = frozenset(),
    deck: set[str] = frozenset(),
) -> Report:
    """Score `tokens` against `known` (lowercased lemmas).

    `deck` (all lowercased lemmas in the deck, studied or not) only splits the unknown
    words into "in your deck, not studied yet" and "not in your deck".
    """
    report = Report()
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
        elif lemma in deck or form in deck:
            report.in_deck_unstudied[lemma if lemma in deck else form] += 1
        else:
            report.not_in_deck[tok.lemma] += 1
    return report
