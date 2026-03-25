import traceback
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
    variables = payload.variables if payload else None
    dry_run = payload.dry_run if payload else False

    logger.info("STREAM_START workflow_id=%s user_id=%s dry_run=%s", workflow_id, current_user.id, dry_run)

    missing_secrets: list[str] = []
    try:
        wf = await get_workflow(user_id=current_user.id, workflow_id=workflow_id)
        if wf is None:
            logger.error("WORKFLOW_NOT_FOUND workflow_id=%s user_id=%s", workflow_id, current_user.id)
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workflow not found")

        graph = json.loads(wf.graph) if isinstance(wf.graph, str) else wf.graph
        secret_refs = _scan_graph_for_secret_refs(graph)

        if secret_refs:
            user_secrets = await list_secrets(user_id=current_user.id)
            existing_keys = {s.key for s in user_secrets}
            missing_secrets = sorted(secret_refs - existing_keys)

        logger.info(
            "SECRETS_SCAN workflow_id=%s missing_count=%s",
            workflow_id,
            len(missing_secrets),
        )

    except HTTPException:
        logger.exception("HTTP_EXCEPTION during workflow setup workflow_id=%s", workflow_id)
        raise
    except Exception:
        logger.exception("SETUP_ERROR workflow_id=%s", workflow_id)

    async def event_stream() -> Any:
        logger.info("EVENT_STREAM_BEGIN workflow_id=%s", workflow_id)

        if missing_secrets:
            logger.info("EMIT_MISSING_SECRETS workflow_id=%s keys=%s", workflow_id, missing_secrets)
            yield f"data: [EVENT]{json.dumps({'type': 'missing_secrets', 'keys': missing_secrets})}\n\n"

        run_done_event: dict | None = None

        try:
            last_sent = asyncio.get_event_loop().time()

            async for event in stream_workflow_run(
                user_id=current_user.id,
                workflow_id=workflow_id,
                variables=variables,
                dry_run=dry_run,
            ):
                event_type = event.get("type")

                logger.debug(
                    "EVENT_RECEIVED workflow_id=%s type=%s payload_keys=%s",
                    workflow_id,
                    event_type,
                    list(event.keys()),
                )

                if event_type == "run_done":
                    run_done_event = event
                    logger.info("RUN_DONE workflow_id=%s status=%s", workflow_id, event.get("status"))

                now = asyncio.get_event_loop().time()

                if now - last_sent > 5:
                    logger.debug("HEARTBEAT_SENT workflow_id=%s", workflow_id)
                    yield ":\n\n"
                    last_sent = now  # ✅ important to avoid heartbeat spam

                try:
                    payload_str = json.dumps(event)
                except Exception:
                    logger.exception(
                        "JSON_SERIALIZATION_ERROR workflow_id=%s event_type=%s",
                        workflow_id,
                        event_type,
                    )
                    continue

                logger.debug("EVENT_SENT workflow_id=%s type=%s", workflow_id, event_type)
                yield f"data: [EVENT]{payload_str}\n\n"
                last_sent = now

        except WorkflowError as exc:
            logger.exception("WORKFLOW_ERROR workflow_id=%s error=%s", workflow_id, str(exc))
            yield f"data: [EVENT]{json.dumps({'type': 'error', 'message': str(exc)})}\n\n"

        except Exception as exc:
            logger.exception("UNHANDLED_STREAM_ERROR workflow_id=%s", workflow_id)
            yield f"data: [EVENT]{json.dumps({'type': 'error', 'message': str(exc)})}\n\n"

        logger.info("STREAM_COMPLETING workflow_id=%s", workflow_id)

        yield "data: [DONE]\n\n"

        logger.info("STREAM_ENDED workflow_id=%s", workflow_id)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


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
