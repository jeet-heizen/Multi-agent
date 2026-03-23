import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from prisma import Prisma

# Use a generous timeout so long-running requests (LLM calls, web searches)
# don't cause Prisma engine connections to time out mid-request.
prisma = Prisma(http={"timeout": httpx.Timeout(60.0, connect=10.0)})
logger = logging.getLogger(__name__)


@asynccontextmanager
async def prisma_lifespan(_: object) -> AsyncIterator[None]:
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
        from app.services.cron_service import shutdown_scheduler

        await shutdown_scheduler()
        await prisma.disconnect()

