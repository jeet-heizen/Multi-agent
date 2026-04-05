from __future__ import annotations

from typing import Any

from app.core.settings import settings
from app.services.nango_service import fetch_openai_actions_config
from app.tools.builtin.nango_actions_tools import NangoActionTool


async def build_slack_action_tools(
    *, enabled_tool_names: set[str] | None = None
) -> list[NangoActionTool]:
    if not settings.SLACK_NANGO_INTEGRATION_ID:
        return []

    configs = await fetch_openai_actions_config()
    tools: list[NangoActionTool] = []

    for cfg in configs:
        if not isinstance(cfg, dict):
            continue
        action_name = cfg.get("name")
        if not isinstance(action_name, str):
            continue

        tool_name = f"slack_{action_name}"
        if enabled_tool_names is not None and tool_name not in enabled_tool_names:
            continue

        desc = (
            cfg.get("description")
            if isinstance(cfg.get("description"), str)
            else f"Nango Slack action: {action_name}"
        )
        params: dict[str, Any] = (
            cfg.get("parameters")
            if isinstance(cfg.get("parameters"), dict)
            else {"type": "object", "properties": {}}
        )
        tools.append(
            NangoActionTool(
                name=tool_name,
                description=desc,
                integration_id=settings.SLACK_NANGO_INTEGRATION_ID,
                action_name=action_name,
                parameters_schema=params,
            )
        )

    return tools
