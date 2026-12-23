"""Today's stories from RSS feeds (the language profile's, plus any in config)."""

from __future__ import annotations

import hashlib
import sys
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime

from tagesschatz.languages.base import clean_field

CONTENT = "{http://purl.org/rss/1.0/modules/content/}encoded"
MAX_FACTS_CHARS = 2500
# Below this, a feed gave only a teaser (common for US feeds): fetch the article page
MIN_FACTS_CHARS = 800
# Live tickers and blogs change by the minute: a retelling of one is stale on arrival
LIVE_MARKERS = ("liveticker", "liveblog", "/live-")


def is_live(title: str, url: str) -> bool:
    return title.lower().startswith(("jetzt live", "live:", "liveblog")) or any(
        m in url.lower() for m in LIVE_MARKERS
    )


@dataclass(frozen=True)
class Story:
    id: str
    topic: str
    title: str
    facts: str  # the feed's summary and content, or the article page's text
    url: str
    published: datetime


def parse_feed(xml: bytes, topic: str) -> list[Story]:
    stories = []
    for item in ET.fromstring(xml).iter("item"):
        title = clean_field(item.findtext("title") or "")
        url = (item.findtext("link") or "").strip()
        if (
            not title
            or not url.startswith(("http://", "https://"))
            or is_live(title, url)
        ):
            continue
        summary = clean_field(item.findtext("description") or "")
        content = clean_field(item.findtext(CONTENT) or "")
        facts = summary
        if len(content) > len(summary):
            facts = f"{summary}\n\n{content}"[:MAX_FACTS_CHARS]
        try:
            published = parsedate_to_datetime(item.findtext("pubDate") or "")
            if published.tzinfo is None:
                published = published.replace(tzinfo=UTC)
        except (TypeError, ValueError):
            published = datetime.now(UTC)
        sid = hashlib.sha1(url.encode()).hexdigest()[:10]
        stories.append(Story(sid, topic, title, facts, url, published))
    return stories


def with_full_text(story: Story) -> Story:
    """If the feed only had a teaser, use the article page's text instead."""
    if len(story.facts) >= MIN_FACTS_CHARS:
        return story
    import trafilatura

    html = trafilatura.fetch_url(story.url)
    text = (trafilatura.extract(html) or "") if html else ""
    if len(text) <= len(story.facts):
        print(f"Warning: only a short summary for {story.url}", file=sys.stderr)
        return story
    return replace(story, facts=text[:MAX_FACTS_CHARS])


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "tagesschatz/0.1"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read()


def fetch_stories(feeds: dict[str, list[str]], topics: list[str]) -> list[Story]:
    stories = []
    for topic in topics:
        for url in feeds.get(topic, []):
            # One bad feed shouldn't stop the paper
            try:
                stories += parse_feed(fetch(url), topic)
            except (OSError, ET.ParseError) as e:
                print(f"Warning: could not read feed {url}: {e}", file=sys.stderr)
    return stories


def pick(
    stories: list[Story], topics: list[str], n: int, now: datetime | None = None
) -> list[Story]:
    """The newest story per topic from the last 24 hours, cycling topics until n."""
    now = now or datetime.now(UTC)
    fresh = [s for s in stories if now - s.published < timedelta(hours=24)]
    by_topic = {
        t: sorted(
            (s for s in fresh if s.topic == t), key=lambda s: s.published, reverse=True
        )
        for t in topics
    }
    picked: list[Story] = []
    seen_titles: set[str] = set()
    while len(picked) < n and any(by_topic.values()):
        for t in topics:
            while by_topic[t]:
                s = by_topic[t].pop(0)
                if s.title not in seen_titles:
                    seen_titles.add(s.title)
                    picked.append(s)
                    break
            if len(picked) == n:
                break
    return picked
