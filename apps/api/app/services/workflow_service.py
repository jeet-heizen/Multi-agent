from __future__ import annotations

import asyncio
import json
import logging
import re
import shlex
import time
from collections import defaultdict
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

# Progress callback: receives a human-readable phase label (e.g. "Searching the web…")
# for the currently executing node, used to drive live status text in the UI.
ProgressCb = Callable[[str], Awaitable[None]]

from app.core.settings import settings
from app.db.client import prisma
from app.services.cron_service import (
    register_workflow_cron,
    unregister_workflow_cron,
    validate_cron_expression,
)
from app.services.execution_logger import execution_logger
from app.services.secrets_service import list_secrets
from app.services.usage_event_service import log_usage_event_best_effort
from app.utils.crypto import decrypt_str, derive_aes256_key

logger = logging.getLogger(__name__)

# Built-in variable names that are auto-populated at runtime (not user secrets)
_BUILTIN_VARIABLE_NAMES = frozenset(
    {"CURRENT_DATE_YYYY_MM_DD", "CURRENT_DATE", "CURRENT_TIME", "CURRENT_DATETIME"}
)


def _get_builtin_variables() -> dict[str, str]:
    """Return built-in variables (current date/time) for workflow template substitution."""
    now = datetime.now(UTC)
    return {
        "CURRENT_DATE_YYYY_MM_DD": now.strftime("%Y-%m-%d"),
        "CURRENT_DATE": now.strftime("%Y-%m-%d"),
        "CURRENT_TIME": now.strftime("%H:%M:%S"),
        "CURRENT_DATETIME": now.strftime("%Y-%m-%d %H:%M:%S"),
    }


async def _log_workflow_run_best_effort(
    *,
    user_id: str | None,
    workflow_id: str,
    workflow_name: str | None,
    status: str,
    meta: dict[str, object] | None,
) -> None:
    await log_usage_event_best_effort(
        user_id=user_id,
        kind="workflow_run",
        target_type="workflow",
        name=workflow_name,
        target_id=workflow_id,
        conversation_id=None,
        agent_id=None,
        status=status,
        meta=meta,
    )


class WorkflowError(Exception):
    pass


def _sanitize_json_control_chars(raw: str) -> str:
    """Escape unescaped control characters inside JSON string values.

    LLMs sometimes emit literal newlines/tabs inside string values which
    makes json.loads fail. This walks the characters and escapes them
    properly while preserving valid JSON structure.
    """
    result: list[str] = []
    in_string = False
    escape_next = False
    _escape_map = {"\n": "\\n", "\r": "\\r", "\t": "\\t", "\b": "\\b", "\f": "\\f"}
    for ch in raw:
        if escape_next:
            result.append(ch)
            escape_next = False
        elif ch == "\\":
            result.append(ch)
            escape_next = True
        elif ch == '"':
            in_string = not in_string
            result.append(ch)
        elif in_string and ord(ch) < 0x20:
            result.append(_escape_map.get(ch, f"\\u{ord(ch):04x}"))
        else:
            result.append(ch)
    return "".join(result)


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------


async def _get_user_timezone(user_id: str) -> str:
    """Return the user's stored timezone, defaulting to UTC."""
    user = await prisma.user.find_unique(where={"id": user_id})
    tz = (user.timezone if user and user.timezone else None) or "UTC"
    # Reject the old placeholder default so users get UTC until they set a real tz
    return tz if tz != "Asia/Calcutta" else "UTC"


def _ensure_terminal_end_node(graph: dict[str, Any]) -> dict[str, Any]:
    """Guarantee the graph has exactly one `end` node and that every leaf node
    (any non-`end` node with no outgoing edge) connects into it, so a run always
    converges on and terminates at `end`. Idempotent — safe to call on any graph.
    """
    if not isinstance(graph, dict):
        return graph
    nodes = graph.get("nodes")
    edges = graph.setdefault("edges", [])
    if not isinstance(nodes, list) or not isinstance(edges, list):
        return graph

    end_nodes = [n for n in nodes if isinstance(n, dict) and n.get("type") == "end"]
    if end_nodes:
        end_node = end_nodes[0]
        # Collapse any accidental duplicate end nodes into the first, repointing edges.
        extra_ids = {n.get("id") for n in end_nodes[1:]}
        if extra_ids:
            nodes[:] = [n for n in nodes if n.get("id") not in extra_ids]
            for e in edges:
                if isinstance(e, dict) and e.get("target") in extra_ids:
                    e["target"] = end_node.get("id")
            edges[:] = [
                e for e in edges if not (isinstance(e, dict) and e.get("source") in extra_ids)
            ]
    else:
        max_y = max(
            (
                n.get("position", {}).get("y", 0)
                for n in nodes
                if isinstance(n, dict) and isinstance(n.get("position"), dict)
            ),
            default=0,
        )
        end_node = {
            "id": "end-node",
            "type": "end",
            "position": {"x": 350, "y": max_y + 160},
            "data": {"label": "End"},
        }
        nodes.append(end_node)

    end_id = end_node.get("id")

    # `end` is terminal — drop any outgoing edges from it.
    edges[:] = [e for e in edges if not (isinstance(e, dict) and e.get("source") == end_id)]

    nodes_with_outgoing = {e.get("source") for e in edges if isinstance(e, dict)}
    existing_edge_keys = {
        (e.get("source"), e.get("target")) for e in edges if isinstance(e, dict)
    }

    # Connect every leaf (no outgoing edge) into `end`.
    for n in nodes:
        if not isinstance(n, dict):
            continue
        nid = n.get("id")
        if n.get("type") == "end" or nid == end_id:
            continue
        if nid in nodes_with_outgoing:
            continue  # already flows downstream
        if (nid, end_id) in existing_edge_keys:
            continue
        edges.append({"id": f"e-{nid}-{end_id}", "source": nid, "target": end_id})
        existing_edge_keys.add((nid, end_id))

    graph["nodes"] = nodes
    graph["edges"] = edges
    return graph


async def _resolve_agent_ids_in_graph(graph: dict[str, Any], user_id: str) -> dict[str, Any]:
    """Walk the graph and resolve placeholder agentIds in agent_call nodes to real DB IDs."""
    nodes = graph.get("nodes", [])
    resolved_nodes = []
    for node in nodes:
        if node.get("type") == "agent_call":
            data = dict(node.get("data") or {})
            raw_id = data.get("agentId")
            if raw_id:
                real_id = await _resolve_agent_id(str(raw_id), user_id)
                if real_id:
                    data["agentId"] = real_id
                    node = {**node, "data": data}
        resolved_nodes.append(node)
    return {**graph, "nodes": resolved_nodes}


async def create_workflow(
    *,
    user_id: str,
    name: str,
    graph: dict[str, Any],
    trigger_type: str = "manual",
    cron_expression: str | None = None,
    timezone: str | None = None,
) -> object:
    if trigger_type == "cron":
        if not cron_expression:
            raise WorkflowError("cronExpression is required when triggerType is 'cron'")
        if not validate_cron_expression(cron_expression):
            raise WorkflowError("Invalid cron expression")

    resolved_tz = timezone or await _get_user_timezone(user_id)

    # Resolve placeholder agent IDs (e.g. {{MainAgent}}) to real DB IDs before saving
    graph = await _resolve_agent_ids_in_graph(graph, user_id)

    wf = await prisma.workflow.create(
        data={
            "userId": user_id,
            "name": name,
            "graph": json.dumps(graph),
            "triggerType": trigger_type,
            "cronExpression": cron_expression,
            "timezone": resolved_tz,
        }
    )

    logger.info(
        "create_workflow created workflow_id=%s user_id=%s name=%r trigger_type=%s enabled=%s",
        wf.id,
        user_id,
        name,
        trigger_type,
        getattr(wf, "enabled", None),
    )

    if wf.triggerType == "cron" and wf.enabled:
        await register_workflow_cron(wf.id)  # type: ignore[arg-type]

    return wf


async def list_workflows(*, user_id: str) -> list[object]:
    return await prisma.workflow.find_many(
        where={"userId": user_id},
        order={"createdAt": "desc"},
    )


async def get_workflow(*, user_id: str, workflow_id: str) -> object | None:
    wf = await prisma.workflow.find_unique(where={"id": workflow_id})
    if wf is None or wf.userId != user_id:
        return None
    return wf


async def update_workflow(*, user_id: str, workflow_id: str, data: dict[str, Any]) -> object:
    wf = await prisma.workflow.find_unique(where={"id": workflow_id})
    if wf is None or wf.userId != user_id:
        raise WorkflowError("Workflow not found")

    update_data: dict[str, Any] = {}
    if "name" in data:
        update_data["name"] = data["name"]
    if "graph" in data:
        resolved_graph = await _resolve_agent_ids_in_graph(data["graph"], user_id)
        update_data["graph"] = json.dumps(resolved_graph)
    if "enabled" in data:
        update_data["enabled"] = data["enabled"]

    if "triggerType" in data:
        update_data["triggerType"] = data["triggerType"]
    if "cronExpression" in data:
        update_data["cronExpression"] = data["cronExpression"]
    if "timezone" in data:
        update_data["timezone"] = data["timezone"]

    # Validate cron settings if applicable
    new_trigger_type = update_data.get("triggerType", wf.triggerType)
    new_cron_expression = update_data.get("cronExpression", wf.cronExpression)
    if new_trigger_type == "cron":
        if not new_cron_expression:
            raise WorkflowError("cronExpression is required when triggerType is 'cron'")
        if not validate_cron_expression(str(new_cron_expression)):
            raise WorkflowError("Invalid cron expression")

    updated = await prisma.workflow.update(where={"id": workflow_id}, data=update_data)

    # Manage scheduler registration
    if updated.triggerType == "cron" and updated.enabled:
        await register_workflow_cron(updated.id)  # type: ignore[arg-type]
    else:
        await unregister_workflow_cron(updated.id)  # type: ignore[arg-type]

    return updated


async def delete_workflow(*, user_id: str, workflow_id: str) -> None:
    wf = await prisma.workflow.find_unique(where={"id": workflow_id})
    if wf is None or wf.userId != user_id:
        raise WorkflowError("Workflow not found")

    await unregister_workflow_cron(workflow_id)
    await prisma.workflow.delete(where={"id": workflow_id})


async def generate_workflow_clarifications(
    *, user_id: str, description: str
) -> list[dict[str, Any]]:
    """Use an LLM to generate targeted clarifying MCQ questions for a workflow request."""
    from langchain_core.messages import HumanMessage, SystemMessage

    from app.llm.langgraph.model import build_chat_model, resolve_provider_model
    from app.llm.langgraph.usage_tracker import RunUsageTracker
    from app.services.usage_service import log_usage

    # Gather user's agents for richer context
    agents = await prisma.agent.find_many(where={"userId": user_id})
    agents_info = ", ".join(f'"{a.name}"' for a in agents) if agents else "none configured"

    system_prompt = f"""You are a workflow assistant helping a user build an automation workflow.
Given the user's request, generate 2-3 targeted clarifying questions in multiple-choice format.
Only ask about things that are genuinely unclear or have meaningful alternatives.

Available agents for this user: {agents_info}

Return ONLY valid JSON with no markdown fences:
{{"questions": [{{"text": "question text", "options": ["Option A", "Option B", "Option C", "Other"]}}]}}

Rules:
1. Generate 2-3 questions maximum — only ask what's truly unclear from the request.
2. Each question must have 3-5 concrete, specific options relevant to the user's request.
3. The last option of every question MUST always be "Other".
4. Options should be short and specific (e.g. "Gmail", "Slack", "Every Monday at 9am").
5. Do not ask about things already clear from the user's message.
6. Focus on: trigger/schedule, specific services/tools involved, output destination, data source."""

    user_msg = f"User's workflow request: {description}"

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
                user_id=user_id,
                provider=totals.provider,
                model=totals.model,
                input_tokens=totals.input_tokens,
                output_tokens=totals.output_tokens,
                conversation_id=None,
                agent_id=None,
                reason="workflow",
            )
    except Exception:
        logger.exception("Failed to log token usage for workflow clarification")
    raw = response.content if hasattr(response, "content") else str(response)

    raw = raw.strip()
    for fence in ("```json", "```"):
        if raw.startswith(fence):
            raw = raw[len(fence) :]
    if raw.endswith("```"):
        raw = raw[:-3]
    raw = raw.strip()

    try:
        parsed = json.loads(raw)
        questions = parsed.get("questions", [])
        # Validate structure
        result = []
        for q in questions:
            if (
                isinstance(q, dict)
                and "text" in q
                and "options" in q
                and isinstance(q["options"], list)
            ):
                # Ensure "Other" is always last
                opts = [o for o in q["options"] if o != "Other"]
                opts.append("Other")
                result.append({"text": q["text"], "options": opts})
        return result if result else _fallback_questions()
    except (json.JSONDecodeError, KeyError):
        return _fallback_questions()


def _fallback_questions() -> list[dict[str, Any]]:
    """Minimal fallback if LLM returns unexpected output."""
    return [
        {
            "text": "How should this workflow be triggered?",
            "options": ["Manually (on demand)", "On a schedule", "Other"],
        },
        {
            "text": "What's the main tool or service involved?",
            "options": ["Email / Calendar", "Web search", "Custom API", "AI agent", "Other"],
        },
    ]


async def generate_workflow_description(*, user_id: str, workflow_id: str) -> object:
    """Use an LLM to generate a concise one-line description for a workflow and persist it."""
    from langchain_core.messages import HumanMessage, SystemMessage

    from app.llm.langgraph.model import build_chat_model, resolve_provider_model
    from app.llm.langgraph.usage_tracker import RunUsageTracker
    from app.services.usage_service import log_usage

    wf = await prisma.workflow.find_unique(where={"id": workflow_id})
    if wf is None or wf.userId != user_id:
        raise WorkflowError("Workflow not found")

    graph = _parse_graph(wf.graph)  # type: ignore[arg-type]

    # Build a readable node summary
    nodes = graph.get("nodes", [])
    node_summaries = []
    for n in nodes:
        ntype = n.get("type", "")
        label = n.get("data", {}).get("label", ntype)
        if ntype not in ("start", "end"):
            node_summaries.append(f"{ntype}: {label}")

    nodes_text = ", ".join(node_summaries) if node_summaries else "no steps yet"
    trigger = wf.triggerType or "manual"

    system_prompt = (
        "You are a workflow documentation assistant. "
        "Given a workflow's name, trigger type, and steps, write a single concise sentence (max 120 chars) "
        "describing what the workflow does. Be specific and action-oriented. "
        "Return ONLY the description sentence — no quotes, no punctuation at the end, no extra text."
    )
    user_msg = f"Workflow name: {wf.name}\nTrigger: {trigger}\nSteps: {nodes_text}"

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
                user_id=user_id,
                provider=totals.provider,
                model=totals.model,
                input_tokens=totals.input_tokens,
                output_tokens=totals.output_tokens,
                conversation_id=None,
                agent_id=None,
                reason="workflow",
            )
    except Exception:
        logger.exception("Failed to log token usage for workflow description generation")

    description = (response.content if hasattr(response, "content") else str(response)).strip()
    # Trim to max 200 chars
    description = description[:200]

    updated = await prisma.workflow.update(
        where={"id": workflow_id},
        data={"description": description},
    )
    return updated


async def ai_edit_workflow(*, user_id: str, workflow_id: str, instruction: str) -> object:
    """Use an LLM to modify a workflow graph based on a natural language instruction."""
    from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

    from app.llm.langgraph.model import build_chat_model, resolve_provider_model
    from app.llm.langgraph.usage_tracker import RunUsageTracker
    from app.services.usage_service import log_usage
    from app.tools.factory import build_tool_registry

    wf = await prisma.workflow.find_unique(where={"id": workflow_id})
    if wf is None or wf.userId != user_id:
        raise WorkflowError("Workflow not found")

    logger.info(
        "ai_edit_workflow start workflow_id=%s user_id=%s instruction_len=%d",
        workflow_id,
        user_id,
        len(instruction or ""),
    )

    graph = _parse_graph(wf.graph)  # type: ignore[arg-type]

    # Gather user's agents for context
    agents = await prisma.agent.find_many(where={"userId": user_id})
    agents_info = "\n".join(f'  - id: "{a.id}", name: "{a.name}", kind: "{a.kind}"' for a in agents)

    # Build tool catalog so the AI knows exact toolName values and their args schemas
    registry = build_tool_registry()
    tool_lines: list[str] = []
    for t in registry.list_tools():
        schema = t.input_model.model_json_schema()
        props = schema.get("properties", {})
        required = set(schema.get("required", []))
        param_parts: list[str] = []
        for pname, pdef in props.items():
            ptype = pdef.get("type", "any")
            req_marker = " (required)" if pname in required else " (optional)"
            pdesc = pdef.get("description", "")
            param_parts.append(f"    - {pname}: {ptype}{req_marker} — {pdesc}")
        params_str = "\n".join(param_parts) if param_parts else "    (no parameters)"
        tool_lines.append(
            f'  toolName: "{t.name}"\n  description: {t.description}\n  args schema:\n{params_str}'
        )

    tools_catalog = "\n\n".join(tool_lines)

    # --- RAG: Enrich with detailed tool documentation for relevant tools ---
    rag_tool_docs_section = ""
    try:
        from app.services.tool_docs_index_service import search_tool_docs

        rag_results = await search_tool_docs(instruction, limit=10)
        if rag_results:
            rag_lines = []
            for r in rag_results:
                rag_lines.append(f"### {r['heading']}\n{r['content'].strip()}")
            rag_tool_docs_section = (
                "\n\n## Detailed Tool Documentation (from RAG — use these exact parameter names, types, and constraints)\n"
                + "\n\n".join(rag_lines)
            )
    except Exception as exc:
        logger.debug("RAG tool doc search failed in ai_edit_workflow: %s", exc)

    _agents_info_str = agents_info if agents_info else "  (none configured yet)"
    _graph_str = json.dumps(graph, indent=2)

    system_prompt = """You are a workflow graph editor. The user will give you a natural language instruction to modify a workflow graph.

## TRIGGER / SCHEDULE CHANGES — READ THIS FIRST
If the user wants to change WHEN the workflow runs (e.g. "run every Monday at 9am", "trigger every 8 hours", "set to manual", "schedule at 10am daily"), you MUST:
- Set "triggerType" to "manual" or "cron" in your response
- Set "cronExpression" to the correct cron string when triggerType is "cron"
- Do NOT add any nodes for this — the Start node handles it automatically
- Leave the nodes and edges UNCHANGED unless the user also asked to change the graph

Common cron expressions:
- Every N minutes: */N * * * *  (e.g. */15 * * * * = every 15 min)
- Every N hours: 0 */N * * *  (e.g. 0 */8 * * * = every 8 hours)
- Every day at H am: 0 H * * *  (e.g. 0 9 * * * = 9am daily)
- Weekdays at H am: 0 H * * 1-5  (e.g. 0 9 * * 1-5 = weekdays 9am)
- Specific day at H am: 0 H * * D  (D: 0=Sun,1=Mon,2=Tue,3=Wed,4=Thu,5=Fri,6=Sat)
- Specific days (comma): 0 H * * D,D  (e.g. 0 9 * * 1,3,5 = Mon/Wed/Fri)

## Node types
- "start" — entry point. data: variables (dict of {{name: default_value}})
- "end" — terminal node
- "agent_call" — calls an AI agent. data: agentId (string), label, prompt (string, may use {{{{nodeId.output}}}} or {{{{variableName}}}} refs)
- "tool_call" — calls a built-in tool. data: toolName (MUST match exactly from catalog below), label, args (object matching the tool's schema). Use args keys exactly as listed in the schema.
- "condition" — branching. data: condition (expression like `{{{{node1.output}}}} == "success"`), label. Outgoing edges use sourceHandle "true" or "false".
- "api_call" — HTTP request. data: url, method (GET/POST/PUT/DELETE/PATCH), apiHeaders ([{{key,value}}]), bodyType (none/json/text), bodyContent, label

Any action node's data may also carry `isOutput: true` to flag its result as a primary workflow output (surfaced prominently in the run view). See the "Output marking" rule below.

## Template variables — CRITICAL, READ CAREFULLY
The template engine supports two reference syntaxes in any prompt, arg, url, or condition field:
- `{{{{variableName}}}}` — resolves a start-node variable by its name (e.g. `{{{{domain}}}}`)
- `{{{{nodeId.field}}}}` — resolves a previous node's output field (e.g. `{{{{agent-1001.output}}}}`)

NEVER write `{{{{start-1.variables.domain}}}}` or any other dot-path through the start node — start nodes do NOT appear in node outputs, so that pattern will NEVER resolve.

### Handling concrete values the user provides
If the user mentions a specific value (domain, URL, email, name, etc.):
- EITHER embed it directly as a literal string in the prompt/args (simplest, always correct)
- OR define it as a start-node variable WITH that value as the default, then reference it as `{{{{variableName}}}}`

Example — user says "look up pags.ai keywords":
CORRECT option A (hardcoded): prompt contains "...the domain pags.ai..."
CORRECT option B (variable): start node has `{{"variables": {{"domain": "pags.ai"}}}}`, prompt uses `{{{{domain}}}}`
WRONG: start node has `{{"variables": {{"domain": ""}}}}` and prompt uses `{{{{start-1.variables.domain}}}}`

### When to use variables vs. literals
- Use a start-node variable when the value is something the user will want to change between runs (e.g. a domain to research, a recipient email, a search query, a feed URL, thresholds).
- ALWAYS set the default_value to the concrete value the user mentioned — NEVER leave it blank or empty string.
- If the user said "monitor @elonmusk" → variable default must be "elonmusk", NOT "".
- If the user said "likes above 100" → variable default must be "100", NOT "".
- If the user said "search for AI news" → variable default must be "AI news", NOT "".
- Variables with empty defaults are a DEFECT. The workflow must be runnable immediately without user edits.
- Use a literal when the value is fixed and will never change.

## Edge format
{{ id, source, target, sourceHandle? ("true"/"false" for condition branches) }}

## Layout
Top-to-bottom, x=350, y increments by 160 per row. Parallel branches: x=150 and x=550.

## Available agents
__AGENTS_INFO__

## Available tools (for tool_call nodes — use EXACT toolName values)
__TOOLS_CATALOG__

## Current graph
__GRAPH_JSON__

## Rules

### Output format
1. Return ONLY a valid JSON object — no markdown fences, no explanation.
2. Trigger/schedule changes: return `{{ "nodes": [...], "edges": [...], "triggerType": "cron", "cronExpression": "..." }}`. Leave nodes/edges unchanged unless also asked.
3. Graph-only changes: return `{{ "nodes": [...], "edges": [...] }}`.

### Node structure
4. Every node needs: id, type, position (`{{x, y}}`), data (with at least `label`).
5. Every edge needs: id (`e-<source>-<target>`), source, target.
6. Preserve existing node IDs. New node IDs: `<type>-1001`, `<type>-1002`, etc.
7. Keep existing nodes/edges unless the instruction explicitly says to remove or replace them.

### Graph structure — PARALLELISM & TERMINATION — CRITICAL
7a. PARALLELIZE independent work. Two action nodes that do NOT depend on each other's output MUST run in parallel: connect BOTH from their common predecessor (usually the `start` node) instead of chaining them one after another. The engine executes the graph in concurrent waves, so parallel branches run at the same time and finish faster.
7b. Chain nodes in series ONLY when one node consumes another's output — i.e. its prompt/args/url/condition contains a `{{{{otherNodeId.field}}}}` reference. If node B references node A, add edge A→B. If B does not reference A (or any other action node), do NOT put it after A — branch it from `start` instead.
7c. CONVERGE to a single `end` node. Every workflow MUST contain exactly one `end` node. EVERY leaf action node (any node that no other action node depends on) MUST have an edge INTO the `end` node. The `end` node itself has NO outgoing edges. A workflow that does not terminate at `end` is a DEFECT.
7d. `start` connects to every node that has no action-node dependency (the roots of the parallel branches). A `condition` node's "true"/"false" branches may also converge into `end`.

### Output marking — set data.isOutput
7e. Mark the node(s) that produce the workflow's primary result by setting `isOutput: true` in their `data`. This is the value a user cares about seeing when the run finishes.
   - Typically the final leaf action node(s) — the ones feeding directly into `end`.
   - When several independent branches each yield a meaningful result, mark each of their leaf nodes.
   - Do NOT mark a node whose only job is to DELIVER a result externally (email_send, gmail_send_email, send_email_from_app, slack/notify sends, db_record_insert) — mark the node that GENERATED the content instead. If a generator feeds directly into such a delivery node, mark the generator.
   - `start`, `end`, and `condition` nodes are never outputs.
   - Preserve any `isOutput` already set on existing nodes unless the instruction says otherwise.

### OPTIMAL NODES — NOT TOO MANY, NOT TOO FEW — CRITICAL
8. Aim for the OPTIMAL number of nodes: give each genuinely distinct STAGE of work its own node, and nothing more. Not the fewest possible, and not one node per micro-step — the right granularity.
   - A stage is "distinct" (deserves its own node) when it uses a different tool/integration, OR is a separable unit of work worth seeing and retrying on its own (fetch → analyse/research → generate → deliver are usually distinct stages).
   - MERGE only trivial glue: don't add logging, status-check, pass-through, or agent_call nodes that just relay data. If a tool_call already returns the needed data, don't add a node to "process" it unless real transformation is required.
   - Do NOT cram unrelated stages into one giant agent_call just to lower the count — that hides steps and hurts observability. One node that "filters + researches + drafts" is usually better split into research and drafting.
   - Typical multi-stage workflow: start + 2–5 action nodes + end. One or two action nodes is right for a simple task; a research-and-produce task usually lands around 3–4.

### EXECUTION MODEL — ONE PASS, NO MANUAL LOOPS — CRITICAL
8a. Each trigger fires exactly ONE top-to-bottom pass. There is NO loop-back, NO per-item graph iteration, and NO state carried between runs except what a tool explicitly reads or writes. Do NOT build a graph that simulates a loop or a state machine — that is the #1 cause of bloated graphs.
8b. A single node already handles a whole COLLECTION. A search/list tool (e.g. gmail_search_emails, rss_fetch) returns ALL matching items at once; the next node processes every item at once. Do NOT split a collection into per-item nodes.
8c. FORBIDDEN scaffolding nodes — NEVER create these; the work belongs inside an action node, or is handled by the trigger and a scoped tool query:
    - "Load state" / "Save cursor" pass-through nodes that merely stash a value between steps — the engine already passes each node's output forward. (LEGIT dedup is allowed and encouraged when the user wants to avoid re-processing items across runs: read the ledger ONCE with `db_records_query` and write per-item with `db_record_upsert` INSIDE the agent — see the REFERENCE EXAMPLE at the end. Prefer a scoped trigger query like `newer_than:1d is:unread` when a durable ledger is not required.)
    - "Plan …" / "Decide steps" / "Prepare …" nodes — planning is the agent's internal job, not a graph node.
    - "Pick one candidate" / "Get full item" / "Choose which pages to scrape" — per-item drill-down happens INSIDE one agent_call, never as separate nodes.
8d. Split by STAGE, not by item. "search the web → choose pages → scrape → write reply" is over-split (choose/scrape are one research stage) — but so is collapsing fetch + research + generation into a single node. The optimal shape for "check inbox → answer relevant emails" is ~3 stages: fetch (tool_call gmail search) → research the answers (agent_call with web tools) → compose & create drafts (agent_call / tool_call). Each stage is one node covering the whole batch.

### CONDITION NODES — RARE, ONLY FOR REAL BRANCHES
8e. Add a `condition` node ONLY when the user explicitly wants two genuinely DIFFERENT downstream actions (e.g. "if it's urgent text me, otherwise just log it"). Most workflows need ZERO condition nodes.
8f. NEVER use a condition for an internal judgment like "is this relevant?", "did we find any emails?", or "is the list empty?". The agent handles those cases itself by simply doing nothing when there is no match. A "Found X? → true/false" branch where one side is empty, or where both sides converge straight into `end`, is a DEFECT — remove it and let the agent no-op.

### No placeholders — MANDATORY
9. Every tool arg, prompt, url, or condition value MUST be a real concrete value or a valid `{{{{variableName}}}}` / `{{{{nodeId.field}}}}` reference.
   FORBIDDEN placeholder strings (never use these): `example.com`, `your-domain.com`, `YOUR_EMAIL`, `<recipient>`, `INSERT_HERE`, `test@test.com`, `placeholder`, `YOUR_API_KEY`, `ENTER_VALUE`, `TODO`, `<value>`, `yourusername`, `your_token`.
   - If the instruction contains a real value (email, URL, keyword, handle), embed it as a literal string OR set it as a start-node variable default.
   - If a required arg value is unknown and not provided by the user, use a start-node variable with a descriptive name and a non-empty example default.

### Variable references — EXACT SYNTAX ONLY
10. Start-node variable: `{{{{variableName}}}}` (e.g. `{{{{searchQuery}}}}`). NEVER `{{{{start-1.variables.key}}}}`.
11. Prior node output: every action node's result is ALWAYS wrapped under a single top-level `output` key — there is NO other top-level field.
    - Whole result: `{{{{nodeId.output}}}}` (e.g. `{{{{agent-1001.output}}}}`).
    - A SPECIFIC field: reference it THROUGH `.output` — `{{{{agent-1001.output.fieldName}}}}` — AND the producing agent_call's prompt MUST instruct it to return STRICT JSON containing exactly that field.
    - NEVER write `{{{{agent-1001.fieldName}}}}` (skipping `.output.`). That key does not exist, the reference will NOT resolve, and the raw `{{{{...}}}}` text is passed downstream verbatim — e.g. into an email `to`, causing a runtime "Invalid To header" / 400.
11a. STRUCTURED HAND-OFF: when a tool_call consumes distinct pieces produced by an agent (e.g. email `to` / `subject` / `body`), the upstream agent_call's prompt MUST end with an explicit contract like: `Return ONLY JSON: {{"to": "<real email address>", "subject": "...", "body": "..."}}` — and the tool args must reference `{{{{thatAgent.output.to}}}}`, `{{{{thatAgent.output.subject}}}}`, `{{{{thatAgent.output.body}}}}`. If you cannot guarantee the agent emits that exact JSON, do NOT split — deliver from inside the agent (see rule 17a).
12. TEMPLATE COMPLETENESS: Scan every node before returning. Every `{{{{variableName}}}}` used anywhere MUST have a matching entry in the start node’s `variables` dict with a NON-EMPTY default value. Empty string "" defaults are FORBIDDEN — always use the real value the user provided or a sensible example. Every `{{{{nodeId.output...}}}}` reference must point at a node that actually runs before it, and must go through `.output`.

### Tool accuracy
13. `toolName` MUST match EXACTLY a name from the "Available tools" catalog. Never invent or approximate. If unsure, use `agent_call` instead.
14. Fill ALL required args for every tool_call. Check the schema — missing required args cause runtime failures.

### Agent call vs code_execute — IMPORTANT
15. For ANY text processing (summarising, reformatting, classifying, extracting, filtering, translating, composing messages, analysing sentiment, comparing, ranking) — ALWAYS use `agent_call`, NEVER `code_execute`.
16. `code_execute` is ONLY for: mathematical computation, numeric aggregation (sums/averages/stats), CSV/JSON parsing that needs exact numeric precision, or algorithm-heavy tasks that an LLM cannot do reliably.
17. If you need to reformat, filter, or transform text output from a previous node — use `agent_call` with a prompt that references `{{nodeId.output}}`.

### Per-item delivery — a send tool sends ONE message — CRITICAL
17a. Delivery tools (`gmail_send_email`, `send_email_from_app`, `telegram_send_message`, `slack_webhook`, `discord_webhook`, `ntfy_push`) send EXACTLY ONE message to ONE fixed recipient/target per call — they do NOT fan out. If the task is per-item ("reply to EACH incoming email", "message EACH user", "one message per row"), a single downstream delivery tool_call CANNOT express it (there is only one `to`/one body). Instead, put the delivery INSIDE an `agent_call` that has the delivery tool: the agent iterates over the items and sends one reply per item. Do NOT chain a single send tool_call after a "compose replies" agent for a per-item task.
17b. When you DO use a delivery tool_call, its recipient (`to`) MUST resolve to a real address: a concrete email literal, a start-node variable default, or `{{nodeId.output.someField}}` where that field is a genuine address the upstream agent emitted as strict JSON. Never a bare `{{agent.field}}` (see rule 11).
17c. Replying to incoming email is inherently per-item AND each reply goes to a DIFFERENT sender — this is the 17a case. Prefer a single email agent (one that owns the Gmail tools) that reads the matching emails, composes, and sends/replies to each, rather than a compose-agent + one send node.

### Agent accuracy
18. Only use `agent_call` with agents listed in "Available agents". If an agent is not in that list, set `agentId` to null and `label` to `[MISSING: AgentName]`.
18a. Pick an agent that can actually DO the step. An agent_call runs a real agent with a FIXED tool set — if the step must send email or write to the DB, choose an agent that owns those tools. For autonomous email triage / reply / dedup, use the **Email Support Agent** (owns Gmail + web_search + db_* and acts without human confirmation). Do NOT use the plain "Gmail Agent" for unattended sending — it is built to ask a human to confirm first, so it will stall in a headless run.
18b. The **Main Agent** is an orchestrator: it delegates to sub-agents but does NOT itself own execution tools (no Gmail, no db_*). It is a reasonable fallback for broad reasoning/routing steps, but for a step that must directly send email or upsert records, reference a sub-agent that owns those tools (e.g. Email Support Agent), not the Main Agent.

### URL hygiene
19. `url` fields and URL-like args MUST NOT be placeholders. Never use `example.com`, `localhost`, `0.0.0.0`, `YOUR_*`. Use only real URLs from the instruction or outputs of prior nodes.

### Free data & feeds — EXACT PARAMS
20. Prefer these keyless native tools over `api_call`/`http_request` for their domains, with EXACT arg names:
    - `rss_fetch`: url (str, REQUIRED — RSS/Atom feed URL), limit (int, 1-50, default 10). Use for blogs, news, GitHub releases, subreddits ('.rss'), YouTube channels.
    - `weather`: location (str, REQUIRED — city/place name), days (int, 1-16, default 3)
    - `github`: repo (str, REQUIRED — 'owner/name'), resource ('repo'|'issues'|'releases'|'commits'|'contributors'), limit (int, 1-50)
    - `hacker_news`: query (str, optional), tags (str, default 'story'), limit (int, 1-50)
    - `wikipedia`: query (str, REQUIRED), lang (str, default 'en')
    - `crypto_price`: coins (str — CoinGecko ids like 'bitcoin,ethereum'), vs_currency (str, default 'usd'); `fx_rates`: base, symbols, amount

### JSON DB (User Database) — EXACT PARAMS
21. Use these tools whenever the workflow needs to SAVE, READ, UPDATE, or DELETE structured data. Each user owns named collections; a collection is like a table with a schema.
    Usage order: `db_record_insert` auto-creates the collection on first insert, so a prior `db_collection_create` is NOT required. Use `db_collection_create` only when you need to set a custom JSON Schema upfront.
    - `db_collection_create`: collectionId (str, REQUIRED — slug like 'leads_wf' or 'form_responses'), name (str, REQUIRED — human label), sourceType ('manual'|'page'|'workflow', optional), sourceId (str, optional — id of the workflow/page that owns it), schema (object, optional — JSON Schema draft-07 e.g. {{"type":"object","properties":{{"email":{{"type":"string"}}}}}})
    - `db_record_insert`: collectionId (str, REQUIRED), data (object, REQUIRED — the JSON record to store)
    - `db_records_list`: collectionId (str, REQUIRED), limit (int, 1–500, default 50), skip (int, default 0). Returns: {{records: [{{id, data, createdAt, updatedAt}}], total}}
    - `db_record_update`: collectionId (str, REQUIRED), recordId (str, REQUIRED — id from insert/list), data (object, REQUIRED — full replacement)
    - `db_record_delete`: collectionId (str, REQUIRED), recordId (str, REQUIRED)
    - `db_record_patch`: collectionId (str, REQUIRED), recordId (str, REQUIRED), patch (object, REQUIRED — only changed fields; use {{"$inc": N}} to add N to a number, {{"$mul": N}} to multiply). Use instead of db_record_update when only updating specific fields or doing arithmetic on stored numbers.
    - `db_record_upsert`: collectionId (str, REQUIRED), matchField (str, REQUIRED), matchValue (any, REQUIRED), data (object, REQUIRED — supports $inc/$mul). Finds record where matchField==matchValue and merges; inserts if not found. Auto-creates collection. Best for running totals and de-duplication.
    - `db_records_query`: collectionId (str, REQUIRED), filters (array, optional — [{{field, op, value}}], ops: eq/ne/gt/gte/lt/lte/contains/startswith/in), limit (int, default 100), skip (int, default 0). Returns {{records, matched}}.
    - `db_aggregate`: collectionId (str, REQUIRED), operation (str, REQUIRED — count/sum/avg/min/max/median), field (str — required except for count), filters (array, optional). Returns {{result, recordCount}}.
    Always use a stable, descriptive collectionId (e.g. 'leads_workflow', 'signups_page', 'survey_responses'). If the user wants to "save results", "store data", "write to DB", "update a counter", or "persist output" — use these tools, not data_store.

## REFERENCE EXAMPLE — email support auto-reply with dedup (COPY THIS SHAPE for similar tasks)
Use this exact pattern whenever the request is like: "check my last N emails, skip the ones I already handled, reply properly to the new ones, and remember which I handled" (support inboxes, auto-responders, lead triage, etc.).

Trigger: cron (the user's interval).

Nodes — start → tool_call-1001 → tool_call-1002 → agent-1003 → end:
1. tool_call `gmail_search_emails` (id `tool_call-1001`): args `{{ "query": "in:inbox newer_than:1d", "max_results": 10 }}`. Fetches the whole batch in ONE call.
2. tool_call `db_records_query` (id `tool_call-1002`): args `{{ "collectionId": "processed_emails" }}`. Reads the whole "already-handled" ledger in ONE call so the agent can skip those ids.
3. agent_call (id `agent-1003`, `isOutput: true`): use the **Email Support Agent** — an autonomous agent that already owns `gmail_send_email`, `web_search`, and the `db_*` tools and is built to reply + dedup without human confirmation. (Pick whatever agent in "Available agents" owns ALL the tools a step needs; Email Support Agent is the one for this pattern.) Its prompt does the per-item work internally:
   "You handle support email. Incoming batch: {{{{tool_call-1001.output}}}}. Already-processed message ids: {{{{tool_call-1002.output}}}}. For EACH incoming email whose Gmail message id is NOT already in the processed list: (a) compose a correct, well-formatted reply; (b) SEND it by calling gmail_send_email with to = that email's sender, a clear subject, the formatted body, and reply_to_message_id = its message id (for threading); (c) then call db_record_upsert on collection 'processed_emails' with matchField 'messageId', matchValue = that id, data = {{ "messageId": id, "subject": subject, "repliedAt": current ISO time }}. Skip ids already processed. If none are new, do nothing."
4. end (agent-1003 → end).

Why this is the CORRECT shape (do NOT deviate):
- Sending and record-writes are PER-ITEM and each reply goes to a DIFFERENT sender, so they MUST happen INSIDE agent-1003 (it calls the tools once per new email). NEVER add a single downstream `gmail_send_email` tool_call or a single `db_record_upsert` tool_call to "send the reply" / "update the record" — one such node handles only ONE item and its `to` cannot fan out (rules 17a, 11).
- Dedup across runs is a real need, so a DB ledger is correct here: read once with `db_records_query`, write per-item with `db_record_upsert` inside the agent. This is NOT a forbidden "load state" node.
- Node count is OPTIMAL at 2 tool_calls + 1 agent_call: fetch, read-ledger, and the one per-item reason→send→record stage.
- All references go through `.output` (`{{{{tool_call-1001.output}}}}`), never a bare `{{{{node.field}}}}`."""

    system_prompt = (
        system_prompt.replace("__AGENTS_INFO__", _agents_info_str)
        .replace("__TOOLS_CATALOG__", tools_catalog + rag_tool_docs_section)
        .replace("__GRAPH_JSON__", _graph_str)
    )

    user_msg = f"Instruction: {instruction}"

    usage = RunUsageTracker()
    provider, model_name = resolve_provider_model(config=None)
    model = build_chat_model(
        streaming=False,
        callbacks=[usage.handler(provider=provider, model=model_name)],
        # Enable extended thinking so the builder reasons about the optimal graph
        # structure (right number of nodes, parallelism, branching) before emitting JSON.
        reasoning_effort="medium",
    )
    response = await model.ainvoke(
        [SystemMessage(content=system_prompt), HumanMessage(content=user_msg)]
    )

    try:
        for totals in usage.grouped().values():
            await log_usage(
                user_id=user_id,
                provider=totals.provider,
                model=totals.model,
                input_tokens=totals.input_tokens,
                output_tokens=totals.output_tokens,
                conversation_id=None,
                agent_id=None,
                reason="workflow",
            )
    except Exception:
        logger.exception("Failed to log token usage for workflow edit")
    raw = response.content if hasattr(response, "content") else str(response)

    # Strip markdown fences if present
    raw = raw.strip()
    for fence in ("```json", "```"):
        if raw.startswith(fence):
            raw = raw[len(fence) :]
    if raw.endswith("```"):
        raw = raw[:-3]
    raw = raw.strip()

    # Escape any unescaped control characters inside JSON string values
    raw = _sanitize_json_control_chars(raw)

    try:
        new_graph = json.loads(raw)
    except json.JSONDecodeError as first_exc:
        logger.warning(
            "ai_edit_workflow json parse failed (first attempt) workflow_id=%s error=%s raw_prefix=%r",
            workflow_id,
            first_exc,
            raw[:200],
        )
        # Retry once with an explicit correction prompt before giving up
        retry_msg = (
            f"Your previous response was not valid JSON ({first_exc}). "
            "Return ONLY the JSON object — no explanation, no markdown fences, no leading text."
        )
        retry_response = await model.ainvoke(
            [
                SystemMessage(content=system_prompt),
                HumanMessage(content=user_msg),
                AIMessage(content=raw),
                HumanMessage(content=retry_msg),
            ]
        )
        raw2 = retry_response.content if hasattr(retry_response, "content") else str(retry_response)
        raw2 = raw2.strip()
        for fence in ("```json", "```"):
            if raw2.startswith(fence):
                raw2 = raw2[len(fence) :]
        if raw2.endswith("```"):
            raw2 = raw2[:-3]
        raw2 = _sanitize_json_control_chars(raw2.strip())
        try:
            new_graph = json.loads(raw2)
        except json.JSONDecodeError as exc:
            logger.exception(
                "ai_edit_workflow json parse failed (second attempt) workflow_id=%s error=%s",
                workflow_id,
                exc,
            )
            raise WorkflowError(f"AI returned invalid JSON after retry: {exc}") from exc

    if not isinstance(new_graph, dict) or "nodes" not in new_graph:
        logger.error(
            "ai_edit_workflow unexpected graph structure workflow_id=%s type=%s keys=%s",
            workflow_id,
            type(new_graph).__name__,
            list(new_graph.keys()) if isinstance(new_graph, dict) else None,
        )
        raise WorkflowError("AI returned unexpected graph structure")

    # Extract optional trigger fields before resolving the graph
    new_trigger_type: str | None = new_graph.pop("triggerType", None)
    new_cron_expression: str | None = new_graph.pop("cronExpression", None)

    # Guarantee the graph always converges on a single terminal `end` node.
    new_graph = _ensure_terminal_end_node(new_graph)

    # Resolve agent name placeholders
    resolved = await _resolve_agent_ids_in_graph(new_graph, user_id)

    update_data: dict[str, Any] = {"graph": json.dumps(resolved)}

    if new_trigger_type in ("manual", "cron"):
        update_data["triggerType"] = new_trigger_type
        if new_trigger_type == "manual":
            update_data["cronExpression"] = None
        elif new_cron_expression:
            if not validate_cron_expression(new_cron_expression):
                raise WorkflowError(f"AI returned invalid cron expression: {new_cron_expression}")
            update_data["cronExpression"] = new_cron_expression

    updated = await prisma.workflow.update(
        where={"id": workflow_id},
        data=update_data,
    )

    # Update scheduler registration if trigger changed
    if new_trigger_type is not None:
        if updated.triggerType == "cron" and updated.enabled:
            await register_workflow_cron(updated.id)  # type: ignore[arg-type]
        else:
            await unregister_workflow_cron(updated.id)  # type: ignore[arg-type]

    logger.info("ai_edit_workflow updated workflow_id=%s", workflow_id)
    return updated


# ---------------------------------------------------------------------------
# Workflow Run
# ---------------------------------------------------------------------------


async def list_workflow_runs(*, workflow_id: str) -> list[object]:
    return await prisma.workflowrun.find_many(
        where={"workflowId": workflow_id},
        order={"startedAt": "desc"},
    )


async def rerun_workflow_node(
    *, user_id: str, workflow_id: str, run_id: str, node_id: str
) -> dict[str, Any]:
    """Re-execute a single node using the upstream outputs stored from a previous run."""
    wf = await prisma.workflow.find_unique(where={"id": workflow_id})
    if wf is None or wf.userId != user_id:
        raise WorkflowError("Workflow not found")

    run = await prisma.workflowrun.find_unique(where={"id": run_id})
    if run is None or run.workflowId != workflow_id:
        raise WorkflowError("Run not found")

    # Parse stored node outputs from the run
    raw_output = run.output
    if isinstance(raw_output, str):
        try:
            raw_output = json.loads(raw_output)
        except (json.JSONDecodeError, TypeError):
            raw_output = {}
    previous_outputs: dict[str, Any] = raw_output if isinstance(raw_output, dict) else {}

    # Remove the target node's old output so it gets re-computed
    previous_outputs.pop(node_id, None)

    graph = _parse_graph(wf.graph)
    nodes_by_id: dict[str, dict[str, Any]] = {n["id"]: n for n in graph.get("nodes", [])}

    node = nodes_by_id.get(node_id)
    if node is None:
        raise WorkflowError(f"Node '{node_id}' not found in workflow graph")

    # Extract start-node default variables from the graph
    variables: dict[str, Any] = {}
    for n in nodes_by_id.values():
        if n.get("type") == "start":
            node_vars = n.get("data", {}).get("variables", {})
            if isinstance(node_vars, dict):
                variables = {**node_vars, **variables}
    variables = {**_get_builtin_variables(), **variables}

    result = await _execute_single_node(
        user_id=user_id,
        node=node,
        node_outputs=previous_outputs,
        variables=variables,
        workflow_name=wf.name,
        run_id=run.id,
    )
    return result


async def run_workflow(
    *,
    user_id: str,
    workflow_id: str,
    variables: dict[str, Any] | None = None,
    skip_usage_log: bool = False,
) -> object:
    start_time = time.perf_counter()
    workflow_name: str | None = None
    usage_status = "error"
    try:
        wf = await prisma.workflow.find_unique(where={"id": workflow_id})
        if wf is None or wf.userId != user_id:
            raise WorkflowError("Workflow not found")
        workflow_name = wf.name  # type: ignore[assignment]

        graph = _parse_graph(wf.graph)
        nodes_by_id: dict[str, dict[str, Any]] = {n["id"]: n for n in graph.get("nodes", [])}
        edges: list[dict[str, Any]] = graph.get("edges", [])
        outgoing, incoming = _build_graph_maps(edges)

        if variables is None:
            variables = {}
        for node in nodes_by_id.values():
            if node.get("type") == "start":
                node_vars = node.get("data", {}).get("variables", {})
                if isinstance(node_vars, dict):
                    variables = {**node_vars, **variables}
                break
        variables = {**_get_builtin_variables(), **variables}

        run = await prisma.workflowrun.create(data={"workflowId": workflow_id, "status": "running"})

        execution_logger.set_context_sync(
            # conversation_id=conversation_id,
            user_id=user_id,
            run_id=run.id,
            # turn_index=turn_index,
            # agent_id=getattr(agent, "id", None),
            # agent_name=getattr(agent, "name", None),
        )
        print("CTX SET FOR LOGGER")

        logger = logging.getLogger("workflow_execution")
        logger.warning("WORKFLOW_TRACE: About to log WORKFLOW_START")
        workflow_span = await execution_logger.log(
            event_type="WORKFLOW_START",
            content={
                "workflowId": workflow_id,
                "workflowRunId": run.id,
                "workflowName": workflow_name,
            },
        )
        logger.warning("WORKFLOW_TRACE: WORKFLOW_START logged, span=%s", workflow_span)

        node_outputs: dict[str, Any] = {}

        async with (
            execution_logger.scoped_run_id(run.id),
            execution_logger.scoped_parent_span_id(workflow_span or None),
        ):
            completed: set[str] = set()
            skipped: set[str] = set()

            try:
                max_waves = len(nodes_by_id) + 5
                for _ in range(max_waves):
                    ready = _get_ready_nodes(nodes_by_id, incoming, completed, skipped)
                    if not ready:
                        break

                    async def _run_node(nid: str) -> tuple[str, dict[str, Any]]:
                        node = nodes_by_id[nid]
                        node_type = str(node.get("type") or "")
                        start = time.monotonic()
                        node_span = await execution_logger.log(
                            event_type="WORKFLOW_NODE_START",
                            parent_span_id=workflow_span or None,
                            content={
                                "workflowRunId": run.id,
                                "nodeId": nid,
                                "nodeType": node_type,
                            },
                        )
                        try:
                            async with execution_logger.scoped_parent_span_id(node_span or None):
                                result = await _execute_single_node(
                                    user_id=user_id,
                                    node=node,
                                    node_outputs=node_outputs,
                                    variables=variables,
                                    workflow_name=workflow_name,
                                    run_id=run.id,
                                )
                        except Exception as exc:
                            logger.exception("Node %s execution failed", nid)
                            result = {
                                "error": str(exc),
                                "status": "failed",
                                "error_type": type(exc).__name__,
                            }
                            err_span = await execution_logger.log(
                                event_type="WORKFLOW_NODE_END",
                                parent_span_id=node_span or (workflow_span or None),
                                duration_ms=int((time.monotonic() - start) * 1000),
                                content={
                                    "workflowRunId": run.id,
                                    "nodeId": nid,
                                    "status": "error",
                                    "output": result,
                                },
                            )
                            await execution_logger.log(
                                event_type="ERROR",
                                parent_span_id=err_span or (node_span or None),
                                content={
                                    "error": str(exc),
                                    "errorType": type(exc).__name__,
                                    "context": {"workflowRunId": run.id, "nodeId": nid},
                                },
                            )
                            return nid, result

                        duration_ms = int((time.monotonic() - start) * 1000)
                        status = (
                            "error"
                            if isinstance(result, dict) and result.get("status") == "failed"
                            else "success"
                        )
                        await execution_logger.log(
                            event_type="WORKFLOW_NODE_END",
                            parent_span_id=node_span or (workflow_span or None),
                            duration_ms=duration_ms,
                            content={
                                "workflowRunId": run.id,
                                "nodeId": nid,
                                "status": status,
                                "output": result,
                            },
                        )
                        return nid, result

                    results = await asyncio.gather(*[_run_node(nid) for nid in ready])

                    hit_end = False
                    hit_failure = False
                    for nid, result in results:
                        node_outputs[nid] = result
                        completed.add(nid)
                        node = nodes_by_id[nid]
                        if isinstance(result, dict) and result.get("status") == "failed":
                            hit_failure = True
                        elif node.get("type") == "end":
                            hit_end = True
                        elif node.get("type") == "condition":
                            cond_result = result.get("result", False)
                            preferred = "true" if cond_result else "false"
                            protected = {
                                e["target"]
                                for e in outgoing.get(nid, [])
                                if str(e.get("sourceHandle", "")).lower() == preferred
                            }
                            for e in outgoing.get(nid, []):
                                handle = str(e.get("sourceHandle", "")).lower()
                                if handle and handle != preferred:
                                    _mark_subtree_skipped(
                                        e["target"],
                                        outgoing,
                                        incoming,
                                        completed,
                                        skipped,
                                        protected=protected,
                                    )
                    if hit_end or hit_failure:
                        break

                final_status = (
                    "failed"
                    if any(
                        isinstance(v, dict) and v.get("status") == "failed"
                        for v in node_outputs.values()
                    )
                    else "completed"
                )
                run = await prisma.workflowrun.update(
                    where={"id": run.id},
                    data={
                        "status": final_status,
                        "output": json.dumps(node_outputs),
                        "finishedAt": datetime.now(UTC),
                    },
                )
                await execution_logger.log(
                    event_type="WORKFLOW_END",
                    parent_span_id=workflow_span or None,
                    content={
                        "workflowRunId": run.id,
                        "status": final_status,
                        "output": node_outputs,
                    },
                )
            except Exception as exc:
                logger.exception("Workflow run %s failed", run.id)
                run = await prisma.workflowrun.update(
                    where={"id": run.id},
                    data={
                        "status": "failed",
                        "output": json.dumps(
                            {
                                "error": str(exc),
                                "error_type": type(exc).__name__,
                                "node_outputs": node_outputs,
                            }
                        ),
                        "finishedAt": datetime.now(UTC),
                    },
                )
                await execution_logger.log(
                    event_type="WORKFLOW_END",
                    parent_span_id=workflow_span or None,
                    content={
                        "workflowRunId": run.id,
                        "status": "failed",
                        "output": node_outputs,
                    },
                )
                await execution_logger.log(
                    event_type="ERROR",
                    parent_span_id=workflow_span or None,
                    content={
                        "error": str(exc),
                        "errorType": type(exc).__name__,
                        "context": {"workflowRunId": run.id},
                    },
                )

        usage_status = "error" if getattr(run, "status", None) == "failed" else "ok"
        return run
    finally:
        if not skip_usage_log:
            duration_ms = int((time.perf_counter() - start_time) * 1000)
            try:
                await _log_workflow_run_best_effort(
                    user_id=user_id,
                    workflow_id=workflow_id,
                    workflow_name=workflow_name,
                    status=usage_status,
                    meta={"durationMs": duration_ms},
                )
            except Exception:
                logger.exception("Failed to log workflow run usage event")


async def stream_workflow_run(
    *,
    user_id: str,
    workflow_id: str,
    variables: dict[str, Any] | None = None,
    dry_run: bool = False,
) -> AsyncIterator[dict[str, Any]]:
    """Async generator that executes a workflow using parallel BFS and yields node-level events.

    Yields dicts with keys:
      type="node_start"  : nodeId, nodeType
      type="node_done"   : nodeId, status, output (partial)
      type="run_done"    : runId, status
    """
    start_time = time.perf_counter()
    workflow_name: str | None = None
    usage_status = "error"
    try:
        wf = await prisma.workflow.find_unique(where={"id": workflow_id})
        if wf is None or wf.userId != user_id:
            raise WorkflowError("Workflow not found")
        workflow_name = wf.name  # type: ignore[assignment]

        graph = _parse_graph(wf.graph)
        nodes_by_id: dict[str, dict[str, Any]] = {n["id"]: n for n in graph.get("nodes", [])}
        edges: list[dict[str, Any]] = graph.get("edges", [])
        outgoing, incoming = _build_graph_maps(edges)

        if variables is None:
            variables = {}
        for node in nodes_by_id.values():
            if node.get("type") == "start":
                node_vars = node.get("data", {}).get("variables", {})
                if isinstance(node_vars, dict):
                    variables = {**node_vars, **variables}
                break
        variables = {**_get_builtin_variables(), **variables}

        run = await prisma.workflowrun.create(
            data={"workflowId": workflow_id, "status": "running", "isTrial": dry_run}
        )

        from app.services.execution_logger import execution_logger

        execution_logger.set_context_sync(
            user_id=user_id, run_id=run.id, conversation_id=run.id, turn_index=0
        )

        workflow_span = await execution_logger.log(
            event_type="WORKFLOW_START",
            content={
                "workflowId": workflow_id,
                "workflowRunId": run.id,
                "workflowName": workflow_name,
            },
        )

        # Pre-populate user context so {{user.email}}, {{user.name}}, {{user.id}} resolve in templates
        user_record = await prisma.user.find_unique(where={"id": user_id})
        node_outputs: dict[str, Any] = {
            "user": {
                "id": user_id,
                "email": user_record.email if user_record else "",
                "name": user_record.email if user_record else "",
            }
        }
        completed: set[str] = set()
        skipped: set[str] = set()

        try:
            async with (
                execution_logger.scoped_run_id(run.id),
                execution_logger.scoped_parent_span_id(workflow_span or None),
            ):
                max_waves = len(nodes_by_id) + 5
                for _ in range(max_waves):
                    ready = _get_ready_nodes(nodes_by_id, incoming, completed, skipped)
                    if not ready:
                        break

                    # Emit node_start for all nodes in this wave
                    for nid in ready:
                        yield {
                            "type": "node_start",
                            "nodeId": nid,
                            "nodeType": nodes_by_id[nid].get("type", ""),
                        }

                    # Live per-node phase updates ("Ideating…", "Searching the web…") are
                    # pushed onto this queue by the concurrently-running nodes and drained
                    # by the wave loop below so they can be yielded to the client in order.
                    progress_queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
                    last_phase: dict[str, str] = {}

                    def _make_progress_cb(node_id: str) -> ProgressCb:
                        async def _cb(phase: str) -> None:
                            if not phase or last_phase.get(node_id) == phase:
                                return
                            last_phase[node_id] = phase
                            await progress_queue.put(
                                {"type": "node_progress", "nodeId": node_id, "phase": phase}
                            )

                        return _cb

                    # Execute all nodes in this wave concurrently
                    async def _run_node(nid: str) -> tuple[str, dict[str, Any]]:
                        node = nodes_by_id[nid]
                        node_type = str(node.get("type") or "")
                        start = time.monotonic()
                        node_span = await execution_logger.log(
                            event_type="WORKFLOW_NODE_START",
                            parent_span_id=workflow_span or None,
                            content={
                                "workflowRunId": run.id,
                                "nodeId": nid,
                                "nodeType": node_type,
                            },
                        )
                        try:
                            async with execution_logger.scoped_parent_span_id(node_span or None):
                                result = await _execute_single_node(
                                    user_id=user_id,
                                    node=node,
                                    node_outputs=node_outputs,
                                    variables=variables,
                                    workflow_name=workflow_name,
                                    run_id=run.id,
                                    progress_cb=_make_progress_cb(nid),
                                )
                        except Exception as exc:
                            logger.exception("Node %s execution failed (stream)", nid)
                            result = {
                                "error": str(exc),
                                "status": "failed",
                                "error_type": type(exc).__name__,
                            }
                            err_span = await execution_logger.log(
                                event_type="WORKFLOW_NODE_END",
                                parent_span_id=node_span or (workflow_span or None),
                                duration_ms=int((time.monotonic() - start) * 1000),
                                content={
                                    "workflowRunId": run.id,
                                    "nodeId": nid,
                                    "status": "error",
                                    "output": result,
                                },
                            )
                            await execution_logger.log(
                                event_type="ERROR",
                                parent_span_id=err_span or (node_span or None),
                                content={
                                    "error": str(exc),
                                    "errorType": type(exc).__name__,
                                    "context": {"workflowRunId": run.id, "nodeId": nid},
                                },
                            )
                            return nid, result

                        duration_ms = int((time.monotonic() - start) * 1000)
                        status = (
                            "error"
                            if isinstance(result, dict) and result.get("status") == "failed"
                            else "success"
                        )
                        await execution_logger.log(
                            event_type="WORKFLOW_NODE_END",
                            parent_span_id=node_span or (workflow_span or None),
                            duration_ms=duration_ms,
                            content={
                                "workflowRunId": run.id,
                                "nodeId": nid,
                                "status": status,
                                "output": result,
                            },
                        )
                        return nid, result

                    # Run the wave, yielding progress events as they arrive. The gather
                    # future completes when every node in the wave is done; until then we
                    # drain queued phase updates (short timeout keeps it responsive without
                    # busy-waiting).
                    gather_fut = asyncio.gather(*[_run_node(nid) for nid in ready])
                    while not gather_fut.done():
                        try:
                            ev = await asyncio.wait_for(progress_queue.get(), timeout=0.15)
                            yield ev
                        except TimeoutError:
                            continue
                    # Flush any phase updates enqueued right before completion.
                    while not progress_queue.empty():
                        yield progress_queue.get_nowait()
                    results = await gather_fut

                    hit_end = False
                    hit_failure = False
                    for nid, result in results:
                        node_outputs[nid] = result
                        completed.add(nid)
                        node = nodes_by_id[nid]

                        node_out = result
                        status = (
                            node_out.get("status", "completed")
                            if isinstance(node_out, dict)
                            else "completed"
                        )
                        safe_out: dict[str, Any] = {"status": status}
                        if isinstance(node_out, dict):
                            if "error" in node_out:
                                safe_out["error"] = node_out["error"]
                            if "status_code" in node_out:
                                safe_out["status_code"] = node_out["status_code"]
                            if "condition" in node_out:
                                safe_out["condition"] = node_out["condition"]
                            if "result" in node_out:
                                safe_out["result"] = node_out["result"]

                        yield {
                            "type": "node_done",
                            "nodeId": nid,
                            "status": status,
                            "output": safe_out,
                        }

                        if status == "failed":
                            hit_failure = True
                        elif node.get("type") == "end":
                            hit_end = True
                        elif node.get("type") == "condition":
                            cond_result = result.get("result", False)
                            preferred = "true" if cond_result else "false"
                            protected = {
                                e["target"]
                                for e in outgoing.get(nid, [])
                                if str(e.get("sourceHandle", "")).lower() == preferred
                            }
                            for e in outgoing.get(nid, []):
                                handle = str(e.get("sourceHandle", "")).lower()
                                if handle and handle != preferred:
                                    _mark_subtree_skipped(
                                        e["target"],
                                        outgoing,
                                        incoming,
                                        completed,
                                        skipped,
                                        protected=protected,
                                    )
                    if hit_end or hit_failure:
                        break

                final_status = (
                    "failed"
                    if any(
                        isinstance(v, dict) and v.get("status") == "failed"
                        for v in node_outputs.values()
                    )
                    else "completed"
                )
                run = await prisma.workflowrun.update(
                    where={"id": run.id},
                    data={
                        "status": final_status,
                        "output": json.dumps(node_outputs),
                        "finishedAt": datetime.now(UTC),
                    },
                )
                await execution_logger.log(
                    event_type="WORKFLOW_END",
                    parent_span_id=workflow_span or None,
                    content={
                        "workflowRunId": run.id,
                        "status": final_status,
                        "output": node_outputs,
                    },
                )
                yield {"type": "run_done", "runId": run.id, "status": final_status}
                usage_status = "ok"

        except Exception as exc:
            logger.exception("Workflow stream run %s failed", run.id)
            run = await prisma.workflowrun.update(
                where={"id": run.id},
                data={
                    "status": "failed",
                    "output": json.dumps({"error": str(exc), "node_outputs": node_outputs}),
                    "finishedAt": datetime.now(UTC),
                },
            )
            await execution_logger.log(
                event_type="WORKFLOW_END",
                parent_span_id=workflow_span or None,
                content={
                    "workflowRunId": run.id,
                    "status": "failed",
                    "output": node_outputs,
                },
            )
            await execution_logger.log(
                event_type="ERROR",
                parent_span_id=workflow_span or None,
                content={
                    "error": str(exc),
                    "errorType": type(exc).__name__,
                    "context": {"workflowRunId": run.id},
                },
            )
            yield {"type": "run_done", "runId": run.id, "status": "failed"}
            usage_status = "error"
    finally:
        duration_ms = int((time.perf_counter() - start_time) * 1000)
        try:
            await _log_workflow_run_best_effort(
                user_id=user_id,
                workflow_id=workflow_id,
                workflow_name=workflow_name,
                status=usage_status,
                meta={"dryRun": dry_run, "durationMs": duration_ms},
            )
        except Exception:
            logger.exception("Failed to log workflow stream run usage event")


def _build_graph_maps(
    edges: list[dict[str, Any]],
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, set[str]]]:
    """Return (outgoing_edges, incoming_sources) maps."""
    outgoing: dict[str, list[dict[str, Any]]] = defaultdict(list)
    incoming: dict[str, set[str]] = defaultdict(set)
    for e in edges:
        outgoing[e["source"]].append(e)
        incoming[e["target"]].add(e["source"])
    return outgoing, incoming


def _mark_subtree_skipped(
    start_nid: str,
    outgoing: dict[str, list[dict[str, Any]]],
    incoming: dict[str, set[str]],
    completed: set[str],
    skipped: set[str],
    protected: set[str] | None = None,
) -> None:
    """Recursively mark nodes reachable from start_nid as skipped
    when they have no non-skipped/non-completed predecessors left.
    Nodes in 'protected' (e.g. targets of the condition's preferred branch) are never skipped."""
    protected = protected or set()
    skipped.add(start_nid)
    queue = [e["target"] for e in outgoing.get(start_nid, [])]
    while queue:
        nid = queue.pop()
        if nid in completed or nid in skipped or nid in protected:
            continue
        # Only skip if every incoming source is completed or skipped
        if all(src in completed or src in skipped for src in incoming.get(nid, set())):
            skipped.add(nid)
            queue.extend(e["target"] for e in outgoing.get(nid, []))


def _get_ready_nodes(
    nodes_by_id: dict[str, dict[str, Any]],
    incoming: dict[str, set[str]],
    completed: set[str],
    skipped: set[str],
) -> list[str]:
    """Return node IDs whose every predecessor is completed or skipped."""
    return [
        nid
        for nid in nodes_by_id
        if nid not in completed
        and nid not in skipped
        and all(src in completed or src in skipped for src in incoming.get(nid, set()))
    ]


async def _execute_single_node(
    *,
    user_id: str,
    node: dict[str, Any],
    node_outputs: dict[str, Any],
    variables: dict[str, Any],
    workflow_name: str | None = None,
    run_id: str | None = None,
    progress_cb: ProgressCb | None = None,
) -> dict[str, Any]:
    node_type = node.get("type", "")
    if node_type in ("start", "end"):
        return {"status": "completed"}
    if node_type == "agent_call":
        return await _execute_agent_node(
            user_id=user_id,
            node=node,
            previous_outputs=node_outputs,
            variables=variables,
            workflow_name=workflow_name,
            run_id=run_id,
            progress_cb=progress_cb,
        )
    if node_type == "tool_call":
        if progress_cb is not None:
            tool_name = str((node.get("data") or {}).get("toolName") or "")
            await progress_cb(_humanize_tool_phase(tool_name))
        return await _execute_tool_node(
            user_id=user_id, node=node, previous_outputs=node_outputs, variables=variables
        )
    if node_type == "api_call":
        if progress_cb is not None:
            await progress_cb("Sending request…")
        return await _execute_api_call_node(
            user_id=user_id, node=node, previous_outputs=node_outputs, variables=variables
        )
    if node_type == "condition":
        if progress_cb is not None:
            await progress_cb("Evaluating…")
        data = node.get("data", {}) or {}
        condition_expr = data.get("condition") or ""
        cond_result = False
        if condition_expr:
            try:
                rendered = _render(condition_expr, node_outputs, variables)
                cond_result = _evaluate_condition(rendered)
            except Exception:
                pass
        return {"status": "evaluated", "condition": condition_expr, "result": cond_result}
    return {"status": "completed"}


def _parse_graph(raw: Any) -> dict[str, Any]:
    if isinstance(raw, str):
        return json.loads(raw)
    if isinstance(raw, dict):
        return raw
    raise WorkflowError("Invalid workflow graph format")


def _find_unresolved_placeholders(value: Any) -> list[str]:
    """Return list of {{...}} placeholders that were not substituted."""
    found: list[str] = []
    if isinstance(value, str):
        found.extend(re.findall(r"\{\{[^}]+\}\}", value))
    elif isinstance(value, dict):
        for v in value.values():
            found.extend(_find_unresolved_placeholders(v))
    elif isinstance(value, list):
        for item in value:
            found.extend(_find_unresolved_placeholders(item))
    return found


def _resolve_dot_path(obj: Any, path: str) -> Any:
    """Walk a dot-separated path into a nested dict/list structure. Returns None if path not found.
    If a string value is encountered mid-path, tries to parse it as JSON to allow traversal into
    agent outputs that return structured JSON text (e.g. {{agentNode.output.blog.markdown}})."""
    current = obj
    for key in path.split("."):
        if isinstance(current, str):
            # Try to parse string as JSON before giving up
            try:
                current = json.loads(current)
            except (json.JSONDecodeError, ValueError):
                return None
        if isinstance(current, dict) and key in current:
            current = current[key]
        else:
            return None
    return current


def _render(value: Any, previous_outputs: dict[str, Any], variables: dict[str, Any]) -> Any:
    """Recursively replace {{nodeId.output}}, {{nodeId.field.path}}, and {{variableName}} in string values."""
    if isinstance(value, str):
        rendered = value

        # Replace dot-notation node references: {{nodeId.field}} or {{nodeId.field.nested}}
        dot_pattern = re.compile(r"\{\{([a-zA-Z0-9_-]+)\.([a-zA-Z0-9_.]+)\}\}")
        for match in dot_pattern.finditer(rendered):
            nid, path = match.group(1), match.group(2)
            if nid in previous_outputs:
                val = _resolve_dot_path(previous_outputs[nid], path)
                # AI-generated expressions often use {{nodeId.output.field}} where "output" is
                # not actually a key — fall back to stripping the leading "output." prefix.
                if val is None and path.startswith("output."):
                    val = _resolve_dot_path(previous_outputs[nid], path[len("output.") :])
                if val is not None:
                    str_val = json.dumps(val) if not isinstance(val, str) else val
                    rendered = rendered.replace(match.group(0), str_val)

        # Resolve {{anyNodeId.variables.varName}} — AI sometimes generates this anti-pattern
        # instead of the correct {{varName}} syntax. Start nodes are never in previous_outputs
        # so the dot-pattern above can't handle this. Resolve from the variables dict directly.
        node_vars_pattern = re.compile(r"\{\{[a-zA-Z0-9_-]+\.variables\.([a-zA-Z0-9_]+)\}\}")
        for match in node_vars_pattern.finditer(rendered):
            var_name = match.group(1)
            if var_name in variables:
                str_val = (
                    str(variables[var_name])
                    if not isinstance(variables[var_name], str)
                    else variables[var_name]
                )
                rendered = rendered.replace(match.group(0), str_val)

        # Replace user-defined variables: {{variableName}}
        for var_name, var_value in variables.items():
            placeholder = f"{{{{{var_name}}}}}"
            if placeholder in rendered:
                rendered = rendered.replace(
                    placeholder,
                    str(var_value) if not isinstance(var_value, str) else var_value,
                )
        return rendered
    if isinstance(value, dict):
        return {k: _render(v, previous_outputs, variables) for k, v in value.items()}
    if isinstance(value, list):
        return [_render(v, previous_outputs, variables) for v in value]
    return value


async def _render_with_secrets(
    value: Any, previous_outputs: dict[str, Any], variables: dict[str, Any], user_id: str
) -> Any:
    """Like _render but also substitutes {{UPPERCASE_KEY}} patterns with user secrets."""
    rendered = _render(value, previous_outputs, variables)
    # Find any remaining unresolved placeholders that look like secret keys (UPPER_CASE pattern)
    remaining = _find_unresolved_placeholders(rendered)
    secret_candidates = [p for p in remaining if re.fullmatch(r"\{\{[A-Z][A-Z0-9_]*\}\}", p)]
    if secret_candidates:
        secrets = await list_secrets(user_id=user_id)
        aes_key = derive_aes256_key(settings.APP_SECRET_KEY)
        secret_map = {}
        for s in secrets:
            try:
                secret_map[s.key] = decrypt_str(key=aes_key, packed_b64=s.encryptedValue)
            except Exception:
                pass
        if isinstance(rendered, str):
            for placeholder in secret_candidates:
                key = placeholder[2:-2]  # strip {{ and }}
                if key in secret_map:
                    rendered = rendered.replace(placeholder, secret_map[key])
    return rendered


def _evaluate_condition(expr: str) -> bool:
    """Evaluate a rendered condition expression safely (no eval). Supports ==, !=, contains."""
    expr = expr.strip()
    if not expr:
        return False
    # Boolean literals
    if expr.lower() in ("true", "1", "yes"):
        return True
    if expr.lower() in ("false", "0", "no", "null", "none", ""):
        return False

    # LHS == RHS
    m = re.match(r"^(.+?)\s*==\s*(.+)$", expr)
    if m:
        lhs, rhs = m.group(1).strip().strip("\"'"), m.group(2).strip().strip("\"'")
        return lhs == rhs

    # LHS != RHS
    m = re.match(r"^(.+?)\s*!=\s*(.+)$", expr)
    if m:
        lhs, rhs = m.group(1).strip().strip("\"'"), m.group(2).strip().strip("\"'")
        return lhs != rhs

    # LHS contains RHS
    m = re.match(r"^(.+?)\s+contains\s+(.+)$", expr, re.IGNORECASE)
    if m:
        lhs, rhs = m.group(1).strip().strip("\"'"), m.group(2).strip().strip("\"'")
        return rhs in lhs

    # LHS >= RHS  (numeric)
    m = re.match(r"^(.+?)\s*>=\s*(.+)$", expr)
    if m:
        try:
            return float(m.group(1).strip()) >= float(m.group(2).strip())
        except ValueError:
            pass

    # LHS <= RHS  (numeric)
    m = re.match(r"^(.+?)\s*<=\s*(.+)$", expr)
    if m:
        try:
            return float(m.group(1).strip()) <= float(m.group(2).strip())
        except ValueError:
            pass

    # LHS > RHS  (numeric)
    m = re.match(r"^(.+?)\s*>\s*(.+)$", expr)
    if m:
        try:
            return float(m.group(1).strip()) > float(m.group(2).strip())
        except ValueError:
            pass

    # LHS < RHS  (numeric)
    m = re.match(r"^(.+?)\s*<\s*(.+)$", expr)
    if m:
        try:
            return float(m.group(1).strip()) < float(m.group(2).strip())
        except ValueError:
            pass

    # Fallback: non-empty string is truthy
    return bool(expr)


async def _resolve_agent_id(agent_id: str | None, user_id: str) -> str | None:
    """Resolve an agentId that may be a {{PlaceholderName}} to a real DB ID."""
    if not agent_id:
        return None

    # Already looks like a real ObjectId (24 hex chars) — use as-is
    if re.fullmatch(r"[0-9a-fA-F]{24}", agent_id):
        return agent_id

    # Extract name hint from {{AgentName}} pattern
    m = re.fullmatch(r"\{\{(.+?)\}\}", agent_id.strip())
    name_hint = m.group(1).strip() if m else agent_id.strip()

    agents = await prisma.agent.find_many(where={"userId": user_id})

    # 1. Exact name match (case-insensitive)
    for a in agents:
        if a.name.lower() == name_hint.lower():
            return a.id

    # 2. Partial match: hint words appear in agent name
    hint_words = [w for w in re.split(r"\W+", name_hint.lower()) if w and w != "agent"]
    for a in agents:
        name_lower = a.name.lower()
        if hint_words and all(w in name_lower for w in hint_words):
            return a.id

    # 3. Any word from hint in agent name
    for a in agents:
        name_lower = a.name.lower()
        if hint_words and any(w in name_lower for w in hint_words):
            return a.id

    # 4. Fall back to main agent
    for a in agents:
        if a.kind == "main":
            return a.id

    return None


def _humanize_tool_phase(tool_name: str) -> str:
    """Map a tool name to a friendly present-tense phase label for live status text."""
    name = (tool_name or "").lower()
    if "search" in name or "google" in name or name.startswith("web"):
        return "Searching the web…"
    if "gmail" in name or "email" in name or "mail" in name:
        return "Reading email…"
    if "calendar" in name or "event" in name or "schedule" in name:
        return "Checking the calendar…"
    if "http" in name or "fetch" in name or "url" in name or "request" in name or "api" in name:
        return "Fetching data…"
    if "read" in name or "file" in name or "get" in name or "list" in name:
        return "Gathering information…"
    if "write" in name or "create" in name or "send" in name or "post" in name:
        return "Taking action…"
    pretty = tool_name.replace("_", " ").strip() if tool_name else ""
    return f"Using {pretty}…" if pretty else "Working…"


def _agent_event_to_phase(ev: dict[str, Any]) -> str | None:
    """Translate an agent sub-event from stream_events_from_app into a phase label.

    Returns None for events that shouldn't change the visible status.
    """
    et = ev.get("type")
    if et == "delegate_start":
        agent = str(ev.get("agent") or "").replace("_", " ").strip() or "a specialist"
        return f"Delegating to {agent}…"
    if et == "delegate_end":
        return "Combining results…"
    if et == "tool_start":
        return _humanize_tool_phase(str(ev.get("tool") or ""))
    if et == "tool_end":
        return "Analyzing results…"
    if et == "token":
        return "Writing…"
    return None


async def _execute_agent_node(
    *,
    user_id: str,
    node: dict[str, Any],
    previous_outputs: dict[str, Any],
    variables: dict[str, Any] | None = None,
    workflow_name: str | None = None,
    run_id: str | None = None,
    progress_cb: ProgressCb | None = None,
) -> dict[str, Any]:
    data = node.get("data", {})
    raw_agent_id = data.get("agentId")
    prompt = data.get("prompt", "Execute the assigned task.")

    if variables is None:
        variables = {}

    # Render template variables in agentId and prompt
    rendered_agent_id = (
        _render(raw_agent_id, previous_outputs, variables) if raw_agent_id else raw_agent_id
    )
    prompt = _render(prompt, previous_outputs, variables)

    # Resolve placeholder names (e.g. {{MainAgent}}) to real DB agent IDs
    agent_id = await _resolve_agent_id(rendered_agent_id, user_id)

    # Inject context from previous nodes
    if previous_outputs:
        try:
            context_snippet = json.dumps(previous_outputs)
            prompt = f"{prompt}\n\n[Context from previous steps]\n{context_snippet}"
        except Exception:
            pass

    if not agent_id:
        return {
            "error": "No agentId specified on agent_call node. Please configure an agent in the workflow editor.",
            "status": "failed",
        }

    try:
        conversation = await prisma.conversation.create(
            data={
                "userId": user_id,
                "agentId": agent_id,
                "title": f"[Workflow] {workflow_name or node.get('id', 'step')}",
                "channel": "workflow",
            }
        )
        await prisma.message.create(
            data={
                "conversationId": conversation.id,
                "role": "user",
                "content": prompt,
            }
        )

        from app.llm.langgraph.supervisor import stream_events_from_app
        from app.llm.langgraph.usage_tracker import RunUsageTracker
        from app.services.chat_run_service import build_conversation_turn_app
        from app.services.usage_service import log_usage

        usage = RunUsageTracker()
        app, input_state = await build_conversation_turn_app(
            user_id=user_id, conversation_id=conversation.id, usage_tracker=usage, run_id=run_id
        )

        acc: list[str] = []
        if progress_cb is not None:
            await progress_cb("Ideating…")
        async for ev in stream_events_from_app(app, input_state):
            if ev.get("type") == "token":
                acc.append(ev["value"])
            if progress_cb is not None:
                phase = _agent_event_to_phase(ev)
                if phase is not None:
                    await progress_cb(phase)

        result = "".join(acc).strip()

        try:
            for totals in usage.grouped().values():
                await log_usage(
                    user_id=user_id,
                    provider=totals.provider,
                    model=totals.model,
                    input_tokens=totals.input_tokens,
                    output_tokens=totals.output_tokens,
                    conversation_id=conversation.id,
                    agent_id=agent_id,
                    reason="workflow",
                )
        except Exception:
            logger.exception("Failed to log token usage for workflow agent node %s", node.get("id"))

        # If streaming produced no tokens, fall back to reading the last assistant message
        # that the agent wrote to the conversation (some providers/models don't stream)
        if not result:
            last_msg = await prisma.message.find_first(
                where={"conversationId": conversation.id, "role": "assistant"},
                order={"createdAt": "desc"},
            )
            if last_msg and last_msg.content:
                result = last_msg.content

        if result:
            # Only persist the message if it wasn't already saved by the agent itself
            existing = await prisma.message.find_first(
                where={"conversationId": conversation.id, "role": "assistant"},
                order={"createdAt": "desc"},
            )
            if not existing or existing.content != result:
                await prisma.message.create(
                    data={
                        "conversationId": conversation.id,
                        "role": "assistant",
                        "content": result,
                    }
                )
        return {
            "output": result or "(no output)",
            "status": "completed",
            "_input": {"prompt": prompt},
        }
    except Exception as exc:
        logger.exception("Agent call failed for node %s", node.get("id"))
        return {"error": str(exc), "status": "failed", "_input": {"prompt": prompt}}


async def _execute_tool_node(
    *,
    user_id: str,
    node: dict[str, Any],
    previous_outputs: dict[str, Any],
    variables: dict[str, Any] | None = None,
) -> dict[str, Any]:
    data = node.get("data", {})
    tool_name = data.get("toolName")

    if not tool_name:
        return {
            "error": "No toolName specified on tool_call node. Please configure a tool in the workflow editor.",
            "status": "failed",
        }

    try:
        from app.tools.factory import build_tool_registry
        from app.tools.types import ToolContext

        registry = build_tool_registry()
        ctx = ToolContext(user_id=user_id, agent_id=None, conversation_id=None)

        if variables is None:
            variables = {}

        raw_args = data.get("args", {})
        rendered_args = await _render_with_secrets(raw_args, previous_outputs, variables, user_id)

        # Warn about still-unresolved placeholders after secret substitution
        unresolved = _find_unresolved_placeholders(rendered_args)
        if unresolved:
            logger.warning(
                "Tool node %s has unresolved placeholders in args: %s",
                node.get("id"),
                unresolved,
            )

        # For shell_exec nodes: AI-generated scripts often reference `input_data` as a
        # predefined dict of previous node outputs. Use Python's sitecustomize.py mechanism
        # (auto-executed before every script on PYTHONPATH) to inject it as a builtin so
        # it works regardless of whether the script is run inline or written to a file first.
        if tool_name == "shell_exec" and isinstance(rendered_args, dict):
            cmd = rendered_args.get("command", "")
            if cmd and "input_data" in cmd:
                inputs_json = shlex.quote(json.dumps(previous_outputs, default=str))
                prelude = (
                    "mkdir -p /tmp/_wf_pyinit && "
                    "cat > /tmp/_wf_pyinit/sitecustomize.py << 'WF_SC_EOF'\n"
                    "import json as _j, os as _os, builtins as _b\n"
                    "try:\n"
                    "    _b.input_data = _j.loads(_os.environ.get('WORKFLOW_INPUTS', '{}'))\n"
                    "except Exception: pass\n"
                    "WF_SC_EOF\n"
                    f"export WORKFLOW_INPUTS={inputs_json}\n"
                    "export PYTHONPATH=/tmp/_wf_pyinit:$PYTHONPATH\n"
                )
                rendered_args = {**rendered_args, "command": prelude + cmd}

        # For code_execute nodes: prepend a `workflow_inputs` dict so the user's code can
        # reference outputs from previous nodes without needing {{placeholder}} syntax.
        if tool_name == "code_execute" and isinstance(rendered_args, dict) and previous_outputs:
            code = rendered_args.get("code", "")
            language = rendered_args.get("language", "python")
            if code:
                inputs_repr = json.dumps(previous_outputs, default=str)
                if language == "python":
                    prelude = f"import json as _json\nworkflow_inputs = _json.loads({repr(inputs_repr)})\n"
                else:
                    prelude = f"const workflow_inputs = JSON.parse({repr(inputs_repr)});\n"
                rendered_args = {**rendered_args, "code": prelude + code}

        # Capture the input args for debugging display (before invoking, in case it fails)
        tool_input = {"tool_name": tool_name, "args": rendered_args}

        result = await registry.invoke(
            name=tool_name,
            ctx=ctx,
            arguments_json=json.dumps(rendered_args) if rendered_args else "{}",
        )
        # Respect status reported by the tool itself (e.g. code_execute sets "failed" on non-zero exit)
        tool_status = result.get("status", "completed") if isinstance(result, dict) else "completed"
        return {"output": result, "status": tool_status, "_input": tool_input}
    except Exception as exc:
        logger.exception("Tool call failed for node %s", node.get("id"))
        return {
            "error": str(exc),
            "status": "failed",
            "_input": {"tool_name": tool_name, "args": rendered_args},
        }


async def _execute_api_call_node(
    *,
    user_id: str,
    node: dict[str, Any],
    previous_outputs: dict[str, Any],
    variables: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Execute a dedicated api_call node by making an HTTP request with secret substitution."""
    from app.tools.builtin.http_tools import HttpRequestInput, HttpRequestTool
    from app.tools.types import ToolContext

    data = node.get("data", {}) or {}
    if variables is None:
        variables = {}

    url = data.get("url", "")
    method = data.get("method", "GET")
    api_headers_list: list[dict] = data.get("apiHeaders") or []
    body_type = data.get("bodyType", "none")
    body_content = data.get("bodyContent", "")

    if not url:
        return {"error": "No URL specified on api_call node.", "status": "failed"}

    # Render all values with secrets substituted
    url = await _render_with_secrets(url, previous_outputs, variables, user_id)
    method = _render(method, previous_outputs, variables)

    # Build headers dict from list of {key, value} pairs
    headers: dict[str, str] = {}
    for item in api_headers_list:
        k = item.get("key", "").strip()
        v = item.get("value", "")
        if k:
            rendered_v = await _render_with_secrets(str(v), previous_outputs, variables, user_id)
            headers[k] = rendered_v

    # Build body
    body: dict[str, Any] | str | None = None
    if body_type == "json" and body_content:
        rendered_body = await _render_with_secrets(
            body_content, previous_outputs, variables, user_id
        )
        try:
            body = json.loads(rendered_body)
        except json.JSONDecodeError:
            body = rendered_body
    elif body_type == "text" and body_content:
        body = await _render_with_secrets(body_content, previous_outputs, variables, user_id)

    api_input = {"method": method.upper(), "url": url, "headers": headers, "body": body}

    try:
        tool = HttpRequestTool()
        ctx = ToolContext(user_id=user_id, agent_id=None, conversation_id=None)
        payload = HttpRequestInput(
            method=method.upper(),
            url=url,
            headers=headers if headers else None,
            body=body,
        )
        result = await tool.run(ctx, payload)

        # Expose key fields at top level for easy dot-notation access: {{nodeId.body}}, {{nodeId.status_code}}
        body_val = result.get("body", "")
        status_code = result.get("status", 0)
        return {
            "status": "completed",
            "status_code": status_code,
            "body": body_val,
            "headers": result.get("headers", {}),
            "output": body_val,  # {{nodeId.output}} returns body text
            "_input": api_input,
        }
    except Exception as exc:
        logger.exception("API call failed for node %s", node.get("id"))
        return {"error": str(exc), "status": "failed", "_input": api_input}


def _scan_graph_for_secret_refs(graph: dict[str, Any]) -> set[str]:
    """Scan all node data in the graph for {{UPPERCASE_KEY}} style secret references.
    Excludes built-in variables (CURRENT_DATE_YYYY_MM_DD, etc.) which are auto-populated."""
    found: set[str] = set()
    secret_pattern = re.compile(r"\{\{([A-Z][A-Z0-9_]*)\}\}")

    def scan_value(v: Any) -> None:
        if isinstance(v, str):
            for m in secret_pattern.finditer(v):
                found.add(m.group(1))
        elif isinstance(v, dict):
            for val in v.values():
                scan_value(val)
        elif isinstance(v, list):
            for item in v:
                scan_value(item)

    for node in graph.get("nodes", []):
        scan_value(node.get("data", {}))
    return found


async def test_workflow_node(
    *,
    node: dict[str, Any],
    user_id: str,
    test_input: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Lightweight validation/dry-run of a single workflow node during build-time testing.

    Does NOT create permanent DB records or cause real side effects. Returns
    {"ok": True/False, "result": ..., "error": ...} so the builder agent can
    decide whether to fix the node config.
    """
    node_type = node.get("type", "")
    data = node.get("data", {}) or {}

    # start/end always pass
    if node_type in ("start", "end"):
        return {"ok": True, "result": "start/end nodes always pass", "node_type": node_type}

    # condition — evaluate with sample values to check expression syntax
    if node_type == "condition":
        condition_expr = data.get("condition") or ""
        if not condition_expr:
            return {"ok": False, "error": "No condition expression set", "node_type": node_type}
        dummy_previous: dict[str, Any] = {}
        dummy_vars = test_input or {}
        try:
            rendered = _render(condition_expr, dummy_previous, dummy_vars)
            result = _evaluate_condition(rendered)
            return {
                "ok": True,
                "result": f"Expression evaluates to {result}",
                "node_type": node_type,
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc), "node_type": node_type}

    # agent_call — verify agent exists in DB (no full execution to avoid cost/side effects)
    if node_type == "agent_call":
        raw_agent_id = data.get("agentId")
        if not raw_agent_id:
            return {
                "ok": False,
                "error": "No agentId configured on agent_call node",
                "node_type": node_type,
            }
        resolved = await _resolve_agent_id(str(raw_agent_id), user_id)
        if not resolved:
            return {
                "ok": False,
                "error": f"Agent '{raw_agent_id}' not found in user's agents",
                "node_type": node_type,
            }
        prompt = data.get("prompt") or ""
        if not prompt.strip():
            return {"ok": False, "error": "Agent prompt is empty", "node_type": node_type}
        return {
            "ok": True,
            "result": f"Agent '{raw_agent_id}' resolved to id={resolved}",
            "node_type": node_type,
        }

    # tool_call — validate tool exists and args schema is satisfied
    if node_type == "tool_call":
        tool_name = data.get("toolName")
        if not tool_name:
            return {
                "ok": False,
                "error": "No toolName configured on tool_call node",
                "node_type": node_type,
            }
        try:
            from app.tools.factory import build_tool_registry

            registry = build_tool_registry()
            tool = registry.get_tool(str(tool_name))
            if tool is None:
                return {
                    "ok": False,
                    "error": f"Tool '{tool_name}' does not exist in the registry",
                    "node_type": node_type,
                }
            # Check required args are present in node data
            schema = tool.input_model.model_json_schema()
            required_fields = set(schema.get("required", []))
            node_args = data.get("args") or {}
            missing = [f for f in required_fields if not node_args.get(f)]
            if missing:
                return {
                    "ok": False,
                    "error": f"Missing required args for '{tool_name}': {', '.join(missing)}",
                    "node_type": node_type,
                }
            return {
                "ok": True,
                "result": f"Tool '{tool_name}' exists and required args present",
                "node_type": node_type,
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc), "node_type": node_type}

    # api_call — validate URL syntax and headers structure
    if node_type == "api_call":
        url = data.get("url") or ""
        if not url.strip():
            return {
                "ok": False,
                "error": "No URL configured on api_call node",
                "node_type": node_type,
            }
        if not (url.startswith("http://") or url.startswith("https://") or url.startswith("{{")):
            return {
                "ok": False,
                "error": f"URL '{url}' does not look like a valid HTTP URL",
                "node_type": node_type,
            }
        method = (data.get("method") or "GET").upper()
        return {
            "ok": True,
            "result": f"{method} {url} — URL syntax looks valid",
            "node_type": node_type,
        }

    # Unknown node type
    return {
        "ok": True,
        "result": f"Node type '{node_type}' has no specific test",
        "node_type": node_type,
    }
