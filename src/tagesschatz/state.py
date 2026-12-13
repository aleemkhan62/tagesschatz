"""What the last paper was made from (data/state.json), for `today --if-changed`."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

FILE = "state.json"


def load(data_dir: Path) -> dict:
    path = data_dir / FILE
    return json.loads(path.read_text()) if path.exists() else {}


def has_new_reviews(data_dir: Path, last_review_ms: int) -> bool:
    """True if the deck has a review newer than the one the last paper saw.
    Also true when there's no record of a last paper yet."""
    seen = load(data_dir).get("last_review_ms")
    return seen is None or last_review_ms > seen


def save(data_dir: Path, last_review_ms: int, day: date) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / FILE).write_text(
        json.dumps({"last_review_ms": last_review_ms, "last_paper": day.isoformat()})
    )
