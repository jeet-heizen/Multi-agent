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
    description: str | None = Field(
        default=None,
        max_length=5000,
        description="Natural-language instruction to regenerate the workflow graph via AI. Use when ai_generation_failed or to retry graph generation with a revised description.",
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
        if p.description is not None:
            try:
                updated_wf = await ai_edit_workflow(
                    user_id=ctx.user_id,
                    workflow_id=p.workflow_id,
                    instruction=p.description,
                )
            except WorkflowError as exc:
                return {"error": f"AI graph regeneration failed: {exc}", "updated": False}
            return {
                "updated": True,
                "workflow_id": updated_wf.id,
                "name": updated_wf.name,
                "trigger_type": updated_wf.triggerType,
                "cron_expression": updated_wf.cronExpression,
                "url": f"/workflows?id={updated_wf.id}",
                "message": "Workflow graph regenerated from description.",
            }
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


async def _validate_built_workflow(user_id: str, workflow_id: str) -> list[str]:
    """Read a freshly-built workflow graph and return a list of issues that may prevent execution."""
    from app.tools.factory import build_tool_registry

    wf = await prisma.workflow.find_unique(where={"id": workflow_id})
    if wf is None or not wf.graph:
        return []

    import json as _json

    try:
        graph = _json.loads(wf.graph) if isinstance(wf.graph, str) else wf.graph
    except Exception:
        return ["Graph could not be parsed as JSON — the workflow may be empty."]

    nodes: list[dict[str, Any]] = graph.get("nodes", [])
    edges: list[dict[str, Any]] = graph.get("edges", [])
    issues: list[str] = []

    # Build a set of valid node IDs
    node_ids = {n.get("id") for n in nodes if n.get("id")}

    # Check edge references
    for edge in edges:
        if edge.get("source") not in node_ids:
            issues.append(
                f"Edge '{edge.get('id')}' references missing source node '{edge.get('source')}'"
            )
        if edge.get("target") not in node_ids:
            issues.append(
                f"Edge '{edge.get('id')}' references missing target node '{edge.get('target')}'"
            )

    # Build sets of valid agent IDs and tool names
    agents_in_db = await prisma.agent.find_many(where={"userId": user_id})
    known_agent_ids = {a.id for a in agents_in_db}
    try:
        registry = build_tool_registry()
        known_tool_names = {t.name for t in registry.list_tools()}
    except Exception:
        known_tool_names = set()

    _INVALID_TEMPLATE_RE = re.compile(r"\{\{[^}]+\.variables\.[^}]+\}\}")

    for node in nodes:
        ntype = node.get("type", "")
        data = node.get("data", {})
        nid = node.get("id", "?")

        if ntype == "agent_call":
            agent_id = data.get("agentId")
            if agent_id and _OBJECT_ID_RE.match(str(agent_id)):
                if agent_id not in known_agent_ids:
                    issues.append(
                        f"Node '{nid}': agentId '{agent_id}' does not exist — "
                        "create the agent or update this node with a valid agentId"
                    )
            prompt = data.get("prompt", "")
            for bad_ref in _INVALID_TEMPLATE_RE.findall(prompt):
                issues.append(
                    f"Node '{nid}': invalid template reference '{bad_ref}' — "
                    "use '{{variableName}}' directly, not '{{nodeId.variables.key}}'"
                )

        elif ntype == "tool_call":
            tool_name = data.get("toolName")
            if tool_name and known_tool_names and tool_name not in known_tool_names:
                issues.append(
                    f"Node '{nid}': toolName '{tool_name}' is not a recognised built-in tool"
                )

    return issues


class WorkflowBuildInput(BaseModel):
    name: str = Field(min_length=1, max_length=200, description="Name for the workflow.")
    description: str = Field(
        min_length=10,
        max_length=5000,
        description=(
            "Full natural-language description of what the workflow should do: "
            "trigger type, steps, tools/services involved, conditions, outputs, etc. "
            "The more detail, the better the generated nodes. "
            "IMPORTANT: Always name native tools explicitly (e.g. 'use gmail_send_email', "
            "'use gcal_create_event', 'use twitter_post_tweet'). "
            "Only mention http_request when no native tool covers the need. "
            "Only mention browser_task as a last resort."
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
        "Returns a URL the user can open to see and run the workflow.\n\n"
        "## Tool Selection Priority (include in your description)\n"
        "When writing the description, ALWAYS specify tools in this priority order:\n"
        "1. NATIVE integrations first — name them explicitly:\n"
        "   - Email: gmail_send_email, gmail_list_emails, gmail_search_emails, gmail_get_email, send_email_from_app\n"
        "   - Calendar: gcal_create_event, gcal_list_events, gcal_update_event, gcal_delete_event\n"
        "   - Twitter/X: twitter_fetch_tweet, twitter_search, twitter_user_timeline, "
        "twitter_batch_lookup (fetch up to 100 tweets by ID), twitter_conversation_count (reply count)\n"
        "   - Storage: data_store, file_read, file_write\n"
        "   - Processing: code_execute, json_transform, text_transform\n"
        "   - Research: web_search, firecrawl_scrape, firecrawl_crawl\n"
        "   - Notifications: notification_send, telegram_send_message\n"
        "2. http_request — ONLY when no native tool covers the API\n"
        "3. browser_task — LAST RESORT, only when http_request cannot work\n\n"
        "Example: 'Use gmail_send_email (not http_request) to send the email. "
        "Use gcal_create_event (not http_request) for the calendar entry.'\n\n"
        "## Graph Design Rules (CRITICAL)\n"
        "1. **Minimal nodes:** Use the fewest nodes that correctly accomplish the task. "
        "No intermediate logging, no status-check nodes, no unnecessary helpers. "
        "Every node must have a direct purpose. One agent_call doing multiple things beats a chain of nodes.\n"
        "2. **Default notification:** If the user has not specified an output destination, "
        "always add a `notification_send` tool_call node as the LAST step. "
        "It should summarise what the workflow completed (e.g. 'Workflow finished: [result summary]').\n\n"
        "## Node Type Preference (CRITICAL — follow this order)\n"
        "1. agent_call nodes — use for ALL data transformation, sorting, filtering, organising, "
        "summarising, classifying, formatting, and any decision-making. They are smarter and self-correcting.\n"
        "2. tool_call nodes — use for native integrations (email, calendar, search, storage, HTTP calls).\n"
        "3. code_execute — ONLY for pure numeric computation or format parsing that agents cannot do. "
        "PREFERRED PATTERN: instead of a bare code_execute node, use an agent_call node with a prompt "
        "like 'Use the code_execute tool to [task]. Input: {{prevNode.output}}. Return result as JSON.' "
        "This lets the agent retry and fix failures automatically.\n"
        "NEVER use code_execute for: text generation, summarisation, classification, API calls.\n\n"
        "## Tool Argument Limits (MUST respect — exceeding these causes runtime failures)\n"
        "- web_search: max_results ≤ 50 (default 5)\n"
        "- file_read: limit ≤ 100000 lines\n"
        "- code_execute: timeout ≤ 600 seconds (default 60)\n"
        "Always stay within these bounds when specifying tool arguments in the description."
    )
    input_model: type[BaseModel] = WorkflowBuildInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(WorkflowBuildInput, payload)

        # Step 1: Create the skeleton workflow record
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

        # Step 2: AI graph generation — distinguish WorkflowError from unexpected errors
        ai_error: str | None = None
        try:
            await ai_edit_workflow(
                user_id=ctx.user_id,
                workflow_id=wf.id,
                instruction=p.description,
            )
        except WorkflowError as exc:
            ai_error = str(exc)
        except Exception as exc:
            ai_error = f"{type(exc).__name__}: {exc}"

        if ai_error:
            return {
                "created": True,
                "workflow_id": wf.id,
                "name": wf.name,
                "url": f"/workflows?id={wf.id}",
                "ai_generation_failed": True,
                "warning": f"Workflow skeleton created but AI graph generation failed: {ai_error}",
                "retry_hint": (
                    f"Call workflow_update with workflow_id='{wf.id}' and a revised, more detailed "
                    "description to retry graph generation."
                ),
            }

        # Step 3: Validate the generated graph and surface any issues
        validation_issues = await _validate_built_workflow(ctx.user_id, wf.id)

        result: dict[str, object] = {
            "created": True,
            "workflow_id": wf.id,
            "name": wf.name,
            "url": f"/workflows?id={wf.id}",
            "ai_generation_failed": False,
            "message": "Workflow created with AI-generated nodes. Open the URL to review and run it.",
        }
        if validation_issues:
            result["validation_warnings"] = validation_issues
            result["message"] = (
                "Workflow created but validation found issues that may prevent it from running correctly. "
                "See validation_warnings for details."
            )
        return result


# ---------------------------------------------------------------------------
# workflow_verify_intent
# ---------------------------------------------------------------------------


class WorkflowVerifyIntentInput(BaseModel):
    workflow_id: str = Field(description="The workflow ID to verify.")
    user_request: str = Field(
        min_length=1,
        max_length=5000,
        description="The user's original workflow request to compare against.",
    )

    @field_validator("workflow_id")
    @classmethod
    def validate_object_id(cls, v: str) -> str:
        if not _OBJECT_ID_RE.match(v):
            raise ValueError("workflow_id must be a 24-character hex ObjectID")
        return v


@dataclass(frozen=True)
class WorkflowVerifyIntentTool:
    name: str = "workflow_verify_intent"
    description: str = (
        "Verify whether a workflow fulfills the user's original request. "
        "Uses AI to compare the workflow graph to the user intent. "
        "Returns passed, issues, and suggested_corrections. Use before workflow_session_verify."
    )
    input_model: type[BaseModel] = WorkflowVerifyIntentInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        from app.llm.langgraph.model import build_chat_model, resolve_provider_model
        from app.llm.langgraph.usage_tracker import RunUsageTracker
        from app.services.usage_service import log_usage
        from langchain_core.messages import HumanMessage, SystemMessage

        import json as _json

        p = cast(WorkflowVerifyIntentInput, payload)
        wf = await prisma.workflow.find_unique(where={"id": p.workflow_id})
        if wf is None or wf.userId != ctx.user_id:
            return {"error": "Workflow not found", "passed": False}

        graph = _json.loads(wf.graph) if isinstance(wf.graph, str) else (wf.graph or {})
        nodes = graph.get("nodes", [])
        node_summaries = []
        for n in nodes:
            ntype = n.get("type", "")
            label = (n.get("data") or {}).get("label", ntype)
            if ntype not in ("start", "end"):
                node_summaries.append(f"{ntype}: {label}")
        workflow_summary = ", ".join(node_summaries) if node_summaries else "no steps"

        system_prompt = """You are a workflow verification assistant. Compare the workflow to the user's request.
Return ONLY valid JSON with no markdown fences:
{"passed": true|false, "issues": ["issue1", "issue2"], "suggested_corrections": ["correction1"]}

- passed: true if the workflow fulfills the request, false if it misses key requirements.
- issues: list of what's wrong or missing.
- suggested_corrections: brief natural-language corrections for ai_edit_workflow (empty if passed)."""

        user_msg = f"User request: {p.user_request}\n\nWorkflow steps: {workflow_summary}"

        usage = RunUsageTracker()
        provider, model_name = resolve_provider_model(config=None)
        model = build_chat_model(
            streaming=False,
            callbacks=[usage.handler(provider=provider, model=model_name)],
        )
        response = await model.ainvoke(
            [SystemMessage(content=system_prompt), HumanMessage(content=user_msg)]
        )
        try:
            for totals in usage.grouped().values():
                await log_usage(
                    user_id=ctx.user_id,
                    provider=totals.provider,
                    model=totals.model,
                    input_tokens=totals.input_tokens,
                    output_tokens=totals.output_tokens,
                    conversation_id=None,
                    agent_id=ctx.agent_id,
                    reason="workflow",
                )
        except Exception:
            pass

        raw = response.content if hasattr(response, "content") else str(response)
        raw = raw.strip()
        for fence in ("```json", "```"):
            if raw.startswith(fence):
                raw = raw[len(fence):]
        if raw.endswith("```"):
            raw = raw[:-3]
        raw = raw.strip()

        try:
            parsed = _json.loads(raw)
            return {
                "passed": bool(parsed.get("passed", False)),
                "issues": parsed.get("issues", []),
                "suggested_corrections": parsed.get("suggested_corrections", []),
            }
        except (_json.JSONDecodeError, TypeError):
            return {"passed": False, "issues": ["Could not parse verification result"], "suggested_corrections": []}
