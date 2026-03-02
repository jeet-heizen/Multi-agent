import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from prisma.models import User
from pydantic import BaseModel

from app.api.deps import get_current_user
from app.schemas.workflows import (
    WorkflowCreateRequest,
    WorkflowPublic,
    WorkflowRunPublic,
    WorkflowUpdateRequest,
)
from app.services.workflow_service import (
    WorkflowError,
    create_workflow,
    delete_workflow,
    get_workflow,
    list_workflow_runs,
    list_workflows,
    run_workflow,
    update_workflow,
)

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
        graph=_parse_graph_field(wf.graph),  # type: ignore[union-attr]
        enabled=wf.enabled,  # type: ignore[union-attr]
        triggerType=wf.triggerType,  # type: ignore[union-attr]
        cronExpression=wf.cronExpression,  # type: ignore[union-attr]
        createdAt=wf.createdAt,  # type: ignore[union-attr]
        updatedAt=wf.updatedAt,  # type: ignore[union-attr]
    )


def _run_to_public(r: object) -> WorkflowRunPublic:
    output = r.output  # type: ignore[union-attr]
    if isinstance(output, str):
        try:
            output = json.loads(output)
        except (json.JSONDecodeError, TypeError):
            pass
    return WorkflowRunPublic(
        id=r.id,  # type: ignore[union-attr]
        workflowId=r.workflowId,  # type: ignore[union-attr]
        status=r.status,  # type: ignore[union-attr]
        output=output,
        startedAt=r.startedAt,  # type: ignore[union-attr]
        finishedAt=r.finishedAt,  # type: ignore[union-attr]
    )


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
    )
    return _to_public(wf)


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
    if payload.graph is not None:
        data["graph"] = payload.graph.model_dump()
    if payload.enabled is not None:
        data["enabled"] = payload.enabled
    if payload.triggerType is not None:
        data["triggerType"] = payload.triggerType
    if payload.cronExpression is not None:
        data["cronExpression"] = payload.cronExpression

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


class WorkflowRunRequest(BaseModel):
    variables: dict[str, Any] | None = None


@router.post("/{workflow_id}/run", response_model=WorkflowRunPublic)
async def post_workflow_run(
    workflow_id: str,
    payload: WorkflowRunRequest | None = None,
    current_user: User = Depends(get_current_user),
) -> WorkflowRunPublic:
    variables = payload.variables if payload else None
    try:
        r = await run_workflow(user_id=current_user.id, workflow_id=workflow_id, variables=variables)
    except WorkflowError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return _run_to_public(r)


@router.get("/{workflow_id}/runs", response_model=list[WorkflowRunPublic])
async def get_workflow_runs(
    workflow_id: str,
    current_user: User = Depends(get_current_user),
) -> list[WorkflowRunPublic]:
    wf = await get_workflow(user_id=current_user.id, workflow_id=workflow_id)
    if wf is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workflow not found")
    runs = await list_workflow_runs(workflow_id=workflow_id)
    return [_run_to_public(r) for r in runs]
