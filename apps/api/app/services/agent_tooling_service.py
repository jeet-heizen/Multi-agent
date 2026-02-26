from __future__ import annotations

from dataclasses import dataclass

from prisma.models import Agent


@dataclass(frozen=True)
class AgentTooling:
    enabled_tool_names: set[str]
    enabled_skill_names: set[str]


def get_agent_tooling(agent: Agent) -> AgentTooling:
    return AgentTooling(
        enabled_tool_names=set(agent.enabledToolNames or []),
        enabled_skill_names=set(agent.enabledSkillNames or []),
    )

