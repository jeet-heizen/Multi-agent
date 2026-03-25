from __future__ import annotations

from typing import Any

import httpx

from app.core.settings import settings


def extract_openai_tools(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract OpenAI-function-style tool definitions from Nango /scripts/config?format=openai.

    Nango's docs show a `{"data": [{name, description, parameters}, ...]}` shape.
    We also tolerate wrapper shapes in case the API evolves or returns per-integration groupings.
    """

    data = payload.get("data")
    if not isinstance(data, list):
        return []

    tools: list[dict[str, Any]] = []

    for item in data:
        if not isinstance(item, dict):
            continue

        # Common (documented) shape: { name, description, parameters }
        if isinstance(item.get("name"), str) and isinstance(item.get("parameters"), dict):
            tools.append(item)
            continue

        # Tolerate grouped shapes: { providerConfigKey, actions: [...] }
        actions = item.get("actions")
        if isinstance(actions, list):
            for a in actions:
                if not isinstance(a, dict):
                    continue
                if isinstance(a.get("name"), str) and isinstance(a.get("parameters"), dict):
                    tools.append(a)

    return tools


_SCRIPTS_CONFIG_CACHE: dict[str, Any] = {"fetchedAt": 0.0, "tools": []}


async def fetch_openai_actions_config(*, cache_ttl_seconds: int = 300) -> list[dict[str, Any]]:
    """Fetch Nango action configs in OpenAI tool format.

    Uses a small in-memory cache to avoid hitting Nango on every request.
    """

    import time

    now = time.monotonic()
    cached_at = float(_SCRIPTS_CONFIG_CACHE.get("fetchedAt") or 0.0)
    cached_tools = _SCRIPTS_CONFIG_CACHE.get("tools")
    if isinstance(cached_tools, list) and (now - cached_at) < cache_ttl_seconds:
        return cached_tools

    nango_base = (settings.NANGO_API_BASE_URL or "https://api.nango.dev").rstrip("/")
    if not settings.NANGO_SECRET_KEY:
        return []

    url = f"{nango_base}/scripts/config"
    headers = {"Authorization": f"Bearer {settings.NANGO_SECRET_KEY}"}
    params = {"format": "openai"}

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.get(url, headers=headers, params=params)
        data = resp.json()
        if resp.status_code >= 400:
            return []
        if not isinstance(data, dict):
            return []

    tools = extract_openai_tools(data)
    _SCRIPTS_CONFIG_CACHE["fetchedAt"] = now
    _SCRIPTS_CONFIG_CACHE["tools"] = tools
    return tools


async def trigger_action(
    *,
    integration_id: str,
    connection_id: str,
    action_name: str,
    input: dict[str, Any] | None,
) -> dict[str, Any]:
    """Trigger a Nango Action synchronously for a given connection."""

    nango_base = (getattr(settings, "NANGO_API_BASE_URL", None) or "https://api.nango.dev").rstrip(
        "/"
    )
    secret = getattr(settings, "NANGO_SECRET_KEY", None)
    if not secret:
        raise RuntimeError("NANGO_SECRET_KEY must be set")

    url = f"{nango_base}/action/trigger"
    headers = {
        "Authorization": f"Bearer {secret}",
        "Connection-Id": connection_id,
        "Provider-Config-Key": integration_id,
    }
    body: dict[str, Any] = {"action_name": action_name}
    if input is not None:
        body["input"] = input

    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.post(url, json=body, headers=headers)
        data = resp.json()
        if resp.status_code >= 400:
            raise RuntimeError(f"Nango action trigger failed ({resp.status_code}): {data}")
        if not isinstance(data, dict):
            raise RuntimeError("Invalid Nango action response")
        return data


async def create_connect_session(*, tags: dict[str, str], allowed_integrations: list[str]) -> str:
    """Create a short-lived Nango Connect session token."""

    nango_base = (settings.NANGO_API_BASE_URL or "https://api.nango.dev").rstrip("/")
    if not settings.NANGO_SECRET_KEY:
        raise RuntimeError("NANGO_SECRET_KEY must be set")

    url = f"{nango_base}/connect/sessions"
    headers = {"Authorization": f"Bearer {settings.NANGO_SECRET_KEY}"}
    body: dict[str, Any] = {
        "tags": tags,
        "allowed_integrations": allowed_integrations,
    }

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(url, json=body, headers=headers)
        data = resp.json()
        if resp.status_code >= 400:
            raise RuntimeError(f"Nango connect session failed ({resp.status_code}): {data}")

    token = data.get("data", {}).get("token") if isinstance(data, dict) else None
    if not isinstance(token, str) or not token:
        raise RuntimeError("Invalid Nango connect session response")
    return token


async def create_reconnect_session(*, connection_id: str, integration_id: str) -> str:
    """Create a Nango reconnect session token for an existing connection."""

    nango_base = (settings.NANGO_API_BASE_URL or "https://api.nango.dev").rstrip("/")
    if not settings.NANGO_SECRET_KEY:
        raise RuntimeError("NANGO_SECRET_KEY must be set")

    url = f"{nango_base}/connect/sessions/reconnect"
    headers = {"Authorization": f"Bearer {settings.NANGO_SECRET_KEY}"}
    body: dict[str, Any] = {
        "connection_id": connection_id,
        "integration_id": integration_id,
    }

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(url, json=body, headers=headers)
        data = resp.json()
        if resp.status_code >= 400:
            raise RuntimeError(f"Nango reconnect session failed ({resp.status_code}): {data}")

    token = data.get("data", {}).get("token") if isinstance(data, dict) else None
    if not isinstance(token, str) or not token:
        raise RuntimeError("Invalid Nango reconnect session response")
    return token
