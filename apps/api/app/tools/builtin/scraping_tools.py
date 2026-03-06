from __future__ import annotations

from dataclasses import dataclass
from typing import cast

import httpx
from pydantic import BaseModel, Field

from app.core.settings import settings
from app.tools.types import ToolContext


# ---------------------------------------------------------------------------
# Serper Search
# ---------------------------------------------------------------------------

class SerperSearchInput(BaseModel):
    query: str = Field(min_length=1, max_length=500, description="The search query.")
    num_results: int = Field(default=10, ge=1, le=20, description="Number of results to return.")
    search_type: str = Field(
        default="search",
        description="Type of search: 'search' (web), 'news', 'images', or 'places'.",
    )


@dataclass(frozen=True)
class SerperSearchTool:
    name: str = "serper_search"
    description: str = (
        "Search the web using Serper (Google Search API). Returns organic results with title, "
        "URL, snippet, and optionally news/images. Much higher quality than basic search."
    )
    input_model: type[BaseModel] = SerperSearchInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(SerperSearchInput, payload)
        api_key = settings.SERPER_API_KEY
        if not api_key:
            return {"error": "SERPER_API_KEY is not configured."}

        url = f"https://google.serper.dev/{p.search_type}"
        headers = {
            "X-API-KEY": api_key,
            "Content-Type": "application/json",
        }
        body: dict[str, object] = {"q": p.query, "num": p.num_results}

        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.post(url, headers=headers, json=body)
                resp.raise_for_status()
        except httpx.HTTPError as exc:
            return {"error": f"Serper request failed: {exc}"}

        data = resp.json()
        results: list[dict[str, str]] = []

        # Organic web results
        for item in data.get("organic", []):
            results.append({
                "title": item.get("title", ""),
                "url": item.get("link", ""),
                "snippet": item.get("snippet", ""),
                "position": str(item.get("position", "")),
            })

        # News results (if search_type == "news")
        for item in data.get("news", []):
            results.append({
                "title": item.get("title", ""),
                "url": item.get("link", ""),
                "snippet": item.get("snippet", ""),
                "source": item.get("source", ""),
                "date": item.get("date", ""),
            })

        # Knowledge graph summary if present
        knowledge_graph = data.get("knowledgeGraph")
        answer_box = data.get("answerBox")

        return {
            "results": results,
            "knowledge_graph": knowledge_graph,
            "answer_box": answer_box,
            "total_found": len(results),
        }


# ---------------------------------------------------------------------------
# Firecrawl Scrape
# ---------------------------------------------------------------------------

class FirecrawlScrapeInput(BaseModel):
    url: str = Field(min_length=1, max_length=2000, description="The URL to scrape.")
    formats: list[str] = Field(
        default=["markdown"],
        description="Output formats to return: 'markdown', 'html', 'rawHtml', 'screenshot', 'links'. Default is ['markdown'].",
    )
    only_main_content: bool = Field(
        default=True,
        description="If true, returns only the main article content, stripping nav/footer/ads.",
    )


@dataclass(frozen=True)
class FirecrawlScrapeTool:
    name: str = "firecrawl_scrape"
    description: str = (
        "Scrape a webpage using Firecrawl and return clean markdown content. "
        "Handles JS-rendered pages, paywalls, and complex sites. "
        "Returns the full page as clean markdown with metadata."
    )
    input_model: type[BaseModel] = FirecrawlScrapeInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(FirecrawlScrapeInput, payload)
        api_key = settings.FIRECRAWL_API_KEY
        if not api_key:
            return {"error": "FIRECRAWL_API_KEY is not configured."}

        url = "https://api.firecrawl.dev/v1/scrape"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        body: dict[str, object] = {
            "url": p.url,
            "formats": p.formats,
            "onlyMainContent": p.only_main_content,
        }

        try:
            async with httpx.AsyncClient(timeout=60) as client:
                resp = await client.post(url, headers=headers, json=body)
                resp.raise_for_status()
        except httpx.HTTPError as exc:
            return {"error": f"Firecrawl request failed: {exc}"}

        data = resp.json()
        if not data.get("success"):
            return {"error": data.get("error", "Firecrawl returned an error.")}

        result_data = data.get("data", {})
        return {
            "url": p.url,
            "title": result_data.get("metadata", {}).get("title", ""),
            "description": result_data.get("metadata", {}).get("description", ""),
            "markdown": result_data.get("markdown", ""),
            "html": result_data.get("html"),
            "links": result_data.get("links", []),
            "metadata": result_data.get("metadata", {}),
        }


# ---------------------------------------------------------------------------
# Firecrawl Crawl (crawl a full site, returns multiple pages)
# ---------------------------------------------------------------------------

class FirecrawlCrawlInput(BaseModel):
    url: str = Field(min_length=1, max_length=2000, description="The base URL to start crawling from.")
    max_pages: int = Field(default=5, ge=1, le=20, description="Maximum number of pages to crawl.")
    include_paths: list[str] = Field(
        default=[],
        description="URL path patterns to include (e.g. ['/blog/*']). Empty means all paths.",
    )
    exclude_paths: list[str] = Field(
        default=[],
        description="URL path patterns to exclude (e.g. ['/admin/*']).",
    )


@dataclass(frozen=True)
class FirecrawlCrawlTool:
    name: str = "firecrawl_crawl"
    description: str = (
        "Crawl an entire website using Firecrawl, following links up to a page limit. "
        "Returns clean markdown content for each discovered page. "
        "Useful for ingesting documentation sites, blogs, or product pages."
    )
    input_model: type[BaseModel] = FirecrawlCrawlInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(FirecrawlCrawlInput, payload)
        api_key = settings.FIRECRAWL_API_KEY
        if not api_key:
            return {"error": "FIRECRAWL_API_KEY is not configured."}

        # Start crawl job
        start_url = "https://api.firecrawl.dev/v1/crawl"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        body: dict[str, object] = {
            "url": p.url,
            "limit": p.max_pages,
            "scrapeOptions": {"formats": ["markdown"], "onlyMainContent": True},
        }
        if p.include_paths:
            body["includePaths"] = p.include_paths
        if p.exclude_paths:
            body["excludePaths"] = p.exclude_paths

        try:
            async with httpx.AsyncClient(timeout=30) as client:
                resp = await client.post(start_url, headers=headers, json=body)
                resp.raise_for_status()
                crawl_data = resp.json()
        except httpx.HTTPError as exc:
            return {"error": f"Firecrawl crawl start failed: {exc}"}

        crawl_id = crawl_data.get("id")
        if not crawl_id:
            return {"error": "Firecrawl did not return a crawl ID."}

        # Poll until complete (max 90s)
        import asyncio
        status_url = f"https://api.firecrawl.dev/v1/crawl/{crawl_id}"
        for _ in range(18):  # 18 x 5s = 90s max
            await asyncio.sleep(5)
            try:
                async with httpx.AsyncClient(timeout=15) as client:
                    status_resp = await client.get(status_url, headers=headers)
                    status_resp.raise_for_status()
                    status_data = status_resp.json()
            except httpx.HTTPError:
                continue

            crawl_status = status_data.get("status")
            if crawl_status == "completed":
                pages = []
                for item in status_data.get("data", []):
                    pages.append({
                        "url": item.get("metadata", {}).get("sourceURL", ""),
                        "title": item.get("metadata", {}).get("title", ""),
                        "markdown": item.get("markdown", ""),
                    })
                return {"pages": pages, "total": len(pages), "crawl_id": crawl_id}
            elif crawl_status == "failed":
                return {"error": f"Crawl failed: {status_data.get('error', 'unknown')}"}

        return {"error": "Crawl timed out after 90 seconds.", "crawl_id": crawl_id}
