from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from prisma.models import User

from app.api.deps import get_current_user
from app.schemas.workflows import WorkflowTemplatePublic
from app.services.workflow_library.workflow_template_service import (
    WorkflowTemplateError,
    create_workflow_from_template,
    list_workflow_templates,
    workflow_template_to_public,
)

router = APIRouter()


@router.get("", response_model=list[WorkflowTemplatePublic])
async def get_workflow_library(
    current_user: User = Depends(get_current_user),
) -> list[WorkflowTemplatePublic]:
    templates = await list_workflow_templates(user_id=current_user.id)
    return [workflow_template_to_public(t) for t in templates]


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
    return {"workflowId": workflow.id}
