from __future__ import annotations

from dataclasses import dataclass
from typing import cast

from pydantic import BaseModel

from app.services.chat_channel_service import list_chat_channels
from app.tools.types import ToolContext


class ChatChannelsListInput(BaseModel):
    """No input fields; lists all configured chat channels for the current user."""


@dataclass(frozen=True)
class ChatChannelsListTool:
    name: str = "chat_channels_list"
    description: str = "List the user's configured chat channels (Telegram, Discord, etc.)."
    input_model: type[BaseModel] = ChatChannelsListInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        _ = cast(ChatChannelsListInput, payload)
        channels = await list_chat_channels(user_id=ctx.user_id)
        items: list[dict[str, object]] = []
        for c in channels:
            webhook_token = getattr(c, "webhookToken", None)
            items.append(
                {
                    "id": c.id,
                    "kind": c.kind,
                    "displayName": c.displayName,
                    "isEnabled": c.isEnabled,
                    "createdAt": c.createdAt.isoformat(),
                    "updatedAt": c.updatedAt.isoformat(),
                    # Expose webhookToken for Telegram so the agent can help the user
                    # understand how the webhook URL is constructed, but never expose
                    # any actual bot tokens or webhook URLs here.
                    "webhookToken": webhook_token,
                }
            )
        return {"channels": items}

