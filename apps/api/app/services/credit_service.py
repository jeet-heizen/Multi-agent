from datetime import datetime, timezone

from prisma.models import User

from app.core.settings import settings
from app.db.client import prisma


def _same_month(a: datetime, b: datetime) -> bool:
    return a.year == b.year and a.month == b.month


async def check_and_reset_monthly(user: User) -> User:
    """Reset credits if the user's last reset was in a previous calendar month."""
    now = datetime.now(timezone.utc)
    reset_at = getattr(user, "creditsResetAt", None) or now
    if reset_at.tzinfo is None:
        reset_at = reset_at.replace(tzinfo=timezone.utc)

    plan = getattr(user, "plan", None) or "free"

    # Backfill missing fields for legacy users on first access
    if getattr(user, "plan", None) is None or getattr(user, "credits", None) is None or getattr(user, "creditsResetAt", None) is None:
        plan_credits = settings.PLAN_CREDITS.get(plan, 100)
        user = await prisma.user.update(
            where={"id": user.id},
            data={
                "plan": plan,
                "credits": getattr(user, "credits", None) if getattr(user, "credits", None) is not None else plan_credits,
                "creditsResetAt": reset_at,
            },
        )
        return user

    if _same_month(reset_at, now):
        return user

    plan_credits = settings.PLAN_CREDITS.get(plan, 100)
    updated = await prisma.user.update(
        where={"id": user.id},
        data={"credits": plan_credits, "creditsResetAt": now},
    )
    await prisma.creditlog.create(
        data={
            "userId": user.id,
            "amount": plan_credits,
            "reason": "monthly_reset",
        }
    )
    return updated


async def deduct_credit(
    user_id: str, amount: int = 1, conversation_id: str | None = None
) -> None:
    """Deduct credits from a user after an AI message is produced."""
    await prisma.user.update(
        where={"id": user_id},
        data={"credits": {"decrement": amount}},
    )
    await prisma.creditlog.create(
        data={
            "userId": user_id,
            "conversationId": conversation_id,
            "amount": -amount,
            "reason": "ai_message",
        }
    )


async def admin_set_plan(user_id: str, plan: str) -> User:
    """Change a user's plan and reset their credits to the new allocation."""
    plan_credits = settings.PLAN_CREDITS.get(plan, 100)
    now = datetime.now(timezone.utc)
    updated = await prisma.user.update(
        where={"id": user_id},
        data={"plan": plan, "credits": plan_credits, "creditsResetAt": now},
    )
    await prisma.creditlog.create(
        data={
            "userId": user_id,
            "amount": plan_credits,
            "reason": "admin_adjustment",
        }
    )
    return updated


async def admin_set_credits(user_id: str, credits: int) -> User:
    """Directly set a user's credit balance."""
    updated = await prisma.user.update(
        where={"id": user_id},
        data={"credits": credits},
    )
    await prisma.creditlog.create(
        data={
            "userId": user_id,
            "amount": credits,
            "reason": "admin_adjustment",
        }
    )
    return updated
