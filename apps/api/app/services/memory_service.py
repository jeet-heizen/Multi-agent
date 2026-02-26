from __future__ import annotations

import os
from functools import lru_cache
from typing import cast

from mem0 import Memory

from app.core.settings import settings


class MemoryError(Exception):
    pass


@lru_cache(maxsize=1)
def _memory() -> Memory:
    if settings.OPENAI_API_KEY is None:
        raise MemoryError("OPENAI_API_KEY must be set for mem0 embeddings")

    os.environ["OPENAI_API_KEY"] = settings.OPENAI_API_KEY

    config: dict[str, object] = {
        "vector_store": {
            "provider": "qdrant",
            "config": {
                "collection_name": settings.QDRANT_COLLECTION,
                "host": settings.QDRANT_HOST,
                "port": settings.QDRANT_PORT,
            },
        }
    }

    return Memory.from_config(config)


def add_memory(*, user_id: str, text: str, metadata: dict[str, object] | None = None) -> dict[str, object]:
    m = _memory()
    result = m.add(text, user_id=user_id, metadata=metadata or {})
    if isinstance(result, dict):
        return cast(dict[str, object], result)
    return {"result": result}


def search_memory(*, user_id: str, query: str, limit: int = 8) -> list[dict[str, object]]:
    m = _memory()
    result = m.search(query=query, user_id=user_id, limit=limit)
    if isinstance(result, list):
        return cast(list[dict[str, object]], result)
    return [{"result": result}]


def delete_memory(*, user_id: str, memory_id: str) -> dict[str, object]:
    m = _memory()
    # mem0 OSS supports delete(memory_id=...)
    result = m.delete(memory_id=memory_id)
    if isinstance(result, dict):
        return cast(dict[str, object], result)
    return {"result": result}

