from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from prisma import Prisma

prisma = Prisma()


@asynccontextmanager
async def prisma_lifespan(_: object) -> AsyncIterator[None]:
    await prisma.connect()
    try:
        # Lazy import to avoid circular import at module load time
        from app.services.agent_library.service import ensure_starter_templates
        from app.services.cron_service import init_scheduler, shutdown_scheduler

        await ensure_starter_templates()
        await init_scheduler()
        yield
    finally:
        from app.services.cron_service import shutdown_scheduler

        await shutdown_scheduler()
        await prisma.disconnect()

