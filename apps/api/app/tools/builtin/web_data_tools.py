"""Keyless public-API tools — real data at $0 (no API key, no connector).

Every tool here hits a well-known public endpoint that requires no
authentication and has a free tier generous enough for automation use.
Sources: Open-Meteo, Wikimedia, Hacker News (Algolia), GitHub public REST,
arXiv, Frankfurter, CoinGecko, Nominatim (OSM), Nager.Date, REST Countries,
ipapi.co.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, cast
from urllib.parse import quote

import httpx
from pydantic import BaseModel, Field

from app.tools.types import ToolContext

_UA = "MultiAgentBot/1.0 (+https://nexusflow.app)"
_TIMEOUT = 20.0


async def _get_json(url: str, *, params: dict[str, Any] | None = None, headers: dict[str, str] | None = None) -> Any:
    h = {"User-Agent": _UA, "Accept": "application/json"}
    if headers:
        h.update(headers)
    async with httpx.AsyncClient(timeout=_TIMEOUT, follow_redirects=True) as client:
        resp = await client.get(url, params=params, headers=h)
        resp.raise_for_status()
        return resp.json()


async def _get_text(url: str, *, params: dict[str, Any] | None = None, headers: dict[str, str] | None = None) -> str:
    h = {"User-Agent": _UA}
    if headers:
        h.update(headers)
    async with httpx.AsyncClient(timeout=_TIMEOUT, follow_redirects=True) as client:
        resp = await client.get(url, params=params, headers=h)
        resp.raise_for_status()
        return resp.text


# ---------------------------------------------------------------------------
# Weather (Open-Meteo — no key)
# ---------------------------------------------------------------------------
class WeatherInput(BaseModel):
    location: str = Field(min_length=1, max_length=200, description="City / place name, e.g. 'San Francisco' or 'Berlin, DE'.")
    days: int = Field(default=3, ge=1, le=16, description="Number of forecast days (1-16).")


@dataclass(frozen=True)
class WeatherTool:
    name: str = "weather"
    description: str = (
        "Get the current weather and a multi-day forecast for any place by name. "
        "Free, no API key (Open-Meteo). Returns current conditions plus daily min/max temp and precipitation."
    )
    input_model: type[BaseModel] = WeatherInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(WeatherInput, payload)
        try:
            geo = await _get_json(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": p.location, "count": 1, "format": "json"},
            )
            results = geo.get("results") or []
            if not results:
                return {"error": f"Could not find a location named '{p.location}'."}
            g = results[0]
            lat, lon = g["latitude"], g["longitude"]
            wx = await _get_json(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "current": "temperature_2m,relative_humidity_2m,apparent_temperature,precipitation,weather_code,wind_speed_10m",
                    "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,weather_code",
                    "forecast_days": p.days,
                    "timezone": "auto",
                },
            )
            return {
                "location": {"name": g.get("name"), "country": g.get("country"), "latitude": lat, "longitude": lon},
                "current": wx.get("current"),
                "current_units": wx.get("current_units"),
                "daily": wx.get("daily"),
                "daily_units": wx.get("daily_units"),
            }
        except httpx.HTTPError as e:
            return {"error": f"Weather lookup failed: {e}"}


# ---------------------------------------------------------------------------
# Wikipedia (Wikimedia REST — no key)
# ---------------------------------------------------------------------------
class WikipediaInput(BaseModel):
    query: str = Field(min_length=1, max_length=300, description="Topic or article title to look up.")
    lang: str = Field(default="en", min_length=2, max_length=8, description="Wikipedia language code (default 'en').")


@dataclass(frozen=True)
class WikipediaTool:
    name: str = "wikipedia"
    description: str = (
        "Look up a topic on Wikipedia and get a concise summary extract plus the page URL. "
        "Free, no API key. Great for grounded facts without spending web-search credits."
    )
    input_model: type[BaseModel] = WikipediaInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(WikipediaInput, payload)
        base = f"https://{p.lang}.wikipedia.org"
        try:
            # Resolve the best-matching title first.
            search = await _get_json(
                f"{base}/w/rest.php/v1/search/page",
                params={"q": p.query, "limit": 1},
            )
            pages = search.get("pages") or []
            if not pages:
                return {"error": f"No Wikipedia article found for '{p.query}'."}
            title = pages[0]["title"]
            summary = await _get_json(f"{base}/api/rest_v1/page/summary/{quote(title, safe='')}")
            return {
                "title": summary.get("title"),
                "description": summary.get("description"),
                "extract": summary.get("extract"),
                "url": (summary.get("content_urls", {}).get("desktop", {}) or {}).get("page"),
            }
        except httpx.HTTPError as e:
            return {"error": f"Wikipedia lookup failed: {e}"}


# ---------------------------------------------------------------------------
# Hacker News (Algolia HN Search — no key)
# ---------------------------------------------------------------------------
class HackerNewsInput(BaseModel):
    query: str | None = Field(default=None, max_length=200, description="Optional search query. If omitted, returns the current front page.")
    tags: str = Field(default="story", max_length=60, description="HN tags filter: 'story', 'comment', 'front_page', 'ask_hn', 'show_hn'.")
    limit: int = Field(default=10, ge=1, le=50, description="Max results (1-50).")


@dataclass(frozen=True)
class HackerNewsTool:
    name: str = "hacker_news"
    description: str = (
        "Search Hacker News or fetch the current front page. Free, no API key (Algolia HN API). "
        "Returns title, url, points, author, comment count and the HN discussion link."
    )
    input_model: type[BaseModel] = HackerNewsInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(HackerNewsInput, payload)
        endpoint = "search" if p.query else "search_by_date"
        params: dict[str, Any] = {"tags": p.tags if not p.query else p.tags, "hitsPerPage": p.limit}
        if p.query:
            params["query"] = p.query
        else:
            params["tags"] = "front_page"
        try:
            data = await _get_json(f"https://hn.algolia.com/api/v1/{endpoint}", params=params)
            hits = []
            for h in data.get("hits", [])[: p.limit]:
                oid = h.get("objectID")
                hits.append({
                    "title": h.get("title") or h.get("story_title"),
                    "url": h.get("url") or h.get("story_url"),
                    "points": h.get("points"),
                    "author": h.get("author"),
                    "num_comments": h.get("num_comments"),
                    "created_at": h.get("created_at"),
                    "hn_url": f"https://news.ycombinator.com/item?id={oid}" if oid else None,
                })
            return {"count": len(hits), "results": hits}
        except httpx.HTTPError as e:
            return {"error": f"Hacker News lookup failed: {e}"}


# ---------------------------------------------------------------------------
# GitHub (public REST — no key; 60 req/hr unauthenticated)
# ---------------------------------------------------------------------------
class GithubInput(BaseModel):
    repo: str = Field(min_length=3, max_length=140, description="Repository in 'owner/name' form, e.g. 'facebook/react'.")
    resource: str = Field(
        default="repo",
        pattern="^(repo|issues|releases|commits|contributors)$",
        description="What to fetch: repo | issues | releases | commits | contributors.",
    )
    limit: int = Field(default=10, ge=1, le=50, description="Max items for list resources (1-50).")


@dataclass(frozen=True)
class GithubTool:
    name: str = "github"
    description: str = (
        "Fetch public data about a GitHub repository: metadata, open issues, releases, recent commits, or contributors. "
        "Free, no API key (public REST, rate-limited to 60/hr). Use 'owner/name' for the repo."
    )
    input_model: type[BaseModel] = GithubInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(GithubInput, payload)
        if "/" not in p.repo:
            return {"error": "repo must be in 'owner/name' form."}
        base = f"https://api.github.com/repos/{p.repo}"
        headers = {"Accept": "application/vnd.github+json"}
        try:
            if p.resource == "repo":
                r = await _get_json(base, headers=headers)
                return {
                    "full_name": r.get("full_name"),
                    "description": r.get("description"),
                    "stars": r.get("stargazers_count"),
                    "forks": r.get("forks_count"),
                    "open_issues": r.get("open_issues_count"),
                    "language": r.get("language"),
                    "topics": r.get("topics"),
                    "url": r.get("html_url"),
                    "pushed_at": r.get("pushed_at"),
                }
            path = {"issues": "/issues", "releases": "/releases", "commits": "/commits", "contributors": "/contributors"}[p.resource]
            items = await _get_json(base + path, params={"per_page": p.limit}, headers=headers)
            if p.resource == "issues":
                out = [{"number": i.get("number"), "title": i.get("title"), "state": i.get("state"), "user": (i.get("user") or {}).get("login"), "url": i.get("html_url")} for i in items if "pull_request" not in i]
            elif p.resource == "releases":
                out = [{"tag": i.get("tag_name"), "name": i.get("name"), "published_at": i.get("published_at"), "url": i.get("html_url")} for i in items]
            elif p.resource == "commits":
                out = [{"sha": (i.get("sha") or "")[:8], "message": ((i.get("commit") or {}).get("message") or "").split("\n")[0], "author": ((i.get("commit") or {}).get("author") or {}).get("name"), "url": i.get("html_url")} for i in items]
            else:  # contributors
                out = [{"login": i.get("login"), "contributions": i.get("contributions"), "url": i.get("html_url")} for i in items]
            return {"repo": p.repo, "resource": p.resource, "count": len(out), "results": out[: p.limit]}
        except httpx.HTTPError as e:
            return {"error": f"GitHub lookup failed: {e}"}


# ---------------------------------------------------------------------------
# arXiv (Atom API — no key)
# ---------------------------------------------------------------------------
class ArxivInput(BaseModel):
    query: str = Field(min_length=1, max_length=300, description="Search terms, e.g. 'diffusion models robotics'.")
    limit: int = Field(default=5, ge=1, le=25, description="Max papers to return (1-25).")


@dataclass(frozen=True)
class ArxivTool:
    name: str = "arxiv"
    description: str = (
        "Search arXiv for recent papers matching a query. Free, no API key. "
        "Returns title, authors, published date, summary, and the abstract URL."
    )
    input_model: type[BaseModel] = ArxivInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        import xml.etree.ElementTree as ET

        p = cast(ArxivInput, payload)
        ns = {"a": "http://www.w3.org/2005/Atom"}
        try:
            text = await _get_text(
                "http://export.arxiv.org/api/query",
                params={"search_query": f"all:{p.query}", "start": 0, "max_results": p.limit, "sortBy": "submittedDate", "sortOrder": "descending"},
            )
            root = ET.fromstring(text)
            papers = []
            for entry in root.findall("a:entry", ns):
                authors = [a.findtext("a:name", default="", namespaces=ns) for a in entry.findall("a:author", ns)]
                papers.append({
                    "title": (entry.findtext("a:title", default="", namespaces=ns) or "").strip(),
                    "authors": authors,
                    "published": entry.findtext("a:published", default="", namespaces=ns),
                    "summary": (entry.findtext("a:summary", default="", namespaces=ns) or "").strip()[:600],
                    "url": entry.findtext("a:id", default="", namespaces=ns),
                })
            return {"count": len(papers), "results": papers}
        except (httpx.HTTPError, ET.ParseError) as e:
            return {"error": f"arXiv search failed: {e}"}


# ---------------------------------------------------------------------------
# FX rates (Frankfurter — no key, ECB data)
# ---------------------------------------------------------------------------
class FxRatesInput(BaseModel):
    base: str = Field(default="USD", min_length=3, max_length=3, description="Base currency ISO code, e.g. 'USD'.")
    symbols: str = Field(default="EUR,GBP,JPY", max_length=200, description="Comma-separated target currency codes, e.g. 'EUR,GBP,INR'.")
    amount: float = Field(default=1.0, gt=0, description="Amount of the base currency to convert.")


@dataclass(frozen=True)
class FxRatesTool:
    name: str = "fx_rates"
    description: str = (
        "Get foreign-exchange rates and convert an amount between currencies. Free, no API key (Frankfurter / ECB). "
        "Returns the converted value for each target currency."
    )
    input_model: type[BaseModel] = FxRatesInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(FxRatesInput, payload)
        symbols = ",".join(s.strip().upper() for s in p.symbols.split(",") if s.strip())
        try:
            data = await _get_json(
                "https://api.frankfurter.app/latest",
                params={"from": p.base.upper(), "to": symbols, "amount": p.amount},
            )
            return {"base": data.get("base"), "amount": p.amount, "date": data.get("date"), "rates": data.get("rates")}
        except httpx.HTTPError as e:
            return {"error": f"FX lookup failed: {e}"}


# ---------------------------------------------------------------------------
# Crypto price (CoinGecko — no key, free tier)
# ---------------------------------------------------------------------------
class CryptoPriceInput(BaseModel):
    coins: str = Field(default="bitcoin,ethereum", max_length=200, description="Comma-separated CoinGecko coin ids, e.g. 'bitcoin,ethereum,solana'.")
    vs_currency: str = Field(default="usd", min_length=2, max_length=10, description="Fiat currency, e.g. 'usd', 'eur'.")


@dataclass(frozen=True)
class CryptoPriceTool:
    name: str = "crypto_price"
    description: str = (
        "Get current cryptocurrency prices (with 24h change) for one or more coins. Free, no API key (CoinGecko). "
        "Use CoinGecko coin ids like 'bitcoin', 'ethereum', 'solana'."
    )
    input_model: type[BaseModel] = CryptoPriceInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(CryptoPriceInput, payload)
        ids = ",".join(c.strip().lower() for c in p.coins.split(",") if c.strip())
        try:
            data = await _get_json(
                "https://api.coingecko.com/api/v3/simple/price",
                params={"ids": ids, "vs_currencies": p.vs_currency.lower(), "include_24hr_change": "true"},
            )
            if not data:
                return {"error": "No prices returned — check the coin ids (use CoinGecko ids, not tickers)."}
            return {"vs_currency": p.vs_currency.lower(), "prices": data}
        except httpx.HTTPError as e:
            return {"error": f"Crypto price lookup failed: {e}"}


# ---------------------------------------------------------------------------
# Geocode (Nominatim / OpenStreetMap — no key)
# ---------------------------------------------------------------------------
class GeocodeInput(BaseModel):
    query: str = Field(min_length=1, max_length=300, description="Address or place to geocode, e.g. '1600 Amphitheatre Pkwy, Mountain View'.")


@dataclass(frozen=True)
class GeocodeTool:
    name: str = "geocode"
    description: str = (
        "Convert an address or place name into latitude/longitude coordinates and a normalized display name. "
        "Free, no API key (OpenStreetMap Nominatim)."
    )
    input_model: type[BaseModel] = GeocodeInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(GeocodeInput, payload)
        try:
            data = await _get_json(
                "https://nominatim.openstreetmap.org/search",
                params={"q": p.query, "format": "json", "limit": 1, "addressdetails": 1},
            )
            if not data:
                return {"error": f"No coordinates found for '{p.query}'."}
            r = data[0]
            return {
                "display_name": r.get("display_name"),
                "latitude": float(r["lat"]),
                "longitude": float(r["lon"]),
                "type": r.get("type"),
                "address": r.get("address"),
            }
        except httpx.HTTPError as e:
            return {"error": f"Geocoding failed: {e}"}


# ---------------------------------------------------------------------------
# Public holidays (Nager.Date — no key)
# ---------------------------------------------------------------------------
class PublicHolidaysInput(BaseModel):
    country_code: str = Field(min_length=2, max_length=2, description="ISO 3166-1 alpha-2 country code, e.g. 'US', 'GB', 'IN'.")
    year: int = Field(ge=1975, le=2100, description="Calendar year, e.g. 2026.")


@dataclass(frozen=True)
class PublicHolidaysTool:
    name: str = "public_holidays"
    description: str = (
        "List public holidays for a country and year. Free, no API key (Nager.Date). "
        "Returns each holiday's date, local name and English name."
    )
    input_model: type[BaseModel] = PublicHolidaysInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(PublicHolidaysInput, payload)
        try:
            data = await _get_json(f"https://date.nager.at/api/v3/PublicHolidays/{p.year}/{p.country_code.upper()}")
            holidays = [{"date": h.get("date"), "localName": h.get("localName"), "name": h.get("name"), "global": h.get("global")} for h in data]
            return {"country": p.country_code.upper(), "year": p.year, "count": len(holidays), "holidays": holidays}
        except httpx.HTTPError as e:
            return {"error": f"Holiday lookup failed (check the country code): {e}"}


# ---------------------------------------------------------------------------
# Country info (REST Countries — no key)
# ---------------------------------------------------------------------------
class CountryInfoInput(BaseModel):
    country: str = Field(min_length=1, max_length=100, description="Country name or code, e.g. 'Japan' or 'JP'.")


@dataclass(frozen=True)
class CountryInfoTool:
    name: str = "country_info"
    description: str = (
        "Get facts about a country: capital, region, population, currencies, languages, timezones and flag. "
        "Free, no API key (REST Countries)."
    )
    input_model: type[BaseModel] = CountryInfoInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(CountryInfoInput, payload)
        try:
            data = await _get_json(f"https://restcountries.com/v3.1/name/{quote(p.country, safe='')}", params={"fields": "name,capital,region,subregion,population,currencies,languages,timezones,flags,cca2"})
            if not data:
                return {"error": f"No country found for '{p.country}'."}
            r = data[0]
            return {
                "name": (r.get("name") or {}).get("common"),
                "official_name": (r.get("name") or {}).get("official"),
                "capital": (r.get("capital") or [None])[0],
                "region": r.get("region"),
                "subregion": r.get("subregion"),
                "population": r.get("population"),
                "currencies": list((r.get("currencies") or {}).keys()),
                "languages": list((r.get("languages") or {}).values()),
                "timezones": r.get("timezones"),
                "flag": (r.get("flags") or {}).get("png"),
            }
        except httpx.HTTPError as e:
            return {"error": f"Country lookup failed: {e}"}


# ---------------------------------------------------------------------------
# IP lookup (ipapi.co — no key, free tier)
# ---------------------------------------------------------------------------
class IpLookupInput(BaseModel):
    ip: str = Field(min_length=3, max_length=45, description="IPv4 or IPv6 address to geolocate.")


@dataclass(frozen=True)
class IpLookupTool:
    name: str = "ip_lookup"
    description: str = (
        "Geolocate a public IP address — city, region, country, org/ISP and coordinates. "
        "Free, no API key (ipapi.co free tier)."
    )
    input_model: type[BaseModel] = IpLookupInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(IpLookupInput, payload)
        try:
            r = await _get_json(f"https://ipapi.co/{quote(p.ip, safe='')}/json/")
            if r.get("error"):
                return {"error": r.get("reason") or "IP lookup failed."}
            return {
                "ip": r.get("ip"),
                "city": r.get("city"),
                "region": r.get("region"),
                "country": r.get("country_name"),
                "country_code": r.get("country_code"),
                "latitude": r.get("latitude"),
                "longitude": r.get("longitude"),
                "org": r.get("org"),
                "timezone": r.get("timezone"),
            }
        except httpx.HTTPError as e:
            return {"error": f"IP lookup failed: {e}"}
