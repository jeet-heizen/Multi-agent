"""Keyless notification sinks — free alternatives to the paid push/email tools.

- ntfy.sh: keyless pub/sub push to phone & desktop. The user just picks a topic
  name and subscribes in the ntfy app. No account, no key.
- Discord / Slack incoming webhooks: the user creates a webhook URL in their
  channel settings and pastes it in. No OAuth, no bot hosting, no key.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

import httpx
from pydantic import BaseModel, Field

from app.tools.builtin.http_tools import _is_blocked_url
from app.tools.types import ToolContext

_TIMEOUT = 15.0


# ---------------------------------------------------------------------------
# ntfy.sh push
# ---------------------------------------------------------------------------
class NtfyPushInput(BaseModel):
    topic: str = Field(min_length=1, max_length=200, description="ntfy topic to publish to (subscribe to it in the ntfy app). Choose a hard-to-guess name.")
    message: str = Field(min_length=1, max_length=4000, description="Notification body text.")
    title: str | None = Field(default=None, max_length=200, description="Optional notification title.")
    priority: int = Field(default=3, ge=1, le=5, description="Priority 1 (min) to 5 (max/urgent).")
    tags: str | None = Field(default=None, max_length=200, description="Optional comma-separated emoji tags, e.g. 'warning,rotating_light'.")
    server: str = Field(default="https://ntfy.sh", max_length=300, description="ntfy server base URL (default public ntfy.sh).")


@dataclass(frozen=True)
class NtfyPushTool:
    name: str = "ntfy_push"
    description: str = (
        "Send a free push notification to your phone/desktop via ntfy.sh — no API key, no account. "
        "Pick a topic name and subscribe to it in the ntfy app; messages published to that topic pop up instantly."
    )
    input_model: type[BaseModel] = NtfyPushInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(NtfyPushInput, payload)
        url = f"{p.server.rstrip('/')}/{p.topic}"
        if _is_blocked_url(url):
            return {"error": "Private or localhost server URLs are not allowed."}
        headers: dict[str, str] = {"Priority": str(p.priority)}
        if p.title:
            headers["Title"] = p.title
        if p.tags:
            headers["Tags"] = p.tags
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
                resp = await client.post(url, content=p.message.encode("utf-8"), headers=headers)
                resp.raise_for_status()
            return {"ok": True, "topic": p.topic, "server": p.server}
        except httpx.HTTPError as e:
            return {"ok": False, "error": f"ntfy push failed: {e}"}


# ---------------------------------------------------------------------------
# Discord incoming webhook
# ---------------------------------------------------------------------------
class DiscordWebhookInput(BaseModel):
    webhook_url: str = Field(min_length=1, max_length=500, description="Discord channel incoming-webhook URL (Channel Settings → Integrations → Webhooks).")
    content: str = Field(min_length=1, max_length=2000, description="Message text to post (Discord limit 2000 chars).")
    username: str | None = Field(default=None, max_length=80, description="Optional override for the webhook display name.")


@dataclass(frozen=True)
class DiscordWebhookTool:
    name: str = "discord_webhook"
    description: str = (
        "Post a message to a Discord channel via an incoming webhook URL. Free, no bot, no OAuth — "
        "the user creates the webhook in the channel's Integrations settings and pastes the URL."
    )
    input_model: type[BaseModel] = DiscordWebhookInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(DiscordWebhookInput, payload)
        if not p.webhook_url.startswith("https://") or "discord" not in p.webhook_url:
            return {"ok": False, "error": "webhook_url must be a valid https Discord webhook URL."}
        body: dict[str, object] = {"content": p.content}
        if p.username:
            body["username"] = p.username
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
                resp = await client.post(p.webhook_url, json=body)
                resp.raise_for_status()
            return {"ok": True}
        except httpx.HTTPError as e:
            return {"ok": False, "error": f"Discord webhook failed: {e}"}


# ---------------------------------------------------------------------------
# Slack incoming webhook
# ---------------------------------------------------------------------------
class SlackWebhookInput(BaseModel):
    webhook_url: str = Field(min_length=1, max_length=500, description="Slack incoming-webhook URL (https://hooks.slack.com/services/...).")
    text: str = Field(min_length=1, max_length=4000, description="Message text to post. Supports Slack mrkdwn.")


@dataclass(frozen=True)
class SlackWebhookTool:
    name: str = "slack_webhook"
    description: str = (
        "Post a message to a Slack channel via an incoming webhook URL. Free, no OAuth app required — "
        "the user creates an incoming webhook and pastes the hooks.slack.com URL."
    )
    input_model: type[BaseModel] = SlackWebhookInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(SlackWebhookInput, payload)
        if not p.webhook_url.startswith("https://hooks.slack.com/"):
            return {"ok": False, "error": "webhook_url must start with https://hooks.slack.com/."}
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
                resp = await client.post(p.webhook_url, json={"text": p.text})
                resp.raise_for_status()
            return {"ok": True}
        except httpx.HTTPError as e:
            return {"ok": False, "error": f"Slack webhook failed: {e}"}
