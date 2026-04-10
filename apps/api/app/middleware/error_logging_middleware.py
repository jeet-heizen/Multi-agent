from __future__ import annotations

import traceback
from collections.abc import Awaitable, Callable
from uuid import uuid4

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp

from app.core.security import AccessTokenError, verify_access_token
from app.services.execution_logger import execution_logger


def _resolve_user_id(request: Request) -> str | None:
    user_id = getattr(request.state, "user_id", None)
    if user_id:
        return user_id

    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        if token:
            try:
                return verify_access_token(token)
            except AccessTokenError:
                pass

    query_token = request.query_params.get("token")
    if query_token:
        try:
            return verify_access_token(query_token)
        except AccessTokenError:
            pass

    query_user_id = request.query_params.get("userId")
    if query_user_id:
        return query_user_id

    header_user_id = request.headers.get("x-user-id")
    if header_user_id:
        return header_user_id

    return None


def _new_object_id() -> str:
    # Prisma ObjectId fields expect a 24-char hex string.
    return uuid4().hex[:24]


class ErrorLoggingMiddleware(BaseHTTPMiddleware):
    """Capture system-wide HTTP 500 failures into ExecutionLogger."""

    def __init__(self, app: ASGIApp) -> None:
        super().__init__(app)

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        user_id = _resolve_user_id(request)
        run_id = f"http-500-{uuid4().hex}"
        conversation_id = getattr(request.state, "conversation_id", None) or _new_object_id()

        try:
            response = await call_next(request)

            # Catch explicit 500 responses that did not raise from middleware perspective.
            if response.status_code == 500:
                await execution_logger.log_for_user(
                    user_id=user_id,
                    run_id=run_id,
                    event_type="ERROR",
                    content={
                        "error": "HTTP 500 Internal Server Error response",
                        "errorType": "HTTP500Response",
                        "stackTrace": None,
                        "context": {
                            "statusCode": 500,
                            "method": request.method,
                            "url": str(request.url),
                        },
                    },
                    conversation_id=conversation_id,
                    turn_index=getattr(request.state, "turn_index", 0),
                    agent_id=getattr(request.state, "agent_id", None),
                    agent_name=getattr(request.state, "agent_name", None),
                )

            return response
        except Exception as exc:
            stack_trace = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
            await execution_logger.log_for_user(
                user_id=user_id,
                run_id=run_id,
                event_type="ERROR",
                content={
                    "error": str(exc),
                    "errorType": type(exc).__name__,
                    "stackTrace": stack_trace,
                    "context": {
                        "statusCode": 500,
                        "method": request.method,
                        "url": str(request.url),
                    },
                },
                conversation_id=conversation_id,
                turn_index=getattr(request.state, "turn_index", 0),
                agent_id=getattr(request.state, "agent_id", None),
                agent_name=getattr(request.state, "agent_name", None),
            )
            raise
