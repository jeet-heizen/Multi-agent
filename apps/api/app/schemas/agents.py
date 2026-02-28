from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

AgentKind = Literal["main", "sub"]

def coerce_agent_kind(value: str) -> AgentKind:
    if value == "main":
        return "main"
    if value == "sub":
        return "sub"
    raise ValueError("Invalid agent kind")


class AgentCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: AgentKind = "sub"
    systemPrompt: str | None = Field(default=None, max_length=8000)
    description: str | None = Field(
        default=None,
        max_length=200,
        description="A short one-line description of the agent's role.",
    )


class AgentUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    systemPrompt: str | None = Field(default=None, max_length=8000)
    enabledToolNames: list[str] | None = None
    enabledSkillNames: list[str] | None = None
    description: str | None = Field(
        default=None,
        max_length=200,
        description="A short one-line description of the agent's role.",
    )


class AgentPublic(BaseModel):
    id: str
    templateId: str | None = None
    name: str
    kind: AgentKind
    systemPrompt: str | None
    description: str | None
    enabledToolNames: list[str]
    enabledSkillNames: list[str]
    createdAt: datetime
    updatedAt: datetime

