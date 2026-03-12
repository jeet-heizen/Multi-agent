import logging
from datetime import UTC, datetime

from app.core.settings import settings
from app.db.client import prisma


def calculate_cost(*, provider: str, model: str, input_tokens: int, output_tokens: int) -> float:
    """Calculate cost in cents.

    `settings.MODEL_PRICING` is configured as USD per 1M tokens (input, output).
    """
    provider_pricing = settings.MODEL_PRICING.get(provider, {})
    usd_in_per_1m, usd_out_per_1m = provider_pricing.get(model, settings.DEFAULT_MODEL_PRICING)

    usd = (input_tokens / 1_000_000.0) * usd_in_per_1m + (
        output_tokens / 1_000_000.0
    ) * usd_out_per_1m
    cents = usd * 100.0
    # Keep a few decimals so totals remain stable under aggregation
    return round(float(cents), 4)


async def log_usage(
    *,
    user_id: str,
    provider: str,
    model: str,
    input_tokens: int,
    output_tokens: int,
    conversation_id: str | None,
    agent_id: str | None,
    reason: str,
) -> object:
    """Persist a TokenUsageLog record."""
    total_tokens = int(input_tokens) + int(output_tokens)
    cost_cents = calculate_cost(
        provider=provider,
        model=model,
        input_tokens=int(input_tokens),
        output_tokens=int(output_tokens),
    )
    service_cost_cents = cost_cents * settings.COST_PER_CALL_MARGIN

    log = await prisma.tokenusagelog.create(
        data={
            "userId": user_id,
            "conversationId": conversation_id,
            "agentId": agent_id,
            "provider": provider,
            "model": model,
            "inputTokens": int(input_tokens),
            "outputTokens": int(output_tokens),
            "totalTokens": total_tokens,
            "costCents": float(cost_cents),
            "serviceCostCents": float(service_cost_cents),
            "reason": reason,
            "createdAt": datetime.now(UTC),
        }
    )
    logging.debug(log)
    return log
