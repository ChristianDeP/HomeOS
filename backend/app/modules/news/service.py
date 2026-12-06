"""Daily news for the kitchen dashboard.

Sources (no API keys):
- BBC News top stories RSS: https://feeds.bbci.co.uk/news/rss.xml
- The Guardian UK RSS: https://www.theguardian.com/uk/rss

Stories that share enough title words are grouped so one card can list multiple
sources. The summary is taken from the publishers' own feed descriptions.
"""

from __future__ import annotations

import hashlib
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from html import unescape

import httpx

from app.core.logging import get_logger
from app.modules.news.schemas import NewsFeedResponse, NewsSource, NewsStory

logger = get_logger(__name__)

FEEDS = (
    ("BBC News", "https://feeds.bbci.co.uk/news/rss.xml"),
    ("The Guardian", "https://www.theguardian.com/uk/rss"),
)
CACHE_SECONDS = 15 * 60
MAX_STORIES = 12
USER_AGENT = "HomeOS/1.5 (kitchen-dashboard; local self-hosted)"

_cache: dict[str, NewsFeedResponse | float] = {}
_STOP = {
    "a", "an", "the", "and", "or", "of", "to", "in", "on", "for", "with", "as", "at",
    "by", "from", "is", "are", "was", "be", "after", "over", "into", "about",
}


@dataclass
class RawItem:
    source: str
    title: str
    summary: str
    url: str


def _clean_text(value: str) -> str:
    text = re.sub(r"<[^>]+>", " ", value or "")
    text = unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _tokens(title: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", title.lower())
    return {word for word in words if len(word) > 2 and word not in _STOP}


def _similar(a: set[str], b: set[str]) -> bool:
    if not a or not b:
        return False
    overlap = len(a & b)
    return overlap >= 3 or overlap / max(len(a), len(b)) >= 0.45


def _parse_rss(xml_text: str, source: str) -> list[RawItem]:
    root = ET.fromstring(xml_text)
    items: list[RawItem] = []
    for item in root.findall("./channel/item"):
        title = _clean_text(item.findtext("title") or "")
        link = (item.findtext("link") or "").strip()
        description = _clean_text(item.findtext("description") or "")
        if not title or not link:
            continue
        # Drop trailing " - Source" sometimes embedded in Google-style titles.
        title = re.sub(r"\s+[—|-]\s+(BBC News|The Guardian)\s*$", "", title, flags=re.I)
        items.append(RawItem(source=source, title=title, summary=description, url=link))
    return items


def _cluster(items: list[RawItem]) -> list[NewsStory]:
    clusters: list[list[RawItem]] = []
    token_sets: list[set[str]] = []
    for item in items:
        tokens = _tokens(item.title)
        matched = False
        for index, existing in enumerate(token_sets):
            if _similar(tokens, existing):
                clusters[index].append(item)
                token_sets[index] |= tokens
                matched = True
                break
        if not matched:
            clusters.append([item])
            token_sets.append(tokens)

    stories: list[NewsStory] = []
    for cluster in clusters:
        lead = max(cluster, key=lambda item: len(item.summary))
        summary = lead.summary
        if not summary:
            summary = f"{lead.title}."
        # Keep summaries brief without inventing new claims.
        if len(summary) > 280:
            clipped = summary[:277].rsplit(" ", 1)[0]
            summary = f"{clipped}…"
        sources: list[NewsSource] = []
        seen: set[str] = set()
        for item in cluster:
            if item.source in seen:
                continue
            seen.add(item.source)
            sources.append(NewsSource(name=item.source, url=item.url))
        digest = hashlib.sha1(lead.title.lower().encode()).hexdigest()[:12]
        stories.append(
            NewsStory(
                id=digest,
                title=lead.title,
                summary=summary,
                sources=sources,
            )
        )
        if len(stories) >= MAX_STORIES:
            break
    return stories


async def get_news() -> NewsFeedResponse:
    cached_at = _cache.get("cached_at")
    if (
        isinstance(cached_at, float)
        and "data" in _cache
        and (time.monotonic() - cached_at) < CACHE_SECONDS
    ):
        return _cache["data"]  # type: ignore[return-value]

    collected: list[RawItem] = []
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:
            for source, url in FEEDS:
                try:
                    response = await client.get(url)
                    response.raise_for_status()
                    collected.extend(_parse_rss(response.text, source))
                except Exception:
                    logger.exception("Failed to fetch news feed %s", source)
    except Exception:
        logger.exception("News client failed")

    if not collected and "data" in _cache:
        return _cache["data"]  # type: ignore[return-value]

    stories = _cluster(collected)
    result = NewsFeedResponse(stories=stories)
    _cache["data"] = result
    _cache["cached_at"] = time.monotonic()
    logger.info("News fetched: %d stories from %d items", len(stories), len(collected))
    return result
