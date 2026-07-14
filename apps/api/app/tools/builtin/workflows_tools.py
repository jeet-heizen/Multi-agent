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
            "'use gcal_create_event', 'use rss_fetch'). "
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
        "The description is used by an AI graph builder to generate all nodes and edges — write it precisely.\n\n"
        "## OPTIMAL NODES — NOT TOO MANY, NOT TOO FEW — MOST IMPORTANT RULE\n"
        "Give each genuinely distinct STAGE of work its own node — not the fewest possible, not one node per micro-step.\n"
        "- A stage is distinct when it uses a different tool/integration OR is a separable unit worth seeing and retrying on its own (fetch → research/analyse → generate → deliver are usually distinct).\n"
        "- MERGE only trivial glue: no logging, status-check, or pass-through nodes; a tool_call that already returns structured data needs no follow-up 'process' node.\n"
        "- Do NOT cram unrelated stages into one giant agent_call just to lower the count — 'filter + research + draft' is usually better as separate research and drafting nodes.\n"
        "- Typical multi-stage workflow: 3–5 nodes (start + 2–4 action nodes + end). A trivial task may be 1–2 action nodes; a research-and-produce task usually lands around 3–4.\n\n"
        "## ONE PASS, NO MANUAL LOOPS\n"
        "Each trigger fires ONE top-to-bottom pass — there is no loop-back or per-item iteration at the graph level.\n"
        "- A search/list tool returns the WHOLE collection at once; the next node processes every item at once. Do NOT split a list into per-item nodes.\n"
        "- NEVER describe 'load state', 'save cursor', 'plan the steps', 'pick one candidate', 'get full item', or 'choose which pages to scrape' nodes. Freshness/dedup comes from the trigger + a scoped query (e.g. gmail `newer_than:1d is:unread`).\n"
        "- Split by STAGE not by item: 'check inbox → answer relevant emails' is ~3 nodes — gmail search (tool_call) → research the answers (agent_call w/ web tools) → compose & create drafts (agent_call/tool_call) — each covering the whole batch.\n\n"
        "## CONDITIONS ARE RARE\n"
        "Only describe a branch when the user explicitly wants two DIFFERENT downstream actions. Never add a 'found X? / is it relevant?' branch — the agent handles empty/irrelevant cases by doing nothing.\n\n"
        "## NODE OUTPUTS ARE WRAPPED UNDER .output\n"
        "Every node's result is under a single `output` key. Reference the whole thing as `{{nodeId.output}}`; a specific field only as `{{nodeId.output.fieldName}}` (through .output) AND only if the producing agent is told to return STRICT JSON with that field. NEVER `{{nodeId.fieldName}}` — it won't resolve and the raw text leaks downstream (e.g. an email 'to' → 'Invalid To header').\n\n"
        "## PER-ITEM DELIVERY — a send tool sends ONE message\n"
        "gmail_send_email / send_email_from_app / telegram_send_message / *_webhook send exactly ONE message to ONE recipient per call. For per-item tasks ('reply to EACH email', 'message EACH user') do NOT chain a single send tool_call after a compose agent — it can't fan out. Instead have ONE agent (that owns the delivery tool) read the items and send/reply to each itself. Replying to incoming email is always this case (each reply goes to a different sender).\n\n"
        "## REFERENCE EXAMPLE — email support auto-reply with dedup (use this shape for similar tasks)\n"
        "For 'check my last N emails, skip ones already handled, reply properly to the new ones, remember which I handled': describe exactly 3 action nodes —\n"
        "1. tool_call gmail_search_emails (query like 'in:inbox newer_than:1d', max_results 10) — fetch the batch.\n"
        "2. tool_call db_records_query (collectionId 'processed_emails') — read the whole already-handled ledger.\n"
        "3. ONE agent_call — use the 'Email Support Agent' (autonomous; owns Gmail + web_search + db_* and sends without human confirmation): for EACH incoming email whose id is NOT in the ledger, research if needed, compose a proper reply, SEND it via gmail_send_email (to the sender, reply_to_message_id for threading), then db_record_upsert into 'processed_emails' (matchField 'messageId'). Skip processed ids.\n"
        "The send AND the record-update happen INSIDE the agent (per-item, different sender each) — never as separate single-item send/db tool_calls. Dedup via the DB ledger is correct here (not a forbidden 'load state' node). Do NOT use the plain 'Gmail Agent' for unattended sending (it waits for human confirmation); the Main Agent does not own Gmail/db tools.\n\n"
        "## NO PLACEHOLDERS — MANDATORY\n"
        "Every tool argument must be a REAL value or a valid variable reference. NEVER use:\n"
        "- Dummy strings: example.com, YOUR_EMAIL, <recipient>, INSERT_HERE, test@test.com, placeholder, YOUR_API_KEY\n"
        "- If the user gave a value (email, URL, keyword), embed it directly or set it as a start-node variable default.\n"
        "- The user's email is already known — use it directly when an address is needed and not specified.\n\n"
        "## VARIABLE REFERENCING — USE EXACTLY\n"
        "- Prior node output: `{{nodeId.output}}` — e.g. `{{agent-1001.output}}`\n"
        "- Start-node variable: `{{variableName}}` — e.g. `{{searchQuery}}`\n"
        "- NEVER write `{{start-1.variables.key}}` — this never resolves.\n"
        "- Every `{{variableName}}` used anywhere MUST have a start-node variable entry with a NON-EMPTY default.\n"
        "- Variable defaults MUST contain the real value the user mentioned (e.g. user says 'monitor the OpenAI blog' → default is the blog's RSS URL, NOT empty).\n"
        "- Empty string defaults are a DEFECT — the workflow must be runnable immediately without edits.\n\n"
        "## TOOL SELECTION ORDER\n"
        "1. Native tool (name it explicitly): gmail_send_email, gmail_search_emails, gcal_create_event, gcal_list_events, "
        "rss_fetch, weather, wikipedia, hacker_news, github, arxiv, fx_rates, crypto_price, geocode, "
        "web_search, firecrawl_scrape, data_store, file_read, file_write, "
        "notification_send, ntfy_push, discord_webhook, slack_webhook, telegram_send_message, "
        "json_transform, csv_tool, datetime_tool, text_transform, math_eval\n"
        "2. http_request — only when no native tool covers the API\n"
        "3. browser_task — last resort only\n\n"
        "## NODE TYPE ORDER\n"
        "1. tool_call — for all native integrations\n"
        "2. agent_call — for reasoning, summarisation, filtering, formatting, decisions, any text reformatting/analysis\n"
        "3. condition — for branching\n"
        "4. api_call — only when no native tool exists\n\n"
        "## WHEN TO USE agent_call vs code_execute\n"
        "- For ANY text processing: summarising, reformatting, classifying, extracting, filtering, translating, "
        "composing emails/messages, analysing sentiment, comparing, ranking — ALWAYS use `agent_call`.\n"
        "- `code_execute` is ONLY for mathematical computation, data aggregation (sums/averages), "
        "CSV/JSON parsing that needs exact numeric precision, or algorithm-heavy tasks.\n"
        "- If in doubt, use `agent_call`. An agent can do everything code_execute does for text, but better.\n\n"
        "## FREE DATA & FEED TOOL PARAMS — USE EXACTLY\n"
        "- rss_fetch: url (str, REQUIRED — RSS/Atom feed URL), limit (int, 1-50, default 10)\n"
        "- weather: location (str, REQUIRED — city/place), days (int, 1-16, default 3)\n"
        "- github: repo (str, REQUIRED — 'owner/name'), resource ('repo'|'issues'|'releases'|'commits'|'contributors'), limit (int, 1-50)\n"
        "- hacker_news: query (str, optional), tags (str, default 'story'), limit (int, 1-50)\n"
        "- wikipedia: query (str, REQUIRED), lang (str, default 'en')\n"
        "- crypto_price: coins (str — CoinGecko ids), vs_currency (str, default 'usd'); fx_rates: base, symbols, amount\n"
        "- ntfy_push: topic (str, REQUIRED), message (str, REQUIRED); discord_webhook/slack_webhook: webhook_url + content/text\n\n"
        "## OUTPUT DEFAULT\n"
        "If the user did not specify an output destination, add a delivery node as the LAST step "
        "(send_email_from_app, ntfy_push, discord_webhook, slack_webhook, or notification_send).\n\n"
        "## TOOL ARG LIMITS\n"
        "- web_search: max_results ≤ 50\n"
        "- file_read: limit ≤ 100000 lines\n"
        "- code_execute: timeout ≤ 600 seconds"
    )
    input_model: type[BaseModel] = WorkflowBuildInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(WorkflowBuildInput, payload)

        # Fetch user email and timezone to include in build context
        user_ctx_lines = ""
        try:
            from app.db.client import prisma as _prisma
            _user = await _prisma.user.find_unique(where={"id": ctx.user_id})
            if _user:
                _email = getattr(_user, "email", None) or ""
                _tz = getattr(_user, "timezone", None) or "UTC"
                if _email:
                    user_ctx_lines += f"\nUser email: {_email}"
                if _tz and _tz != "UTC":
                    user_ctx_lines += f"\nUser timezone: {_tz}"
        except Exception:
            pass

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
        except Exception as exc:
            return {"error": f"{type(exc).__name__}: {exc}", "created": False}

        # Step 2: AI graph generation + validation retries
        # If ANY attempt fails or validation finds issues, retry locally.
        max_attempts = 3
        last_error: str | None = None

        # Ensure agent receives actionable context on what to fix.
        base_instruction = (
            f"User workflow request:\n{p.description}\n"
            + user_ctx_lines
            + "\n\nYou are editing a workflow graph. You MUST produce a runnable graph.\n"
            "Rules:\n"
            "- Ensure every edge references existing nodes.\n"
            "- Ensure agentId values are valid (do not leave placeholder IDs).\n"
            "- Ensure toolName values match exactly the recognized built-in tool names.\n"
            "- Avoid invalid template syntax.\n"
        )

        validation_issues: list[str] = []
        for attempt in range(1, max_attempts + 1):
            attempt_ctx = f"(attempt {attempt}/{max_attempts})"
            instruction = base_instruction
            if last_error:
                instruction += f"\n\nPrevious failure {attempt_ctx}:\n{last_error}\n\nFix it and re-generate the full graph."
            if validation_issues:
                instruction += (
                    f"\n\nValidation issues found {attempt_ctx}:\n"
                    + "\n".join(f"- {iss}" for iss in validation_issues)
                    + "\n\nFix all issues and re-generate the full graph."
                )

            try:
                await ai_edit_workflow(
                    user_id=ctx.user_id,
                    workflow_id=wf.id,
                    instruction=instruction,
                )
            except WorkflowError as exc:
                last_error = f"AI graph generation failed: {exc}"
                validation_issues = []
                continue
            except Exception as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                validation_issues = []
                continue

            # Validate the generated graph; if issues exist, treat as failure and retry.
            validation_issues = await _validate_built_workflow(ctx.user_id, wf.id)
            if not validation_issues:
                return {
                    "created": True,
                    "workflow_id": wf.id,
                    "name": wf.name,
                    "url": f"/workflows?id={wf.id}",
                    "ai_generation_failed": False,
                    "message": "Workflow created with AI-generated nodes. Open the URL to review and run it.",
                }

            last_error = "Validation failed: generated workflow graph had issues."

        # Step 3: Fail hard after retries
        # Disable the partially-built workflow so it won't silently appear.
        try:
            await prisma.workflow.update(where={"id": wf.id}, data={"enabled": False})
        except Exception:
            # Best-effort only; we still return the failure.
            pass

        return {
            "error": "Workflow build failed after retries.",
            "created": False,
            "workflow_id": wf.id,
            "name": wf.name,
            "url": f"/workflows?id={wf.id}",
            "attempts": max_attempts,
            "last_error": last_error,
            "validation_issues": validation_issues,
        }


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
