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
    workflows = await prisma.workflow.find_many(
        where={"enabled": True, "triggerType": "cron"}  # type: ignore[arg-type]
    )
    for wf in workflows:
        _add_workflow_job_to_scheduler(scheduler, wf)
    scheduler.start()
    logger.info(
        "Cron scheduler started with %d cron jobs and %d workflow crons",
        len(jobs),
        len(workflows),
    )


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


def _workflow_job_id(workflow_id: str) -> str:
    return f"workflow:{workflow_id}"


def _add_workflow_job_to_scheduler(scheduler: AsyncIOScheduler, wf: object) -> None:
    expr = wf.cronExpression  # type: ignore[union-attr]
    if not expr:
        logger.warning("No cron expression for workflow %s", wf.id)  # type: ignore[union-attr]
        return
    try:
        trigger = CronTrigger.from_crontab(expr)
    except ValueError:
        logger.warning(
            "Invalid cron expression for workflow %s: %s",
            wf.id,
            expr,  # type: ignore[union-attr]
        )
        return
    scheduler.add_job(
        _execute_workflow_cron,
        trigger=trigger,
        id=_workflow_job_id(wf.id),  # type: ignore[union-attr]
        args=[wf.id],  # type: ignore[union-attr]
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


async def register_workflow_cron(workflow_id: str) -> None:
    scheduler = get_scheduler()
    wf = await prisma.workflow.find_unique(where={"id": workflow_id})
    if wf is None or not wf.enabled or wf.triggerType != "cron" or not wf.cronExpression:
        return
    _add_workflow_job_to_scheduler(scheduler, wf)


async def unregister_workflow_cron(workflow_id: str) -> None:
    scheduler = get_scheduler()
    try:
        scheduler.remove_job(_workflow_job_id(workflow_id))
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
                "channel": "cron",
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
        from app.llm.langgraph.usage_tracker import RunUsageTracker
        from app.services.usage_service import log_usage

        usage = RunUsageTracker()
        app, input_state = await build_conversation_turn_app(
            user_id=job.userId,
            conversation_id=conversation.id,
            usage_tracker=usage,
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

        try:
            for totals in usage.grouped().values():
                await log_usage(
                    user_id=job.userId,
                    provider=totals.provider,
                    model=totals.model,
                    input_tokens=totals.input_tokens,
                    output_tokens=totals.output_tokens,
                    conversation_id=conversation.id,
                    agent_id=job.agentId,
                    reason="cron",
                )
        except Exception:
            logger.exception("Failed to log token usage for cron job %s", job.id)

        await prisma.cronjob.update(
            where={"id": cron_job_id},
            data={"lastRunAt": datetime.now(timezone.utc)},
        )
        logger.info("Cron job %s completed", job.name)

        # Create in-app notification for this cron run
        try:
            from app.services.notification_service import create_notification

            await create_notification(
                user_id=job.userId,
                type="cron_run",
                title=f"Cron job '{job.name}' completed",
                body=assistant_text[:200] if assistant_text else None,
                link_url="/cron",
                meta={"cronJobId": job.id, "conversationId": conversation.id},
            )
        except Exception:
            logger.exception("Failed to create notification for cron job %s", job.name)
    except Exception:
        logger.exception("Cron job %s failed", job.name)
        try:
            from app.services.notification_service import create_notification

            await create_notification(
                user_id=job.userId,
                type="cron_run",
                title=f"Cron job '{job.name}' failed",
                body="The scheduled task encountered an error.",
                link_url="/cron",
                meta={"cronJobId": job.id},
            )
        except Exception:
            logger.exception("Failed to create failure notification for cron job %s", job.name)


async def _execute_workflow_cron(workflow_id: str) -> None:
    wf = await prisma.workflow.find_unique(where={"id": workflow_id})
    if wf is None or not wf.enabled or wf.triggerType != "cron":
        return

    logger.info("Executing workflow cron %s (%s)", wf.name, wf.id)

    try:
        from app.services.workflow_service import run_workflow

        await run_workflow(user_id=wf.userId, workflow_id=workflow_id)  # type: ignore[arg-type]
        logger.info("Workflow cron %s completed", wf.name)
    except Exception:
        logger.exception("Workflow cron %s failed", wf.name)
