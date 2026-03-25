from __future__ import annotations

import logging
from datetime import UTC, datetime

from prisma import Json

from app.core.settings import settings
from app.db.client import prisma

logger = logging.getLogger(__name__)


async def log_x_api_call(
    *,
    user_id: str,
    operation: str,
    conversation_id: str | None = None,
    agent_id: str | None = None,
    meta: dict | None = None,
) -> object:
    """Log X API call cost to database.

    Args:
        user_id: The user making the API call
        operation: The operation name (e.g., 'TWITTER_SEARCH')
        conversation_id: Optional conversation ID for attribution
        agent_id: Optional agent ID for attribution
        meta: Additional metadata about the call

    Returns:
        The created XApiTokenUsage record
    """
    cost_dollars = settings.X_API_PRICING.get(operation, settings.DEFAULT_X_API_COST)
    margin_dollars = cost_dollars * settings.X_API_MARGIN

    meta_json = Json(meta) if meta is not None else None

    log = await prisma.xapitokenusage.create(
        data={
            "userId": user_id,
            "conversationId": conversation_id,
            "agentId": agent_id,
            "operation": operation,
            "costDollars": float(cost_dollars),
            "marginDollars": float(margin_dollars),
            "meta": meta_json,
            "createdAt": datetime.now(UTC),
        }
    )
    logger.debug(f"Logged X API call: {operation} cost={cost_dollars} margin={margin_dollars}")
    return log
