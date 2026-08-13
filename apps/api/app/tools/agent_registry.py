from __future__ import annotations

from prisma.models import Agent

from app.services.agent_tooling_service import get_agent_tooling
from app.services.notion_nango_actions_catalog import build_notion_action_tools
from app.services.slack_nango_actions_catalog import build_slack_action_tools
from app.services.skills.skill_proxy_tools import build_skill_proxy_tools
from app.services.user_tool_service import get_user_tools_by_names
from app.tools.dynamic import UserToolScriptTool, UserToolWebhookTool
from app.tools.factory import build_tool_registry
from app.tools.registry import ToolRegistry
from app.tools.types import ToolContext


async def build_registry_for_agent(*, agent: Agent, ctx: ToolContext) -> ToolRegistry:
    tooling = await get_agent_tooling(agent)
    base = build_tool_registry(allowed_tool_names=tooling.enabled_tool_names)
    base_tools = list(base.list_tools())

    # Add user-defined custom tools (webhook, and later script) whose names are enabled
    custom_records = await get_user_tools_by_names(
        user_id=agent.userId,
        names=tooling.enabled_tool_names,
    )
    custom_tool_instances: list = []
    for t in custom_records:
        if t.implementationType == "webhook" and t.webhookUrl:
            custom_tool_instances.append(
                UserToolWebhookTool(
                    name=t.name,
                    description=t.description,
                    webhook_url=t.webhookUrl,
                    webhook_method=t.webhookMethod or "POST",
                    webhook_headers=t.webhookHeaders if t.webhookHeaders is not None else None,
                    parameters_schema=t.parametersSchema or {},
                )
            )
        elif t.implementationType == "script" and t.scriptBody:
            custom_tool_instances.append(
                UserToolScriptTool(
                    name=t.name,
                    description=t.description,
                    script_body=t.scriptBody,
                    script_language=t.scriptLanguage or "python3",
                    parameters_schema=t.parametersSchema or {},
                )
            )

    nango_tools = await build_notion_action_tools(
        enabled_tool_names=set(tooling.enabled_tool_names)
    )
    slack_tools = await build_slack_action_tools(
        enabled_tool_names=set(tooling.enabled_tool_names)
    )

    combined_tools = base_tools + custom_tool_instances + nango_tools + slack_tools
    combined_registry = ToolRegistry(tools=combined_tools)

    skill_tools = await build_skill_proxy_tools(
        user_id=ctx.user_id,
        enabled_skill_names=tooling.enabled_skill_names,
        ctx=ctx,
        base_registry=combined_registry,
    )
    if not skill_tools:
        return combined_registry
    return ToolRegistry(tools=[*combined_tools, *skill_tools])

