from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from croniter import croniter

from app.db.client import prisma

logger = logging.getLogger(__name__)

_scheduler: AsyncIOScheduler | None = None


def get_scheduler() -> AsyncIOScheduler:
    global _scheduler
    if _scheduler is None:
        _scheduler = AsyncIOScheduler()
    return _scheduler


async def init_scheduler() -> None:
    scheduler = get_scheduler()
    jobs = await prisma.cronjob.find_many(where={"enabled": True})
    for job in jobs:
        _add_job_to_scheduler(scheduler, job)
    scheduler.start()
    logger.info("Cron scheduler started with %d jobs", len(jobs))


async def shutdown_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
        logger.info("Cron scheduler shut down")


def validate_cron_expression(expr: str) -> bool:
    try:
        croniter(expr)
        return True
    except (ValueError, KeyError):
        return False


def _add_job_to_scheduler(scheduler: AsyncIOScheduler, job: object) -> None:
    try:
        trigger = CronTrigger.from_crontab(job.cronExpression)  # type: ignore[union-attr]
    except ValueError:
        logger.warning("Invalid cron expression for job %s: %s", job.id, job.cronExpression)  # type: ignore[union-attr]
        return
    scheduler.add_job(
        _execute_cron_job,
        trigger=trigger,
        id=job.id,  # type: ignore[union-attr]
        args=[job.id],  # type: ignore[union-attr]
        replace_existing=True,
    )


async def register_cron_job(job_id: str) -> None:
    scheduler = get_scheduler()
    job = await prisma.cronjob.find_unique(where={"id": job_id})
    if job is None or not job.enabled:
        return
    _add_job_to_scheduler(scheduler, job)


async def unregister_cron_job(job_id: str) -> None:
    scheduler = get_scheduler()
    try:
        scheduler.remove_job(job_id)
    except Exception:
        pass


async def _execute_cron_job(cron_job_id: str) -> None:
    job = await prisma.cronjob.find_unique(where={"id": cron_job_id})
    if job is None or not job.enabled:
        return

    logger.info("Executing cron job %s (%s)", job.name, job.id)

    try:
        # Create a conversation for this cron run
        conversation = await prisma.conversation.create(
            data={
                "userId": job.userId,
                "agentId": job.agentId,
                "title": f"[Cron] {job.name} - {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')}",
            }
        )

        # Add the cron prompt as a user message
        await prisma.message.create(
            data={
                "conversationId": conversation.id,
                "role": "user",
                "content": job.prompt,
            }
        )

        # Build and run the agent
        from app.services.chat_run_service import build_conversation_turn_app
        from app.llm.langgraph.supervisor import stream_events_from_app

        app, input_state = await build_conversation_turn_app(
            user_id=job.userId, conversation_id=conversation.id
        )

        acc: list[str] = []
        async for ev in stream_events_from_app(app, input_state):
            if ev.get("type") == "token":
                acc.append(ev["value"])

        assistant_text = "".join(acc).strip()
        if assistant_text:
            await prisma.message.create(
                data={
                    "conversationId": conversation.id,
                    "role": "assistant",
                    "content": assistant_text,
                }
            )

        await prisma.cronjob.update(
            where={"id": cron_job_id},
            data={"lastRunAt": datetime.now(timezone.utc)},
        )
        logger.info("Cron job %s completed", job.name)
    except Exception:
        logger.exception("Cron job %s failed", job.name)
