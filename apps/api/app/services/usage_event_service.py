import json
import logging
from datetime import UTC, datetime


logger = logging.getLogger(__name__)


prisma = None


def _get_prisma():
    global prisma
    if prisma is not None:
        return prisma

    # Lazy import so unit tests can run without prisma installed.
    from app.db.client import prisma as prisma_client

    prisma = prisma_client
    return prisma


async def log_usage_event(
    *,
    user_id: str,
    conversation_id: str | None,
    agent_id: str | None,
    kind: str,
    target_type: str | None,
    name: str | None,
    target_id: str | None,
    status: str,
    meta: dict | None,
) -> None:
    prisma_client = _get_prisma()

    await prisma_client.usageevent.create(
        data={
            "userId": user_id,
            "conversationId": conversation_id,
            "agentId": agent_id,
            "kind": kind,
            "targetType": target_type,
            "name": name,
            "targetId": target_id,
            "status": status,
            "meta": json.dumps(meta) if meta is not None else None,
            "createdAt": datetime.now(UTC),
        }
    )


async def log_usage_event_best_effort(**kwargs) -> None:
    try:
        await log_usage_event(**kwargs)
    except Exception:
        logger.warning("log_usage_event failed (non-fatal)", exc_info=True)
