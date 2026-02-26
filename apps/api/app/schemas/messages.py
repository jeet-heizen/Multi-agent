from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

MessageRole = Literal["user", "assistant", "tool"]

def coerce_message_role(value: str) -> MessageRole:
    if value == "user":
        return "user"
    if value == "assistant":
        return "assistant"
    if value == "tool":
        return "tool"
    raise ValueError("Invalid message role")


class MessageCreateRequest(BaseModel):
    content: str = Field(min_length=1, max_length=20000)


class MessagePublic(BaseModel):
    id: str
    role: MessageRole
    content: str
    createdAt: datetime

