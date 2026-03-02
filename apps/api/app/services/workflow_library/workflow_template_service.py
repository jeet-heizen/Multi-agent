from __future__ import annotations

import json
from typing import Any

from prisma.models import WorkflowTemplate

from app.db.client import prisma
from app.schemas.workflows import WorkflowTemplatePublic
from app.services.workflow_library.starter_workflow_templates import STARTER_WORKFLOW_TEMPLATES
from app.services.workflow_service import create_workflow


class WorkflowTemplateError(Exception):
    pass


async def ensure_starter_workflow_templates() -> None:
    """Seed global workflow templates (ownerUserId=None) from STARTER_WORKFLOW_TEMPLATES."""
    existing = await prisma.workflowtemplate.find_many(where={"ownerUserId": None})
    existing_names = {t.name for t in existing}

    for item in STARTER_WORKFLOW_TEMPLATES:
        if item["name"] in existing_names:
            continue
        graph = item["graph"]
        graph_json = json.dumps(graph) if isinstance(graph, dict) else graph
        await prisma.workflowtemplate.create(
            data={
                "ownerUserId": None,
                "name": item["name"],
                "description": item["description"],
                "category": item["category"],
                "graph": graph_json,
            }
        )


async def list_workflow_templates(*, user_id: str | None = None) -> list[WorkflowTemplate]:
    """List templates available to the user: global (ownerUserId=None) and optionally own."""
    if user_id:
        return await prisma.workflowtemplate.find_many(
            where={"OR": [{"ownerUserId": None}, {"ownerUserId": user_id}]},
            order={"updatedAt": "desc"},
        )
    return await prisma.workflowtemplate.find_many(
        where={"ownerUserId": None},
        order={"updatedAt": "desc"},
    )


async def get_workflow_template(*, template_id: str) -> WorkflowTemplate | None:
    return await prisma.workflowtemplate.find_unique(where={"id": template_id})


def workflow_template_to_public(t: WorkflowTemplate) -> WorkflowTemplatePublic:
    graph = t.graph
    if isinstance(graph, str):
        try:
            graph = json.loads(graph)
        except json.JSONDecodeError:
            graph = {}
    return WorkflowTemplatePublic(
        id=t.id,
        name=t.name,
        description=t.description,
        category=t.category,
        graph=graph,
        ownerUserId=t.ownerUserId,
        createdAt=t.createdAt,
        updatedAt=t.updatedAt,
    )


async def create_workflow_from_template(
    *,
    user_id: str,
    template_id: str,
    name: str | None = None,
    trigger_type: str = "manual",
    cron_expression: str | None = None,
) -> Any:
    """Instantiate a new workflow from a template. Optionally override name and trigger settings."""
    template = await get_workflow_template(template_id=template_id)
    if template is None:
        raise WorkflowTemplateError("Workflow template not found")

    graph = template.graph
    if isinstance(graph, str):
        try:
            graph = json.loads(graph)
        except json.JSONDecodeError:
            raise WorkflowTemplateError("Invalid template graph")
    if not isinstance(graph, dict):
        raise WorkflowTemplateError("Invalid template graph")

    workflow_name = name or template.name
    return await create_workflow(
        user_id=user_id,
        name=workflow_name,
        graph=graph,
        trigger_type=trigger_type,
        cron_expression=cron_expression,
    )
