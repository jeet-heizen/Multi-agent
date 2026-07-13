import logging
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.settings import settings
from app.db.client import prisma_lifespan
from app.middleware.error_logging_middleware import ErrorLoggingMiddleware

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s — %(message)s",
)

# Execution-logging trace output is verbose and only relevant to the internal
# evaluator/self-improving pipeline. Keep it quiet unless explicitly debugging.
logging.getLogger("execution_logging").setLevel(logging.ERROR)
logging.getLogger("app.services.execution_logger").setLevel(logging.ERROR)


def _configure_langsmith() -> None:
    os.environ.setdefault("LANGSMITH_TRACING", settings.LANGSMITH_TRACING)
    os.environ.setdefault("LANGSMITH_ENDPOINT", settings.LANGSMITH_ENDPOINT)
    os.environ.setdefault("LANGSMITH_PROJECT", settings.LANGSMITH_PROJECT)
    if settings.LANGSMITH_API_KEY:
        os.environ.setdefault("LANGSMITH_API_KEY", settings.LANGSMITH_API_KEY)


def create_app() -> FastAPI:
    _configure_langsmith()
    app = FastAPI(title=settings.APP_NAME, lifespan=prisma_lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.add_middleware(ErrorLoggingMiddleware)

    app.include_router(api_router)
    return app


app = create_app()
