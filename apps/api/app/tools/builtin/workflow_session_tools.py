"""Workflow creation session tools — Phase 2 deterministic workflow building."""
import os

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, cast

from pydantic import BaseModel, Field

from app.db.client import prisma
from app.services.workflow_capabilities_service import build_capabilities_snapshot
from app.services.workflow_creation_service import (
    WorkflowCreationError,
    advance_build,
    advance_clarification,
    advance_plan,
    advance_provisioning,
    advance_secrets,
    advance_test_run,
    advance_to_test_running,
    advance_verification,
    create_session,
    fail_session,
    get_active_session_for_conversation,
    get_session,
)
from app.services.workflow_service import (
    WorkflowError,
    _scan_graph_for_secret_refs,
    ai_edit_workflow,
    create_workflow,
    run_workflow,
)
from app.tools.types import ToolContext
from app.tools.builtin.workflows_tools import _validate_built_workflow

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# workflow_session_start
# ---------------------------------------------------------------------------


class WorkflowSessionStartInput(BaseModel):
    raw_prompt: str = Field(
        min_length=1,
        max_length=10000,
        description="The user's workflow request in natural language.",
    )


@dataclass(frozen=True)
class WorkflowSessionStartTool:
    name: str = "workflow_session_start"
    description: str = (
        "Start a new workflow creation session. Call this first when the user asks to create a workflow. "
        "Pass the user's request as raw_prompt. Capabilities are fetched automatically. "
        "Returns session_id for subsequent workflow_session_* calls."
    )
    input_model: type[BaseModel] = WorkflowSessionStartInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        if not ctx.conversation_id:
            return {"error": "No conversation context — cannot create session", "session_id": None}
        p = cast(WorkflowSessionStartInput, payload)
        capabilities = await build_capabilities_snapshot(user_id=ctx.user_id)
        try:
            session = await create_session(
                user_id=ctx.user_id,
                conversation_id=ctx.conversation_id,
                raw_prompt=p.raw_prompt,
                capabilities=capabilities,
            )
        except WorkflowCreationError as exc:
            return {"error": str(exc), "session_id": None}
        return {
            "session_id": session.id,
            "status": session.status,
            "message": "Session created. Proceed to workflow_session_clarify or workflow_session_plan.",
        }


# ---------------------------------------------------------------------------
# workflow_session_get_active
# ---------------------------------------------------------------------------


class WorkflowSessionGetActiveInput(BaseModel):
    pass


@dataclass(frozen=True)
class WorkflowSessionGetActiveTool:
    name: str = "workflow_session_get_active"
    description: str = (
        "Get the active (in-progress) workflow creation session for the current conversation. "
        "Call this at the start of each turn to resume a session. Returns null if no active session."
    )
    input_model: type[BaseModel] = WorkflowSessionGetActiveInput

    async def run(self, ctx: ToolContext, _: BaseModel) -> dict[str, object]:
        if not ctx.conversation_id:
            return {"session": None, "message": "No conversation context"}
        session = await get_active_session_for_conversation(
            conversation_id=ctx.conversation_id,
            user_id=ctx.user_id,
        )
        if session is None:
            return {"session": None, "message": "No active session"}
        return {
            "session": {
                "id": session.id,
                "status": session.status,
                "rawPrompt": session.rawPrompt,
                "workflowId": getattr(session, "workflowId", None),
                "secretsRequired": getattr(session, "secretsRequired", []) or [],
            },
            "message": f"Active session {session.id} in status {session.status}",
        }


# ---------------------------------------------------------------------------
# workflow_session_clarify
# ---------------------------------------------------------------------------


class ClarifyQuestionInput(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    options: list[str] = Field(min_length=2, max_length=6)


class WorkflowSessionClarifyInput(BaseModel):
    session_id: str = Field(description="Session ID from workflow_session_start or workflow_session_get_active.")
    questions: list[ClarifyQuestionInput] = Field(min_length=1, max_length=4)
    preamble: str | None = Field(default=None, max_length=300)


@dataclass(frozen=True)
class WorkflowSessionClarifyTool:
    name: str = "workflow_session_clarify"
    description: str = (
        "Ask 1–4 clarifying questions for a workflow session. Call this in the clarifying stage. "
        "Returns formatted_questions to show the user. After user replies, call workflow_session_submit_clarification."
    )
    input_model: type[BaseModel] = WorkflowSessionClarifyInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        import re
        LETTERS = "ABCDEFGHIJ"
        _LETTER_PREFIX_RE = re.compile(r"^[A-Ja-j][).]\s*")

        p = cast(WorkflowSessionClarifyInput, payload)
        session = await get_session(session_id=p.session_id, user_id=ctx.user_id)
        if session is None:
            return {"error": "Session not found", "formatted_questions": None}
        if session.status != "clarifying":
            return {"error": f"Session is in {session.status}, not clarifying", "formatted_questions": None}

        lines: list[str] = []
        if p.preamble:
            lines.append(p.preamble)
            lines.append("")
        for qi, q in enumerate(p.questions, start=1):
            prefix = f"**{qi}.** " if len(p.questions) > 1 else ""
            lines.append(f"{prefix}{q.question}")
            for oi, opt in enumerate(q.options):
                letter = LETTERS[oi] if oi < len(LETTERS) else str(oi + 1)
                clean_opt = _LETTER_PREFIX_RE.sub("", opt).strip()
                lines.append(f"  **{letter})** {clean_opt}")
            lines.append("")
        lines.append("_Reply with the letter(s) or type your own answer._")
        formatted = "\n".join(lines)

        return {
            "formatted_questions": formatted,
            "question_count": len(p.questions),
            "session_id": p.session_id,
            "next_action": "Show these questions to the user. After they reply, call workflow_session_submit_clarification.",
        }


# ---------------------------------------------------------------------------
# workflow_session_submit_clarification
# ---------------------------------------------------------------------------


class WorkflowSessionSubmitClarificationInput(BaseModel):
    session_id: str = Field(description="Session ID.")
    answers: dict[str, Any] = Field(
        default_factory=dict,
        description="User's answers, e.g. {\"1\": \"A\", \"2\": \"B\"} or {\"1\": \"custom text\"}.",
    )
    assumptions: list[str] = Field(
        default_factory=list,
        description="Assumptions you made when the user didn't specify.",
    )


@dataclass(frozen=True)
class WorkflowSessionSubmitClarificationTool:
    name: str = "workflow_session_submit_clarification"
    description: str = (
        "Submit the user's answers to clarifying questions and advance to planning. "
        "Call this after the user has replied to workflow_session_clarify."
    )
    input_model: type[BaseModel] = WorkflowSessionSubmitClarificationInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(WorkflowSessionSubmitClarificationInput, payload)
        session = await get_session(session_id=p.session_id, user_id=ctx.user_id)
        if session is None:
            return {"error": "Session not found", "advanced": False}
        try:
            await advance_clarification(
                session_id=p.session_id,
                user_id=ctx.user_id,
                questions_asked=[],
                answers=p.answers,
                assumptions=p.assumptions,
            )
        except WorkflowCreationError as exc:
            return {"error": str(exc), "advanced": False}
        return {"advanced": True, "session_id": p.session_id, "status": "planning"}


# ---------------------------------------------------------------------------
# workflow_session_plan
# ---------------------------------------------------------------------------


class WorkflowSessionPlanInput(BaseModel):
    session_id: str = Field(description="Session ID.")
    plan_json: dict[str, Any] = Field(
        description="Structured plan with keys: trigger (type, cron_expression?), steps, required_agents, required_tools, required_skills, output_destination, description.",
    )


@dataclass(frozen=True)
class WorkflowSessionPlanTool:
    name: str = "workflow_session_plan"
    description: str = (
        "Submit the workflow plan and advance to provisioning. "
        "Plan must include: trigger, steps, required_agents, required_tools, required_skills, output_destination, description."
    )
    input_model: type[BaseModel] = WorkflowSessionPlanInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(WorkflowSessionPlanInput, payload)
        session = await get_session(session_id=p.session_id, user_id=ctx.user_id)
        if session is None:
            return {"error": "Session not found", "advanced": False}
        try:
            await advance_plan(
                session_id=p.session_id,
                user_id=ctx.user_id,
                plan_json=p.plan_json,
            )
        except WorkflowCreationError as exc:
            return {"error": str(exc), "advanced": False}
        return {"advanced": True, "session_id": p.session_id, "status": "provisioning"}


# ---------------------------------------------------------------------------
# workflow_session_provision
# ---------------------------------------------------------------------------


class WorkflowSessionProvisionInput(BaseModel):
    session_id: str = Field(description="Session ID.")
    agents_created: list[dict[str, Any]] = Field(
        default_factory=list,
        description="List of agents created, e.g. [{\"id\": \"...\", \"name\": \"...\"}].",
    )
    skills_enabled: list[str] = Field(
        default_factory=list,
        description="List of skill names you enabled via skills_enable_bundled.",
    )
    checklist: list[str] = Field(
        default_factory=list,
        description="Items the user must do manually (e.g. 'Install skill X from catalog').",
    )


@dataclass(frozen=True)
class WorkflowSessionProvisionTool:
    name: str = "workflow_session_provision"
    description: str = (
        "Record provisioning result and advance to building. "
        "Call agents_create and skills_enable_bundled first, then call this with the results."
    )
    input_model: type[BaseModel] = WorkflowSessionProvisionInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(WorkflowSessionProvisionInput, payload)
        session = await get_session(session_id=p.session_id, user_id=ctx.user_id)
        if session is None:
            return {"error": "Session not found", "advanced": False}
        try:
            await advance_provisioning(
                session_id=p.session_id,
                user_id=ctx.user_id,
                agents_created=p.agents_created,
                skills_enabled=p.skills_enabled,
                checklist=p.checklist,
            )
        except WorkflowCreationError as exc:
            return {"error": str(exc), "advanced": False}
        return {"advanced": True, "session_id": p.session_id, "status": "building"}


# ---------------------------------------------------------------------------
# workflow_session_build
# ---------------------------------------------------------------------------


class WorkflowSessionBuildInput(BaseModel):
    session_id: str = Field(description="Session ID.")
    name: str = Field(min_length=1, max_length=200, description="Workflow name.")
    description: str = Field(
        min_length=10,
        max_length=5000,
        description="Full natural-language description for AI graph generation.",
    )
    trigger_type: str = Field(default="manual", pattern="^(manual|cron)$")
    cron_expression: str | None = Field(default=None, max_length=100)


@dataclass(frozen=True)
class WorkflowSessionBuildTool:
    name: str = "workflow_session_build"
    description: str = (
        "Build the workflow from the plan and advance to verifying. "
        "Creates the workflow and uses AI to generate the graph from the description."
    )
    input_model: type[BaseModel] = WorkflowSessionBuildInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(WorkflowSessionBuildInput, payload)
        session = await get_session(session_id=p.session_id, user_id=ctx.user_id)
        if session is None:
            return {"error": "Session not found", "workflow_id": None}

        logger.info(
            "workflow_session_build start session=%s user=%s workflow_name=%r",
            p.session_id,
            ctx.user_id,
            p.name,
        )
        try:
            wf = await create_workflow(
                user_id=ctx.user_id,
                name=p.name,
                graph={"nodes": [], "edges": []},
                trigger_type=p.trigger_type,
                cron_expression=p.cron_expression,
            )
        except WorkflowError as exc:
            await fail_session(session_id=p.session_id, user_id=ctx.user_id, error_message=str(exc))
            logger.exception(
                "workflow_session_build create_workflow failed session=%s user=%s error=%s",
                p.session_id,
                ctx.user_id,
                exc,
            )
            return {"error": str(exc), "workflow_id": None}

        logger.info(
            "workflow_session_build created skeleton workflow_id=%s session=%s",
            wf.id,
            p.session_id,
        )

        max_attempts = 3
        last_error: str | None = None
        validation_issues: list[str] = []

        # Retry loop: if AI generation is invalid, validate and ask the model to fix.
        for attempt in range(1, max_attempts + 1):
            attempt_ctx = f"(attempt {attempt}/{max_attempts})"
            instruction = p.description
            if last_error:
                instruction += f"\n\nPrevious failure {attempt_ctx}:\n{last_error}\n\nFix the workflow graph and regenerate it fully."
            if validation_issues:
                instruction += (
                    f"\n\nValidation issues found {attempt_ctx}:\n"
                    + "\n".join(f"- {iss}" for iss in validation_issues)
                    + "\n\nFix all validation issues and regenerate the full graph."
                )

            logger.info(
                "workflow_session_build ai_edit_workflow start workflow_id=%s session=%s %s",
                wf.id,
                p.session_id,
                attempt_ctx,
            )

            try:
                await ai_edit_workflow(
                    user_id=ctx.user_id,
                    workflow_id=wf.id,
                    instruction=instruction,
                )
            except WorkflowError as exc:
                last_error = str(exc)
                validation_issues = []
                logger.exception(
                    "workflow_session_build ai_edit_workflow WorkflowError workflow_id=%s session=%s %s error=%s",
                    wf.id,
                    p.session_id,
                    attempt_ctx,
                    exc,
                )
                continue
            except Exception as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                validation_issues = []
                logger.exception(
                    "workflow_session_build ai_edit_workflow Exception workflow_id=%s session=%s %s error=%s",
                    wf.id,
                    p.session_id,
                    attempt_ctx,
                    exc,
                )
                continue

            validation_issues = await _validate_built_workflow(ctx.user_id, wf.id)
            if not validation_issues:
                logger.info(
                    "workflow_session_build validation passed workflow_id=%s session=%s attempt=%s",
                    wf.id,
                    p.session_id,
                    attempt,
                )
                last_error = None
                break

            last_error = "Validation failed: generated workflow graph had issues."
            logger.warning(
                "workflow_session_build validation failed workflow_id=%s session=%s attempt=%s issues=%d",
                wf.id,
                p.session_id,
                attempt,
                len(validation_issues),
            )

            # Try again if we still have attempts left.
            if attempt < max_attempts:
                continue

        if last_error:
            # Disable the broken workflow so it won't show as runnable.
            try:
                await prisma.workflow.update(where={"id": wf.id}, data={"enabled": False})
            except Exception:
                logger.exception("workflow_session_build failed to disable workflow_id=%s", wf.id)

            error_message = f"AI graph generation/validation failed: {last_error}"
            await fail_session(session_id=p.session_id, user_id=ctx.user_id, error_message=error_message)
            return {
                "error": error_message,
                "workflow_id": wf.id,
                "url": f"/workflows?id={wf.id}",
                "attempts": max_attempts,
                "validation_issues": validation_issues,
            }

        try:
            await advance_build(
                session_id=p.session_id,
                user_id=ctx.user_id,
                workflow_id=wf.id,
            )
        except WorkflowCreationError as exc:
            logger.exception(
                "workflow_session_build advance_build failed session=%s user=%s workflow_id=%s error=%s",
                p.session_id,
                ctx.user_id,
                wf.id,
                exc,
            )
            return {"error": str(exc), "workflow_id": wf.id}

        logger.info(
            "workflow_session_build success session=%s workflow_id=%s now verifying",
            p.session_id,
            wf.id,
        )
        return {
            "workflow_id": wf.id,
            "url": f"/workflows?id={wf.id}",
            "session_id": p.session_id,
            "status": "verifying",
        }


# ---------------------------------------------------------------------------
# workflow_session_verify
# ---------------------------------------------------------------------------


class WorkflowSessionVerifyInput(BaseModel):
    session_id: str = Field(description="Session ID.")
    passed: bool = Field(description="Whether the workflow fulfills the user's request.")
    issues: list[str] = Field(default_factory=list)
    corrections_made: list[str] = Field(default_factory=list)


@dataclass(frozen=True)
class WorkflowSessionVerifyTool:
    name: str = "workflow_session_verify"
    description: str = (
        "Record verification result and advance to secrets_pending. "
        "Use workflow_verify_intent to check, then call this with the result."
    )
    input_model: type[BaseModel] = WorkflowSessionVerifyInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(WorkflowSessionVerifyInput, payload)
        session = await get_session(session_id=p.session_id, user_id=ctx.user_id)
        if session is None:
            return {"error": "Session not found", "advanced": False}
        try:
            await advance_verification(
                session_id=p.session_id,
                user_id=ctx.user_id,
                passed=p.passed,
                issues=p.issues,
                corrections_made=p.corrections_made,
            )
        except WorkflowCreationError as exc:
            return {"error": str(exc), "advanced": False}
        return {"advanced": True, "session_id": p.session_id, "status": "secrets_pending"}


# ---------------------------------------------------------------------------
# workflow_session_scan_secrets
# ---------------------------------------------------------------------------


class WorkflowSessionScanSecretsInput(BaseModel):
    session_id: str = Field(description="Session ID.")


@dataclass(frozen=True)
class WorkflowSessionScanSecretsTool:
    name: str = "workflow_session_scan_secrets"
    description: str = (
        "Scan the workflow graph for {{SECRET_KEY}} refs and record required secrets. "
        "Call this after workflow_session_verify. Ask user to configure missing secrets."
    )
    input_model: type[BaseModel] = WorkflowSessionScanSecretsInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        from app.db.client import prisma

        p = cast(WorkflowSessionScanSecretsInput, payload)
        session = await get_session(session_id=p.session_id, user_id=ctx.user_id)
        if session is None:
            return {"error": "Session not found", "secrets_required": []}
        workflow_id = getattr(session, "workflowId", None)
        if not workflow_id:
            return {"error": "No workflow in session", "secrets_required": []}

        wf = await prisma.workflow.find_unique(where={"id": workflow_id})
        if wf is None or wf.userId != ctx.user_id:
            return {"error": "Workflow not found", "secrets_required": []}

        import json
        graph = json.loads(wf.graph) if isinstance(wf.graph, str) else (wf.graph or {})
        secrets_required = list(_scan_graph_for_secret_refs(graph))

        try:
            await advance_secrets(
                session_id=p.session_id,
                user_id=ctx.user_id,
                secrets_required=secrets_required,
            )
        except WorkflowCreationError:
            pass

        return {
            "secrets_required": secrets_required,
            "session_id": p.session_id,
            "message": f"Configure these in Settings → Secrets: {secrets_required}" if secrets_required else "No secrets required.",
        }


# ---------------------------------------------------------------------------
# workflow_session_test_run
# ---------------------------------------------------------------------------


class WorkflowSessionTestRunInput(BaseModel):
    session_id: str = Field(description="Session ID.")
    run_test: bool = Field(
        default=False,
        description="Whether to execute the final test run. Set false to skip testing and complete the session.",
    )
    sample_variables: dict[str, Any] = Field(
        default_factory=dict,
        description="Optional sample variable values for the start node.",
    )


@dataclass(frozen=True)
class WorkflowSessionTestRunTool:
    name: str = "workflow_session_test_run"
    description: str = (
        "Final testing phase (configurable): run once with sample variables OR skip test, then advance to completed. "
        "Call this after user has configured required secrets (or if none needed)."
    )
    input_model: type[BaseModel] = WorkflowSessionTestRunInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(WorkflowSessionTestRunInput, payload)
        session = await get_session(session_id=p.session_id, user_id=ctx.user_id)
        if session is None:
            return {"error": "Session not found", "run_id": None}
        workflow_id = getattr(session, "workflowId", None)
        if not workflow_id:
            return {"error": "No workflow in session", "run_id": None}

        # Allow callers to explicitly skip test execution and still close the session.
        if not p.run_test:
            try:
                await advance_test_run(
                    session_id=p.session_id,
                    user_id=ctx.user_id,
                    run_id="skipped",
                    status="skipped",
                    output_summary={"status": "skipped", "reason": "test_run_disabled"},
                )
            except WorkflowCreationError as exc:
                return {"error": str(exc), "run_id": None, "status": "skipped"}

            return {
                "run_id": None,
                "status": "skipped",
                "session_id": p.session_id,
                "completed": True,
                "message": "Final test phase skipped (run_test=false). Workflow creation complete.",
            }

        try:
            await advance_to_test_running(session_id=p.session_id, user_id=ctx.user_id)
        except WorkflowCreationError:
            pass

        try:
            run = await run_workflow(
                user_id=ctx.user_id,
                workflow_id=workflow_id,
                variables=p.sample_variables,
            )
        except WorkflowError as exc:
            await fail_session(session_id=p.session_id, user_id=ctx.user_id, error_message=str(exc))
            return {
                "error": str(exc) if os.environ.get("FASTAPI_DEBUG", "").lower() == "true" else "Workflow execution failed",
                "run_id": None,
            }

        output_summary: dict[str, Any] = {"status": run.status}
        if hasattr(run, "output") and run.output:
            raw = run.output
            if isinstance(raw, str):
                import json
                try:
                    raw = json.loads(raw)
                except Exception:
                    raw = {"raw": str(raw)[:500]}
            if isinstance(raw, dict):
                output_summary["node_count"] = len(raw)
                output_summary["has_errors"] = any(
                    isinstance(v, dict) and v.get("status") == "failed"
                    for v in raw.values()
                )

        try:
            await advance_test_run(
                session_id=p.session_id,
                user_id=ctx.user_id,
                run_id=run.id,
                status=run.status,
                output_summary=output_summary,
            )
        except WorkflowCreationError as exc:
            return {"error": str(exc), "run_id": run.id, "status": run.status}

        return {
            "run_id": run.id,
            "status": run.status,
            "session_id": p.session_id,
            "completed": True,
            "message": f"Test run {run.status}. Workflow creation complete.",
        }
