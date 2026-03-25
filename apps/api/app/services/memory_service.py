from __future__ import annotations

import logging
import os
from functools import lru_cache
from typing import cast

from mem0 import Memory

from app.core.settings import settings
from app.prompts import load_context_file, save_context_file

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


# ── Sync user-profile memories to user.md ────────────────────────────────────

_USER_MD_SYNC_PROMPT = """\
You are a profile updater. You will receive:
1. The current contents of a user's profile file (user.md).
2. A new memory that was just saved for this user.

Your job: decide if the memory contains user-profile information (name, role, company, background, current projects, goals, preferences, expertise, timezone, etc.).

- If YES: return the FULL updated user.md with the new info merged in. Keep existing content intact, only add/update relevant sections. Preserve the markdown structure.
- If NO (the memory is a general fact, task detail, or not about the user): return EXACTLY the string "NO_UPDATE".

Reply with ONLY the updated markdown or "NO_UPDATE". No explanation."""


async def sync_memory_to_user_md(*, user_id: str, memory_text: str) -> bool:
    """Check if a memory is user-profile-relevant and update user.md if so.

    Returns True if user.md was updated, False otherwise.
    Runs as a best-effort background task — failures are logged but not raised.
    """
    try:
        from langchain_core.messages import HumanMessage, SystemMessage
        from app.llm.langgraph.model import build_reviewer_model

        current_user_md = load_context_file(user_id, "user.md") or ""

        model = build_reviewer_model()
        result = await model.ainvoke(
            [
                SystemMessage(content=_USER_MD_SYNC_PROMPT),
                HumanMessage(
                    content=(
                        f"## Current user.md\n```\n{current_user_md}\n```\n\n"
                        f"## New memory\n{memory_text}"
                    )
                ),
            ]
        )
        response = result.content if isinstance(result.content, str) else str(result.content)
        response = response.strip()

        if response == "NO_UPDATE" or not response:
            return False

        save_context_file(user_id, "user.md", response)
        logger.info("user.md updated for user %s from memory sync", user_id)
        return True

    except Exception:
        logger.exception("Failed to sync memory to user.md for user %s", user_id)
        return False

