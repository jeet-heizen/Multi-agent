from datetime import datetime, timezone

from prisma.models import User

from app.core.settings import settings
from app.db.client import prisma
from app.services.usage_service import calculate_cost


def _same_month(a: datetime, b: datetime) -> bool:
    return a.year == b.year and a.month == b.month


async def check_and_reset_monthly(user: User) -> User:
    """Reset USD balance if the user's last reset was in a previous calendar month."""
    now = datetime.now(timezone.utc)
    reset_at = getattr(user, "creditsResetAt", None) or now
    if reset_at.tzinfo is None:
        reset_at = reset_at.replace(tzinfo=timezone.utc)

    plan = getattr(user, "plan", None) or "free"

    # Initialize balance if it doesn't exist
    if getattr(user, "balance", None) is None or getattr(user, "creditsResetAt", None) is None:
        plan_usd = settings.PLAN_USD_ALLOWANCE.get(plan, 10.0)
        user = await prisma.user.update(
            where={"id": user.id},
            data={
                "plan": plan,
                "balance": plan_usd,
                "creditsResetAt": reset_at,
            },
        )
        return user

    if _same_month(reset_at, now):
        return user

    plan_usd = settings.PLAN_USD_ALLOWANCE.get(plan, 10.0)
    updated = await prisma.user.update(
        where={"id": user.id},
        data={"balance": plan_usd, "creditsResetAt": now},
    )
    await prisma.creditlog.create(
        data={
            "userId": user.id,
            "amount": plan_usd,
            "reason": "monthly_reset",
        }
    )
    return updated


async def deduct_cost(
    user_id: str,
    provider: str,
    model: str,
    input_tokens: int,
    output_tokens: int,
    conversation_id: str | None = None,
) -> None:
    """Deduct USD cost from user balance after an LLM call."""
    cost_cents = calculate_cost(
        provider=provider,
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
    )

    total_cost_cents = cost_cents * (1 + settings.COST_PER_CALL_MARGIN)
    amount_dollars = total_cost_cents / 100.0

    await prisma.user.update(
        where={"id": user_id},
        data={"balance": {"decrement": amount_dollars}},
    )
    await prisma.creditlog.create(
        data={
            "userId": user_id,
            "conversationId": conversation_id,
            "amount": -amount_dollars,
            "reason": "llm_call",
        }
    )


async def admin_set_plan(user_id: str, plan: str) -> User:
    """Change a user's plan and reset their USD balance to the new allocation."""
    plan_usd = settings.PLAN_USD_ALLOWANCE.get(plan, 10.0)
    now = datetime.now(timezone.utc)
    updated = await prisma.user.update(
        where={"id": user_id},
        data={"plan": plan, "balance": plan_usd, "creditsResetAt": now},
    )
    await prisma.creditlog.create(
        data={
            "userId": user_id,
            "amount": plan_usd,
            "reason": "admin_adjustment",
        }
    )
    return updated


async def admin_set_balance(user_id: str, amount: float) -> User:
    """Directly set a user's USD balance."""
    updated = await prisma.user.update(
        where={"id": user_id},
        data={"balance": amount},
    )
    await prisma.creditlog.create(
        data={
            "userId": user_id,
            "amount": amount,
            "reason": "admin_adjustment",
        }
    )
    return updated
