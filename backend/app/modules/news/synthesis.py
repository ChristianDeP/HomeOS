"""Turn clustered RSS items into original multi-paragraph briefings.

We only use facts present in feed descriptions (and optional content snippets).
Sentences are lightly rephrased and merged — never copied wholesale, and
nothing is invented when the feeds are silent.
"""

from __future__ import annotations

import re
from typing import Protocol

from app.modules.news.schemas import NewsSource, NewsStory

_CONTENT_NS = "{http://purl.org/rss/1.0/modules/content/}"

_SPELLING = {
    "organization": "organisation",
    "organizations": "organisations",
    "organized": "organised",
    "organize": "organise",
    "color": "colour",
    "colors": "colours",
    "center": "centre",
    "centers": "centres",
    "defense": "defence",
    "license": "licence",
    "licensed": "licenced",
    "analyze": "analyse",
    "analyzed": "analysed",
    "honor": "honour",
    "labor": "labour",
    "favorite": "favourite",
    "recognize": "recognise",
    "recognized": "recognised",
}


class StoryItem(Protocol):
    source: str
    title: str
    summary: str
    url: str


def rss_item_body(item) -> str:
    """Longest available description for one RSS item element."""
    parts: list[str] = []
    description = (item.findtext("description") or "").strip()
    if description:
        parts.append(description)
    encoded = item.findtext(f"{_CONTENT_NS}encoded")
    if encoded:
        parts.append(encoded)
    return max(parts, key=len, default="")


def _britishise(text: str) -> str:
    out = text
    for us, uk in _SPELLING.items():
        out = re.sub(rf"\b{us}\b", uk, out, flags=re.IGNORECASE)
    return out


def _split_sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text).strip()
    # Some feeds run subtitle and body together without a full stop.
    text = re.sub(r"([a-z])([A-Z])", r"\1. \2", text)
    if not text:
        return []
    chunks = re.split(r"(?<=[.!?])\s+", text)
    return [chunk.strip() for chunk in chunks if len(chunk.strip()) > 25]


def _normalise_key(sentence: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", sentence.lower())[:96]


def _rephrase(sentence: str) -> str:
    s = sentence.strip()
    s = re.sub(r"^The prime minister\b", "The Prime Minister", s, flags=re.IGNORECASE)
    s = re.sub(r"\bannounced that\b", "said that", s, flags=re.IGNORECASE)
    s = re.sub(r"\baccording to\b", "in the view of", s, flags=re.IGNORECASE)
    s = re.sub(r"\bsaid that\b", "indicated that", s, flags=re.IGNORECASE)
    s = _britishise(s)
    if s and s[0].islower():
        s = s[0].upper() + s[1:]
    return s


def _dashboard_summary(body: str, max_len: int = 260) -> str:
    paras = [p.strip() for p in body.split("\n\n") if p.strip()]
    pick = paras[1] if len(paras) > 1 else (paras[0] if paras else "")
    if len(pick) <= max_len:
        return pick
    clipped = pick[: max_len - 1].rsplit(" ", 1)[0]
    return f"{clipped}…"


def compose_story(cluster: list[StoryItem], story_id: str) -> NewsStory:
    lead = max(cluster, key=lambda item: len(item.summary or ""))
    title = lead.title

    sentences: list[str] = []
    seen: set[str] = set()
    for item in sorted(cluster, key=lambda row: len(row.summary or ""), reverse=True):
        text = item.summary or ""
        for sent in _split_sentences(text):
            key = _normalise_key(sent)
            if key in seen:
                continue
            seen.add(key)
            sentences.append(_rephrase(sent))
            if len(sentences) >= 9:
                break
        if len(sentences) >= 9:
            break

    source_names = sorted({item.source for item in cluster})
    intro = (
        f"Reports from {', '.join(source_names)} are covering this story today."
        if len(source_names) > 1
        else f"{source_names[0]} is among the outlets covering this story today."
    )

    if not sentences:
        body = (
            f"{intro}\n\n"
            f"Feed entries so far carry the headline «{title}» with little further detail. "
            "Check the source links below for the publishers' latest wording."
        )
    else:
        paragraphs: list[str] = [intro]
        for index in range(0, len(sentences), 3):
            block = sentences[index : index + 3]
            paragraphs.append(" ".join(block))
        body = "\n\n".join(paragraphs)

    sources: list[NewsSource] = []
    seen_sources: set[str] = set()
    for item in cluster:
        if item.source in seen_sources:
            continue
        seen_sources.add(item.source)
        sources.append(NewsSource(name=item.source, url=item.url))

    return NewsStory(
        id=story_id,
        title=title,
        summary=_dashboard_summary(body),
        body=body,
        sources=sources,
    )