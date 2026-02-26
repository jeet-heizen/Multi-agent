from __future__ import annotations

import re
from collections.abc import AsyncIterator
from dataclasses import dataclass

from langgraph.prebuilt import create_react_agent  # noqa: deprecation moved to langchain.agents
from pydantic import BaseModel, Field

from app.llm.langgraph.model import build_chat_model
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
    registry: ToolRegistry


def build_supervisor_app(
    *,
    supervisor_prompt: str,
    worker_specs: list[WorkerSpec],
    ctx: ToolContext,
    supervisor_registry: ToolRegistry,
) -> object:
    base_tools = registry_tools_to_langchain(registry=supervisor_registry, ctx=ctx, allowed_tool_names=None)

    model = build_chat_model(streaming=True)

    worker_tools = []
    for w in worker_specs:
        worker_model = build_chat_model(streaming=False)
        worker_tools_lc = registry_tools_to_langchain(
            registry=w.registry,
            ctx=ToolContext(user_id=ctx.user_id, agent_id=w.id, conversation_id=ctx.conversation_id),
            allowed_tool_names=None,
        )
        worker_app = create_react_agent(
            model=worker_model,
            tools=worker_tools_lc,
            name=f"worker_{_safe_tool_suffix(w.id)}",
            prompt=w.prompt,
        )

        async def _delegate(task: str, *, _worker_app: object = worker_app) -> str:
            if not hasattr(_worker_app, "ainvoke"):
                return "Worker unavailable"
            result = await getattr(_worker_app, "ainvoke")({"messages": [{"role": "user", "content": task}]})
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
                description=f"Delegate a task to worker agent '{w.name}'.",
                args_schema=DelegateInput,
                coroutine=_delegate,
            )
        )

    supervisor_app = create_react_agent(
        model=model,
        tools=[*base_tools, *worker_tools],
        name="supervisor",
        prompt=supervisor_prompt,
    )
    return supervisor_app


async def stream_tokens_from_app(app: object, input_state: dict[str, object]) -> AsyncIterator[str]:
    if not hasattr(app, "astream_events"):
        return

    async for ev in getattr(app, "astream_events")(input_state, version="v2"):
        if not isinstance(ev, dict):
            continue
        if ev.get("event") != "on_chat_model_stream":
            continue
        data = ev.get("data")
        if not isinstance(data, dict):
            continue
        chunk = data.get("chunk")
        text = _chunk_to_text(chunk)
        if text:
            yield text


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

