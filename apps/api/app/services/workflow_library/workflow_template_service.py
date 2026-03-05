from __future__ import annotations

import copy
import json
import re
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
    """List all templates: global (ownerUserId=None) and all user-published templates."""
    return await prisma.workflowtemplate.find_many(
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


async def publish_workflow_as_template(
    *,
    user_id: str,
    workflow_id: str,
    name: str,
    description: str = "",
    category: str = "Custom",
) -> WorkflowTemplate:
    """Publish a user's workflow to the template library.

    Sanitizes the graph before publishing:
    - Clears start node variable *values* (keeps keys so the user knows what to fill)
    - Replaces real agentId DB values with {{AgentName}} placeholders so every
      user who later adds the template gets their own agent resolved dynamically.
    """
    from app.services.workflow_service import get_workflow, _parse_graph  # avoid circular at module level

    wf = await get_workflow(user_id=user_id, workflow_id=workflow_id)
    if wf is None:
        raise WorkflowTemplateError("Workflow not found")

    graph = _parse_graph(wf.graph)  # type: ignore[attr-defined]
    sanitized = await _sanitize_graph_for_template(copy.deepcopy(graph), user_id=user_id)

    return await prisma.workflowtemplate.create(
        data={
            "ownerUserId": user_id,
            "name": name,
            "description": description,
            "category": category,
            "graph": json.dumps(sanitized),
        }
    )


async def _sanitize_graph_for_template(graph: dict[str, Any], user_id: str) -> dict[str, Any]:
    """Strip sensitive run-time values from a graph before publishing as a template."""
    # Build a map of agentId → agent name for placeholder substitution
    agents = await prisma.agent.find_many(where={"userId": user_id})
    agent_name_by_id: dict[str, str] = {a.id: a.name for a in agents}

    sanitized_nodes = []
    for node in graph.get("nodes", []):
        node = dict(node)
        data = dict(node.get("data") or {})

        if node.get("type") == "start":
            # Clear variable *values* but keep keys so recipients know what to fill
            if isinstance(data.get("variables"), dict):
                data["variables"] = {k: "" for k in data["variables"]}

        elif node.get("type") == "agent_call":
            raw_id = data.get("agentId")
            if raw_id and re.fullmatch(r"[0-9a-fA-F]{24}", str(raw_id)):
                agent_name = agent_name_by_id.get(raw_id, "Agent")
                # Normalise name: keep only safe chars for a placeholder
                safe_name = re.sub(r"[^a-zA-Z0-9 _-]", "", agent_name).strip().title().replace(" ", "")
                data["agentId"] = f"{{{{{safe_name}}}}}"

        # Strip execution-status overlays that have no meaning in a template
        data.pop("executionStatus", None)
        data.pop("executionOutput", None)

        node["data"] = data
        sanitized_nodes.append(node)

    return {**graph, "nodes": sanitized_nodes}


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
