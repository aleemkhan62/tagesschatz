"""Language-agnostic lemmatization: spaCy plus the language's own token fixes."""

from __future__ import annotations

import spacy

from tagesschatz.languages import Language, Tok


class Lemmatizer:
    def __init__(self, language: Language):
        self.language = language
        try:
            self.nlp = spacy.load(language.spacy_model)
        except OSError:
            raise SystemExit(
                f"spaCy model {language.spacy_model!r} is not installed. Run `uv sync`."
            ) from None

    def tokens(self, text: str) -> list[Tok]:
        return self.language.merge_tokens(self.nlp(text))
