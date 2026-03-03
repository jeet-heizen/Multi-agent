from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Request, status

from app.db.client import prisma
from app.services.chat_router import ChatRouterError, route_incoming_message

logger = logging.getLogger(__name__)

router = APIRouter()


async def _find_channel_by_webhook_token(token: str):
    channel = await prisma.chatchannel.find_first(
        where={"kind": "telegram", "webhookToken": token}
    )
    return channel


@router.post("/{token}")
async def telegram_webhook(token: str, request: Request) -> dict[str, Any]:
    """Inbound Telegram webhook endpoint.

    The token path segment is a secret per ChatChannel used to route messages.
    """
    channel = await _find_channel_by_webhook_token(token)
    if channel is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Channel not found")

    payload = await request.json()
    try:
        message = payload.get("message") or payload.get("edited_message") or {}
        chat = message.get("chat") or {}
        chat_id = str(chat.get("id", ""))
        text = message.get("text", "")
    except Exception:
        logger.exception("Failed to parse Telegram webhook payload")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid payload")

    logger.info(
        "Telegram webhook received: channel_id=%s chat_id=%s text=%r",
        channel.id,
        chat_id,
        text,
    )

    if not text or not chat_id:
        # Nothing to do; ignore silently to avoid Telegram retries on empty updates.
        return {"status": "ignored"}

    try:
        reply = await route_incoming_message(
            user_id=channel.userId,
            source="telegram",
            channel_id=channel.id,
            text=text,
            external_chat_id=chat_id,
        )
    except ChatRouterError as exc:
        logger.exception("Failed to route Telegram message: %s", exc)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Router failure")

    # The actual sending of the reply back to Telegram is handled via the
    # telegram_send_message tool when the agent chooses to respond on that
    # channel. Here we just acknowledge the webhook.
    return {"status": "ok", "routed": bool(reply)}

