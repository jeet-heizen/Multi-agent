from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from croniter import croniter
from prisma.errors import UniqueViolationError

from app.db.client import prisma
from app.services.usage_event_service import log_usage_event_best_effort

logger = logging.getLogger(__name__)

_scheduler: AsyncIOScheduler | None = None


async def _log_cron_job_run_best_effort(
    *,
    user_id: str | None,
    cron_job_id: str,
    cron_job_name: str | None,
    status: str,
    meta: dict[str, object] | None,
) -> None:
    await log_usage_event_best_effort(
        user_id=user_id,
        kind="cron_job_run",
        target_type="cronJob",
        name=cron_job_name,
        target_id=cron_job_id,
        conversation_id=None,
        agent_id=None,
        status=status,
        meta=meta,
    )


def get_scheduler() -> AsyncIOScheduler:
    global _scheduler
    if _scheduler is None:
        _scheduler = AsyncIOScheduler()
    return _scheduler


def _user_tz(user: object | None) -> str:
    """Extract timezone from a User record, falling back to UTC."""
    tz = getattr(user, "timezone", None) or "UTC"
    return tz if tz != "Asia/Calcutta" else "UTC"


async def init_scheduler() -> None:
    scheduler = get_scheduler()

    # Load all cron jobs with their user timezone
    jobs = await prisma.cronjob.find_many(
        where={"enabled": True},
        include={"user": True},  # type: ignore[arg-type]
    )
    for job in jobs:
        _add_job_to_scheduler(scheduler, job, tz=_user_tz(getattr(job, "user", None)))

    # Load all workflow crons with their stored timezone (falls back to user tz)
    workflows = await prisma.workflow.find_many(
        where={"enabled": True, "triggerType": "cron"},  # type: ignore[arg-type]
        include={"user": True},  # type: ignore[arg-type]
    )
    for wf in workflows:
        wf_tz = getattr(wf, "timezone", None) or _user_tz(getattr(wf, "user", None))
        if wf_tz == "Asia/Calcutta":
            wf_tz = "UTC"
        _add_workflow_job_to_scheduler(scheduler, wf, tz=wf_tz)

    # Nightly agent routing cache rebuild (2 AM UTC)
    scheduler.add_job(
        _rebuild_all_routing_caches,
        CronTrigger(hour=2, minute=0, timezone="UTC"),
        id="rebuild_agent_routing_caches",
        replace_existing=True,
    )

    # Hourly meeting recording poll – checks all pending deployments from last 24h.
    scheduler.add_job(
        _poll_pending_meeting_recordings,
        CronTrigger(minute=0, timezone="UTC"),  # top of every hour
        id="poll_pending_meeting_recordings",
        replace_existing=True,
    )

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


def _add_job_to_scheduler(scheduler: AsyncIOScheduler, job: object, tz: str = "UTC") -> None:
    try:
        trigger = CronTrigger.from_crontab(job.cronExpression, timezone=tz)  # type: ignore[union-attr]
    except (ValueError, Exception):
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


def _utc_minute_dedupe_key(entity_id: str) -> tuple[str, str]:
    """Fallback: wall-clock UTC minute (can diverge across replicas near minute boundaries)."""
    minute = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    bucket = minute.strftime("%Y%m%d%H%M")
    return f"{entity_id}:{bucket}", bucket


def _cron_schedule_dedupe_key(
    cron_expression: str,
    tz_name: str | None,
    entity_id: str,
) -> tuple[str, str]:
    """Dedupe key from the cron's previous fire time (stable across replica clock skew).

    Wall-clock UTC minutes can differ when one host is 09:14:59 and another 09:15:00,
    producing two inserts. We use croniter's previous occurrence with a +30s reference
    in the schedule timezone so both map to the same scheduled minute.
    """
    if tz_name == "Asia/Calcutta":
        tz_name = "UTC"
    resolved = tz_name or "UTC"
    try:
        from zoneinfo import ZoneInfo

        tz = ZoneInfo(resolved)
    except Exception:
        tz = ZoneInfo("UTC")
    ref = datetime.now(timezone.utc).astimezone(tz) + timedelta(seconds=30)
    try:
        it = croniter(cron_expression, ref)
        prev = it.get_prev(datetime)
    except Exception:
        logger.warning(
            "cron dedupe falling back to UTC minute wall clock (entity_id=%s)",
            entity_id,
        )
        return _utc_minute_dedupe_key(entity_id)
    if prev.tzinfo is None:
        prev = prev.replace(tzinfo=tz)
    prev_utc = prev.astimezone(timezone.utc)
    bucket = prev_utc.strftime("%Y%m%d%H%M")
    return f"{entity_id}:{bucket}", bucket


def _add_workflow_job_to_scheduler(scheduler: AsyncIOScheduler, wf: object, tz: str = "UTC") -> None:
    expr = wf.cronExpression  # type: ignore[union-attr]
    if not expr:
        logger.warning("No cron expression for workflow %s", wf.id)  # type: ignore[union-attr]
        return
    try:
        trigger = CronTrigger.from_crontab(expr, timezone=tz)
    except Exception:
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
    job = await prisma.cronjob.find_unique(
        where={"id": job_id},
        include={"user": True},  # type: ignore[arg-type]
    )
    if job is None or not job.enabled:
        return
    _add_job_to_scheduler(scheduler, job, tz=_user_tz(getattr(job, "user", None)))


async def unregister_cron_job(job_id: str) -> None:
    scheduler = get_scheduler()
    try:
        scheduler.remove_job(job_id)
    except Exception:
        pass


async def register_workflow_cron(workflow_id: str) -> None:
    scheduler = get_scheduler()
    wf = await prisma.workflow.find_unique(
        where={"id": workflow_id},
        include={"user": True},  # type: ignore[arg-type]
    )
    if wf is None or not wf.enabled or wf.triggerType != "cron" or not wf.cronExpression:
        return
    wf_tz = getattr(wf, "timezone", None) or _user_tz(getattr(wf, "user", None))
    if wf_tz == "Asia/Calcutta":
        wf_tz = "UTC"
    _add_workflow_job_to_scheduler(scheduler, wf, tz=wf_tz)


async def unregister_workflow_cron(workflow_id: str) -> None:
    scheduler = get_scheduler()
    try:
        scheduler.remove_job(_workflow_job_id(workflow_id))
    except Exception:
        pass


async def _execute_cron_job(cron_job_id: str) -> None:
    start_time = time.perf_counter()
    cron_job_name: str | None = None
    cron_user_id: str | None = None
    usage_status = "error"
    log_usage_event = True

    job = None
    try:
        job = await prisma.cronjob.find_unique(
            where={"id": cron_job_id},
            include={"user": True},  # type: ignore[arg-type]
        )
        if job is None:
            return
        cron_job_name = job.name  # type: ignore[assignment]
        cron_user_id = job.userId  # type: ignore[assignment]
        if not job.enabled:
            usage_status = "ok"
            return

        job_tz = _user_tz(getattr(job, "user", None))
        dedupe_key, bucket = _cron_schedule_dedupe_key(
            job.cronExpression,  # type: ignore[union-attr]
            job_tz,
            cron_job_id,
        )
        try:
            await prisma.cronjobdedupe.create(
                data={"cronJobId": cron_job_id, "dedupeKey": dedupe_key}
            )
        except UniqueViolationError:
            log_usage_event = False
            logger.info(
                "Skipping cron job %s (%s); another instance claimed minute UTC %s",
                job.name,
                job.id,
                bucket,
            )
            return

        logger.info("Executing cron job %s (%s)", job.name, job.id)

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
        usage_status = "ok"
    except Exception:
        if job is not None:
            logger.exception("Cron job %s failed", job.name)
        else:
            logger.exception("Cron job %s failed", cron_job_id)
        if job is not None:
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
        usage_status = "error"
    finally:
        if log_usage_event:
            duration_ms = int((time.perf_counter() - start_time) * 1000)
            try:
                await _log_cron_job_run_best_effort(
                    user_id=cron_user_id,
                    cron_job_id=cron_job_id,
                    cron_job_name=cron_job_name,
                    status=usage_status,
                    meta={"durationMs": duration_ms},
                )
            except Exception:
                logger.exception("Failed to log cron job run usage event")


async def _rebuild_all_routing_caches() -> None:
    """Nightly job: rebuild the agent routing prompt cache for every user."""
    try:
        from app.services.agent_prompt_cache_service import rebuild_all_prompt_caches
        await rebuild_all_prompt_caches()
    except Exception:
        logger.exception("Nightly agent routing cache rebuild failed")
    try:
        cutoff = datetime.now(timezone.utc) - timedelta(days=30)
        n_wf = await prisma.workflowcrondedupe.delete_many(where={"createdAt": {"lt": cutoff}})
        n_cj = await prisma.cronjobdedupe.delete_many(where={"createdAt": {"lt": cutoff}})
        if n_wf or n_cj:
            logger.info(
                "Pruned cron dedupe rows older than 30 days: %d workflow(s), %d cron job(s)",
                n_wf,
                n_cj,
            )
    except Exception:
        logger.exception("Cron dedupe retention prune failed")


async def _poll_pending_meeting_recordings() -> None:
    """Hourly job: sync all pending meeting recordings from the last 24 hours."""
    try:
        from app.services.calendar_service import sync_all_pending_meeting_recordings
        result = await sync_all_pending_meeting_recordings()
        logger.info(
            "Hourly meeting recording poll completed: %d item(s) synced",
            result.get("count", 0),
        )
    except Exception:
        logger.exception("Hourly meeting recording poll failed")


async def _execute_workflow_cron(workflow_id: str) -> None:
    start_time = time.perf_counter()
    workflow_name: str | None = None
    workflow_user_id: str | None = None
    usage_status = "error"
    log_usage_event = True

    wf = None
    try:
        wf = await prisma.workflow.find_unique(
            where={"id": workflow_id},
            include={"user": True},  # type: ignore[arg-type]
        )
        if wf is None:
            return
        workflow_name = wf.name  # type: ignore[assignment]
        workflow_user_id = wf.userId  # type: ignore[assignment]
        if not wf.enabled or wf.triggerType != "cron":
            usage_status = "ok"
            return

        wf_tz = getattr(wf, "timezone", None) or _user_tz(getattr(wf, "user", None))
        if wf_tz == "Asia/Calcutta":
            wf_tz = "UTC"
        expr = getattr(wf, "cronExpression", None) or ""
        if not expr:
            usage_status = "ok"
            return
        dedupe_key, bucket = _cron_schedule_dedupe_key(expr, wf_tz, workflow_id)
        try:
            await prisma.workflowcrondedupe.create(
                data={"workflowId": workflow_id, "dedupeKey": dedupe_key}
            )
        except UniqueViolationError:
            log_usage_event = False
            logger.info(
                "Skipping workflow cron %s (%s); another instance claimed minute UTC %s",
                wf.name,
                wf.id,
                bucket,
            )
            return

        logger.info("Executing workflow cron %s (%s)", wf.name, wf.id)

        from app.services.workflow_service import run_workflow

        await run_workflow(
            user_id=wf.userId,  # type: ignore[arg-type]
            workflow_id=workflow_id,
            skip_usage_log=True,
        )
        logger.info("Workflow cron %s completed", wf.name)
        usage_status = "ok"
    except Exception:
        if wf is not None:
            logger.exception("Workflow cron %s failed", wf.name)
        else:
            logger.exception("Workflow cron %s failed", workflow_id)
        usage_status = "error"
    finally:
        if log_usage_event:
            duration_ms = int((time.perf_counter() - start_time) * 1000)
            try:
                from app.services.workflow_service import _log_workflow_run_best_effort

                await _log_workflow_run_best_effort(
                    user_id=workflow_user_id,
                    workflow_id=workflow_id,
                    workflow_name=workflow_name,
                    status=usage_status,
                    meta={"durationMs": duration_ms},
                )
            except Exception:
                logger.exception("Failed to log workflow cron usage event")
