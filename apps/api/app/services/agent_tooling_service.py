from __future__ import annotations

from dataclasses import dataclass

from prisma.models import Agent

from app.db.client import prisma


@dataclass(frozen=True)
class AgentTooling:
    enabled_tool_names: set[str]
    enabled_skill_names: set[str]


# Tools that are always available to main agents regardless of stored config.
_MAIN_AGENT_ALWAYS_ON_TOOLS: frozenset[str] = frozenset({"connectors_status", "workflow_list_runs"})


async def get_agent_tooling(agent: Agent) -> AgentTooling:
    # If the agent is linked to a template, always use the template's current
    # default tool/skill configuration so that admin changes are reflected
    # everywhere without needing to touch individual agents.
    if agent.templateId:
        template = await prisma.agenttemplate.find_unique(where={"id": agent.templateId})
        if template:
            return AgentTooling(
                enabled_tool_names=set(template.defaultEnabledToolNames or []),
                enabled_skill_names=set(template.defaultEnabledSkillNames or []),
            )

    # Fallback: standalone agents use their own stored configuration.
    tool_names = set(agent.enabledToolNames or [])

    # Always inject platform tools for main agents so they remain available
    # even when the agent was created before these tools existed.
    if getattr(agent, "kind", None) == "main":
        tool_names |= _MAIN_AGENT_ALWAYS_ON_TOOLS

    return AgentTooling(
        enabled_tool_names=tool_names,
        enabled_skill_names=set(agent.enabledSkillNames or []),
    )

