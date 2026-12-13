"""Load config.toml (see config.example.toml)."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path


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
    targets_per_day: int
    coverage_threshold: float
    data_dir: Path
    out_dir: Path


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
    return Config(
        language=raw.get("language", "de"),
        level=raw.get("level", "B1"),
        anki=AnkiConfig(**anki),
        targets_per_day=raw.get("articles", {}).get("targets_per_day", 24),
        coverage_threshold=raw.get("coverage", {}).get("threshold", 0.95),
        data_dir=Path(paths.get("data", "data")),
        out_dir=Path(paths.get("out", "out")),
    )
