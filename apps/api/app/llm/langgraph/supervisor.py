from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from langchain.agents import create_agent
from pydantic import BaseModel, Field

from app.llm.langgraph.model import ModelConfig, build_chat_model
from app.llm.langgraph.tool_adapter import make_worker_tool, registry_tools_to_langchain
from app.tools.registry import ToolRegistry
from app.tools.types import ToolContext


def _safe_tool_suffix(value: str) -> str:
    lowered = value.lower()
    cleaned = re.sub(r"[^a-z0-9]+", "_", lowered).strip("_")
    return cleaned[:40] or "agent"


class DelegateInput(BaseModel):
    task: str = Field(min_length=1, max_length=8000)


@dataclass(frozen=True)
class WorkerSpec:
    id: str
    name: str
    prompt: str
    description: str
    registry: ToolRegistry
    context_messages: tuple = ()  # Last N messages from the main conversation for context
    model_config: ModelConfig | None = None  # Per-agent model override; None = env default


def build_supervisor_app(
    *,
    supervisor_prompt: str,
    worker_specs: list[WorkerSpec],
    ctx: ToolContext,
    supervisor_registry: ToolRegistry,
    supervisor_model_config: ModelConfig | None = None,
) -> object:
    base_tools = registry_tools_to_langchain(registry=supervisor_registry, ctx=ctx, allowed_tool_names=None)

    model = build_chat_model(streaming=True, config=supervisor_model_config)

    worker_tools = []
    for w in worker_specs:
        worker_model = build_chat_model(streaming=False, config=w.model_config)
        worker_tools_lc = registry_tools_to_langchain(
            registry=w.registry,
            ctx=ToolContext(user_id=ctx.user_id, agent_id=w.id, conversation_id=ctx.conversation_id),
            allowed_tool_names=None,
        )
        worker_app = create_agent(
            model=worker_model,
            tools=worker_tools_lc,
            name=f"worker_{_safe_tool_suffix(w.id)}",
            system_prompt=w.prompt,
        )

        async def _delegate(
            task: str,
            *,
            _worker_app: object = worker_app,
            _ctx: tuple = w.context_messages,
        ) -> str:
            if not hasattr(_worker_app, "ainvoke"):
                return "Worker unavailable"
            # Prepend recent conversation context so the sub-agent has background
            messages: list[dict[str, str]] = [*_ctx, {"role": "user", "content": task}]
            result = await getattr(_worker_app, "ainvoke")({"messages": messages})
            if isinstance(result, dict) and "messages" in result:
                msgs = result.get("messages")
                if isinstance(msgs, list) and msgs:
                    last = msgs[-1]
                    if isinstance(last, dict) and isinstance(last.get("content"), str):
                        return last["content"]
                    if hasattr(last, "content") and isinstance(getattr(last, "content"), str):
                        return getattr(last, "content")
            return "No response"

        worker_tools.append(
            make_worker_tool(
                tool_name=f"delegate_to_{_safe_tool_suffix(w.name)}_{_safe_tool_suffix(w.id)}",
                description=(
                    f"{w.description} Use this to delegate a task to worker agent '{w.name}'."
                    if w.description
                    else f"Delegate a task to worker agent '{w.name}'."
                ),
                args_schema=DelegateInput,
                coroutine=_delegate,
            )
        )

    supervisor_app = create_agent(
        model=model,
        tools=[*base_tools, *worker_tools],
        name="supervisor",
        system_prompt=supervisor_prompt,
    )
    return supervisor_app


StreamEvent = dict[str, Any]


async def stream_events_from_app(app: object, input_state: dict[str, object]) -> AsyncIterator[StreamEvent]:
    """Yield structured events: token, tool_start, tool_end, delegate_start, delegate_end."""
    if not hasattr(app, "astream_events"):
        return

    async for ev in getattr(app, "astream_events")(input_state, version="v2"):
        if not isinstance(ev, dict):
            continue

        event_type = ev.get("event")

        if event_type == "on_chat_model_stream":
            data = ev.get("data")
            if not isinstance(data, dict):
                continue
            chunk = data.get("chunk")
            text = _chunk_to_text(chunk)
            if text:
                yield {"type": "token", "value": text}

        elif event_type == "on_tool_start":
            data = ev.get("data", {})
            tool_input = data.get("input", {})
            tool_name = ev.get("name", "unknown")
            if tool_name.startswith("delegate_to_"):
                agent_label = tool_name.replace("delegate_to_", "").rsplit("_", 1)[0]
                task_text = tool_input.get("task", "") if isinstance(tool_input, dict) else str(tool_input)
                yield {"type": "delegate_start", "agent": agent_label, "task": task_text}
            else:
                yield {"type": "tool_start", "tool": tool_name, "args": tool_input}

        elif event_type == "on_tool_end":
            data = ev.get("data", {})
            tool_name = ev.get("name", "unknown")
            output = data.get("output", "")
            if isinstance(output, str) and len(output) > 500:
                output = output[:500] + "…"
            if tool_name.startswith("delegate_to_"):
                agent_label = tool_name.replace("delegate_to_", "").rsplit("_", 1)[0]
                yield {"type": "delegate_end", "agent": agent_label}
            else:
                yield {"type": "tool_end", "tool": tool_name}


async def stream_tokens_from_app(app: object, input_state: dict[str, object]) -> AsyncIterator[str]:
    """Backward-compatible wrapper that yields only token text."""
    async for ev in stream_events_from_app(app, input_state):
        if ev.get("type") == "token":
            yield ev["value"]


def _chunk_to_text(chunk: object) -> str:
    if chunk is None:
        return ""
    if hasattr(chunk, "content"):
        content = getattr(chunk, "content")
        if isinstance(content, str):
            return content
        # Sometimes content can be list of parts; ignore for now.
        return ""
    return ""

