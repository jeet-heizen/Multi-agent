from __future__ import annotations

import json
from typing import Any

from prisma.models import Message

from app.db.client import prisma
from app.schemas.messages import AttachmentItem
from app.services.conversation_service import get_conversation


class MessageError(Exception):
    pass


def extract_attachments(message: Message) -> list[dict[str, Any]]:
    """Pull attachments list from a message's metadata JSON."""
    raw = message.metadata
    if raw is None:
        return []
    meta = raw if isinstance(raw, dict) else {}
    if isinstance(raw, str):
        try:
            meta = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return []
    return meta.get("attachments", [])


async def list_messages(*, user_id: str, conversation_id: str) -> list[Message]:
    conversation = await get_conversation(user_id=user_id, conversation_id=conversation_id)
    if conversation is None:
        raise MessageError("Conversation not found")
    return await prisma.message.find_many(
        where={"conversationId": conversation_id},
        order={"createdAt": "asc"},
    )


async def add_user_message(
    *,
    user_id: str,
    conversation_id: str,
    content: str,
    attachments: list[AttachmentItem] | None = None,
) -> Message:
    conversation = await get_conversation(user_id=user_id, conversation_id=conversation_id)
    if conversation is None:
        raise MessageError("Conversation not found")

    metadata: dict[str, Any] | None = None
    if attachments:
        metadata = {"attachments": [a.model_dump() for a in attachments]}

    msg = await prisma.message.create(
        data={
            "conversationId": conversation_id,
            "role": "user",
            "content": content,
            "metadata": json.dumps(metadata) if metadata else None,
        }
    )
    return msg

