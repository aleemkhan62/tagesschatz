"""Render the day's articles as a static HTML page, plus an index of all days.

Each day is also saved as JSON (out/YYYY-MM-DD.json), so pages can be re-rendered after
template changes without calling the LLM again: `tagesschatz render`.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from jinja2 import Environment, PackageLoader, select_autoescape
from markupsafe import Markup, escape

from tagesschatz.generate import Article
from tagesschatz.languages import Language

_env = Environment(
    loader=PackageLoader("tagesschatz", "templates"),
    autoescape=select_autoescape(["j2"]),
    trim_blocks=True,
    lstrip_blocks=True,
)
_DAY_FILE = re.compile(r"^\d{4}-\d{2}-\d{2}\.json$")


def page_data(day: date, articles: list[Article], language: Language) -> dict:
    """Everything the page needs, as plain JSON-serializable data."""
    return {
        "date": day.isoformat(),
        "lang": language.code,
        "articles": [
            {
                "id": a.story.id,
                "topic": a.story.topic,
                "title": a.title,
                "body": a.body,
                "marks": [
                    {
                        "start": m.start,
                        "end": m.end,
                        "kind": m.kind,
                        "meaning": m.meaning,
                    }
                    for m in a.marks
                ],
                "glosses": a.glosses,
                "questions": a.questions,
                "source_title": a.story.title,
                "source_url": a.story.url,
                "coverage": round(a.report.coverage, 4),
                "targets": [
                    {"lemma": c.lemma, "back": c.back, "missing": c in a.missing}
                    for c in a.targets
                ],
            }
            for a in articles
        ],
    }


def body_html(body: str, marks: list[dict]) -> list[Markup]:
    """The body as escaped HTML paragraphs, with marked words wrapped for tooltips."""
    out, pos = [], 0
    for m in sorted(marks, key=lambda m: m["start"]):
        if m["start"] < pos:
            continue  # overlapping mark
        cls = "t" if m["kind"] == "target" else "g"
        meaning = " ".join(m["meaning"].split())
        out.append(escape(body[pos : m["start"]]))
        out.append(
            Markup('<span class="{}" tabindex="0" data-m="{}">{}</span>').format(
                cls, meaning, body[m["start"] : m["end"]]
            )
        )
        pos = m["end"]
    out.append(escape(body[pos:]))
    html = Markup("").join(out)
    return [
        Markup(p.strip().replace("\n", " "))
        for p in re.split(r"\n\s*\n", html)
        if p.strip()
    ]


def day_html(data: dict, language: Language) -> str:
    day = date.fromisoformat(data["date"])
    articles = [
        {**a, "paragraphs": body_html(a["body"], a["marks"])} for a in data["articles"]
    ]
    return _env.get_template("day.html.j2").render(
        lang=data["lang"],
        long_date=language.long_date(day),
        ui=language.ui,
        articles=articles,
    )


def index_html(days: list[dict], language: Language) -> str:
    entries = [
        {
            "file": f"{d['date']}.html",
            "long_date": language.long_date(date.fromisoformat(d["date"])),
            "titles": [a["title"] for a in d["articles"]],
        }
        for d in sorted(days, key=lambda d: d["date"], reverse=True)
    ]
    return _env.get_template("index.html.j2").render(
        lang=language.code, ui=language.ui, days=entries
    )


def write_day(out_dir: Path, data: dict, language: Language) -> Path:
    """Save the day's JSON and HTML, and refresh the index. Returns the HTML path."""
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{data['date']}.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=1)
    )
    page = out_dir / f"{data['date']}.html"
    page.write_text(day_html(data, language))
    write_index(out_dir, language)
    return page


def load_days(out_dir: Path) -> list[dict]:
    return [
        json.loads(p.read_text())
        for p in sorted(out_dir.glob("*.json"))
        if _DAY_FILE.match(p.name)
    ]


def write_index(out_dir: Path, language: Language) -> Path:
    index = out_dir / "index.html"
    index.write_text(index_html(load_days(out_dir), language))
    return index


def rerender_all(out_dir: Path, language: Language) -> list[Path]:
    pages = []
    for data in load_days(out_dir):
        page = out_dir / f"{data['date']}.html"
        page.write_text(day_html(data, language))
        pages.append(page)
    write_index(out_dir, language)
    return pages
