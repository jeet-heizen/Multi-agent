"""Smart Workflow Builder API routes.

POST /workflow-builder          — start a new builder session, returns {session_id}
GET  /workflow-builder/{id}/stream — SSE stream of builder events
POST /workflow-builder/{id}/clarify — submit MCQ answers to resume a paused session
GET  /workflow-builder/{id}/status  — lightweight poll for session status
"""

from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from prisma.models import User
from pydantic import BaseModel

from app.api.deps import get_current_user
from app.services.workflow_builder_agent import (
    start_builder_session,
    submit_clarification_answers,
    stream_builder_events,
    get_session,
)

logger = logging.getLogger(__name__)
router = APIRouter()


# ---------------------------------------------------------------------------
# Request / Response models
# ---------------------------------------------------------------------------

class StartBuilderRequest(BaseModel):
    prompt: str


class StartBuilderResponse(BaseModel):
    session_id: str


class ClarifyRequest(BaseModel):
    answers: dict[str, str]


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("", response_model=StartBuilderResponse, status_code=status.HTTP_201_CREATED)
async def post_start_builder(
    payload: StartBuilderRequest,
    current_user: User = Depends(get_current_user),
) -> StartBuilderResponse:
    """Start a new Smart Builder session. Returns a session_id to connect to the SSE stream."""
    if not payload.prompt.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="prompt is required")

    session_id = await start_builder_session(
        user_id=current_user.id,
        raw_prompt=payload.prompt.strip(),
    )
    return StartBuilderResponse(session_id=session_id)


@router.get("/{session_id}/stream")
async def get_builder_stream(
    session_id: str,
    current_user: User = Depends(get_current_user),
) -> StreamingResponse:
    """SSE stream for a builder session.

    Emits JSON events framed as: data: [EVENT]{...}\\n\\n
    Closes with: data: [DONE]\\n\\n
    """
    async def event_generator() -> Any:
        try:
            async for evt in stream_builder_events(session_id):
                yield f"data: [EVENT]{json.dumps(evt)}\n\n"
        except Exception as exc:
            logger.exception("Builder stream error for session %s", session_id)
            yield f"data: [EVENT]{json.dumps({'type': 'error', 'message': str(exc)})}\n\n"
        finally:
            yield "data: [DONE]\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.post("/{session_id}/clarify", status_code=status.HTTP_200_OK)
async def post_builder_clarify(
    session_id: str,
    payload: ClarifyRequest,
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    """Submit MCQ answers to resume a paused builder session."""
    ok = await submit_clarification_answers(
        session_id=session_id,
        answers=payload.answers,
    )
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Builder session not found or already completed",
        )
    return {"status": "ok"}


@router.get("/{session_id}/status")
async def get_builder_status(
    session_id: str,
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Return the current in-memory status of a builder session."""
    from app.db.client import prisma

    try:
        rec = await prisma.workflowbuildersession.find_first(
            where={"userId": current_user.id}
        )
        if rec and rec.status:
            return {
                "session_id": session_id,
                "status": rec.status,
                "workflow_id": rec.workflowId,
            }
    except Exception:
        pass

    session = get_session(session_id)
    if not session:
        return {"session_id": session_id, "status": "unknown"}
    return {"session_id": session_id, "status": "running"}
