from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from prisma.models import User

import anyio

from app.api.deps import get_current_user
from app.services.memory_service import delete_memory, get_all_memories, update_memory

router = APIRouter()


class MemoryItem(BaseModel):
    id: str
    memory: str
    metadata: dict | None = None
    created_at: str | None = None
    updated_at: str | None = None


class MemoryUpdateRequest(BaseModel):
    memory: str


@router.get("", response_model=list[MemoryItem])
async def list_memories(
    current_user: User = Depends(get_current_user),
) -> list[MemoryItem]:
    items = await anyio.to_thread.run_sync(
        lambda: get_all_memories(user_id=current_user.id)
    )
    result = []
    for item in items:
        result.append(
            MemoryItem(
                id=str(item.get("id", "")),
                memory=str(item.get("memory", "")),
                metadata=item.get("metadata") if isinstance(item.get("metadata"), dict) else None,
                created_at=str(item["created_at"]) if item.get("created_at") else None,
                updated_at=str(item["updated_at"]) if item.get("updated_at") else None,
            )
        )
    return result


@router.patch("/{memory_id}", response_model=MemoryItem)
async def update_memory_item(
    memory_id: str,
    payload: MemoryUpdateRequest,
    current_user: User = Depends(get_current_user),
) -> MemoryItem:
    if not payload.memory.strip():
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Memory text cannot be empty")

    await anyio.to_thread.run_sync(
        lambda: update_memory(memory_id=memory_id, text=payload.memory.strip())
    )
    return MemoryItem(
        id=memory_id,
        memory=payload.memory.strip(),
    )


@router.delete("/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_memory_item(
    memory_id: str,
    current_user: User = Depends(get_current_user),
) -> None:
    await anyio.to_thread.run_sync(
        lambda: delete_memory(user_id=current_user.id, memory_id=memory_id)
    )
