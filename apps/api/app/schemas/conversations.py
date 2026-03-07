from datetime import datetime

from pydantic import BaseModel, Field


class ConversationCreateRequest(BaseModel):
    agentId: str = Field(min_length=1)
    title: str | None = Field(default=None, max_length=200)
    channel: str = Field(default="web", pattern=r"^(web|telegram|discord|cron|workflow)$")


class ConversationUpdateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class ConversationPublic(BaseModel):
    id: str
    agentId: str
    title: str | None
    channel: str
    createdAt: datetime
    updatedAt: datetime

