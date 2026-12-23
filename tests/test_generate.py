from datetime import UTC, datetime, timedelta

import pytest

from tagesschatz.anki import DUE, Card
from tagesschatz.generate import Writer
from tagesschatz.languages.de import GERMAN
from tagesschatz.llm import FakeLLM
from tagesschatz.news import Story, parse_feed, pick
from tagesschatz.render import body_html

STORY = Story("s1", "domestic", "Hund rettet Kind", "Ein Hund hat ein Kind gerettet.",
              "https://example.org/a", datetime.now(UTC))  # fmt: skip
HUND = Card(1, 1, "der Hund, -e", "Hund", "dog", DUE, 30)
KIND = Card(2, 2, "das Kind, -er", "Kind", "child", DUE, 30)
KNOWN = {"hund", "kind", "retten", "heute", "groß"}


@pytest.fixture(scope="module")
def lemmatizer():
    from tagesschatz.lemma import Lemmatizer

    return Lemmatizer(GERMAN)


def writer(llm, lemmatizer, max_rounds=3):
    return Writer(llm, GERMAN, lemmatizer, "B1", sorted(KNOWN), KNOWN, KNOWN,
                  threshold=0.95, max_rounds=max_rounds)  # fmt: skip


def draft(body, title="Hund rettet Kind"):
    return {"title": title, "body": body, "questions": ["Wer?"], "glosses": {}}


def test_good_first_draft_needs_one_round(lemmatizer):
    llm = FakeLLM([draft("Heute rettet ein großer Hund ein Kind.")])
    a = writer(llm, lemmatizer).write(STORY, [HUND, KIND])
    assert a.rounds == 1
    assert a.missing == []
    assert a.report.coverage == 1.0
    assert len(llm.prompts) == 1
    assert "Hund (dog)" in llm.prompts[0]  # targets are in the prompt
    assert "{" not in llm.prompts[0]  # every template field was filled


def test_revision_lists_unknown_words_and_missing_targets(lemmatizer):
    llm = FakeLLM([
        draft("Heute rettet ein Feuerwehrmann ein Kind.", title="Rettung"),
        draft("Heute rettet ein Hund ein Kind."),
    ])  # fmt: skip
    a = writer(llm, lemmatizer).write(STORY, [HUND, KIND])
    assert a.rounds == 2
    assert "Feuerwehrmann" in llm.prompts[1]
    assert "missing: Hund" in llm.prompts[1]
    assert a.missing == [] and a.report.coverage == 1.0


def test_keeps_best_draft_when_rounds_run_out(lemmatizer):
    llm = FakeLLM([
        draft("Heute rettet ein Hund ein Feuerwehrmann."),  # one unknown word
        draft("Feuerwehrleute retten Katzen.", title="Rettung"),  # worse: also misses targets
    ])  # fmt: skip
    a = writer(llm, lemmatizer, max_rounds=2).write(STORY, [HUND, KIND])
    assert len(llm.prompts) == 2
    assert a.body == "Heute rettet ein Hund ein Feuerwehrmann."


def test_marks_cover_inflected_targets_and_glosses(lemmatizer):
    w = writer(FakeLLM([]), lemmatizer)
    body = "Die Hunde sehen einen Elfmeter."
    marks = w.marks(body, [HUND], {"Elfmeter": "penalty kick"})
    got = [(body[m.start : m.end], m.kind, m.meaning) for m in marks]
    assert got == [("Hunde", "target", "dog"), ("Elfmeter", "gloss", "penalty kick")]


def test_body_html_escapes_and_wraps_marks():
    body = "A <b> & Hunde.\n\nZweiter Absatz."
    marks = [{"start": 8, "end": 13, "kind": "target", "meaning": 'dog "x"'}]
    paras = body_html(body, marks)
    assert len(paras) == 2
    assert paras[0] == (
        'A &lt;b&gt; &amp; <span class="t" tabindex="0" data-m="dog &#34;x&#34;">'
        "Hunde</span>."
    )
    assert paras[1] == "Zweiter Absatz."


def test_body_html_collapses_multiline_meaning():
    paras = body_html(
        "Ein Hund.", [{"start": 4, "end": 8, "kind": "gloss", "meaning": "a\n\ndog"}]
    )
    assert paras == ['Ein <span class="g" tabindex="0" data-m="a dog">Hund</span>.']


def test_day_page_renders(tmp_path):
    from datetime import date

    from tagesschatz.render import load_days, write_day

    data = {
        "date": "2026-12-13", "lang": "de",
        "articles": [{
            "id": "s1", "topic": "world", "title": "Titel", "body": "Ein Hund.",
            "marks": [{"start": 4, "end": 8, "kind": "target", "meaning": "dog"}],
            "glosses": {}, "questions": ["Wer?"], "source_title": "Quelle",
            "source_url": "https://example.org", "coverage": 0.97,
            "targets": [{"lemma": "Hund", "back": "dog", "missing": False}],
        }],
    }  # fmt: skip
    page = write_day(tmp_path, data, GERMAN)
    html = page.read_text()
    assert "Sonntag, 13. Dezember 2026" in html
    assert "Ausland" in html and "97% bekannt" in html
    assert 'data-m="dog"' in html
    assert "2026-12-13.html" in (tmp_path / "index.html").read_text()
    assert load_days(tmp_path)[0]["date"] == date(2026, 12, 13).isoformat()


RSS = b"""<?xml version="1.0"?><rss><channel>
<item><title>Neu</title><link>https://x/1</link><description>A &lt;b&gt;b&lt;/b&gt;</description>
<pubDate>Sun, 13 Dec 2026 10:00:00 +0100</pubDate></item>
<item><title>Alt</title><link>https://x/2</link><description>C</description>
<pubDate>Wed, 09 Dec 2026 10:00:00 +0100</pubDate></item>
</channel></rss>"""


def test_parse_feed_and_pick_fresh_story_per_topic():
    stories = parse_feed(RSS, "domestic") + parse_feed(RSS, "world")
    assert stories[0].facts == "A b"  # HTML stripped
    now = datetime(2026, 12, 13, 12, tzinfo=UTC)
    picked = pick(stories, ["domestic", "world"], 3, now=now)
    # Only one fresh story; the duplicate title from the other topic is skipped
    assert [s.title for s in picked] == ["Neu"]
    assert all(now - s.published < timedelta(hours=24) for s in picked)


def test_parse_feed_handles_naive_pubdate_and_skips_non_http_links():
    xml = b"""<?xml version="1.0"?><rss><channel>
    <item><title>Naive</title><link>https://x/1</link><description>D</description>
    <pubDate>Sun, 13 Dec 2026 10:00:00</pubDate></item>
    <item><title>Bad</title><link>javascript:alert(1)</link><description>D</description>
    <pubDate>Sun, 13 Dec 2026 10:00:00 +0000</pubDate></item>
    </channel></rss>"""
    stories = parse_feed(xml, "world")
    assert [s.title for s in stories] == ["Naive"]
    assert stories[0].published.tzinfo is UTC
    now = datetime(2026, 12, 13, 12, tzinfo=UTC)
    assert [s.title for s in pick(stories, ["world"], 2, now=now)] == ["Naive"]


def test_config_rejects_invalid_bounds(tmp_path):
    from tagesschatz import config

    cfg = tmp_path / "config.toml"
    cfg.write_text(
        '[anki]\nprofile = "U"\ndeck = "D"\nword_field = "W"\nback_field = "B"\n'
        "[articles]\nmax_rounds = 0\n"
    )
    with pytest.raises(SystemExit, match="max_rounds"):
        config.load(cfg)


def test_live_tickers_are_skipped():
    from tagesschatz.news import is_live

    assert is_live("Jetzt live - Hoffenheim führt", "https://www.sportschau.de/x")
    assert is_live("Bayern", "https://www.sportschau.de/fussball/ma1/liveticker")
    assert not is_live("Papst will neue Kardinäle ernennen", "https://x/papst-100.html")


def test_with_full_text_fetches_page_only_for_teasers(monkeypatch):
    import sys
    import types
    from datetime import UTC, datetime

    from tagesschatz import news

    page = "Full article text. " * 100
    fake = types.SimpleNamespace(fetch_url=lambda url: "<html>", extract=lambda h: page)
    monkeypatch.setitem(sys.modules, "trafilatura", fake)
    now = datetime.now(UTC)
    teaser = news.Story("a", "USA", "T", "One short sentence.", "https://x", now)
    long = news.Story("b", "world", "T", "x" * 900, "https://y", now)

    assert news.with_full_text(teaser).facts == page[: news.MAX_FACTS_CHARS]
    assert news.with_full_text(long) is long
