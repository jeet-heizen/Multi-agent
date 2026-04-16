from __future__ import annotations

from dataclasses import dataclass
from typing import cast

import httpx
from pydantic import BaseModel, Field

from app.core.settings import settings
from app.tools.types import ToolContext

_BUFFER_API_BASE = "https://api.bufferapp.com/1"


def _auth_headers(access_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {access_token}"}


# ---------------------------------------------------------------------------
# buffer_get_profiles
# ---------------------------------------------------------------------------


class BufferGetProfilesInput(BaseModel):
    pass


@dataclass(frozen=True)
class BufferGetProfilesTool:
    name: str = "buffer_get_profiles"
    description: str = (
        "List all social media profiles connected to the Buffer account. "
        "Returns profile ID, service (twitter, facebook, linkedin, etc.), "
        "username, and follower/connection counts. "
        "Use this first to get profile IDs needed for other Buffer tools."
    )
    input_model: type[BaseModel] = BufferGetProfilesInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        token = settings.BUFFER_ACCESS_TOKEN
        if not token:
            return {
                "error": (
                    "Buffer access token is not configured. "
                    "Set BUFFER_ACCESS_TOKEN in your environment variables."
                )
            }

        async with httpx.AsyncClient(timeout=30) as client:
            try:
                resp = await client.get(
                    f"{_BUFFER_API_BASE}/profiles.json",
                    headers=_auth_headers(token),
                )
            except httpx.RequestError as exc:
                return {"error": f"Network error fetching Buffer profiles: {exc}"}

        if resp.status_code == 401:
            return {
                "error": (
                    "Buffer authentication failed — "
                    "check that BUFFER_ACCESS_TOKEN is valid and not expired."
                )
            }
        if resp.status_code == 403:
            return {"error": "Buffer access denied — insufficient permissions for this token."}
        if resp.status_code != 200:
            return {"error": f"Buffer API returned HTTP {resp.status_code}: {resp.text[:300]}"}

        raw: list[dict] = resp.json()
        profiles = [
            {
                "id": p.get("id"),
                "service": p.get("service"),
                "service_username": p.get("service_username"),
                "service_id": p.get("service_id"),
                "avatar": p.get("avatar"),
                "timezone": p.get("timezone"),
                "follower_count": (p.get("statistics") or {}).get("followers"),
                "connections_count": (p.get("statistics") or {}).get("connections"),
                "default": p.get("default", False),
            }
            for p in raw
        ]

        return {"profiles": profiles, "total": len(profiles)}


# ---------------------------------------------------------------------------
# buffer_get_sent_updates
# ---------------------------------------------------------------------------


class BufferGetSentUpdatesInput(BaseModel):
    profile_id: str = Field(
        description=(
            "Buffer profile ID to fetch sent updates for. "
            "Use buffer_get_profiles to get profile IDs."
        )
    )
    count: int = Field(
        default=10,
        ge=1,
        le=100,
        description="Number of sent updates to retrieve (1–100).",
    )
    page: int = Field(
        default=1,
        ge=1,
        description="Page number for pagination.",
    )
    since: int | None = Field(
        default=None,
        description="Unix timestamp — only return updates sent after this time.",
    )
    utc: bool = Field(
        default=True,
        description="Return times in UTC (default True).",
    )


@dataclass(frozen=True)
class BufferGetSentUpdatesTool:
    name: str = "buffer_get_sent_updates"
    description: str = (
        "Get sent (published) social media updates for a Buffer profile. "
        "Returns post text, service type, sent time, and engagement metrics "
        "(clicks, reach, likes, retweets, mentions, shares). "
        "Use for social media performance reporting and content analysis."
    )
    input_model: type[BaseModel] = BufferGetSentUpdatesInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(BufferGetSentUpdatesInput, payload)

        token = settings.BUFFER_ACCESS_TOKEN
        if not token:
            return {
                "error": (
                    "Buffer access token is not configured. "
                    "Set BUFFER_ACCESS_TOKEN in your environment variables."
                )
            }

        params: dict[str, str | int] = {
            "count": p.count,
            "page": p.page,
            "utc": 1 if p.utc else 0,
        }
        if p.since is not None:
            params["since"] = p.since

        async with httpx.AsyncClient(timeout=30) as client:
            try:
                resp = await client.get(
                    f"{_BUFFER_API_BASE}/profiles/{p.profile_id}/updates/sent.json",
                    headers=_auth_headers(token),
                    params=params,
                )
            except httpx.RequestError as exc:
                return {"error": f"Network error fetching Buffer sent updates: {exc}"}

        if resp.status_code == 401:
            return {
                "error": (
                    "Buffer authentication failed — "
                    "check that BUFFER_ACCESS_TOKEN is valid and not expired."
                )
            }
        if resp.status_code == 403:
            return {"error": "Buffer access denied — insufficient permissions for this token."}
        if resp.status_code == 404:
            return {
                "error": (
                    f"Buffer profile '{p.profile_id}' not found. "
                    "Use buffer_get_profiles to list valid profile IDs."
                )
            }
        if resp.status_code != 200:
            return {"error": f"Buffer API returned HTTP {resp.status_code}: {resp.text[:300]}"}

        body = resp.json()
        raw_updates: list[dict] = body.get("updates") or []
        total_count: int = body.get("total", len(raw_updates))

        updates = []
        for u in raw_updates:
            stats = u.get("statistics") or {}
            updates.append(
                {
                    "id": u.get("id"),
                    "text": u.get("text"),
                    "service": u.get("profile_service"),
                    "sent_at": u.get("sent_at"),
                    "via": u.get("via"),
                    "media": u.get("media"),
                    "metrics": {
                        "clicks": stats.get("clicks", 0),
                        "reach": stats.get("reach", 0),
                        "likes": stats.get("likes", 0),
                        "comments": stats.get("comments", 0),
                        "retweets": stats.get("retweets", 0),
                        "mentions": stats.get("mentions", 0),
                        "shares": stats.get("shares", 0),
                        "favorites": stats.get("favorites", 0),
                    },
                }
            )

        return {
            "updates": updates,
            "total": total_count,
            "page": p.page,
            "count_returned": len(updates),
        }


# ---------------------------------------------------------------------------
# buffer_get_update_analytics
# ---------------------------------------------------------------------------


class BufferGetUpdateAnalyticsInput(BaseModel):
    update_id: str = Field(
        description="Buffer update ID to fetch analytics for.",
    )
    event: str = Field(
        default="clicks",
        description=(
            "Interaction type to retrieve: 'clicks', 'likes', 'retweets', "
            "'mentions', 'shares'. Default: 'clicks'."
        ),
    )
    count: int = Field(
        default=10,
        ge=1,
        le=100,
        description="Number of interactions to return (1–100).",
    )
    page: int = Field(
        default=1,
        ge=1,
        description="Page number for pagination.",
    )
    utc: bool = Field(
        default=True,
        description="Return times in UTC (default True).",
    )


@dataclass(frozen=True)
class BufferGetUpdateAnalyticsTool:
    name: str = "buffer_get_update_analytics"
    description: str = (
        "Get interaction analytics for a specific Buffer update/post. "
        "Returns individual interactions (who clicked, liked, retweeted, etc.) "
        "for a given update. Use buffer_get_sent_updates to find update IDs, "
        "then drill into specific post analytics for detailed engagement data."
    )
    input_model: type[BaseModel] = BufferGetUpdateAnalyticsInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(BufferGetUpdateAnalyticsInput, payload)

        token = settings.BUFFER_ACCESS_TOKEN
        if not token:
            return {
                "error": (
                    "Buffer access token is not configured. "
                    "Set BUFFER_ACCESS_TOKEN in your environment variables."
                )
            }

        params: dict[str, str | int] = {
            "event": p.event,
            "count": p.count,
            "page": p.page,
            "utc": 1 if p.utc else 0,
        }

        async with httpx.AsyncClient(timeout=30) as client:
            try:
                resp = await client.get(
                    f"{_BUFFER_API_BASE}/updates/{p.update_id}/interactions.json",
                    headers=_auth_headers(token),
                    params=params,
                )
            except httpx.RequestError as exc:
                return {"error": f"Network error fetching Buffer update analytics: {exc}"}

        if resp.status_code == 401:
            return {
                "error": (
                    "Buffer authentication failed — "
                    "check that BUFFER_ACCESS_TOKEN is valid and not expired."
                )
            }
        if resp.status_code == 403:
            return {"error": "Buffer access denied — insufficient permissions for this token."}
        if resp.status_code == 404:
            return {
                "error": (
                    f"Buffer update '{p.update_id}' not found. "
                    "Use buffer_get_sent_updates to get valid update IDs."
                )
            }
        if resp.status_code != 200:
            return {"error": f"Buffer API returned HTTP {resp.status_code}: {resp.text[:300]}"}

        body = resp.json()
        interactions: list[dict] = body.get("interactions") or []
        total = body.get("total", len(interactions))

        return {
            "update_id": p.update_id,
            "event": p.event,
            "interactions": interactions,
            "total": total,
            "page": p.page,
            "count_returned": len(interactions),
        }
