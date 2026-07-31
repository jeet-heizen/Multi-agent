from urllib.parse import urlparse
from __future__ import annotations

from dataclasses import dataclass
from typing import cast

import httpx
from bs4 import BeautifulSoup
from pydantic import BaseModel, Field

from app.core.settings import settings
from app.tools.types import ToolContext

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; MultiAgentBot/1.0)",
}


# ---------------------------------------------------------------------------
# Web Search (DuckDuckGo)
# ---------------------------------------------------------------------------

class WebSearchInput(BaseModel):
    query: str = Field(min_length=1, max_length=500, description="The search query.")
    max_results: int = Field(default=5, ge=1, le=50, description="Maximum number of results to return.")


@dataclass(frozen=True)
class WebSearchTool:
    name: str = "web_search"
    description: str = (
        "Search the web using Exa (with Tavily and DuckDuckGo fallbacks) and return a list of results with title, URL, and snippet."
    )
    input_model: type[BaseModel] = WebSearchInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(WebSearchInput, payload)
        # Try Exa first
        results: list[dict[str, str]] = []
        if settings.EXA_API_KEY:
            results = await _exa_search(p.query, p.max_results)

        # Fall back to Tavily if Exa is unavailable or returns no results
        if not results and settings.TAVILY_API_KEY:
            results = await _tavily_search(p.query, p.max_results)

        # Final fallback to DuckDuckGo HTML scraping to avoid complete failure
        if not results:
            results = await _ddg_search(p.query, p.max_results)

        return {"results": results}


async def _ddg_search(query: str, max_results: int) -> list[dict[str, str]]:
    """Query DuckDuckGo HTML search and parse results."""
    url = "https://html.duckduckgo.com/html/"
    async with httpx.AsyncClient(headers=_HEADERS, follow_redirects=True, timeout=15) as client:
        resp = await client.post(url, data={"q": query})
        resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")
    results: list[dict[str, str]] = []

    for item in soup.select(".result"):
        title_el = item.select_one(".result__a")
        snippet_el = item.select_one(".result__snippet")
        if not title_el:
            continue
        href = title_el.get("href", "")
        results.append({
            "title": title_el.get_text(strip=True),
            "url": str(href),
            "snippet": snippet_el.get_text(strip=True) if snippet_el else "",
        })
        if len(results) >= max_results:
            break

    return results


async def _exa_search(query: str, max_results: int) -> list[dict[str, str]]:
    """Search the web using Exa's search API."""
    api_key = settings.EXA_API_KEY
    if not api_key:
        return []

    url = "https://api.exa.ai/search"
    headers = {
        "x-api-key": api_key,
        "Content-Type": "application/json",
    }
    payload = {
        "query": query,
        "type": "auto",
        "numResults": max_results,
        "contents": {
            "highlights": {
                "maxCharacters": 400,
            }
        },
    }

    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
    except httpx.HTTPError:
        return []

    data = resp.json()
    results: list[dict[str, str]] = []

    for item in data.get("results", []) or []:
        title = cast(str | None, item.get("title")) or cast(str | None, item.get("id")) or ""
        url_value = cast(str | None, item.get("url")) or cast(str | None, item.get("id")) or ""

        highlights = item.get("highlights")
        text = item.get("text")
        if isinstance(highlights, list):
            snippet_source = " ".join([str(h) for h in highlights])
        elif isinstance(text, str):
            snippet_source = text
        else:
            snippet_source = ""

        results.append(
            {
                "title": title,
                "url": url_value,
                "snippet": snippet_source[:400],
            }
        )

        if len(results) >= max_results:
            break

    return results


async def _tavily_search(query: str, max_results: int) -> list[dict[str, str]]:
    """Search the web using Tavily's /search endpoint."""
    api_key = settings.TAVILY_API_KEY
    if not api_key:
        return []

    url = "https://api.tavily.com/search"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "query": query,
        "search_depth": "basic",
        "max_results": max_results,
        "include_answer": False,
        "include_raw_content": False,
        "include_images": False,
        "include_image_descriptions": False,
        "include_favicon": False,
    }

    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
    except httpx.HTTPError:
        return []

    data = resp.json()
    results: list[dict[str, str]] = []

    for item in data.get("results", []) or []:
        title = cast(str | None, item.get("title")) or ""
        url_value = cast(str | None, item.get("url")) or ""
        content = cast(str | None, item.get("content")) or ""

        results.append(
            {
                "title": title,
                "url": url_value,
                "snippet": content[:400],
            }
        )

        if len(results) >= max_results:
            break

    return results


# ---------------------------------------------------------------------------
# Webpage Scraper
# ---------------------------------------------------------------------------

class WebScrapeInput(BaseModel):
    url: str = Field(min_length=1, max_length=2000, description="The URL of the webpage to scrape.")
    max_length: int = Field(
        default=5000,
        ge=100,
        le=50000,
        description="Maximum character length of the returned text content.",
    )


@dataclass(frozen=True)
class WebScrapeTool:
    name: str = "web_scrape"
    description: str = (
        "Fetch a webpage and extract its text content. "
        "Returns the page title and plain-text body stripped of HTML tags."
    )
    input_model: type[BaseModel] = WebScrapeInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(WebScrapeInput, payload)
        return await _scrape_page(p.url, p.max_length)


async def _scrape_page(url: str, max_length: int) -> dict[str, object]:
    """Fetch a URL and return its text content."""
    async with httpx.AsyncClient(headers=_HEADERS, follow_redirects=True, timeout=20) as client:
        parsed = urlparse(url)
        allowed_hosts = set(getattr(globals().get("settings"), "WEB_SCRAPE_ALLOWED_HOSTS", ()))
        host = parsed.hostname
        if parsed.scheme != "https" or not host or host not in allowed_hosts or host == "localhost" or host.endswith(".localhost"):
            raise httpx.InvalidURL("Only allowlisted HTTPS URLs are supported")
        safe_url = parsed._replace(fragment="").geturl()
        resp = await client.get(safe_url, follow_redirects=False)
        resp.raise_for_status()

    content_type = resp.headers.get("content-type", "")
    if "text/html" not in content_type and "application/xhtml" not in content_type:
        return {"error": f"Unsupported content type: {content_type}"}

    soup = BeautifulSoup(resp.text, "html.parser")

    # Remove non-content elements
    for tag in soup(["script", "style", "nav", "footer", "header", "aside", "noscript"]):
        tag.decompose()

    title = soup.title.get_text(strip=True) if soup.title else ""
    text = soup.get_text(separator="\n", strip=True)

    # Collapse blank lines
    lines = [line for line in text.splitlines() if line.strip()]
    text = "\n".join(lines)

    truncated = len(text) > max_length
    if truncated:
        text = text[:max_length]

    return {"title": title, "text": text, "url": url, "truncated": truncated}
