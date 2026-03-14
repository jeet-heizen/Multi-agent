"""Workflow management tools for agents to create and manage workflows."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, cast

from pydantic import BaseModel, Field, field_validator
from prisma.errors import DataError

from app.services.workflow_service import WorkflowError, ai_edit_workflow, create_workflow, update_workflow
from app.tools.types import ToolContext
from app.db.client import prisma

_OBJECT_ID_RE = re.compile(r"^[0-9a-fA-F]{24}$")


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


class WorkflowRunInput(BaseModel):
    workflow_id: str = Field(description="The ID of the workflow to run. Must be the 24-character hex ObjectID, NOT the workflow name.")
    variables: dict[str, str] | None = Field(
        default=None,
        description="Optional variable values for the workflow's start node.",
    )

    @field_validator("workflow_id")
    @classmethod
    def validate_object_id(cls, v: str) -> str:
        if not _OBJECT_ID_RE.match(v):
            raise ValueError(
                f"Invalid workflow_id '{v}'. The workflow_id must be the 24-character hex database ID, "
                "not the workflow name. Use workflow_list_runs or check the workflow URL to find the correct ID."
            )
        return v


@dataclass(frozen=True)
class WorkflowRunTool:
    name: str = "workflow_run"
    description: str = (
        "Run an existing workflow by its ID. Use this when the user asks to execute, trigger, "
        "or run a workflow they @mentioned. Optionally provide start-node variables."
    )
    input_model: type[BaseModel] = WorkflowRunInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        from app.services.workflow_service import run_workflow

        p = cast(WorkflowRunInput, payload)
        try:
            wf = await prisma.workflow.find_unique(where={"id": p.workflow_id})
        except DataError as exc:
            return {"error": f"Invalid workflow ID: {exc}", "ran": False}
        if wf is None or wf.userId != ctx.user_id:
            return {"error": "Workflow not found", "ran": False}
        try:
            run = await run_workflow(
                user_id=ctx.user_id,
                workflow_id=p.workflow_id,
                variables=p.variables or {},
            )
        except WorkflowError as exc:
            return {"error": str(exc), "ran": False}

        return {
            "ran": True,
            "run_id": run.id,
            "status": run.status,
            "workflow_id": p.workflow_id,
        }


class WorkflowListRunsInput(BaseModel):
    workflow_id: str = Field(description="The ID of the workflow to fetch runs for. Must be the 24-character hex ObjectID, NOT the workflow name.")
    limit: int = Field(
        default=5,
        ge=1,
        le=20,
        description="Maximum number of recent runs to return (default 5, max 20).",
    )

    @field_validator("workflow_id")
    @classmethod
    def validate_object_id(cls, v: str) -> str:
        if not _OBJECT_ID_RE.match(v):
            raise ValueError(
                f"Invalid workflow_id '{v}'. The workflow_id must be the 24-character hex database ID, "
                "not the workflow name."
            )
        return v


@dataclass(frozen=True)
class WorkflowListRunsTool:
    name: str = "workflow_list_runs"
    description: str = (
        "Retrieve recent runs and their outputs for a workflow. Use this when the user asks about "
        "past executions, results, or output of a workflow. Returns run status, timestamps, and "
        "the full output from each node."
    )
    input_model: type[BaseModel] = WorkflowListRunsInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        import json

        p = cast(WorkflowListRunsInput, payload)
        try:
            wf = await prisma.workflow.find_unique(where={"id": p.workflow_id})
        except DataError as exc:
            return {"error": f"Invalid workflow ID: {exc}"}
        if wf is None or wf.userId != ctx.user_id:
            return {"error": "Workflow not found"}

        runs = await prisma.workflowrun.find_many(
            where={"workflowId": p.workflow_id},
            order={"startedAt": "desc"},
            take=p.limit,
        )
        run_list = []
        for r in runs:
            output = r.output
            if isinstance(output, str):
                try:
                    output = json.loads(output)
                except (json.JSONDecodeError, TypeError):
                    pass
            run_list.append({
                "run_id": r.id,
                "status": r.status,
                "started_at": r.startedAt.isoformat() if r.startedAt else None,
                "finished_at": r.finishedAt.isoformat() if r.finishedAt else None,
                "output": output,
            })
        return {
            "workflow_id": p.workflow_id,
            "workflow_name": wf.name,
            "total_runs_returned": len(run_list),
            "runs": run_list,
        }


class WorkflowUpdateInput(BaseModel):
    workflow_id: str = Field(description="The ID of the workflow to update. Must be the 24-character hex ObjectID, NOT the workflow name.")
    name: str | None = Field(default=None, max_length=200, description="New name for the workflow.")

    @field_validator("workflow_id")
    @classmethod
    def validate_object_id(cls, v: str) -> str:
        if not _OBJECT_ID_RE.match(v):
            raise ValueError(
                f"Invalid workflow_id '{v}'. The workflow_id must be the 24-character hex database ID, "
                "not the workflow name."
            )
        return v
    graph: dict[str, Any] | None = Field(
        default=None,
        description="Updated workflow graph with 'nodes' and 'edges' arrays.",
    )
    trigger_type: str | None = Field(
        default=None,
        pattern="^(manual|cron)$",
        description="Change how the workflow triggers: 'manual' (run button) or 'cron' (scheduled). "
                    "When setting to 'cron', you must also provide cron_expression.",
    )
    cron_expression: str | None = Field(
        default=None,
        max_length=100,
        description="Cron expression for scheduled execution (e.g. '0 */8 * * *' = every 8 hours, "
                    "'0 9 * * 1-5' = weekdays at 9 AM). Required when trigger_type is 'cron'.",
    )


@dataclass(frozen=True)
class WorkflowUpdateTool:
    name: str = "workflow_update"
    description: str = (
        "Update an existing workflow's name, graph structure, or trigger schedule. "
        "Use this when the user asks to modify, edit, rename, or reschedule a workflow they @mentioned. "
        "You can update the name, the graph, the trigger type (manual vs cron), or the cron schedule, or any combination."
    )
    input_model: type[BaseModel] = WorkflowUpdateInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(WorkflowUpdateInput, payload)
        try:
            wf = await prisma.workflow.find_unique(where={"id": p.workflow_id})
        except DataError as exc:
            return {"error": f"Invalid workflow ID: {exc}", "updated": False}
        if wf is None or wf.userId != ctx.user_id:
            return {"error": "Workflow not found", "updated": False}
        data: dict[str, Any] = {}
        if p.name is not None:
            data["name"] = p.name
        if p.graph is not None:
            data["graph"] = p.graph
        if p.trigger_type is not None:
            data["triggerType"] = p.trigger_type
            if p.trigger_type == "manual":
                data["cronExpression"] = None
        if p.cron_expression is not None:
            data["cronExpression"] = p.cron_expression
            data["triggerType"] = "cron"
        if not data:
            return {"error": "No fields to update", "updated": False}
        try:
            updated = await update_workflow(
                user_id=ctx.user_id,
                workflow_id=p.workflow_id,
                data=data,
            )
        except WorkflowError as exc:
            return {"error": str(exc), "updated": False}

        return {
            "updated": True,
            "workflow_id": updated.id,
            "name": updated.name,
            "trigger_type": updated.triggerType,
            "cron_expression": updated.cronExpression,
            "url": f"/workflows?id={updated.id}",
        }


class WorkflowListInput(BaseModel):
    name_filter: str | None = Field(
        default=None,
        max_length=200,
        description="Optional substring to filter workflows by name (case-insensitive).",
    )
    limit: int = Field(
        default=20,
        ge=1,
        le=50,
        description="Maximum number of workflows to return (default 20, max 50).",
    )


@dataclass(frozen=True)
class WorkflowListTool:
    name: str = "workflow_list"
    description: str = (
        "List the user's workflows to find their IDs. "
        "Use this when you need the workflow_id for another tool and only have the workflow name. "
        "Returns workflow IDs, names, and trigger types."
    )
    input_model: type[BaseModel] = WorkflowListInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(WorkflowListInput, payload)
        where: dict[str, Any] = {"userId": ctx.user_id}
        workflows = await prisma.workflow.find_many(
            where=where,
            order={"updatedAt": "desc"},
            take=p.limit,
        )
        if p.name_filter:
            name_lower = p.name_filter.lower()
            workflows = [wf for wf in workflows if name_lower in wf.name.lower()]

        return {
            "total": len(workflows),
            "workflows": [
                {
                    "id": wf.id,
                    "name": wf.name,
                    "trigger_type": wf.triggerType,
                    "enabled": wf.enabled,
                    "url": f"/workflows?id={wf.id}",
                }
                for wf in workflows
            ],
        }


class WorkflowBuildInput(BaseModel):
    name: str = Field(min_length=1, max_length=200, description="Name for the workflow.")
    description: str = Field(
        min_length=10,
        max_length=5000,
        description=(
            "Full natural-language description of what the workflow should do: "
            "trigger type, steps, tools/services involved, conditions, outputs, etc. "
            "The more detail, the better the generated nodes."
        ),
    )
    trigger_type: str = Field(
        default="manual",
        pattern="^(manual|cron)$",
        description="'manual' or 'cron'.",
    )
    cron_expression: str | None = Field(
        default=None,
        max_length=100,
        description="Cron expression if trigger_type is 'cron' (e.g. '0 9 * * 1').",
    )


@dataclass(frozen=True)
class WorkflowBuildTool:
    name: str = "workflow_build"
    description: str = (
        "Create a complete workflow from a natural-language description. "
        "This tool creates the workflow AND uses AI to generate all the nodes and edges "
        "based on the description — no manual graph building required. "
        "Use this after you have gathered enough requirements from the user. "
        "Returns a URL the user can open to see and run the workflow."
    )
    input_model: type[BaseModel] = WorkflowBuildInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(WorkflowBuildInput, payload)
        try:
            wf = await create_workflow(
                user_id=ctx.user_id,
                name=p.name,
                graph={"nodes": [], "edges": []},
                trigger_type=p.trigger_type,
                cron_expression=p.cron_expression,
            )
        except WorkflowError as exc:
            return {"error": str(exc), "created": False}

        try:
            await ai_edit_workflow(
                user_id=ctx.user_id,
                workflow_id=wf.id,
                instruction=p.description,
            )
        except Exception as exc:
            return {
                "created": True,
                "workflow_id": wf.id,
                "warning": f"Workflow created but AI generation failed: {exc}",
                "url": f"/workflows?id={wf.id}",
            }

        return {
            "created": True,
            "workflow_id": wf.id,
            "name": wf.name,
            "url": f"/workflows?id={wf.id}",
            "message": "Workflow created with AI-generated nodes. The user can open the URL to review and run it.",
        }
