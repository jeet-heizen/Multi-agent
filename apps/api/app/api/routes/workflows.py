import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status

logger = logging.getLogger(__name__)
from fastapi.responses import StreamingResponse
from prisma.models import User
from pydantic import BaseModel

from app.api.deps import get_current_user
from app.schemas.workflows import (
    WorkflowCreateRequest,
    WorkflowPublic,
    WorkflowRunPublic,
    WorkflowRunResponse,
    WorkflowUpdateRequest,
)
from app.services.workflow_service import (
    WorkflowError,
    _scan_graph_for_secret_refs,
    ai_edit_workflow,
    generate_workflow_clarifications,
    generate_workflow_description,
    create_workflow,
    delete_workflow,
    get_workflow,
    list_workflow_runs,
    list_workflows,
    rerun_workflow_node,
    run_workflow,
    stream_workflow_run,
    update_workflow,
)
from app.services.secrets_service import list_secrets
from app.db.client import prisma

router = APIRouter()


def _parse_graph_field(raw: Any) -> Any:
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return raw
    return raw


def _to_public(wf: object) -> WorkflowPublic:
    return WorkflowPublic(
        id=wf.id,  # type: ignore[union-attr]
        name=wf.name,  # type: ignore[union-attr]
        description=getattr(wf, "description", None) or None,
        graph=_parse_graph_field(wf.graph),  # type: ignore[union-attr]
        enabled=wf.enabled,  # type: ignore[union-attr]
        triggerType=wf.triggerType,  # type: ignore[union-attr]
        cronExpression=wf.cronExpression,  # type: ignore[union-attr]
        timezone=getattr(wf, "timezone", None),
        createdAt=wf.createdAt,  # type: ignore[union-attr]
        updatedAt=wf.updatedAt,  # type: ignore[union-attr]
    )


def _run_to_public(r: object, *, costs: dict[str, float] | None = None) -> WorkflowRunPublic:
    output = r.output  # type: ignore[union-attr]
    if isinstance(output, str):
        try:
            output = json.loads(output)
        except (json.JSONDecodeError, TypeError):
            pass

    llm = float((costs or {}).get("llm", 0.0))
    xapi = float((costs or {}).get("xapi", 0.0))
    total = llm + xapi

    return WorkflowRunPublic(
        id=r.id,  # type: ignore[union-attr]
        workflowId=r.workflowId,  # type: ignore[union-attr]
        status=r.status,  # type: ignore[union-attr]
        output=output,
        isTrial=getattr(r, "isTrial", False),
        startedAt=r.startedAt,  # type: ignore[union-attr]
        finishedAt=r.finishedAt,  # type: ignore[union-attr]
        totalCostDollars=total if total > 0 else None,
        llmCostDollars=llm if llm > 0 else None,
        xApiCostDollars=xapi if xapi > 0 else None,
    )


async def _best_effort_run_costs(
    *, user_id: str, runs: list[object]
) -> dict[str, dict[str, float]]:
    if not runs:
        return {}

    now = datetime.now(timezone.utc)
    intervals = []
    for r in runs:
        start = getattr(r, "startedAt", None)
        if start is None:
            continue
        end = getattr(r, "finishedAt", None) or now
        intervals.append((getattr(r, "id", ""), start, end))

    intervals.sort(key=lambda x: x[1])
    if not intervals:
        return {}

    min_start = intervals[0][1]
    max_end = max(e for _, _, e in intervals)

    llm_logs = await prisma.tokenusagelog.find_many(
        where={
            "userId": user_id,
            "reason": "workflow",
            "createdAt": {"gte": min_start, "lte": max_end},
        },
        order={"createdAt": "asc"},
        take=20000,
    )
    x_logs = await prisma.xapitokenusage.find_many(
        where={
            "userId": user_id,
            "createdAt": {"gte": min_start, "lte": max_end},
        },
        order={"createdAt": "asc"},
        take=20000,
    )

    acc: dict[str, dict[str, float]] = {}
    for rid, _, _ in intervals:
        if rid:
            acc[rid] = {"llm": 0.0, "xapi": 0.0}

    llm_idx = 0
    for l in llm_logs or []:
        dt = getattr(l, "createdAt", None)
        if dt is None:
            continue
        while llm_idx < len(intervals) and dt > intervals[llm_idx][2]:
            llm_idx += 1
        if llm_idx >= len(intervals):
            break
        rid, start, end = intervals[llm_idx]
        if start <= dt <= end and rid in acc:
            cents = float(getattr(l, "costCents", 0.0) or 0.0)
            acc[rid]["llm"] += cents / 100.0

    x_idx = 0
    for l in x_logs or []:
        dt = getattr(l, "createdAt", None)
        if dt is None:
            continue
        while x_idx < len(intervals) and dt > intervals[x_idx][2]:
            x_idx += 1
        if x_idx >= len(intervals):
            break
        rid, start, end = intervals[x_idx]
        if start <= dt <= end and rid in acc:
            dollars = float(getattr(l, "costDollars", 0.0) or 0.0)
            acc[rid]["xapi"] += dollars

    # Drop empty
    return {
        rid: v
        for rid, v in acc.items()
        if (v.get("llm", 0.0) or 0.0) > 0 or (v.get("xapi", 0.0) or 0.0) > 0
    }


@router.get("", response_model=list[WorkflowPublic])
async def get_workflows(current_user: User = Depends(get_current_user)) -> list[WorkflowPublic]:
    workflows = await list_workflows(user_id=current_user.id)
    return [_to_public(wf) for wf in workflows]


@router.post("", response_model=WorkflowPublic, status_code=status.HTTP_201_CREATED)
async def post_workflow(
    payload: WorkflowCreateRequest,
    current_user: User = Depends(get_current_user),
) -> WorkflowPublic:
    wf = await create_workflow(
        user_id=current_user.id,
        name=payload.name,
        graph=payload.graph.model_dump(),
        trigger_type=payload.triggerType,
        cron_expression=payload.cronExpression,
        timezone=payload.timezone,
    )
    return _to_public(wf)


class WorkflowClarifyRequest(BaseModel):
    description: str


class WorkflowClarifyQuestion(BaseModel):
    text: str
    options: list[str]


class WorkflowClarifyResponse(BaseModel):
    questions: list[WorkflowClarifyQuestion]


@router.post("/clarify", response_model=WorkflowClarifyResponse)
async def post_workflow_clarify(
    payload: WorkflowClarifyRequest,
    current_user: User = Depends(get_current_user),
) -> WorkflowClarifyResponse:
    """Generate AI-tailored clarifying MCQ questions for a workflow description."""
    questions = await generate_workflow_clarifications(
        user_id=current_user.id,
        description=payload.description,
    )
    return WorkflowClarifyResponse(questions=[WorkflowClarifyQuestion(**q) for q in questions])


@router.get("/{workflow_id}", response_model=WorkflowPublic)
async def get_workflow_by_id(
    workflow_id: str,
    current_user: User = Depends(get_current_user),
) -> WorkflowPublic:
    wf = await get_workflow(user_id=current_user.id, workflow_id=workflow_id)
    if wf is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workflow not found")
    return _to_public(wf)


@router.put("/{workflow_id}", response_model=WorkflowPublic)
async def put_workflow(
    workflow_id: str,
    payload: WorkflowUpdateRequest,
    current_user: User = Depends(get_current_user),
) -> WorkflowPublic:
    data: dict[str, Any] = {}
    if payload.name is not None:
        data["name"] = payload.name
    if payload.description is not None:
        data["description"] = payload.description
    if payload.graph is not None:
        data["graph"] = payload.graph.model_dump()
    if payload.enabled is not None:
        data["enabled"] = payload.enabled
    if payload.triggerType is not None:
        data["triggerType"] = payload.triggerType
    if payload.cronExpression is not None:
        data["cronExpression"] = payload.cronExpression
    if payload.timezone is not None:
        data["timezone"] = payload.timezone

    try:
        wf = await update_workflow(user_id=current_user.id, workflow_id=workflow_id, data=data)
    except WorkflowError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    return _to_public(wf)


@router.delete("/{workflow_id}", status_code=status.HTTP_204_NO_CONTENT)
async def del_workflow(
    workflow_id: str,
    current_user: User = Depends(get_current_user),
) -> None:
    try:
        await delete_workflow(user_id=current_user.id, workflow_id=workflow_id)
    except WorkflowError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


@router.post("/{workflow_id}/generate-description", response_model=WorkflowPublic)
async def post_generate_description(
    workflow_id: str,
    current_user: User = Depends(get_current_user),
) -> WorkflowPublic:
    """Use AI to generate a concise one-line description for the workflow and save it."""
    try:
        wf = await generate_workflow_description(user_id=current_user.id, workflow_id=workflow_id)
    except WorkflowError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    return _to_public(wf)


class WorkflowRunRequest(BaseModel):
    variables: dict[str, Any] | None = None
    dry_run: bool = False


@router.post("/{workflow_id}/run", response_model=WorkflowRunResponse)
async def post_workflow_run(
    workflow_id: str,
    payload: WorkflowRunRequest | None = None,
    current_user: User = Depends(get_current_user),
) -> WorkflowRunResponse:
    variables = payload.variables if payload else None

    # Check for missing secrets before running
    wf = await get_workflow(user_id=current_user.id, workflow_id=workflow_id)
    if wf is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workflow not found")

    missing_secrets: list[str] = []
    try:
        graph = json.loads(wf.graph) if isinstance(wf.graph, str) else wf.graph  # type: ignore[union-attr]
        secret_refs = _scan_graph_for_secret_refs(graph)
        if secret_refs:
            user_secrets = await list_secrets(user_id=current_user.id)
            existing_keys = {s.key for s in user_secrets}
            missing_secrets = sorted(secret_refs - existing_keys)
    except Exception:
        pass  # Don't block run on scan failure

    try:
        r = await run_workflow(
            user_id=current_user.id, workflow_id=workflow_id, variables=variables
        )
    except WorkflowError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return WorkflowRunResponse(run=_run_to_public(r), missingSecrets=missing_secrets)


@router.post("/{workflow_id}/run-stream")
async def post_workflow_run_stream(
    workflow_id: str,
    payload: WorkflowRunRequest | None = None,
    current_user: User = Depends(get_current_user),
) -> StreamingResponse:
    """Stream workflow execution events in real-time (Server-Sent Events).

    Emits JSON events:
      {"type":"node_start","nodeId":"...","nodeType":"..."}
      {"type":"node_done","nodeId":"...","status":"completed"|"failed"|"evaluated","output":{...}}
      {"type":"run_done","runId":"...","status":"completed"|"partially_completed"|"failed"}
    """
    variables = payload.variables if payload else None
    dry_run = payload.dry_run if payload else False

    # Scan for missing secrets (non-blocking, just include in first event)
    missing_secrets: list[str] = []
    try:
        wf = await get_workflow(user_id=current_user.id, workflow_id=workflow_id)
        if wf is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workflow not found")
        graph = json.loads(wf.graph) if isinstance(wf.graph, str) else wf.graph  # type: ignore[union-attr]
        secret_refs = _scan_graph_for_secret_refs(graph)
        if secret_refs:
            user_secrets = await list_secrets(user_id=current_user.id)
            existing_keys = {s.key for s in user_secrets}
            missing_secrets = sorted(secret_refs - existing_keys)
    except HTTPException:
        raise
    except Exception:
        pass

    async def event_stream() -> Any:
        # Emit missing secrets warning first
        if missing_secrets:
            yield f"data: [EVENT]{json.dumps({'type': 'missing_secrets', 'keys': missing_secrets})}\n\n"
        run_done_event: dict | None = None
        try:
            async for event in stream_workflow_run(
                user_id=current_user.id,
                workflow_id=workflow_id,
                variables=variables,
                dry_run=dry_run,
            ):
                if event.get("type") == "run_done":
                    run_done_event = event
                yield f"data: [EVENT]{json.dumps(event)}\n\n"
        except WorkflowError as exc:
            yield f"data: [EVENT]{json.dumps({'type': 'error', 'message': str(exc)})}\n\n"
        except Exception as exc:
            logger.exception("Workflow stream error for %s", workflow_id)
            yield f"data: [EVENT]{json.dumps({'type': 'error', 'message': str(exc)})}\n\n"

        # Self-improvement phase: runs in background so feedback is persisted even if client disconnects
        if run_done_event and run_done_event.get("status") in ("partially_completed", "failed"):
            run_id = run_done_event.get("runId", "")
            run_status = run_done_event.get("status", "failed")
            user_id = current_user.id

            async def _run_self_improvement_background() -> None:
                try:
                    from app.services.workflow_self_improve_service import run_self_improvement

                    stored = await prisma.workflowrun.find_unique(where={"id": run_id})
                    if not stored or not stored.output:
                        return
                    raw = (
                        json.loads(stored.output)
                        if isinstance(stored.output, str)
                        else stored.output
                    )
                    # Handle exception format: {"error": "...", "node_outputs": {...}}
                    node_outputs = raw.get("node_outputs", raw) if isinstance(raw, dict) else raw
                    if not isinstance(node_outputs, dict):
                        return
                    wf = await prisma.workflow.find_unique(where={"id": workflow_id})
                    if not wf:
                        return
                    wf_graph = json.loads(wf.graph) if isinstance(wf.graph, str) else wf.graph
                    async for _ in run_self_improvement(
                        user_id=user_id,
                        workflow_id=workflow_id,
                        run_id=run_id,
                        run_status=run_status,
                        node_outputs=node_outputs,
                        graph=wf_graph,
                    ):
                        pass  # consume; persistence happens inside run_self_improvement
                except Exception as exc:
                    logger.exception(
                        "Self-improvement background task failed for workflow %s", workflow_id
                    )

            asyncio.create_task(_run_self_improvement_background())

        yield "data: [DONE]\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.get("/{workflow_id}/runs", response_model=list[WorkflowRunPublic])
async def get_workflow_runs(
    workflow_id: str,
    current_user: User = Depends(get_current_user),
) -> list[WorkflowRunPublic]:
    wf = await get_workflow(user_id=current_user.id, workflow_id=workflow_id)
    if wf is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workflow not found")
    runs = await list_workflow_runs(workflow_id=workflow_id)
    costs = await _best_effort_run_costs(user_id=current_user.id, runs=runs)
    return [_run_to_public(r, costs=costs.get(getattr(r, "id", ""))) for r in runs]


class RerunNodeRequest(BaseModel):
    nodeId: str


@router.post("/{workflow_id}/runs/{run_id}/rerun-node")
async def post_rerun_node(
    workflow_id: str,
    run_id: str,
    payload: RerunNodeRequest,
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Re-execute a single node from a previous run using that run's upstream outputs."""
    try:
        result = await rerun_workflow_node(
            user_id=current_user.id,
            workflow_id=workflow_id,
            run_id=run_id,
            node_id=payload.nodeId,
        )
        return result
    except WorkflowError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


class WorkflowAiEditRequest(BaseModel):
    instruction: str


@router.post("/{workflow_id}/ai-edit", response_model=WorkflowPublic)
async def post_workflow_ai_edit(
    workflow_id: str,
    payload: WorkflowAiEditRequest,
    current_user: User = Depends(get_current_user),
) -> WorkflowPublic:
    """Use AI to modify the workflow graph from a natural language instruction."""
    try:
        wf = await ai_edit_workflow(
            user_id=current_user.id,
            workflow_id=workflow_id,
            instruction=payload.instruction,
        )
    except WorkflowError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return _to_public(wf)
