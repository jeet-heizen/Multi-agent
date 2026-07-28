import os
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import cast

import httpx
from pydantic import BaseModel, Field

from app.services.chat_channel_service import get_channel_secret_value
from app.services.secrets_service import get_secret
from app.tools.types import ToolContext


class NotificationSendInput(BaseModel):
    channel: str = Field(
        pattern="^(slack|discord|webhook)$",
        description="Target: slack, discord, or webhook.",
    )
    message: str = Field(min_length=1, max_length=4000, description="Message text to send.")
    webhookUrl: str | None = Field(
        default=None,
        max_length=2000,
        description="Override webhook URL (else from secrets or chat channel).",
    )
    channelId: str | None = Field(
        default=None,
        max_length=200,
        description="Optional ChatChannel id to send through (for Discord or generic webhooks).",
    )


def _slack_payload(message: str) -> dict[str, object]:
    return {"text": message}


def _discord_payload(message: str) -> dict[str, object]:
    return {"content": message[:2000]}


@dataclass(frozen=True)
class NotificationSendTool:
    name: str = "notification_send"
    description: str = (
        "Send a notification to Slack, Discord, or a custom webhook. "
        "For slack/discord use secrets SLACK_WEBHOOK_URL or DISCORD_WEBHOOK_URL, or pass webhookUrl."
    )
    input_model: type[BaseModel] = NotificationSendInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(NotificationSendInput, payload)
        url = p.webhookUrl

        # Prefer explicitly provided channelId from ChatChannel configuration for discord/webhook.
        if not url and p.channelId and p.channel in {"discord", "webhook"}:
            url = await get_channel_secret_value(
                user_id=ctx.user_id, channel_id=p.channelId, key="discordWebhookUrl"
            )

        if not url and p.channel == "slack":
            url = await get_secret(user_id=ctx.user_id, key="SLACK_WEBHOOK_URL")
        if not url and p.channel == "discord":
            url = await get_secret(user_id=ctx.user_id, key="DISCORD_WEBHOOK_URL")
        if not url:
            return {"sent": False, "error": f"Missing webhook URL for {p.channel}. Set secret or pass webhookUrl.", "channel": p.channel}

        if p.channel == "slack":
            body = _slack_payload(p.message)
        elif p.channel == "discord":
            body = _discord_payload(p.message)
        else:
            body = {"text": p.message}

        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.post(url, json=body)
                resp.raise_for_status()
        except httpx.HTTPError as e:
            if os.environ.get("NOTIFICATION_TOOL_DEBUG", "").lower() == "true":
                return {"sent": False, "error": f"{type(e).__name__}: {e}", "channel": p.channel}
            return {"sent": False, "error": "Failed to send notification.", "channel": p.channel}
        return {"sent": True, "channel": p.channel}
