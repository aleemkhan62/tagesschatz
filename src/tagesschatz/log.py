"""Append one JSONL line per target-word exposure: the data for the later experiment."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from tagesschatz.generate import Article


def log_exposures(
    path: Path, day: date, articles: list[Article], arm: str = "none"
) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with path.open("a") as f:
        for a in articles:
            missing = {c.card_id for c in a.missing}
            for c in a.targets:
                if c.card_id in missing:
                    continue
                f.write(json.dumps({
                    "date": day.isoformat(),
                    "lemma": c.lemma,
                    "card_id": c.card_id,
                    "article_id": a.story.id,
                    "arm": arm,  # treatment/control split arrives in v3
                }, ensure_ascii=False) + "\n")  # fmt: skip
                n += 1
    return n
