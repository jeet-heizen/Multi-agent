"""Workflow creation session service — state machine for deterministic workflow building."""

from __future__ import annotations

import json
from typing import Any

from app.db.client import prisma


class WorkflowCreationError(Exception):
    pass


# Valid status transitions
_STATUS_ORDER = [
    "clarifying",
    "planning",
    "provisioning",
    "building",
    "verifying",
    "secrets_pending",
    "test_running",
    "completed",
    "failed",
]


def _validate_status_transition(current: str, next_status: str) -> None:
    """Ensure we only advance forward in the state machine."""
    if next_status == "failed":
        return
    try:
        curr_idx = _STATUS_ORDER.index(current)
        next_idx = _STATUS_ORDER.index(next_status)
        if next_idx <= curr_idx:
            raise WorkflowCreationError(
                f"Cannot transition from {current} to {next_status}"
            )
    except ValueError:
        raise WorkflowCreationError(f"Invalid status: {next_status}")


async def create_session(
    *,
    user_id: str,
    conversation_id: str,
    raw_prompt: str,
    capabilities: dict[str, Any],
) -> object:
    """Create a new workflow creation session. Status starts as 'clarifying'."""
    # Verify conversation belongs to user
    conv = await prisma.conversation.find_unique(
        where={"id": conversation_id}
    )
    if conv is None or conv.userId != user_id:
        raise WorkflowCreationError("Conversation not found")

    return await prisma.workflowcreationsession.create(
        data={
            "userId": user_id,
            "conversationId": conversation_id,
            "status": "clarifying",
            "rawPrompt": raw_prompt,
            "capabilitiesSnapshot": json.dumps(capabilities),
        }
    )


async def get_session(*, session_id: str, user_id: str) -> object | None:
    """Get a session by ID, ensuring it belongs to the user."""
    session = await prisma.workflowcreationsession.find_unique(
        where={"id": session_id}
    )
    if session is None or session.userId != user_id:
        return None
    return session


async def get_active_session_for_conversation(
    *, conversation_id: str, user_id: str
) -> object | None:
    """Get the in-progress session for a conversation, if any."""
    in_progress = [
        "clarifying",
        "planning",
        "provisioning",
        "building",
        "verifying",
        "secrets_pending",
        "test_running",
    ]
    session = await prisma.workflowcreationsession.find_first(
        where={
            "conversationId": conversation_id,
            "userId": user_id,
            "status": {"in": in_progress},
        },
        order={"createdAt": "desc"},
    )
    return session


async def advance_clarification(
    *,
    session_id: str,
    user_id: str,
    questions_asked: list[dict[str, Any]],
    answers: dict[str, Any],
    assumptions: list[str],
) -> object:
    """Persist clarification result and advance to planning."""
    session = await get_session(session_id=session_id, user_id=user_id)
    if session is None:
        raise WorkflowCreationError("Session not found")

    _validate_status_transition(session.status, "planning")

    clarification_result = {
        "questions_asked": questions_asked,
        "answers": answers,
        "assumptions": assumptions,
    }
    return await prisma.workflowcreationsession.update(
        where={"id": session_id},
        data={
            "clarificationResult": json.dumps(clarification_result),
            "status": "planning",
        },
    )


async def advance_plan(
    *,
    session_id: str,
    user_id: str,
    plan_json: dict[str, Any],
) -> object:
    """Persist plan and advance to provisioning."""
    session = await get_session(session_id=session_id, user_id=user_id)
    if session is None:
        raise WorkflowCreationError("Session not found")

    _validate_status_transition(session.status, "provisioning")

    # Basic validation: plan should have expected keys
    if "trigger" not in plan_json or "steps" not in plan_json:
        raise WorkflowCreationError("Plan must include 'trigger' and 'steps'")

    return await prisma.workflowcreationsession.update(
        where={"id": session_id},
        data={
            "planJson": json.dumps(plan_json),
            "status": "provisioning",
        },
    )


async def advance_provisioning(
    *,
    session_id: str,
    user_id: str,
    agents_created: list[dict[str, Any]],
    skills_enabled: list[str],
    checklist: list[str],
) -> object:
    """Persist provisioning result and advance to building."""
    session = await get_session(session_id=session_id, user_id=user_id)
    if session is None:
        raise WorkflowCreationError("Session not found")

    _validate_status_transition(session.status, "building")

    provisioning_result = {
        "agents_created": agents_created,
        "skills_enabled": skills_enabled,
        "checklist": checklist,
    }
    return await prisma.workflowcreationsession.update(
        where={"id": session_id},
        data={
            "provisioningResult": json.dumps(provisioning_result),
            "status": "building",
        },
    )


async def advance_build(
    *,
    session_id: str,
    user_id: str,
    workflow_id: str,
) -> object:
    """Persist workflow ID and advance to verifying."""
    session = await get_session(session_id=session_id, user_id=user_id)
    if session is None:
        raise WorkflowCreationError("Session not found")

    _validate_status_transition(session.status, "verifying")

    return await prisma.workflowcreationsession.update(
        where={"id": session_id},
        data={
            "workflowId": workflow_id,
            "status": "verifying",
        },
    )


async def advance_verification(
    *,
    session_id: str,
    user_id: str,
    passed: bool,
    issues: list[str],
    corrections_made: list[str],
) -> object:
    """Persist verification result and advance to secrets_pending or completed."""
    session = await get_session(session_id=session_id, user_id=user_id)
    if session is None:
        raise WorkflowCreationError("Session not found")

    next_status = "secrets_pending"  # Will scan secrets next
    verification_result = {
        "passed": passed,
        "issues": issues,
        "corrections_made": corrections_made,
    }
    return await prisma.workflowcreationsession.update(
        where={"id": session_id},
        data={
            "verificationResult": json.dumps(verification_result),
            "status": next_status,
        },
    )


async def advance_secrets(
    *,
    session_id: str,
    user_id: str,
    secrets_required: list[str],
) -> object:
    """Set required secrets and keep status as secrets_pending (user must configure)."""
    session = await get_session(session_id=session_id, user_id=user_id)
    if session is None:
        raise WorkflowCreationError("Session not found")

    return await prisma.workflowcreationsession.update(
        where={"id": session_id},
        data={
            "secretsRequired": secrets_required,
            "status": "secrets_pending",
        },
    )


async def advance_test_run(
    *,
    session_id: str,
    user_id: str,
    run_id: str,
    status: str,
    output_summary: dict[str, Any],
) -> object:
    """Persist test run result and advance to completed."""
    session = await get_session(session_id=session_id, user_id=user_id)
    if session is None:
        raise WorkflowCreationError("Session not found")

    _validate_status_transition(session.status, "completed")

    test_run_result = {
        "run_id": run_id,
        "status": status,
        "output_summary": output_summary,
    }
    return await prisma.workflowcreationsession.update(
        where={"id": session_id},
        data={
            "testRunResult": json.dumps(test_run_result),
            "status": "completed",
        },
    )


async def advance_to_test_running(
    *,
    session_id: str,
    user_id: str,
) -> object:
    """Mark session as test_running (before executing the test run)."""
    session = await get_session(session_id=session_id, user_id=user_id)
    if session is None:
        raise WorkflowCreationError("Session not found")

    _validate_status_transition(session.status, "test_running")

    return await prisma.workflowcreationsession.update(
        where={"id": session_id},
        data={"status": "test_running"},
    )


async def fail_session(
    *,
    session_id: str,
    user_id: str,
    error_message: str,
) -> object:
    """Mark session as failed."""
    session = await get_session(session_id=session_id, user_id=user_id)
    if session is None:
        raise WorkflowCreationError("Session not found")

    return await prisma.workflowcreationsession.update(
        where={"id": session_id},
        data={
            "status": "failed",
            "errorMessage": error_message,
        },
    )
