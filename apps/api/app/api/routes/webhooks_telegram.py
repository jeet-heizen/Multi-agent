from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Request, status

from app.db.client import prisma
from app.services.chat_router import ChatRouterError, route_incoming_message

logger = logging.getLogger(__name__)

router = APIRouter()

# In-memory set of recently-seen Telegram update_ids to prevent duplicate
# processing when Telegram retries a webhook delivery.  This is bounded to
# the last N entries to avoid unbounded memory growth.
_MAX_SEEN = 2000
_seen_update_ids: set[int] = set()
_seen_order: list[int] = []


def _mark_seen(update_id: int) -> bool:
    """Return True if this update_id was already seen (duplicate)."""
    if update_id in _seen_update_ids:
        return True
    _seen_update_ids.add(update_id)
    _seen_order.append(update_id)
    # Evict oldest entries when we exceed the cap.
    while len(_seen_order) > _MAX_SEEN:
        old = _seen_order.pop(0)
        _seen_update_ids.discard(old)
    return False


async def _find_channel_by_webhook_token(token: str):
    channel = await prisma.chatchannel.find_first(
        where={"kind": "telegram", "webhookToken": token}
    )
    return channel


async def _process_message(
    user_id: str, channel_id: str, chat_id: str, text: str
) -> None:
    """Background task that routes the message through the agent pipeline."""
    try:
        await route_incoming_message(
            user_id=user_id,
            source="telegram",
            channel_id=channel_id,
            text=text,
            external_chat_id=chat_id,
        )
    except ChatRouterError:
        logger.exception("Failed to route Telegram message")
    except Exception:
        logger.exception("Unexpected error processing Telegram message")


@router.post("/{token}")
async def telegram_webhook(token: str, request: Request) -> dict[str, Any]:
    """Inbound Telegram webhook endpoint.

    The token path segment is a secret per ChatChannel used to route messages.
    We return 200 OK immediately and process the message in the background so
    that Telegram does not retry the webhook due to a slow response.
    """
    channel = await _find_channel_by_webhook_token(token)
    if channel is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Channel not found")

    payload = await request.json()

    # --- Deduplicate by Telegram update_id ---
    update_id = payload.get("update_id")
    if update_id is not None and _mark_seen(update_id):
        logger.info("Duplicate Telegram update_id=%s, ignoring", update_id)
        return {"status": "duplicate"}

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

    # Fire-and-forget: run the agent pipeline in the background so we can
    # return 200 OK to Telegram immediately and avoid retries.
    asyncio.create_task(
        _process_message(
            user_id=channel.userId,
            channel_id=channel.id,
            chat_id=chat_id,
            text=text,
        )
    )

    return {"status": "ok"}
