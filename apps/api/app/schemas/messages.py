from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

MessageRole = Literal["user", "assistant", "tool"]

def coerce_message_role(value: str) -> MessageRole:
    if value == "user":
        return "user"
    if value == "assistant":
        return "assistant"
    if value == "tool":
        return "tool"
    raise ValueError("Invalid message role")


def parse_metadata(raw: Any) -> dict[str, Any] | None:
    """Safely extract metadata dict from Prisma Json field."""
    if raw is None:
        return None
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else None
        except (json.JSONDecodeError, TypeError):
            return None
    return None


class MentionItem(BaseModel):
    type: Literal["page", "workflow", "agent"]
    id: str
    name: str


class AttachmentItem(BaseModel):
    id: str
    filename: str
    mimeType: str
    size: int


class MessageCreateRequest(BaseModel):
    content: str = Field(min_length=0, max_length=20000)
    mentions: list[MentionItem] = Field(default_factory=list)
    attachments: list[AttachmentItem] = Field(default_factory=list, max_length=5)

    @model_validator(mode="after")
    def require_content_or_attachments(self) -> "MessageCreateRequest":
        if not self.content.strip() and not self.attachments:
            raise ValueError("Message must have text content or at least one attachment")
        return self


class MessagePublic(BaseModel):
    id: str
    role: MessageRole
    content: str
    metadata: dict[str, Any] | None = None
    attachments: list[AttachmentItem] = Field(default_factory=list)
    createdAt: datetime

