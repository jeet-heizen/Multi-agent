from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from app.tools.dynamic.user_tool_script import UserToolScriptTool
    from app.tools.dynamic.user_tool_webhook import UserToolInput, UserToolWebhookTool


def __getattr__(name: str):  # pragma: no cover
    # Avoid importing optional heavy dependencies (e.g. docker) at module import time.
    if name in ("UserToolInput", "UserToolWebhookTool"):
        from app.tools.dynamic.user_tool_webhook import UserToolInput, UserToolWebhookTool

        return {"UserToolInput": UserToolInput, "UserToolWebhookTool": UserToolWebhookTool}[name]
    if name == "UserToolScriptTool":
        from app.tools.dynamic.user_tool_script import UserToolScriptTool

        return UserToolScriptTool
    raise AttributeError(name)


__all__ = ["UserToolInput", "UserToolWebhookTool", "UserToolScriptTool"]
