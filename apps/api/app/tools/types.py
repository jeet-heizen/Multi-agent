from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from pydantic import BaseModel


@dataclass(frozen=True)
class ToolContext:
    user_id: str
    agent_id: str | None
    conversation_id: str | None


class Tool(Protocol):
    name: str
    description: str
    input_model: type[BaseModel]

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        ...

