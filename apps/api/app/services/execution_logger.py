import asyncio
import json
import logging
import os
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from app.db.client import prisma
from app.services.evaluator_service import trigger_evaluator_webhook_for_event

logger = logging.getLogger(__name__)


SELF_IMPROVING_SANDBOX = os.getenv("SELF_IMPROVING_SANDBOX", "false").lower() == "true"
logger.warning(f"WORKFLOW_LOG: SELF_IMPROVING_SANDBOX = {SELF_IMPROVING_SANDBOX}")

# Thread-safe queue for cross-thread logging (LangChain callbacks run in threads)
# Initialized in app.db.client.prisma_lifespan
_log_queue: asyncio.Queue[dict[str, Any] | None] | None = None


def _get_log_queue() -> asyncio.Queue[dict[str, Any] | None]:
    global _log_queue
    if _log_queue is None:
        # Try to get from db.client if it was initialized there
        try:
            from app.db.client import get_log_queue

            return get_log_queue()
        except Exception:
            pass
        raise RuntimeError("Log queue not initialized. Ensure app startup has run.")
    return _log_queue


def _get_prisma():
    global prisma
    if prisma is not None:
        return prisma

    # Lazy import so unit tests can run without prisma installed.
    from app.db.client import prisma as prisma_client

    prisma = prisma_client
    return prisma


def _new_object_id() -> str:
    # Prisma @db.ObjectId fields expect a 24-char hex string.
    return uuid4().hex[:24]


@dataclass(frozen=True, slots=True)
class ExecutionContext:
    user_id: str | None
    run_id: str

    # Optional depending on context type
    conversation_id: str | None = None
    turn_index: int | None = None

    agent_id: str | None = None
    agent_name: str | None = None

    parent_span_id: str | None = None


_session_context: ContextVar[ExecutionContext | None] = ContextVar(
    "execution_logger_session_context", default=None
)


_REDACTED = "[REDACTED]"

_SECRET_KEY_NAMES = {
    "apikey",
    "api_key",
    "api-key",
    "password",
    "secret",
    "secretkey",
    "secret_key",
    "token",
    "access_token",
    "refresh_token",
    "authorization",
    "bearer",
    "private_key",
}


def _normalize_key(key: str) -> str:
    return re.sub(r"[^a-z0-9]", "", key.lower())


_SECRET_KEYS_NORM = {_normalize_key(k) for k in _SECRET_KEY_NAMES}

_VALUE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"sk-[a-zA-Z0-9]{20,}"),
    re.compile(r"sk-proj-[a-zA-Z0-9-]{20,}"),
    re.compile(r"ya29\.[a-zA-Z0-9-_]+"),
    re.compile(r"AIza[a-zA-Z0-9-_]{35}"),
    re.compile(r"(?i)(Authorization\s*:\s*Bearer\s+)([^\s'\"\n]+)"),
)

_PEM_PRIVATE_KEY: re.Pattern[str] = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
    flags=re.DOTALL,
)


def _redact_string(value: str) -> str:
    if _PEM_PRIVATE_KEY.search(value):
        return _REDACTED

    out = value
    for pat in _VALUE_PATTERNS:
        # Preserve the "Authorization: Bearer " prefix group if present
        if pat.groups >= 2 and "Authorization" in pat.pattern:
            out = pat.sub(r"\1" + _REDACTED, out)
        else:
            out = pat.sub(_REDACTED, out)
    return out


def redact_secrets(content: Any) -> Any:
    if content is None:
        return None

    if isinstance(content, str):
        return _redact_string(content)

    if isinstance(content, bytes):
        try:
            return _redact_string(content.decode("utf-8", errors="replace"))
        except Exception:
            return _REDACTED

    if isinstance(content, dict):
        out: dict[Any, Any] = {}
        for k, v in content.items():
            if isinstance(k, str) and _normalize_key(k) in _SECRET_KEYS_NORM:
                out[k] = _REDACTED
            else:
                out[k] = redact_secrets(v)
        return out

    if isinstance(content, list):
        return [redact_secrets(v) for v in content]

    if isinstance(content, tuple):
        return tuple(redact_secrets(v) for v in content)

    return content


async def _persist_execution_log(data: dict[str, Any]) -> None:
    try:
        prisma_client = _get_prisma()
        if not hasattr(prisma_client, "executionlog"):
            logger.error(
                "EXECUTION_LOGGER: Prisma client has no executionlog model. "
                "Run `prisma generate` after updating prisma/schema.prisma."
            )
            return
        logger.warning(
            "EXECUTION_LOGGER: About to write to DB: eventType=%s", data.get("eventType")
        )
        await prisma_client.executionlog.create(data=data)
        logger.warning(
            "EXECUTION_LOGGER: Successfully wrote to DB: eventType=%s spanId=%s",
            data.get("eventType"),
            data.get("spanId"),
        )

        run_id = str(data.get("runId") or "")
        event_type = str(data.get("eventType") or "")
        if run_id and event_type:
            try:
                await trigger_evaluator_webhook_for_event(run_id=run_id, event_type=event_type)
            except Exception:
                logger.exception(
                    "EXECUTION_LOGGER: evaluator trigger failed run_id=%s event_type=%s",
                    run_id,
                    event_type,
                )
    except Exception:
        # Use error-level to avoid being filtered out in dev.
        logger.exception("EXECUTION_LOGGER: execution log persistence failed")


class ExecutionLogger:
    def log_for_user_sync(
        self,
        *,
        user_id: str | None,
        run_id: str,
        event_type: Any,
        content: Any,
        conversation_id: str | None = None,
        turn_index: int | None = None,
        parent_span_id: str | None = None,
        duration_ms: int | float | None = None,
        agent_id: str | None = None,
        agent_name: str | None = None,
    ) -> str:
        if not user_id:
            logger.warning(
                "EXECUTION_LOGGER: skipping log_for_user_sync because user_id is missing"
            )
            return ""

        token = _session_context.set(
            ExecutionContext(
                user_id=user_id,
                run_id=run_id,
                conversation_id=conversation_id or _new_object_id(),
                turn_index=turn_index if turn_index is not None else 0,
                agent_id=agent_id,
                agent_name=agent_name,
                parent_span_id=parent_span_id,
            )
        )
        try:
            return self.log_sync(
                event_type=event_type,
                content=content,
                parent_span_id=parent_span_id,
                duration_ms=duration_ms,
                agent_id=agent_id,
                agent_name=agent_name,
            )
        finally:
            _session_context.reset(token)

    async def log_for_user(
        self,
        *,
        user_id: str | None,
        run_id: str,
        event_type: Any,
        content: Any,
        conversation_id: str | None = None,
        turn_index: int | None = None,
        parent_span_id: str | None = None,
        duration_ms: int | float | None = None,
        agent_id: str | None = None,
        agent_name: str | None = None,
    ) -> str:
        if not SELF_IMPROVING_SANDBOX:
            return ""

        return self.log_for_user_sync(
            user_id=user_id,
            run_id=run_id,
            event_type=event_type,
            content=content,
            conversation_id=conversation_id,
            turn_index=turn_index,
            parent_span_id=parent_span_id,
            duration_ms=duration_ms,
            agent_id=agent_id,
            agent_name=agent_name,
        )

    def set_context_sync(
        self,
        run_id: str,
        *,
        user_id: str | None = None,
        conversation_id: str | None = None,
        turn_index: int | None = None,
        agent_id: str | None = None,
        agent_name: str | None = None,
    ) -> None:
        _session_context.set(
            ExecutionContext(
                user_id=user_id,
                run_id=run_id,
                conversation_id=conversation_id or _new_object_id(),
                turn_index=turn_index if turn_index is not None else 0,
                agent_id=agent_id,
                agent_name=agent_name,
                parent_span_id=None,
            )
        )

    def set_parent_span_id_sync(self, span_id: str | None) -> None:
        ctx = _session_context.get()
        if ctx is None:
            return
        _session_context.set(replace(ctx, parent_span_id=span_id))

    @asynccontextmanager
    async def scoped_run_id(self, run_id: str) -> AsyncIterator[None]:
        ctx = _session_context.get()
        if ctx is None:
            yield
            return

        token = _session_context.set(replace(ctx, run_id=run_id))
        try:
            yield
        finally:
            _session_context.reset(token)

    @asynccontextmanager
    async def scoped_parent_span_id(self, span_id: str | None) -> AsyncIterator[None]:
        ctx = _session_context.get()
        if ctx is None:
            yield
            return

        token = _session_context.set(replace(ctx, parent_span_id=span_id))
        try:
            yield
        finally:
            _session_context.reset(token)

    def log_sync(
        self,
        event_type: Any,
        content: Any,
        parent_span_id: str | None = None,
        duration_ms: int | float | None = None,
        agent_id: str | None = None,
        agent_name: str | None = None,
    ) -> str:
        ctx = _session_context.get()
        if ctx is None:
            return ""

        # Skip logging if required fields are missing to avoid MissingRequiredValueError
        if ctx.user_id is None or ctx.conversation_id is None:
            return ""

        span_id = uuid4().hex
        timestamp = datetime.now(UTC)

        redacted_content = redact_secrets(content)
        content_json = json.dumps(redacted_content, default=str)

        data: dict[str, Any] = {
            "conversationId": ctx.conversation_id,
            "userId": ctx.user_id,
            "runId": ctx.run_id,
            "turnIndex": ctx.turn_index,
            "spanId": span_id,
            "eventType": event_type,
            "parentSpanId": parent_span_id if parent_span_id is not None else ctx.parent_span_id,
            "content": content_json,
            "timestamp": timestamp,
            "durationMs": int(duration_ms) if duration_ms is not None else None,
            "agentId": agent_id if agent_id is not None else ctx.agent_id,
            "agentName": agent_name if agent_name is not None else ctx.agent_name,
        }

        try:
            # Try to get the running loop first (works in async contexts)
            loop = asyncio.get_running_loop()
            try:
                logger.warning(
                    "EXECUTION_LOGGER: Creating background task for eventType=%s", event_type
                )
                loop.create_task(_persist_execution_log(data))
                logger.warning(
                    "EXECUTION_LOGGER: Background task created for eventType=%s", event_type
                )
                return span_id
            except RuntimeError:
                pass
        except RuntimeError:
            pass

        # No running event loop - use thread-safe queue instead (for LangChain callbacks in threads)
        try:
            queue = _get_log_queue()
            queue.put_nowait(data)
            logger.warning(
                "EXECUTION_LOGGER: Queued log for eventType=%s (thread-safe)", event_type
            )
        except Exception as e:
            logger.warning(
                "EXECUTION_LOGGER: Failed to queue log for eventType=%s: %s",
                event_type,
                e,
            )

        return span_id

    async def log(
        self,
        event_type: Any,
        content: Any,
        parent_span_id: str | None = None,
        duration_ms: int | float | None = None,
        agent_id: str | None = None,
        agent_name: str | None = None,
    ) -> str:

        if not SELF_IMPROVING_SANDBOX:
            return ""

        return self.log_sync(
            event_type=event_type,
            content=content,
            parent_span_id=parent_span_id,
            duration_ms=duration_ms,
            agent_id=agent_id,
            agent_name=agent_name,
        )


def build_where_clause(filters):
    where = {}

    if filters.get("conversationId"):
        where["conversationId"] = filters["conversationId"]

    if filters.get("runId"):
        where["runId"] = filters["runId"]

    if filters.get("userId"):
        where["userId"] = filters["userId"]

    if filters.get("agentId"):
        where["agentId"] = filters["agentId"]

    if filters.get("spanId"):
        where["spanId"] = filters["spanId"]

    if filters.get("parentSpanId"):
        where["parentSpanId"] = filters["parentSpanId"]

    if filters.get("turnIndex") is not None:
        where["turnIndex"] = filters["turnIndex"]

    if filters.get("eventTypes"):
        where["eventType"] = {"in": filters["eventTypes"]}

    if filters.get("startTime") or filters.get("endTime"):
        where["timestamp"] = {}
        if filters.get("startTime"):
            where["timestamp"]["gte"] = filters["startTime"]
        if filters.get("endTime"):
            where["timestamp"]["lte"] = filters["endTime"]

    return where


async def fetch_execution_logs(filters, limit, cursor, sortOrder):
    where = build_where_clause(filters)

    query = {
        "where": where,
        "order": {"timestamp": sortOrder},
        "take": limit,
    }

    if cursor:
        query["cursor"] = {"id": cursor}
        query["skip"] = 1

    logs = await prisma.executionlog.find_many(**query)

    return logs


# WARN: The `distinct` function of the prisma find_many clause has a tendancy to timeout.
# FIX: Ideally, use mongo aggregations
async def fetch_unique_run_ids(filters, limit):
    where = build_where_clause(filters)

    logs = await prisma.executionlog.find_many(
        where=where,
        distinct=["runId"],
        order={"timestamp": "desc"},  # latest runs first
        take=limit,
    )

    return [
        {
            "runId": log.runId,
            "latestTimestamp": log.timestamp,
        }
        for log in logs
        if log.runId is not None
    ]


execution_logger = ExecutionLogger()
