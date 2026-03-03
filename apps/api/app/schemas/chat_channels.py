from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class ChatChannelPublic(BaseModel):
    id: str
    kind: str
    displayName: str
    isEnabled: bool
    createdAt: datetime
    updatedAt: datetime
    # For Telegram channels, this is the per-channel webhook token that should
    # be appended to the backend API base URL for configuring the bot webhook.
    webhookToken: str | None = None


class ChatChannelCreateRequest(BaseModel):
    kind: Literal["telegram", "discord"]
    displayName: str = Field(min_length=1, max_length=100)
    isEnabled: bool = True

    # Telegram-specific credentials
    telegramBotToken: str | None = Field(
        default=None,
        min_length=1,
        max_length=512,
        description="Bot token for your Telegram bot (required for Telegram channels).",
    )
    # Optional default chat id; if omitted, workflows/tools must supply chat_id explicitly.
    telegramChatId: str | None = Field(
        default=None,
        max_length=512,
        description="Optional default Telegram chat or channel id.",
    )

    # Discord-specific credentials (outbound notifications via webhook)
    discordWebhookUrl: str | None = Field(default=None, min_length=1, max_length=2000)


class ChatChannelUpdateRequest(BaseModel):
    displayName: str | None = Field(default=None, min_length=1, max_length=100)
    isEnabled: bool | None = None

    telegramBotToken: str | None = Field(default=None, min_length=1, max_length=512)
    telegramChatId: str | None = Field(
        default=None,
        max_length=512,
        description="Optional default Telegram chat or channel id.",
    )

    discordWebhookUrl: str | None = Field(default=None, min_length=1, max_length=2000)

