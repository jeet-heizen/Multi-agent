from __future__ import annotations

from dataclasses import dataclass
from typing import cast

import httpx
from bs4 import BeautifulSoup
from pydantic import BaseModel, Field

from app.tools.types import ToolContext

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; MultiAgentBot/1.0)",
}


# ---------------------------------------------------------------------------
# Web Search (DuckDuckGo)
# ---------------------------------------------------------------------------

class WebSearchInput(BaseModel):
    query: str = Field(min_length=1, max_length=500, description="The search query.")
    max_results: int = Field(default=5, ge=1, le=20, description="Maximum number of results to return.")


@dataclass(frozen=True)
class WebSearchTool:
    name: str = "web_search"
    description: str = (
        "Search the web using DuckDuckGo and return a list of results with title, URL, and snippet."
    )
    input_model: type[BaseModel] = WebSearchInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(WebSearchInput, payload)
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
        resp = await client.get(url)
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
