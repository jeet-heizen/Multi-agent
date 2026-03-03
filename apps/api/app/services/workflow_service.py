from __future__ import annotations

import json
import logging
import re
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from app.db.client import prisma
from app.services.cron_service import register_workflow_cron, unregister_workflow_cron, validate_cron_expression

logger = logging.getLogger(__name__)


class WorkflowError(Exception):
    pass


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------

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
) -> object:
    if trigger_type == "cron":
        if not cron_expression:
            raise WorkflowError("cronExpression is required when triggerType is 'cron'")
        if not validate_cron_expression(cron_expression):
            raise WorkflowError("Invalid cron expression")

    # Resolve placeholder agent IDs (e.g. {{MainAgent}}) to real DB IDs before saving
    graph = await _resolve_agent_ids_in_graph(graph, user_id)

    wf = await prisma.workflow.create(
        data={
            "userId": user_id,
            "name": name,
            "graph": json.dumps(graph),
            "triggerType": trigger_type,
            "cronExpression": cron_expression,
        }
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


# ---------------------------------------------------------------------------
# Workflow Run
# ---------------------------------------------------------------------------

async def list_workflow_runs(*, workflow_id: str) -> list[object]:
    return await prisma.workflowrun.find_many(
        where={"workflowId": workflow_id},
        order={"startedAt": "desc"},
    )


async def run_workflow(*, user_id: str, workflow_id: str, variables: dict[str, Any] | None = None) -> object:
    wf = await prisma.workflow.find_unique(where={"id": workflow_id})
    if wf is None or wf.userId != user_id:
        raise WorkflowError("Workflow not found")

    graph = _parse_graph(wf.graph)
    nodes_by_id: dict[str, dict[str, Any]] = {n["id"]: n for n in graph.get("nodes", [])}
    edges: list[dict[str, Any]] = graph.get("edges", [])

    outgoing: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in edges:
        outgoing[e["source"]].append(e)

    # Extract workflow-level variables from start node data if not provided
    if variables is None:
        variables = {}
    for node in nodes_by_id.values():
        if node.get("type") == "start":
            node_vars = node.get("data", {}).get("variables", {})
            if isinstance(node_vars, dict):
                # Merge node-level variables with provided variables (provided take precedence)
                merged = {**node_vars, **variables}
                variables = merged
            break

    # Find start node
    start_node_id: str | None = None
    for nid, node in nodes_by_id.items():
        if node.get("type") == "start":
            start_node_id = nid
            break
    if start_node_id is None and nodes_by_id:
        start_node_id = next(iter(nodes_by_id.keys()))

    run = await prisma.workflowrun.create(
        data={
            "workflowId": workflow_id,
            "status": "running",
        }
    )

    try:
        node_outputs: dict[str, Any] = {}
        current_id = start_node_id
        steps = 0
        max_steps = max(len(nodes_by_id) * 2, 10)

        while current_id is not None and steps < max_steps:
            steps += 1
            node = nodes_by_id.get(current_id)
            if node is None:
                break

            node_type = node.get("type", "")
            node_id = node.get("id", "")
            next_id: str | None = None

            try:
                if node_type == "start":
                    node_outputs[node_id] = {"status": "completed"}

                elif node_type == "end":
                    node_outputs[node_id] = {"status": "completed"}
                    break  # Reached the end node, stop execution

                elif node_type == "agent_call":
                    result = await _execute_agent_node(
                        user_id=user_id, node=node, previous_outputs=node_outputs, variables=variables
                    )
                    node_outputs[node_id] = result

                elif node_type == "tool_call":
                    result = await _execute_tool_node(
                        user_id=user_id, node=node, previous_outputs=node_outputs, variables=variables
                    )
                    node_outputs[node_id] = result

                elif node_type == "condition":
                    data = node.get("data", {}) or {}
                    condition_expr = data.get("condition") or ""

                    cond_result = False
                    if condition_expr:
                        try:
                            cond_result = condition_expr in json.dumps(node_outputs)
                        except Exception:
                            cond_result = False

                    node_outputs[node_id] = {
                        "status": "evaluated",
                        "condition": condition_expr,
                        "result": cond_result,
                    }

                    outs = outgoing.get(node_id, [])
                    preferred_handle = "true" if cond_result else "false"
                    next_edge = None
                    for e in outs:
                        if e.get("sourceHandle") == preferred_handle:
                            next_edge = e
                            break
                    if next_edge is None and outs:
                        next_edge = outs[0]

                    current_id = next_edge.get("target") if next_edge else None
                    continue  # Skip the generic edge-following below

                # Generic edge-following for start / end / agent_call / tool_call
                outs = outgoing.get(node_id, [])
                for e in outs:
                    tgt = e.get("target")
                    if isinstance(tgt, str):
                        next_id = tgt
                        break

                current_id = next_id

            except Exception as node_exc:
                logger.exception("Node %s execution failed", node_id)
                node_outputs[node_id] = {
                    "error": str(node_exc),
                    "status": "failed",
                    "error_type": type(node_exc).__name__,
                }
                # Continue to next node on failure
                outs = outgoing.get(node_id, [])
                next_id = None
                for e in outs:
                    tgt = e.get("target")
                    if isinstance(tgt, str):
                        next_id = tgt
                        break
                current_id = next_id

        has_failures = any(
            isinstance(output, dict) and output.get("status") == "failed"
            for output in node_outputs.values()
        )

        final_status = "completed" if not has_failures else "partially_completed"

        run = await prisma.workflowrun.update(
            where={"id": run.id},
            data={
                "status": final_status,
                "output": json.dumps(node_outputs),
                "finishedAt": datetime.now(timezone.utc),
            },
        )
    except Exception as exc:
        logger.exception("Workflow run %s failed", run.id)
        error_details = {
            "error": str(exc),
            "error_type": type(exc).__name__,
            "node_outputs": node_outputs if node_outputs else {},
        }
        run = await prisma.workflowrun.update(
            where={"id": run.id},
            data={
                "status": "failed",
                "output": json.dumps(error_details),
                "finishedAt": datetime.now(timezone.utc),
            },
        )

    return run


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


def _render(value: Any, previous_outputs: dict[str, Any], variables: dict[str, Any]) -> Any:
    """Recursively replace {{nodeId.output}} and {{variableName}} in string values."""
    if isinstance(value, str):
        rendered = value
        # Replace node output references: {{nodeId.output}}
        for nid, out in previous_outputs.items():
            placeholder = f"{{{{{nid}.output}}}}"
            if placeholder in rendered:
                out_val = out.get("output", out) if isinstance(out, dict) else out
                rendered = rendered.replace(placeholder, json.dumps(out_val) if not isinstance(out_val, str) else out_val)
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


async def _execute_agent_node(
    *, user_id: str, node: dict[str, Any], previous_outputs: dict[str, Any], variables: dict[str, Any] | None = None
) -> dict[str, Any]:
    data = node.get("data", {})
    raw_agent_id = data.get("agentId")
    prompt = data.get("prompt", "Execute the assigned task.")

    if variables is None:
        variables = {}

    # Render template variables in agentId and prompt
    rendered_agent_id = _render(raw_agent_id, previous_outputs, variables) if raw_agent_id else raw_agent_id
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
        return {"error": "No agentId specified on agent_call node. Please configure an agent in the workflow editor.", "status": "failed"}

    try:
        conversation = await prisma.conversation.create(
            data={
                "userId": user_id,
                "agentId": agent_id,
                "title": f"[Workflow] {node.get('id', 'step')}",
            }
        )
        await prisma.message.create(
            data={
                "conversationId": conversation.id,
                "role": "user",
                "content": prompt,
            }
        )

        from app.services.chat_run_service import build_conversation_turn_app
        from app.llm.langgraph.supervisor import stream_events_from_app

        app, input_state = await build_conversation_turn_app(
            user_id=user_id, conversation_id=conversation.id
        )

        acc: list[str] = []
        async for ev in stream_events_from_app(app, input_state):
            if ev.get("type") == "token":
                acc.append(ev["value"])

        result = "".join(acc).strip()
        if result:
            await prisma.message.create(
                data={
                    "conversationId": conversation.id,
                    "role": "assistant",
                    "content": result,
                }
            )
        return {"output": result, "status": "completed"}
    except Exception as exc:
        logger.exception("Agent call failed for node %s", node.get("id"))
        return {"error": str(exc), "status": "failed"}


async def _execute_tool_node(
    *, user_id: str, node: dict[str, Any], previous_outputs: dict[str, Any], variables: dict[str, Any] | None = None
) -> dict[str, Any]:
    data = node.get("data", {})
    tool_name = data.get("toolName")

    if not tool_name:
        return {"error": "No toolName specified on tool_call node. Please configure a tool in the workflow editor.", "status": "failed"}

    try:
        from app.tools.factory import build_tool_registry
        from app.tools.types import ToolContext

        registry = build_tool_registry()
        ctx = ToolContext(user_id=user_id, agent_id=None, conversation_id=None)

        if variables is None:
            variables = {}

        raw_args = data.get("args", {})
        rendered_args = _render(raw_args, previous_outputs, variables)

        # Warn about unresolved placeholders (they likely indicate missing variables)
        unresolved = _find_unresolved_placeholders(rendered_args)
        if unresolved:
            logger.warning(
                "Tool node %s has unresolved placeholders in args: %s",
                node.get("id"), unresolved,
            )

        result = await registry.invoke(
            name=tool_name,
            ctx=ctx,
            arguments_json=json.dumps(rendered_args) if rendered_args else "{}",
        )
        return {"output": result, "status": "completed"}
    except Exception as exc:
        logger.exception("Tool call failed for node %s", node.get("id"))
        return {"error": str(exc), "status": "failed"}
