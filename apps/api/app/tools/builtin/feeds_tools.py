"""RSS / Atom feed reader — free, no API key.

Parses standard RSS 2.0 and Atom feeds using the stdlib XML parser, so no
extra dependency is required. This is the core primitive for event-driven
content pipelines: monitor blogs, news, release feeds, podcasts, subreddits
(add '.rss'), YouTube channels, status pages, etc.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Any, cast

import httpx
from pydantic import BaseModel, Field

from app.tools.builtin.http_tools import _is_blocked_url
from app.tools.types import ToolContext

_UA = "MultiAgentBot/1.0 (+https://nexusflow.app)"
_ATOM = "{http://www.w3.org/2005/Atom}"


def _text(el: ET.Element | None) -> str:
    return (el.text or "").strip() if el is not None else ""


def _parse_rss(root: ET.Element, limit: int) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    channel = root.find("channel")
    if channel is None:
        return {}, []
    meta = {
        "title": _text(channel.find("title")),
        "description": _text(channel.find("description")),
        "link": _text(channel.find("link")),
    }
    items = []
    for item in channel.findall("item")[:limit]:
        items.append({
            "title": _text(item.find("title")),
            "link": _text(item.find("link")),
            "published": _text(item.find("pubDate")),
            "summary": _text(item.find("description"))[:800],
            "author": _text(item.find("author")) or _text(item.find("{http://purl.org/dc/elements/1.1/}creator")),
        })
    return meta, items


def _parse_atom(root: ET.Element, limit: int) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    def _link(el: ET.Element) -> str:
        link_el = el.find(f"{_ATOM}link")
        return link_el.get("href", "") if link_el is not None else ""

    meta = {
        "title": _text(root.find(f"{_ATOM}title")),
        "description": _text(root.find(f"{_ATOM}subtitle")),
        "link": _link(root),
    }
    items = []
    for entry in root.findall(f"{_ATOM}entry")[:limit]:
        items.append({
            "title": _text(entry.find(f"{_ATOM}title")),
            "link": _link(entry),
            "published": _text(entry.find(f"{_ATOM}published")) or _text(entry.find(f"{_ATOM}updated")),
            "summary": (_text(entry.find(f"{_ATOM}summary")) or _text(entry.find(f"{_ATOM}content")))[:800],
            "author": _text(entry.find(f"{_ATOM}author/{_ATOM}name")),
        })
    return meta, items


class RssFetchInput(BaseModel):
    url: str = Field(min_length=1, max_length=2000, description="Full URL of an RSS 2.0 or Atom feed.")
    limit: int = Field(default=10, ge=1, le=50, description="Max feed items to return (1-50).")


@dataclass(frozen=True)
class RssFetchTool:
    name: str = "rss_fetch"
    description: str = (
        "Fetch and parse an RSS or Atom feed. Free, no API key. Returns the feed title plus recent items "
        "(title, link, published date, summary, author). Use this to monitor blogs, news, GitHub releases, "
        "subreddits (append '.rss'), YouTube channels, podcasts and status pages."
    )
    input_model: type[BaseModel] = RssFetchInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(RssFetchInput, payload)
        if _is_blocked_url(p.url):
            return {"error": "Private or localhost URLs are not allowed."}
        try:
            async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
                resp = await client.get(p.url, headers={"User-Agent": _UA, "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml"})
                resp.raise_for_status()
                raw = resp.content
        except httpx.HTTPError as e:
            return {"error": f"Failed to fetch feed: {e}"}

        try:
            root = ET.fromstring(raw)
        except ET.ParseError as e:
            return {"error": f"Feed is not valid XML: {e}"}

        tag = root.tag.lower()
        if tag.endswith("rss") or root.find("channel") is not None:
            meta, items = _parse_rss(root, p.limit)
        elif tag.endswith("feed"):
            meta, items = _parse_atom(root, p.limit)
        else:
            return {"error": f"Unrecognized feed root element: {root.tag}"}

        return {"feed": meta, "count": len(items), "items": items}
