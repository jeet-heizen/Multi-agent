from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

TemplateVisibility = Literal["public", "private"]

def coerce_template_visibility(value: str) -> TemplateVisibility:
    if value == "public":
        return "public"
    if value == "private":
        return "private"
    raise ValueError("Invalid template visibility")


class AgentTemplatePublic(BaseModel):
    id: str
    ownerUserId: str | None
    name: str
    description: str
    systemPrompt: str | None
    defaultEnabledToolNames: list[str]
    defaultEnabledSkillNames: list[str]
    visibility: TemplateVisibility
    createdAt: datetime
    updatedAt: datetime


class AgentTemplateCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=1024)
    systemPrompt: str | None = Field(default=None, max_length=8000)
    defaultEnabledToolNames: list[str] = Field(default_factory=list, max_length=200)
    defaultEnabledSkillNames: list[str] = Field(default_factory=list, max_length=200)
    visibility: TemplateVisibility = "public"


class AgentTemplateUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, min_length=1, max_length=1024)
    systemPrompt: str | None = Field(default=None, max_length=8000)
    defaultEnabledToolNames: list[str] | None = Field(default=None, max_length=200)
    defaultEnabledSkillNames: list[str] | None = Field(default=None, max_length=200)
    visibility: TemplateVisibility | None = None

