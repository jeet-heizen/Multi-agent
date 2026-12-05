from __future__ import annotations

import json
import logging
import asyncio
from datetime import UTC, datetime
from typing import Callable, Awaitable, Any

import httpx
from prisma.errors import UniqueViolationError

logger = logging.getLogger(__name__)

from app.core.settings import settings
from app.db.client import prisma

_NS = "browser_session"
_KEY = "session"
_session_locks: dict[str, asyncio.Lock] = {}


def _lock_for_user(user_id: str) -> asyncio.Lock:
    lock = _session_locks.get(user_id)
    if lock is None:
        lock = asyncio.Lock()
        _session_locks[user_id] = lock
    return lock


# ---------------------------------------------------------------------------
# DataStore helpers
# ---------------------------------------------------------------------------

async def _get_stored(user_id: str) -> dict | None:
    row = await prisma.datastore.find_first(
        where={"userId": user_id, "namespace": _NS, "key": _KEY}
    )
    if row is None:
        return None
    raw = row.value
    return json.loads(raw) if isinstance(raw, str) else raw  # type: ignore[return-value]


async def _store(user_id: str, session_id: str, connect_url: str, viewer_url: str) -> bool:
    value = json.dumps({
        "session_id": session_id,
        "connect_url": connect_url,
        "viewer_url": viewer_url,
        "created_at": datetime.now(UTC).isoformat(),
    })
    existing = await prisma.datastore.find_first(
        where={"userId": user_id, "namespace": _NS, "key": _KEY}
    )
    if existing:
        await prisma.datastore.update(where={"id": existing.id}, data={"value": value})
        return True
    try:
        await prisma.datastore.create(
            data={"userId": user_id, "namespace": _NS, "key": _KEY, "value": value}
        )
        return True
    except UniqueViolationError:
        # Another worker/process won the unique key race.
        return False


async def _clear(user_id: str) -> None:
    await prisma.datastore.delete_many(
        where={"userId": user_id, "namespace": _NS, "key": _KEY}
    )


# ---------------------------------------------------------------------------
# Steel REST helpers
# ---------------------------------------------------------------------------

def _headers() -> dict[str, str]:
    return {"Steel-Api-Key": settings.STEEL_API_KEY or ""}


async def _release_steel_session_by_id(session_id: str) -> None:
    url = f"{settings.STEEL_BASE_URL}/v1/sessions/{session_id}"
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            await client.delete(url, headers=_headers())
    except httpx.HTTPError:
        pass


async def _is_alive(session_id: str) -> bool:
    url = f"{settings.STEEL_BASE_URL}/v1/sessions/{session_id}"
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(url, headers=_headers())
            if resp.status_code == 404:
                return False
            resp.raise_for_status()
            status = str(resp.json().get("status") or "").lower()
            # Treat non-terminal statuses as alive so we can reuse a just-created
            # session while it is still spinning up (prevents duplicate sessions).
            terminal_statuses = {
                "ended",
                "stopped",
                "released",
                "failed",
                "expired",
                "timed_out",
                "timeout",
                "error",
                "closed",
                "dead",
            }
            return status not in terminal_statuses
    except httpx.HTTPError:
        return False


async def _create_steel_session() -> tuple[str, str, str]:
    """Returns (session_id, connect_url, viewer_url)."""
    url = f"{settings.STEEL_BASE_URL}/v1/sessions"
    body: dict[str, object] = {
        "timeout": settings.STEEL_SESSION_TIMEOUT,
        "useProxy": False,
    }
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(url, headers={**_headers(), "Content-Type": "application/json"}, json=body)
        resp.raise_for_status()
    data = resp.json()
    logger.info("[steel] Session created — response keys: %s", list(data.keys()))

    session_id = data["id"]
    # Steel's response may use different field names across API versions.
    # We prefer websocketUrl / websocket_url but fall back gracefully since
    # the CDP URL is constructed independently via browser_use_cdp_url().
    connect_url = (
        data.get("websocketUrl")
        or data.get("websocket_url")
        or data.get("cdpUrl")
        or data.get("cdp_url")
        or ""
    )
    # Steel now exposes a WebRTC-based live viewer via `debugUrl`. Older
    # responses may still include `sessionViewerUrl` or `viewerUrl`, so we
    # prefer `debugUrl` but fall back gracefully.
    viewer_url = (
        data.get("debugUrl")
        or data.get("debug_url")
        or data.get("sessionViewerUrl")
        or data.get("session_viewer_url")
        or data.get("viewerUrl")
        or data.get("viewer_url")
        or ""
    )
    # Default to read-only embed to avoid accidental remote input conflicts.
    if viewer_url:
        joiner = "&" if "?" in viewer_url else "?"
        if "interactive=" not in viewer_url:
            viewer_url = f"{viewer_url}{joiner}interactive=false"
    logger.info("[steel] session_id=%s connect_url=%r viewer_url=%r", session_id, connect_url, viewer_url)
    return session_id, connect_url, viewer_url


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def browser_use_cdp_url(session_id: str) -> str:
    """Return the CDP URL in the format required by browser-use + Steel.dev."""
    return f"wss://connect.steel.dev?apiKey={settings.STEEL_API_KEY}&sessionId={session_id}"


async def get_or_create_session(user_id: str) -> tuple[str, str, str]:
    """Returns (session_id, connect_url, viewer_url). Creates a new session if needed."""
    lock = _lock_for_user(user_id)
    async with lock:
        stored = await _get_stored(user_id)
        if stored:
            sid = stored["session_id"]
            if await _is_alive(sid):
                return sid, stored["connect_url"], stored.get("viewer_url", "")
            await _clear(user_id)

        sid, connect_url, viewer_url = await _create_steel_session()
        stored = await _store(user_id, sid, connect_url, viewer_url)
        if stored:
            return sid, connect_url, viewer_url

        # If we lost a race, reuse the winner and clean up this extra session.
        winner = await _get_stored(user_id)
        if winner:
            await _release_steel_session_by_id(sid)
            winner_sid = winner["session_id"]
            if await _is_alive(winner_sid):
                return winner_sid, winner["connect_url"], winner.get("viewer_url", "")

        # Fallback: no winner found/usable, keep the created session.
        await _store(user_id, sid, connect_url, viewer_url)
        return sid, connect_url, viewer_url


async def release_session(user_id: str) -> bool:
    """Release the Steel session and clear storage. Returns True if a session was released."""
    stored = await _get_stored(user_id)
    if not stored:
        return False
    url = f"{settings.STEEL_BASE_URL}/v1/sessions/{stored['session_id']}"
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            await client.delete(url, headers=_headers())
    except httpx.HTTPError:
        pass  # best-effort
    await _clear(user_id)
    return True


async def get_session_info(user_id: str) -> dict[str, object]:
    stored = await _get_stored(user_id)
    if not stored:
        return {"active": False, "session_id": None}
    sid = stored["session_id"]
    url = f"{settings.STEEL_BASE_URL}/v1/sessions/{sid}"
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(url, headers=_headers())
            if resp.status_code == 404:
                await _clear(user_id)
                return {"active": False, "session_id": sid, "error": "Session expired"}
            resp.raise_for_status()
            data = resp.json()
        return {
            "active": data.get("status") == "live",
            "session_id": sid,
            "current_url": data.get("currentUrl"),
            "status": data.get("status"),
            "viewer_url": stored.get("viewer_url", ""),
            "created_at": stored.get("created_at"),
        }
    except httpx.HTTPError as exc:
        return {"active": False, "session_id": sid, "error": (f"Failed to fetch session info: {exc}" if getattr(settings, "DEBUG", False) else "Failed to fetch session info")}


# ---------------------------------------------------------------------------
# Playwright CDP helper
# ---------------------------------------------------------------------------

async def run_in_browser(connect_url: str, action: Callable[..., Awaitable[Any]]) -> Any:
    """Connect Playwright to the Steel session CDP endpoint, run action(page), then disconnect."""
    from playwright.async_api import async_playwright  # lazy import

    async with async_playwright() as pw:
        browser = await pw.chromium.connect_over_cdp(connect_url)
        try:
            ctx = browser.contexts[0] if browser.contexts else await browser.new_context()
            page = ctx.pages[0] if ctx.pages else await ctx.new_page()
            return await action(page)
        finally:
            await browser.close()  # disconnects from CDP — Steel session stays alive
