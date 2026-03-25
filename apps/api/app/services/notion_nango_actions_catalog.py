from __future__ import annotations

from typing import Any

from app.core.settings import settings
from app.services.nango_service import fetch_openai_actions_config
from app.tools.builtin.nango_actions_tools import NangoActionTool

_NOTION_TOOL_TO_ACTION: dict[str, str] = {
    "notion_search": "search",
    "notion_query_database": "query-database",
    "notion_get_page": "retrieve-page",
    "notion_create_page": "create-page",
    "notion_update_page": "update-page",
    "notion_append_blocks": "append-block-children",
    "notion_get_block_children": "retrieve-block-children",
    "notion_create_database": "create-database",
}


async def build_notion_action_tools(
    *, enabled_tool_names: set[str] | None = None
) -> list[NangoActionTool]:
    if not settings.NOTION_NANGO_INTEGRATION_ID:
        return []

    configs = await fetch_openai_actions_config()
    by_action_name: dict[str, dict[str, Any]] = {
        cfg.get("name"): cfg for cfg in configs if isinstance(cfg.get("name"), str)
    }

    tools: list[NangoActionTool] = []
    for tool_name, action_name in _NOTION_TOOL_TO_ACTION.items():
        if enabled_tool_names is not None and tool_name not in enabled_tool_names:
            continue
        cfg = by_action_name.get(action_name) or {}
        desc = (
            cfg.get("description")
            if isinstance(cfg.get("description"), str)
            else f"Nango action: {action_name}"
        )
        params = (
            cfg.get("parameters")
            if isinstance(cfg.get("parameters"), dict)
            else {"type": "object", "properties": {}}
        )
        tools.append(
            NangoActionTool(
                name=tool_name,
                description=desc,
                integration_id=settings.NOTION_NANGO_INTEGRATION_ID,
                action_name=action_name,
                parameters_schema=params,
            )
        )
    return tools
