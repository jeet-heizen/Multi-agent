from __future__ import annotations

from dataclasses import dataclass
from typing import Literal
from typing import cast

from pydantic import BaseModel, Field, model_validator

from app.services.agent_service import AgentError, create_agent, list_agents, update_agent
from app.tools.types import ToolContext


class AgentsListInput(BaseModel):
    pass


class AgentsCreateInput(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    kind: Literal["sub", "main"] = "sub"
    systemPrompt: str | None = Field(default=None, max_length=8000)
    argsRaw: str | None = Field(default=None, max_length=2000)
    description: str | None = Field(
        default=None,
        max_length=200,
        description="A short one-line description of the agent's role.",
    )

    @model_validator(mode="after")
    def validate_one_of(self):
        if self.argsRaw and self.name:
            return self
        if self.argsRaw and not self.name:
            return self
        if self.name and not self.argsRaw:
            return self
        raise ValueError("Provide either name or argsRaw")


class AgentsUpdateInput(BaseModel):
    agentId: str = Field(min_length=1)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    systemPrompt: str | None = Field(default=None, max_length=8000)
    description: str | None = Field(
        default=None,
        max_length=200,
        description="A short one-line description of the agent's role.",
    )


@dataclass(frozen=True)
class AgentsListTool:
    name: str = "agents_list"
    description: str = "List agents for the current user."
    input_model: type[BaseModel] = AgentsListInput

    async def run(self, ctx: ToolContext, _: BaseModel) -> dict[str, object]:
        agents = await list_agents(user_id=ctx.user_id)
        return {
            "agents": [
                {
                    "id": a.id,
                    "name": a.name,
                    "kind": a.kind,
                    "systemPrompt": a.systemPrompt,
                }
                for a in agents
            ]
        }


@dataclass(frozen=True)
class AgentsCreateTool:
    name: str = "agents_create"
    description: str = "Create a new agent (typically a sub-agent) for the current user."
    input_model: type[BaseModel] = AgentsCreateInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(AgentsCreateInput, payload)

        name = p.name
        if name is None and p.argsRaw is not None:
            name = p.argsRaw.strip()[:120] or "Sub agent"
        if name is None:
            name = "Sub agent"

        try:
            agent = await create_agent(
                user_id=ctx.user_id,
                name=name,
                kind=p.kind,
                system_prompt=p.systemPrompt,
                description=p.description,
            )
        except AgentError as exc:
            return {"error": str(exc)}

        return {"agent": {"id": agent.id, "name": agent.name, "kind": agent.kind}}


@dataclass(frozen=True)
class AgentsUpdateTool:
    name: str = "agents_update"
    description: str = "Update an existing agent's name/system prompt."
    input_model: type[BaseModel] = AgentsUpdateInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(AgentsUpdateInput, payload)

        try:
            agent = await update_agent(
                user_id=ctx.user_id,
                agent_id=p.agentId,
                name=p.name,
                system_prompt=p.systemPrompt,
                description=p.description,
            )
        except AgentError as exc:
            return {"error": str(exc)}

        return {"agent": {"id": agent.id, "name": agent.name, "kind": agent.kind}}

