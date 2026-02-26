from __future__ import annotations

import json
import logging
from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Any

from app.db.client import prisma

logger = logging.getLogger(__name__)


class WorkflowError(Exception):
    pass


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------

async def create_workflow(*, user_id: str, name: str, graph: dict[str, Any]) -> object:
    return await prisma.workflow.create(
        data={
            "userId": user_id,
            "name": name,
            "graph": json.dumps(graph),
        }
    )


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
        update_data["graph"] = json.dumps(data["graph"])
    if "enabled" in data:
        update_data["enabled"] = data["enabled"]

    return await prisma.workflow.update(where={"id": workflow_id}, data=update_data)


async def delete_workflow(*, user_id: str, workflow_id: str) -> None:
    wf = await prisma.workflow.find_unique(where={"id": workflow_id})
    if wf is None or wf.userId != user_id:
        raise WorkflowError("Workflow not found")
    await prisma.workflow.delete(where={"id": workflow_id})


# ---------------------------------------------------------------------------
# Workflow Run
# ---------------------------------------------------------------------------

async def list_workflow_runs(*, workflow_id: str) -> list[object]:
    return await prisma.workflowrun.find_many(
        where={"workflowId": workflow_id},
        order={"startedAt": "desc"},
    )


async def run_workflow(*, user_id: str, workflow_id: str) -> object:
    wf = await prisma.workflow.find_unique(where={"id": workflow_id})
    if wf is None or wf.userId != user_id:
        raise WorkflowError("Workflow not found")

    graph = _parse_graph(wf.graph)
    execution_order = _topological_sort(graph)

    run = await prisma.workflowrun.create(
        data={
            "workflowId": workflow_id,
            "status": "running",
        }
    )

    try:
        node_outputs: dict[str, Any] = {}
        for node in execution_order:
            node_type = node.get("type", "")
            node_id = node.get("id", "")

            if node_type == "start":
                node_outputs[node_id] = {"status": "started"}
            elif node_type == "end":
                node_outputs[node_id] = {"status": "completed"}
            elif node_type == "agent_call":
                result = await _execute_agent_node(user_id=user_id, node=node, previous_outputs=node_outputs)
                node_outputs[node_id] = result
            elif node_type == "tool_call":
                result = await _execute_tool_node(user_id=user_id, node=node, previous_outputs=node_outputs)
                node_outputs[node_id] = result
            elif node_type == "condition":
                # Conditions are evaluated for routing but we continue linearly
                node_outputs[node_id] = {"status": "evaluated"}

        run = await prisma.workflowrun.update(
            where={"id": run.id},
            data={
                "status": "completed",
                "output": json.dumps(node_outputs),
                "finishedAt": datetime.now(timezone.utc),
            },
        )
    except Exception as exc:
        logger.exception("Workflow run %s failed", run.id)
        run = await prisma.workflowrun.update(
            where={"id": run.id},
            data={
                "status": "failed",
                "output": json.dumps({"error": str(exc)}),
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


def _topological_sort(graph: dict[str, Any]) -> list[dict[str, Any]]:
    nodes = {n["id"]: n for n in graph.get("nodes", [])}
    edges = graph.get("edges", [])

    adj: dict[str, list[str]] = defaultdict(list)
    in_degree: dict[str, int] = {nid: 0 for nid in nodes}

    for edge in edges:
        src = edge["source"]
        tgt = edge["target"]
        adj[src].append(tgt)
        in_degree[tgt] = in_degree.get(tgt, 0) + 1

    queue: deque[str] = deque()
    for nid, deg in in_degree.items():
        if deg == 0:
            queue.append(nid)

    ordered: list[dict[str, Any]] = []
    while queue:
        nid = queue.popleft()
        ordered.append(nodes[nid])
        for neighbor in adj[nid]:
            in_degree[neighbor] -= 1
            if in_degree[neighbor] == 0:
                queue.append(neighbor)

    return ordered


async def _execute_agent_node(
    *, user_id: str, node: dict[str, Any], previous_outputs: dict[str, Any]
) -> dict[str, Any]:
    data = node.get("data", {})
    agent_id = data.get("agentId")
    prompt = data.get("prompt", "Execute the assigned task.")

    if not agent_id:
        return {"error": "No agentId specified on agent_call node"}

    try:
        # Create a temp conversation for this workflow step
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
        return {"output": result}
    except Exception as exc:
        return {"error": str(exc)}


async def _execute_tool_node(
    *, user_id: str, node: dict[str, Any], previous_outputs: dict[str, Any]
) -> dict[str, Any]:
    data = node.get("data", {})
    tool_name = data.get("toolName")

    if not tool_name:
        return {"error": "No toolName specified on tool_call node"}

    try:
        from app.tools.factory import build_tool_registry
        from app.tools.types import ToolContext

        registry = build_tool_registry()
        ctx = ToolContext(user_id=user_id, agent_id=None, conversation_id=None)
        args = data.get("args", {})
        result = await registry.invoke(
            name=tool_name,
            ctx=ctx,
            arguments_json=json.dumps(args) if args else "{}",
        )
        return {"output": result}
    except Exception as exc:
        return {"error": str(exc)}
