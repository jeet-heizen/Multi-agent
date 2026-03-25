from __future__ import annotations

from dataclasses import dataclass
from typing import cast

import anyio
from pydantic import BaseModel, Field

from app.services.memory_service import add_memory, delete_memory, search_memory, sync_memory_to_user_md
from app.tools.types import ToolContext


class MemoryAddInput(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    agentId: str | None = Field(default=None, min_length=1)
    conversationId: str | None = Field(default=None, min_length=1)


class MemorySearchInput(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    topK: int = Field(default=8, ge=1, le=50)


class MemoryDeleteInput(BaseModel):
    memoryId: str = Field(min_length=1, max_length=200)


@dataclass(frozen=True)
class MemoryAddTool:
    name: str = "memory_add"
    description: str = "Add a memory for the current user."
    input_model: type[BaseModel] = MemoryAddInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(MemoryAddInput, payload)
        metadata: dict[str, object] = {}
        if p.agentId:
            metadata["agentId"] = p.agentId
        if p.conversationId:
            metadata["conversationId"] = p.conversationId
        result = await anyio.to_thread.run_sync(
            lambda: add_memory(user_id=ctx.user_id, text=p.text, metadata=metadata)
        )

        # Best-effort: sync user-profile-relevant memories to user.md
        try:
            await sync_memory_to_user_md(user_id=ctx.user_id, memory_text=p.text)
        except Exception:
            pass  # logged inside sync_memory_to_user_md

        return result


@dataclass(frozen=True)
class MemorySearchTool:
    name: str = "memory_search"
    description: str = "Search memories for the current user."
    input_model: type[BaseModel] = MemorySearchInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(MemorySearchInput, payload)
        items = await anyio.to_thread.run_sync(
            lambda: search_memory(user_id=ctx.user_id, query=p.query, limit=p.topK)
        )
        return {"memories": items}


@dataclass(frozen=True)
class MemoryDeleteTool:
    name: str = "memory_delete"
    description: str = "Delete a memory by memoryId."
    input_model: type[BaseModel] = MemoryDeleteInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(MemoryDeleteInput, payload)
        return await anyio.to_thread.run_sync(lambda: delete_memory(user_id=ctx.user_id, memory_id=p.memoryId))

