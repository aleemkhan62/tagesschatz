from datetime import UTC, datetime, timedelta

import pytest

from tagesschatz.anki import DUE, Card
from tagesschatz.generate import Writer
from tagesschatz.languages.de import GERMAN
from tagesschatz.llm import FakeLLM
from tagesschatz.news import Story, parse_feed, pick
from tagesschatz.render import highlight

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


def test_target_spans_cover_inflected_forms(lemmatizer):
    w = writer(FakeLLM([]), lemmatizer)
    body = "Die Hunde spielen."
    spans = w.target_spans(body, [HUND])
    assert [body[s:e] for s, e in spans] == ["Hunde"]
    assert highlight(body, spans) == "Die **Hunde** spielen."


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


def test_live_tickers_are_skipped():
    from tagesschatz.news import is_live

    assert is_live("Jetzt live - Hoffenheim führt", "https://www.sportschau.de/x")
    assert is_live("Bayern", "https://www.sportschau.de/fussball/ma1/liveticker")
    assert not is_live("Papst will neue Kardinäle ernennen", "https://x/papst-100.html")
