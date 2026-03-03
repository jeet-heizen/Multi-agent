from __future__ import annotations

from dataclasses import dataclass
from typing import cast

from pydantic import BaseModel, Field
from telegram import Bot

from app.services.chat_channel_service import ChatChannelError, get_telegram_credentials
from app.tools.types import ToolContext


class TelegramSendMessageInput(BaseModel):
    channel_id: str = Field(
        min_length=1,
        max_length=200,
        description="ChatChannel id for the Telegram channel to use.",
    )
    text: str = Field(
        min_length=1,
        max_length=4000,
        description="Message text to send to the Telegram chat.",
    )


@dataclass(frozen=True)
class TelegramSendMessageTool:
    name: str = "telegram_send_message"
    description: str = (
        "Send a message to a configured Telegram chat channel. "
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
        try:
            await bot.send_message(chat_id=chat_id, text=p.text)
        except Exception as exc:  # pragma: no cover - network errors
            return {"sent": False, "error": str(exc)}

        return {"sent": True, "channelId": p.channel_id}

