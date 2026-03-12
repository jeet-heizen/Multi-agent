from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from prisma.models import User

from app.api.deps import get_current_user
from app.db.client import prisma
from app.schemas.library_metrics import LibraryAddMetricItem, LibraryAddMetricsResponse
from app.schemas.workflows import WorkflowPublishRequest, WorkflowTemplatePublic
from app.services.usage_event_service import log_usage_event_best_effort
from app.services.workflow_library.workflow_template_service import (
    WorkflowTemplateError,
    create_workflow_from_template,
    list_workflow_templates,
    publish_workflow_as_template,
    workflow_template_to_public,
)

router = APIRouter()


@router.get("", response_model=list[WorkflowTemplatePublic])
async def get_workflow_library(
    current_user: User = Depends(get_current_user),
) -> list[WorkflowTemplatePublic]:
    templates = await list_workflow_templates(user_id=current_user.id)
    return [workflow_template_to_public(t) for t in templates]


@router.post("", response_model=WorkflowTemplatePublic, status_code=status.HTTP_201_CREATED)
async def post_workflow_template(
    payload: WorkflowPublishRequest,
    workflow_id: str,
    current_user: User = Depends(get_current_user),
) -> WorkflowTemplatePublic:
    """Publish a workflow as a community template. The workflow_id query param identifies which workflow to publish."""
    try:
        template = await publish_workflow_as_template(
            user_id=current_user.id,
            workflow_id=workflow_id,
            name=payload.name,
            description=payload.description,
            category=payload.category,
        )
    except WorkflowTemplateError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return workflow_template_to_public(template)


@router.post("/{template_id}/add", status_code=status.HTTP_201_CREATED)
async def add_workflow_from_template(
    template_id: str,
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    try:
        workflow = await create_workflow_from_template(
            user_id=current_user.id,
            template_id=template_id,
        )
    except WorkflowTemplateError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    await log_usage_event_best_effort(
        user_id=current_user.id,
        kind="library_add",
        target_type="workflowTemplate",
        target_id=template_id,
        name=None,
        conversation_id=None,
        agent_id=None,
        status="ok",
        meta=None,
    )
    return {"workflowId": workflow.id}


@router.get("/metrics/adds", response_model=LibraryAddMetricsResponse)
async def get_workflow_library_add_metrics(
    days: int | None = None,
    _current_user: User = Depends(get_current_user),
) -> LibraryAddMetricsResponse:
    where: dict[str, object] = {
        "kind": "library_add",
        "targetType": "workflowTemplate",
        "status": "ok",
        "targetId": {"not": None},
    }
    if days is not None:
        since = datetime.now(UTC) - timedelta(days=int(days))
        where["createdAt"] = {"gte": since}

    grouped = await prisma.usageevent.group_by(
        by=["targetId"],
        where=where,
        count={"_all": True},
    )

    items: list[LibraryAddMetricItem] = []
    for g in grouped:
        template_id = g.get("targetId")
        if not template_id:
            continue
        counts = g.get("_count", {})
        items.append(
            LibraryAddMetricItem(
                templateId=str(template_id),
                addCount=int(counts.get("_all") or 0),
            )
        )

    items.sort(key=lambda i: i.addCount, reverse=True)
    return LibraryAddMetricsResponse(items=items)
