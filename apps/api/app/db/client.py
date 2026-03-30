import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
from prisma import Prisma

# Use a generous timeout so long-running requests (LLM calls, web searches)
# don't cause Prisma engine connections to time out mid-request.
prisma = Prisma(http={"timeout": httpx.Timeout(60.0, connect=10.0)})
logger = logging.getLogger(__name__)


# Queue for thread-safe execution logging (LangChain callbacks run in threads)
_log_queue: asyncio.Queue[dict[str, Any] | None] | None = None


def get_log_queue() -> asyncio.Queue[dict[str, Any] | None]:
    global _log_queue
    if _log_queue is None:
        raise RuntimeError("Log queue not initialized")
    return _log_queue


async def _process_log_queue() -> None:
    """Background task to process logs from the queue."""
    global _log_queue
    if _log_queue is None:
        return

    while True:
        try:
            data = await _log_queue.get()
            if data is None:
                break
            from app.services.execution_logger import _persist_execution_log

            await _persist_execution_log(data)
            _log_queue.task_done()
        except Exception:
            logger.exception("Error processing log queue")


@asynccontextmanager
async def prisma_lifespan(_: object) -> AsyncIterator[None]:
    global _log_queue

    # Initialize the log queue for thread-safe execution logging
    _log_queue = asyncio.Queue(maxsize=10000)

    # Start the background task to process logs from the queue
    queue_task = asyncio.create_task(_process_log_queue())

    await prisma.connect()
    try:
        # Lazy import to avoid circular import at module load time
        from app.services.agent_library.service import ensure_starter_templates
        from app.services.cron_service import init_scheduler, shutdown_scheduler
        from app.services.workflow_library.workflow_template_service import ensure_starter_workflow_templates

        try:
            await ensure_starter_templates()
        except Exception as exc:
            logger.warning("ensure_starter_templates failed (non-fatal): %s", exc)

        try:
            await ensure_starter_workflow_templates()
        except Exception as exc:
            logger.warning("ensure_starter_workflow_templates failed (non-fatal): %s", exc)

        try:
            await init_scheduler()
        except Exception as exc:
            logger.warning("init_scheduler failed (non-fatal): %s", exc)

        try:
            from app.services.tool_docs_index_service import check_and_reindex_tool_docs
            await check_and_reindex_tool_docs()
        except Exception as exc:
            logger.warning("check_and_reindex_tool_docs failed (non-fatal): %s", exc)

        yield
    finally:
        # Signal the queue processor to stop
        await _log_queue.put(None)
        await queue_task

        from app.services.cron_service import shutdown_scheduler

        await shutdown_scheduler()
        await prisma.disconnect()

