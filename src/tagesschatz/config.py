"""Load config.toml (see config.example.toml)."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

from tagesschatz.llm import DEFAULT_MODELS, PROVIDERS, THINKING_LEVELS


@dataclass(frozen=True)
class AnkiConfig:
    profile: str
    deck: str
    word_field: str
    back_field: str
    rank_field: str | None = None
    collection: Path | None = None
    known_interval: int = 21
    new_per_day: int = 20


@dataclass(frozen=True)
class Config:
    language: str
    level: str
    anki: AnkiConfig
    words_per_article: int
    min_articles: int
    max_articles: int
    topics: list[str]
    feeds: dict[str, list[str]]  # extra or replacement feeds per topic
    max_rounds: int
    provider: str
    model: str
    coverage_threshold: float
    data_dir: Path
    out_dir: Path
    publish_repo: str | None = None  # git URL the pages are pushed to, if any
    count_basis: str = "lapses"  # "lapses" (recently missed) or "due" (all due words)
    due_window_days: int = 2  # include missed cards due within this many days
    lapse_lookback_days: int = 7  # how many days back to look for "Again" presses
    thinking_level: str | None = (
        "low"  # Gemini thinking budget: minimal/low/medium/high
    )


def load(path: Path) -> Config:
    if not path.exists():
        raise SystemExit(
            f"No config at {path}. Copy config.example.toml to config.toml and edit it."
        )
    raw = tomllib.loads(path.read_text())
    anki = dict(raw["anki"])
    if "collection" in anki:
        anki["collection"] = Path(anki["collection"]).expanduser()
    paths = raw.get("paths", {})
    articles = raw.get("articles", {})
    count_basis = articles.get("count_basis", "lapses")
    if count_basis not in ("lapses", "due"):
        raise SystemExit(
            f"Invalid articles.count_basis {count_basis!r}: use 'lapses' or 'due'."
        )
    words_per_article = articles.get("words_per_article", 8)
    min_articles = articles.get("min_count", 3)
    max_articles = articles.get("max_count", 6)
    max_rounds = articles.get("max_rounds", 3)
    coverage_threshold = raw.get("coverage", {}).get("threshold", 0.95)
    if words_per_article < 1:
        raise SystemExit("articles.words_per_article must be at least 1.")
    if min_articles < 1 or max_articles < min_articles:
        raise SystemExit("articles.min_count must be >= 1 and <= articles.max_count.")
    if max_rounds < 1:
        raise SystemExit("articles.max_rounds must be at least 1.")
    if not (0.0 <= coverage_threshold <= 1.0):
        raise SystemExit("coverage.threshold must be between 0 and 1.")
    llm = raw.get("llm", {})
    provider = llm.get("provider", "gemini")
    if provider not in PROVIDERS:
        raise SystemExit(
            f"Invalid llm.provider {provider!r}: use one of {', '.join(PROVIDERS)}."
        )
    model = llm.get("model", DEFAULT_MODELS[provider])
    thinking_level = llm.get("thinking_level", "low" if provider == "gemini" else None)
    if thinking_level == "":
        thinking_level = None
    if thinking_level is not None and thinking_level.lower() not in THINKING_LEVELS:
        raise SystemExit(
            f"Invalid llm.thinking_level {thinking_level!r}: "
            f"use one of {', '.join(THINKING_LEVELS)}."
        )
    if thinking_level is not None:
        thinking_level = thinking_level.lower()
    return Config(
        language=raw.get("language", "de"),
        level=raw.get("level", "B1"),
        anki=AnkiConfig(**anki),
        words_per_article=words_per_article,
        min_articles=min_articles,
        max_articles=max_articles,
        topics=articles.get("topics", ["domestic", "world", "culture"]),
        feeds=raw.get("feeds", {}),
        max_rounds=max_rounds,
        provider=provider,
        model=model,
        coverage_threshold=coverage_threshold,
        data_dir=Path(paths.get("data", "data")),
        out_dir=Path(paths.get("out", "out")),
        publish_repo=raw.get("publish", {}).get("repo"),
        count_basis=count_basis,
        due_window_days=articles.get("due_window_days", 2),
        lapse_lookback_days=articles.get("lapse_lookback_days", 7),
        thinking_level=thinking_level,
    )
