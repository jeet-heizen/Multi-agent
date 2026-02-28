from __future__ import annotations

from prisma.models import Agent

from app.services.agent_tooling_service import get_agent_tooling
from app.services.skills.skill_proxy_tools import build_skill_proxy_tools
from app.tools.factory import build_tool_registry
from app.tools.registry import ToolRegistry
from app.tools.types import ToolContext


async def build_registry_for_agent(*, agent: Agent, ctx: ToolContext) -> ToolRegistry:
    tooling = await get_agent_tooling(agent)
    base = build_tool_registry(allowed_tool_names=tooling.enabled_tool_names)
    skill_tools = await build_skill_proxy_tools(
        user_id=ctx.user_id,
        enabled_skill_names=tooling.enabled_skill_names,
        ctx=ctx,
        base_registry=base,
    )
    if not skill_tools:
        return base
    return ToolRegistry(tools=[*base.list_tools(), *skill_tools])

