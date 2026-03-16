from __future__ import annotations

import logging
import os
from functools import lru_cache
from typing import cast

from mem0 import Memory

from app.core.settings import settings

logger = logging.getLogger(__name__)


class MemoryError(Exception):
    pass


class MemoryUnavailableError(MemoryError):
    """Raised when the vector store (Qdrant) is unreachable."""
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


def _get_memory() -> Memory:
    """Get the Memory instance, clearing the cache on connection errors so the
    next call retries instead of receiving a stale failed state."""
    try:
        return _memory()
    except Exception as exc:
        # Clear the lru_cache so the next call retries the connection
        _memory.cache_clear()
        _check_connection_error(exc)
        raise


def _check_connection_error(exc: BaseException) -> None:
    """Re-raise as MemoryUnavailableError if the root cause is a refused connection."""
    msg = str(exc)
    if "Connection refused" in msg or "ECONNREFUSED" in msg or "Errno 61" in msg:
        raise MemoryUnavailableError(
            "Memory service unavailable: Qdrant is not running. "
            "Start Qdrant or ignore memory tools for now."
        ) from exc


def add_memory(*, user_id: str, text: str, metadata: dict[str, object] | None = None) -> dict[str, object]:
    try:
        m = _get_memory()
        result = m.add(text, user_id=user_id, metadata=metadata or {})
        if isinstance(result, dict):
            return cast(dict[str, object], result)
        return {"result": result}
    except MemoryUnavailableError:
        logger.warning("memory_add skipped: Qdrant unavailable")
        return {"result": "skipped", "reason": "Memory service unavailable (Qdrant not running)"}
    except Exception as exc:
        _check_connection_error(exc)
        raise


def search_memory(*, user_id: str, query: str, limit: int = 8) -> list[dict[str, object]]:
    try:
        m = _get_memory()
        result = m.search(query=query, user_id=user_id, limit=limit)
        if isinstance(result, list):
            return cast(list[dict[str, object]], result)
        return [{"result": result}]
    except MemoryUnavailableError:
        logger.warning("memory_search skipped: Qdrant unavailable")
        return []
    except Exception as exc:
        _check_connection_error(exc)
        raise


def delete_memory(*, user_id: str, memory_id: str) -> dict[str, object]:
    try:
        m = _get_memory()
        # mem0 OSS supports delete(memory_id=...)
        result = m.delete(memory_id=memory_id)
        if isinstance(result, dict):
            return cast(dict[str, object], result)
        return {"result": result}
    except MemoryUnavailableError:
        logger.warning("memory_delete skipped: Qdrant unavailable")
        return {"result": "skipped", "reason": "Memory service unavailable (Qdrant not running)"}
    except Exception as exc:
        _check_connection_error(exc)
        raise


def get_all_memories(*, user_id: str) -> list[dict[str, object]]:
    try:
        m = _get_memory()
        result = m.get_all(user_id=user_id)
        # mem0 returns {"results": [...]} or a list directly depending on version
        if isinstance(result, dict):
            items = result.get("results", [])
        elif isinstance(result, list):
            items = result
        else:
            items = []
        return cast(list[dict[str, object]], items)
    except MemoryUnavailableError:
        logger.warning("memory_get_all skipped: Qdrant unavailable")
        return []
    except Exception as exc:
        _check_connection_error(exc)
        raise


def update_memory(*, memory_id: str, text: str) -> dict[str, object]:
    try:
        m = _get_memory()
        result = m.update(memory_id=memory_id, data=text)
        if isinstance(result, dict):
            return cast(dict[str, object], result)
        return {"result": result}
    except MemoryUnavailableError:
        logger.warning("memory_update skipped: Qdrant unavailable")
        return {"result": "skipped", "reason": "Memory service unavailable (Qdrant not running)"}
    except Exception as exc:
        _check_connection_error(exc)
        raise

