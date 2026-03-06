from __future__ import annotations

from dataclasses import dataclass
from typing import cast

from pydantic import BaseModel, Field

from app.tools.types import ToolContext


class InAppNotificationInput(BaseModel):
    title: str = Field(min_length=1, max_length=200, description="Short notification title.")
    body: str | None = Field(
        default=None,
        max_length=1000,
        description="Optional longer description.",
    )
    link_url: str | None = Field(
        default=None,
        max_length=500,
        description="Optional in-app link (e.g. '/cron', '/chat?id=abc').",
    )


@dataclass(frozen=True)
class InAppNotificationTool:
    name: str = "in_app_notification"
    description: str = (
        "Send an in-app notification to the user. "
        "The notification appears in the Notifications page inside the app. "
        "Use this to alert the user about important results, completed tasks, or anything noteworthy."
    )
    input_model: type[BaseModel] = InAppNotificationInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(InAppNotificationInput, payload)

        from app.services.notification_service import create_notification

        notif = await create_notification(
            user_id=ctx.user_id,
            type="agent",
            title=p.title,
            body=p.body,
            link_url=p.link_url,
            meta={"agentId": ctx.agent_id} if ctx.agent_id else None,
        )
        return {"sent": True, "notificationId": notif.id}
