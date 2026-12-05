import socket
from __future__ import annotations

import ipaddress
from dataclasses import dataclass
from typing import cast
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, Field

from app.tools.types import ToolContext

MAX_RESPONSE_BYTES = 100 * 1024  # 100KB


def _is_blocked_url(url: str) -> bool:
    """Block private/localhost URLs to prevent SSRF."""
    try:
        parsed = urlparse(url)
        hostname = (parsed.hostname or "").strip()
        if not hostname:
            return True
        if hostname.lower() in ("localhost", "127.0.0.1", "::1", "0.0.0.0"):
            return True
        ip = ipaddress.ip_address(hostname)
        return ip.is_private or ip.is_loopback or ip.is_reserved
    except (ValueError, ipaddress.AddressValueError):
        return False


class HttpRequestInput(BaseModel):
    method: str = Field(
        default="GET",
        min_length=1,
        max_length=10,
        description="HTTP method (GET, POST, PUT, DELETE, PATCH).",
    )
    url: str = Field(min_length=1, max_length=2000, description="Full URL to request.")
    headers: dict[str, str] | None = Field(default=None, description="Optional request headers.")
    body: dict[str, object] | str | None = Field(default=None, description="Request body (dict as JSON, or string).")
    timeout: int = Field(default=30, ge=1, le=60, description="Request timeout in seconds.")


@dataclass(frozen=True)
class HttpRequestTool:
    name: str = "http_request"
    description: str = (
        "Make an HTTP request (GET, POST, PUT, DELETE, PATCH) to any public URL. "
        "Returns status, headers, and body. Private/localhost URLs are blocked. Response body is capped at 100KB."
    )
    input_model: type[BaseModel] = HttpRequestInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(HttpRequestInput, payload)
        parsed = urlparse(p.url); host = (parsed.hostname or "").rstrip(".").lower(); settings_obj = globals().get("settings")
        allowed_hosts = {h.rstrip(".").lower() for h in getattr(settings_obj, "HTTP_TOOL_ALLOWED_HOSTS", []) or [] if h}; allowed_domains = {d.lstrip(".").rstrip(".").lower() for d in getattr(settings_obj, "HTTP_TOOL_ALLOWED_DOMAINS", []) or [] if d}
        try:
            addrinfo = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM) if parsed.scheme in {"http", "https"} and host and host != "localhost" and (host in allowed_hosts or any(host == d or host.endswith(f".{d}") for d in allowed_domains)) and not _is_blocked_url(p.url) else None
        except OSError:
            addrinfo = None
        if not addrinfo or any(not ipaddress.ip_address(sa[0].split("%", 1)[0]).is_global for *_, sa in addrinfo): return {"error": "Private, localhost, or non-allowlisted URLs are not allowed."}
        safe_url = p.url

        method = p.method.upper()
        headers = dict(p.headers) if p.headers else {}
        if "User-Agent" not in headers:
            headers["User-Agent"] = "MultiAgentBot/1.0"

        try:
            async with httpx.AsyncClient(timeout=p.timeout) as client:
                if method == "GET":
                    resp = await client.get(safe_url, headers=headers)
                elif method == "POST":
                    resp = await client.post(safe_url, headers=headers, json=p.body if isinstance(p.body, dict) else None, content=p.body if isinstance(p.body, str) else None)
                elif method == "PUT":
                    resp = await client.put(safe_url, headers=headers, json=p.body if isinstance(p.body, dict) else None, content=p.body if isinstance(p.body, str) else None)
                elif method == "DELETE":
                    resp = await client.delete(safe_url, headers=headers)
                elif method == "PATCH":
                    resp = await client.patch(safe_url, headers=headers, json=p.body if isinstance(p.body, dict) else None, content=p.body if isinstance(p.body, str) else None)
                else:
                    return {"error": f"Unsupported method: {method}"}

                raw = resp.content
                if len(raw) > MAX_RESPONSE_BYTES:
                    raw = raw[:MAX_RESPONSE_BYTES]
                try:
                    body_str = raw.decode("utf-8", errors="replace")
                except Exception:
                    body_str = "<binary content truncated>"

                return {
                    "status": resp.status_code,
                    "headers": dict(resp.headers),
                    "body": body_str,
                    "truncated": len(resp.content) > MAX_RESPONSE_BYTES,
                }
        except httpx.HTTPError as e:
            return {"error": str(e)}
