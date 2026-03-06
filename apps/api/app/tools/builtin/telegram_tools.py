from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import cast

from pydantic import BaseModel, Field
from telegram import Bot

from app.services.chat_channel_service import ChatChannelError, get_telegram_credentials
from app.tools.types import ToolContext
from app.utils.telegram_format import md_to_telegram_html, chunk_message

logger = logging.getLogger(__name__)


class TelegramSendMessageInput(BaseModel):
    channel_id: str = Field(
        min_length=1,
        max_length=200,
        description="ChatChannel id for the Telegram channel to use.",
    )
    text: str = Field(
        min_length=1,
        max_length=100_000,
        description=(
            "Message text to send (Markdown supported). "
            "Long messages are automatically split into multiple Telegram messages."
        ),
    )


@dataclass(frozen=True)
class TelegramSendMessageTool:
    name: str = "telegram_send_message"
    description: str = (
        "Send a message to a configured Telegram chat channel. "
        "Supports Markdown formatting (bold, italic, code, links, etc.). "
        "Long messages are automatically chunked to fit Telegram's 4096-char limit. "
        "The channel_id must refer to a ChatChannel of kind 'telegram'."
    )
    input_model: type[BaseModel] = TelegramSendMessageInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(TelegramSendMessageInput, payload)
        try:
            bot_token, chat_id = await get_telegram_credentials(
                user_id=ctx.user_id, channel_id=p.channel_id
            )
        except ChatChannelError as exc:
            return {"sent": False, "error": str(exc)}

        bot = Bot(token=bot_token)

        # Convert markdown to Telegram HTML and chunk
        formatted = _md_to_telegram_html(p.text)
        chunks = _chunk_message(formatted)

        sent_count = 0
        errors: list[str] = []
        for chunk in chunks:
            try:
                await bot.send_message(
                    chat_id=chat_id,
                    text=chunk,
                    parse_mode="HTML",
                )
                sent_count += 1
            except Exception:
                # Fallback: send as plain text if HTML parsing fails
                logger.warning("Telegram HTML parse failed for tool, falling back to plain text")
                try:
                    plain_chunks = _chunk_message(p.text)
                    for pc in plain_chunks:
                        await bot.send_message(chat_id=chat_id, text=pc)
                        sent_count += 1
                except Exception as fallback_exc:
                    errors.append(str(fallback_exc))
                break

        if errors and sent_count == 0:
            return {"sent": False, "error": errors[0], "channelId": p.channel_id}

        return {
            "sent": True,
            "channelId": p.channel_id,
            "messagesSent": sent_count,
            "totalChunks": len(chunks),
        }
