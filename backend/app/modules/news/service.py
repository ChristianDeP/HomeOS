"""Daily news for the Woodcote kitchen dashboard.

Sources (no API keys):
- BBC News top stories RSS
- The Guardian UK RSS
- Sky News home RSS
- The Independent UK news RSS
"""

from __future__ import annotations

import hashlib
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import timedelta
from html import unescape

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import get_or_fetch
from app.core.config import settings
from app.core.logging import get_logger
from app.modules.news.schemas import NewsFeedResponse, NewsStory
from app.modules.news.synthesis import compose_story, rss_item_body

logger = get_logger(__name__)

FEEDS = (
    ("BBC News", "https://feeds.bbci.co.uk/news/rss.xml"),
    ("The Guardian", "https://www.theguardian.com/uk/rss"),
    ("Sky News", "https://feeds.skynews.com/feeds/rss/home.xml"),
    ("The Independent", "https://www.independent.co.uk/news/uk/rss"),
)
CACHE_KEY = "news:uk"
MAX_STORIES = 12
USER_AGENT = "Woodcote/1.5 (kitchen-dashboard; local self-hosted)"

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
        raw_body = _clean_text(rss_item_body(item))
        description = raw_body or _clean_text(item.findtext("description") or "")
        if not title or not link:
            continue
        title = re.sub(
            r"\s+[—|-]\s+(BBC News|The Guardian|Sky News|The Independent)\s*$",
            "",
            title,
            flags=re.IGNORECASE,
        )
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
        lead = max(cluster, key=lambda row: len(row.summary))
        digest = hashlib.sha1(lead.title.lower().encode()).hexdigest()[:12]
        stories.append(compose_story(cluster, digest))
        if len(stories) >= MAX_STORIES:
            break
    return stories


async def get_news(db: AsyncSession) -> NewsFeedResponse:
    """Headlines fetched on request and cached in the database."""
    result = await get_or_fetch(
        db,
        CACHE_KEY,
        NewsFeedResponse,
        timedelta(minutes=settings.NEWS_CACHE_MINUTES),
        _fetch_news,
    )
    return result or NewsFeedResponse(stories=[])


async def _fetch_news() -> NewsFeedResponse | None:
    collected: list[RawItem] = []
    try:
        async with httpx.AsyncClient(
            timeout=15, follow_redirects=True, headers={"User-Agent": USER_AGENT}
        ) as client:
            for source, url in FEEDS:
                try:
                    response = await client.get(url)
                    response.raise_for_status()
                    collected.extend(_parse_rss(response.text, source))
                except Exception:
                    logger.exception("Failed to fetch news feed %s", source)
    except Exception:
        logger.exception("News client failed")

    if not collected:
        return None

    stories = _cluster(collected)
    logger.info("News fetched: %d stories from %d items", len(stories), len(collected))
    return NewsFeedResponse(stories=stories)
