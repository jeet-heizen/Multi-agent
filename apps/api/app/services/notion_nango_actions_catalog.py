from __future__ import annotations

from typing import Any

from app.core.settings import settings
from app.services.nango_service import fetch_openai_actions_config
from app.tools.builtin.nango_actions_tools import NangoActionTool

_NOTION_TOOL_TO_ACTION: dict[str, str] = {
    "notion_search": "search",
    "notion_query_database": "query-database",
    "notion_get_database": "retrieve-database",
    "notion_get_page": "retrieve-page",
    "notion_create_page": "create-page",
    "notion_update_page": "update-page",
    "notion_append_blocks": "append-block-children",
    "notion_get_block_children": "retrieve-block-children",
    "notion_create_database": "create-database",
}

# Override descriptions for tools where the Nango-provided description is insufficient.
# Each block in 'children' MUST have exactly one valid block type key at the top level.
# Never place a bare 'children' field at the root of a block without specifying its type.
_NOTION_TOOL_DESCRIPTION_OVERRIDES: dict[str, str] = {
    "notion_create_page": (
        "Create a new page (record) in a Notion database or as a child of an existing page. "
        "CRITICAL PROPERTY NAME RULES:\n"
        "1. ALWAYS call notion_get_database first to retrieve the target database schema and see the EXACT property names that exist.\n"
        "2. NEVER guess or assume property names — use only names returned by notion_get_database.\n"
        "3. Property names are case-sensitive and must match exactly (e.g. 'Title' ≠ 'title', 'Source Type' ≠ 'source_type').\n"
        "4. If you cannot call notion_get_database first (e.g. database ID is unknown), use notion_search to find the database, then call notion_get_database.\n\n"
        "CORRECT workflow for database page creation:\n"
        "  Step 1: notion_get_database({\"database_id\": \"<id>\"}) → inspect returned 'properties' keys\n"
        "  Step 2: notion_create_page({\"parent\": {\"database_id\": \"<id>\"}, \"properties\": {<use exact keys from step 1>}})\n\n"
        "WRONG (causes validation error):\n"
        "  notion_create_page with assumed property names like 'Name', 'Source Type', 'Platforms' without verifying schema first"
    ),
    "notion_append_blocks": (
        "Append content blocks to a Notion page. "
        "The 'children' array must contain properly-typed block objects. "
        "CRITICAL BLOCK STRUCTURE RULES:\n"
        "1. Every block object MUST have a top-level 'type' key (e.g. 'heading_1', 'paragraph', 'bulleted_list_item').\n"
        "2. Every block object MUST have a matching key equal to the 'type' value that holds the block content.\n"
        "3. NEVER place a bare 'children' field at the root of a block without also specifying 'type' and the matching content key.\n"
        "4. Nested children (e.g. sub-bullets) go INSIDE the content key object, not at the block root.\n\n"
        "CORRECT block examples:\n"
        '  {"type": "heading_1", "heading_1": {"rich_text": [{"type": "text", "text": {"content": "Title"}}]}}\n'
        '  {"type": "paragraph", "paragraph": {"rich_text": [{"type": "text", "text": {"content": "Body text"}}]}}\n'
        '  {"type": "bulleted_list_item", "bulleted_list_item": {"rich_text": [{"type": "text", "text": {"content": "Item"}}]}}\n'
        '  {"type": "numbered_list_item", "numbered_list_item": {"rich_text": [{"type": "text", "text": {"content": "Item"}}]}}\n\n'
        "WRONG (missing type key — causes validation error):\n"
        '  {"children": [{"type": "bulleted_list_item", ...}]}  ← INVALID: no type on parent block\n\n'
        "Always pass a flat list of fully-typed blocks in 'children'. "
        "Do not wrap blocks in an extra container object."
    ),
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
        # Use hardcoded override when available, then fall back to Nango config description.
        desc = _NOTION_TOOL_DESCRIPTION_OVERRIDES.get(tool_name) or (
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
