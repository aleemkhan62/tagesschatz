"""Render the day's articles. v1: Markdown (HTML comes in v2)."""

from __future__ import annotations

from datetime import date

from tagesschatz.generate import Article


def highlight(body: str, spans: list[tuple[int, int]]) -> str:
    """Bold the given character spans."""
    out, pos = [], 0
    for start, end in sorted(set(spans)):
        if start < pos:
            continue  # overlapping span
        out += [body[pos:start], "**", body[start:end], "**"]
        pos = end
    out.append(body[pos:])
    return "".join(out)


def markdown(day: date, articles: list[Article], threshold: float) -> str:
    lines = [f"# Tagesschatz · {day.isoformat()}", ""]
    for i, a in enumerate(articles, 1):
        lines += [f"## {i}. {a.title}", "", highlight(a.body, a.target_spans), ""]
        if a.glosses:
            lines.append(
                "*Wörter:* " + " · ".join(f"**{w}** {m}" for w, m in a.glosses.items())
            )
            lines.append("")
        if a.questions:
            lines += ["**Fragen**", ""]
            lines += [f"{n}. {q}" for n, q in enumerate(a.questions, 1)]
            lines.append("")
        targets = ", ".join(f"{c.lemma} ({c.back})" for c in a.targets)
        status = "✓" if a.report.coverage >= threshold else "below goal"
        footer = [
            f"Source: [{a.story.title}]({a.story.url})",
            f"Known words: {a.report.coverage:.1%} ({status}) · {a.rounds} draft(s)",
            f"Today's words: {targets}",
        ]
        if a.missing:
            footer.append("Missing: " + ", ".join(c.lemma for c in a.missing))
        lines += ["<sub>" + "<br>".join(footer) + "</sub>", "", "---", ""]
    return "\n".join(lines)
