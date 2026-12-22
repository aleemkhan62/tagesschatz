"""Write one article per story with the LLM, then verify and revise it.

Verification is plain Python: lemmatize the draft, score its coverage, and check every
target word appears. If coverage is below the threshold or targets are missing, send a
targeted revision request. At most `max_rounds` LLM calls per article; the best draft wins.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from importlib import resources

from tagesschatz.anki import Card
from tagesschatz.coverage import Report, score
from tagesschatz.languages import Language, Tok
from tagesschatz.lemma import Lemmatizer
from tagesschatz.llm import LLM
from tagesschatz.news import Story

SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "body": {"type": "string"},
        "questions": {"type": "array", "items": {"type": "string"}},
        "glosses": {"type": "object", "additionalProperties": {"type": "string"}},
    },
    "required": ["title", "body", "questions", "glosses"],
}


def load_prompt(name: str) -> str:
    return (resources.files("tagesschatz") / "prompts" / f"{name}.txt").read_text()


@dataclass(frozen=True)
class Mark:
    """A highlighted word in an article body, with its meaning for the tooltip."""

    start: int
    end: int
    kind: str  # "target" (today's Anki word) or "gloss" (a word outside the deck)
    meaning: str


@dataclass
class Article:
    story: Story
    targets: list[Card]
    title: str
    body: str
    questions: list[str]
    glosses: dict[str, str]
    report: Report
    missing: list[Card]  # targets that don't appear
    rounds: int  # LLM calls used
    marks: list[Mark] = field(default_factory=list)  # highlights in `body`


@dataclass
class Check:
    report: Report
    missing: list[Card]


class Writer:
    def __init__(
        self,
        llm: LLM,
        language: Language,
        lemmatizer: Lemmatizer,
        level: str,
        known_words: list[str],  # display forms, for the prompt
        known_keys: set[str],  # lowercased match keys, for scoring
        deck_keys: set[str],
        threshold: float = 0.95,
        max_rounds: int = 3,
    ):
        self.llm = llm
        self.language = language
        self.lemmatizer = lemmatizer
        self.level = level
        self.known_list = ", ".join(known_words)
        self.known_keys = known_keys
        self.deck_keys = deck_keys
        self.threshold = threshold
        if max_rounds < 1:
            raise ValueError("max_rounds must be at least 1")
        self.max_rounds = max_rounds
        self._nlp_lock = threading.Lock()  # articles are written in parallel threads

    # -- verification -------------------------------------------------------------

    def _tokens(self, text: str) -> list[Tok]:
        with self._nlp_lock:
            return self.lemmatizer.tokens(text)

    def _target_keys(self, card: Card) -> set[str]:
        return self.language.lemma_keys(card.lemma)

    def _tok_keys(self, tok: Tok) -> set[str]:
        """Lowercased forms a token can match: lemma, surface form, hyphen parts."""
        keys = {tok.lemma.lower(), tok.text.lower()}
        parts = (tok.lemma if "-" in tok.lemma else tok.text).split("-")
        if len(parts) > 1:
            for p in parts:
                if p:
                    keys |= self.language.hyphen_part_forms(p)
        return keys

    def _matches(self, tok: Tok, keys: set[str]) -> bool:
        return bool(self._tok_keys(tok) & keys)

    def check(self, title: str, body: str, targets: list[Card]) -> Check:
        tokens = self._tokens(f"{title}\n\n{body}")
        report = score(
            tokens,
            known=self.known_keys,
            function_words=self.language.function_words,
            deck=self.deck_keys,
            part_forms=self.language.hyphen_part_forms,
        )
        missing = [
            c for c in targets
            if not any(self._matches(t, self._target_keys(c)) for t in tokens)
        ]  # fmt: skip
        return Check(report, missing)

    def marks(
        self, body: str, targets: list[Card], glosses: dict[str, str]
    ) -> list[Mark]:
        """Spans of target words and glossed words in `body`, with their meanings."""
        target_meaning = {k: c.back for c in targets for k in self._target_keys(c)}
        gloss_meaning = {
            k: meaning
            for word, meaning in glosses.items()
            for k in self.language.lemma_keys(word)
        }
        out = []
        for tok in self._tokens(body):
            if tok.idx < 0:
                continue
            keys = self._tok_keys(tok)
            if hit := keys & target_meaning.keys():
                kind, meaning = "target", target_meaning[min(hit)]
            elif hit := keys & gloss_meaning.keys():
                kind, meaning = "gloss", gloss_meaning[min(hit)]
            else:
                continue
            out.append(Mark(tok.idx, tok.idx + len(tok.text), kind, meaning))
        return out

    # -- generation ---------------------------------------------------------------

    def _fill(self, name: str, **values: str) -> str:
        return load_prompt(name).format(
            language_name=self.language.name,
            level=self.level,
            level_notes=self.language.level_notes.get(self.level, ""),
            known_words=self.known_list,
            **values,
        )

    @staticmethod
    def _targets_text(targets: list[Card]) -> str:
        return "\n".join(f"- {c.lemma} ({c.back})" for c in targets)

    def _problems(self, chk: Check) -> str:
        lines = []
        if chk.report.coverage < self.threshold:
            unknown = chk.report.in_deck_unstudied + chk.report.not_in_deck
            words = ", ".join(w for w, _ in unknown.most_common())
            lines.append(
                f"- Only {chk.report.coverage:.0%} of the words are known; the goal is "
                f"{self.threshold:.0%}. Unknown words: {words}"
            )
        if chk.missing:
            lines.append(
                "- These target words are missing: "
                + ", ".join(c.lemma for c in chk.missing)
            )
        return "\n".join(lines)

    def write(self, story: Story, targets: list[Card]) -> Article:
        draft = self.llm.complete(
            self._fill(
                "article",
                story_title=story.title,
                story_facts=story.facts,
                targets=self._targets_text(targets),
            ),
            schema=SCHEMA,
        )
        best: tuple[tuple, dict, Check] | None = None
        for rounds in range(1, self.max_rounds + 1):
            chk = self.check(draft["title"], draft["body"], targets)
            good = chk.report.coverage >= self.threshold and not chk.missing
            rank = (good, -len(chk.missing), chk.report.coverage)
            if best is None or rank > best[0]:
                best = (rank, draft, chk)
            if good or rounds == self.max_rounds:
                break
            draft = self.llm.complete(
                self._fill(
                    "revise",
                    title=draft["title"],
                    body=draft["body"],
                    problems=self._problems(chk),
                    targets=", ".join(c.lemma for c in targets),
                ),
                schema=SCHEMA,
            )
        assert best is not None
        _, draft, chk = best
        return Article(
            story=story,
            targets=targets,
            title=draft["title"],
            body=draft["body"].strip(),
            questions=list(draft.get("questions", [])),
            glosses=dict(draft.get("glosses", {})),
            report=chk.report,
            missing=chk.missing,
            rounds=rounds,
            marks=self.marks(
                draft["body"].strip(), targets, dict(draft.get("glosses", {}))
            ),
        )
