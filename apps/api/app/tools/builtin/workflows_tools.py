"""Workflow management tools for agents to create and manage workflows."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, cast

from pydantic import BaseModel, Field

from app.services.workflow_service import WorkflowError, create_workflow
from app.tools.types import ToolContext


class WorkflowCreateInput(BaseModel):
    name: str = Field(min_length=1, max_length=200, description="Name of the workflow.")
    description: str | None = Field(
        default=None,
        max_length=500,
        description="Optional description of what the workflow does.",
    )
    graph: dict[str, Any] = Field(
        description="The workflow graph with 'nodes' and 'edges' arrays."
    )
    trigger_type: str = Field(
        default="manual",
        pattern="^(manual|cron)$",
        description="How the workflow triggers: 'manual' or 'cron'."
    )
    cron_expression: str | None = Field(
        default=None,
        max_length=100,
        description="Cron expression (e.g. '0 9 * * *') if trigger_type is 'cron'."
    )


@dataclass(frozen=True)
class WorkflowCreateTool:
    name: str = "create_workflow"
    description: str = (
        "Create a new workflow in the system. "
        "The workflow will be saved and visible in the Workflow Library. "
        "The graph must include nodes with 'id', 'type', 'position', and 'data' fields, "
        "and edges with 'id', 'source', 'target', and optional 'sourceHandle'. "
        "Use this to save workflows you design for the user."
    )
    input_model: type[BaseModel] = WorkflowCreateInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(WorkflowCreateInput, payload)

        try:
            wf = await create_workflow(
                user_id=ctx.user_id,
                name=p.name,
                graph=p.graph,
                trigger_type=p.trigger_type,
                cron_expression=p.cron_expression,
            )
        except WorkflowError as exc:
            return {"error": str(exc), "created": False}

        return {
            "created": True,
            "workflow": {
                "id": wf.id,
                "name": wf.name,
                "enabled": wf.enabled,
                "triggerType": wf.triggerType,
                "cronExpression": wf.cronExpression,
                "url": f"/workflows?id={wf.id}",
            },
        }
