"""Workflow creation session API — Phase 1 of deterministic workflow building."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from prisma.models import User

from app.api.deps import get_current_user
from app.schemas.workflows import WorkflowCreationSessionPublic, WorkflowSessionCreateRequest
from app.services.workflow_capabilities_service import build_capabilities_snapshot
from app.services.workflow_creation_service import (
    WorkflowCreationError,
    create_session,
    get_active_session_for_conversation,
    get_session,
)


router = APIRouter()


def _to_public(session: object) -> WorkflowCreationSessionPublic:
    return WorkflowCreationSessionPublic(
        id=session.id,  # type: ignore[union-attr]
        conversationId=session.conversationId,  # type: ignore[union-attr]
        status=session.status,  # type: ignore[union-attr]
        rawPrompt=session.rawPrompt,  # type: ignore[union-attr]
        capabilitiesSnapshot=session.capabilitiesSnapshot,  # type: ignore[union-attr]
        clarificationResult=getattr(session, "clarificationResult", None),
        planJson=getattr(session, "planJson", None),
        provisioningResult=getattr(session, "provisioningResult", None),
        workflowId=getattr(session, "workflowId", None),
        verificationResult=getattr(session, "verificationResult", None),
        secretsRequired=getattr(session, "secretsRequired", []) or [],
        testRunResult=getattr(session, "testRunResult", None),
        errorMessage=getattr(session, "errorMessage", None),
        createdAt=session.createdAt,  # type: ignore[union-attr]
        updatedAt=session.updatedAt,  # type: ignore[union-attr]
    )


@router.post("", response_model=WorkflowCreationSessionPublic, status_code=status.HTTP_201_CREATED)
async def post_session(
    payload: WorkflowSessionCreateRequest,
    current_user: User = Depends(get_current_user),
) -> WorkflowCreationSessionPublic:
    """
    Create a new workflow creation session.

    Capabilities are fetched automatically for the current user.
    """
    capabilities = await build_capabilities_snapshot(user_id=current_user.id)
    try:
        session = await create_session(
            user_id=current_user.id,
            conversation_id=payload.conversationId,
            raw_prompt=payload.rawPrompt,
            capabilities=capabilities,
        )
    except WorkflowCreationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )
    return _to_public(session)


@router.get("/active", response_model=WorkflowCreationSessionPublic | None)
async def get_active_session(
    conversation_id: str,
    current_user: User = Depends(get_current_user),
) -> WorkflowCreationSessionPublic | None:
    """
    Get the active (in-progress) workflow creation session for a conversation.

    Returns null if no active session exists.
    """
    session = await get_active_session_for_conversation(
        conversation_id=conversation_id,
        user_id=current_user.id,
    )
    if session is None:
        return None
    return _to_public(session)


@router.get("/{session_id}", response_model=WorkflowCreationSessionPublic)
async def get_session_by_id(
    session_id: str,
    current_user: User = Depends(get_current_user),
) -> WorkflowCreationSessionPublic:
    """Get a workflow creation session by ID."""
    session = await get_session(session_id=session_id, user_id=current_user.id)
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Session not found",
        )
    return _to_public(session)
