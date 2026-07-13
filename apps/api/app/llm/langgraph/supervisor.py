from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

from app.tools.registry import ToolRegistry
from app.tools.types import ToolContext
from app.services.usage_event_service import log_usage_event_best_effort


async def _log_delegation_best_effort(
    *,
    user_id: str | None,
    conversation_id: str | None,
    agent_id: str | None,
    delegated_agent_id: str | None,
    delegated_agent_name: str | None,
    status: str,
    meta: dict[str, object] | None,
) -> None:
    await log_usage_event_best_effort(
        user_id=user_id,
        kind="delegation",
        target_type="agent",
        name=delegated_agent_name,
        target_id=delegated_agent_id,
        conversation_id=conversation_id,
        agent_id=agent_id,
        status=status,
        meta=meta,
    )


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
    delegation_context: str | None = (
        None  # Extra context prepended when delegating (e.g. capabilities for Workflow Manager)
    )


def build_supervisor_app(
    *,
    supervisor_prompt: str,
    worker_specs: list[WorkerSpec],
    ctx: ToolContext,
    supervisor_registry: ToolRegistry,
    supervisor_model_config: ModelConfig | None = None,
    usage_tracker: object | None = None,
) -> object:
    # Local imports to keep this module importable in minimal unit-test
    # environments that don't install LangChain.
    from langchain.agents import create_agent

    from app.llm.langgraph.model import build_chat_model, resolve_provider_model
    from app.llm.langgraph.tool_adapter import make_worker_tool, registry_tools_to_langchain

    base_tools = registry_tools_to_langchain(
        registry=supervisor_registry, ctx=ctx, allowed_tool_names=None
    )

    callbacks = None
    cb_list: list[BaseCallbackHandler] = []
    if usage_tracker is not None:
        from app.llm.langgraph.usage_tracker import RunUsageTracker

        if isinstance(usage_tracker, RunUsageTracker):
            provider, model_name = resolve_provider_model(config=supervisor_model_config)
            cb_list.append(usage_tracker.handler(provider=provider, model=model_name))

    try:
        from app.llm.langgraph.execution_logging_callback import ExecutionLoggingCallback, execution_logging_enabled

        if execution_logging_enabled():
            provider, model_name = resolve_provider_model(config=supervisor_model_config)
            cb_list.append(ExecutionLoggingCallback(provider=provider, model=model_name))
    except Exception:
        pass

    callbacks = cb_list or None

    model = build_chat_model(streaming=True, config=supervisor_model_config, callbacks=callbacks)

    worker_tools = []
    for w in worker_specs:
        worker_callbacks = None
        worker_cb_list: list[BaseCallbackHandler] = []
        if usage_tracker is not None:
            from app.llm.langgraph.usage_tracker import RunUsageTracker

            if isinstance(usage_tracker, RunUsageTracker):
                provider, model_name = resolve_provider_model(config=w.model_config)
                worker_cb_list.append(usage_tracker.handler(provider=provider, model=model_name))

        try:
            from app.llm.langgraph.execution_logging_callback import ExecutionLoggingCallback, execution_logging_enabled

            if execution_logging_enabled():
                provider, model_name = resolve_provider_model(config=w.model_config)
                worker_cb_list.append(ExecutionLoggingCallback(provider=provider, model=model_name))
        except Exception:
            pass

        worker_callbacks = worker_cb_list or None
        worker_model = build_chat_model(
            streaming=False, config=w.model_config, callbacks=worker_callbacks
        )
        worker_tools_lc = registry_tools_to_langchain(
            registry=w.registry,
            ctx=ToolContext(
                user_id=ctx.user_id, agent_id=w.id, conversation_id=ctx.conversation_id
            ),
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
            _supervisor_ctx: ToolContext = ctx,
            _delegated_agent_id: str = w.id,
            _delegated_agent_name: str = w.name,
            _delegation_context: str | None = w.delegation_context,
        ) -> str:
            start = time.monotonic()
            status = "ok"
            response_text: str | None = None
            from app.services.execution_logger import execution_logger

            agent_start_span = await execution_logger.log(
                event_type="AGENT_START",
                content={
                    "agentId": _delegated_agent_id,
                    "agentName": _delegated_agent_name,
                    "task": task,
                },
                agent_id=_delegated_agent_id,
                agent_name=_delegated_agent_name,
            )
            try:
                if not hasattr(_worker_app, "ainvoke"):
                    response_text = "Worker unavailable"
                    await execution_logger.log(
                        event_type="AGENT_OUTPUT",
                        parent_span_id=agent_start_span or None,
                        content={
                            "agentId": _delegated_agent_id,
                            "agentName": _delegated_agent_name,
                            "output": response_text,
                        },
                        agent_id=_delegated_agent_id,
                        agent_name=_delegated_agent_name,
                    )
                    return response_text
                # Prepend delegation context (e.g. capabilities for Workflow Manager) if provided
                user_content = task
                if _delegation_context:
                    user_content = f"{_delegation_context}\n\n---\n\n**User request:**\n{task}"
                # Prepend recent conversation context so the sub-agent has background
                messages: list[dict[str, str]] = [*_ctx, {"role": "user", "content": user_content}]
                # Workflow creation and other multi-step flows need more than the default 25 steps
                config = {"recursion_limit": 75}
                result = await getattr(_worker_app, "ainvoke")(
                    {"messages": messages}, config=config
                )
                if isinstance(result, dict) and "messages" in result:
                    msgs = result.get("messages")
                    if isinstance(msgs, list) and msgs:
                        # If request_clarification or workflow_session_clarify was called,
                        # return ONLY the formatted questions — discard whatever the LLM generated.
                        for msg in reversed(msgs):
                            msg_name = getattr(msg, "name", None)
                            if msg_name in ("request_clarification", "workflow_session_clarify"):
                                try:
                                    raw = (
                                        msg.content
                                        if isinstance(msg.content, str)
                                        else str(msg.content)
                                    )
                                    data = json.loads(raw)
                                    if isinstance(data, dict) and data.get("formatted_questions"):
                                        logger.info(
                                            "Intercepted %s — returning formatted questions only",
                                            msg_name,
                                        )
                                        response_text = (
                                            "[RELAY VERBATIM — do not add any text before or after]\n\n"
                                            + data["formatted_questions"]
                                        )
                                        await execution_logger.log(
                                            event_type="AGENT_OUTPUT",
                                            parent_span_id=agent_start_span or None,
                                            content={
                                                "agentId": _delegated_agent_id,
                                                "agentName": _delegated_agent_name,
                                                "output": response_text,
                                            },
                                            agent_id=_delegated_agent_id,
                                            agent_name=_delegated_agent_name,
                                        )
                                        return response_text
                                except Exception as exc:
                                    logger.warning("Failed to parse %s result: %s", msg_name, exc)

                        last = msgs[-1]
                        if isinstance(last, dict) and isinstance(last.get("content"), str):
                            response_text = last["content"]
                            await execution_logger.log(
                                event_type="AGENT_OUTPUT",
                                parent_span_id=agent_start_span or None,
                                content={
                                    "agentId": _delegated_agent_id,
                                    "agentName": _delegated_agent_name,
                                    "output": response_text,
                                },
                                agent_id=_delegated_agent_id,
                                agent_name=_delegated_agent_name,
                            )
                            return response_text
                        if hasattr(last, "content") and isinstance(getattr(last, "content"), str):
                            response_text = getattr(last, "content")
                            await execution_logger.log(
                                event_type="AGENT_OUTPUT",
                                parent_span_id=agent_start_span or None,
                                content={
                                    "agentId": _delegated_agent_id,
                                    "agentName": _delegated_agent_name,
                                    "output": response_text,
                                },
                                agent_id=_delegated_agent_id,
                                agent_name=_delegated_agent_name,
                            )
                            return response_text

                response_text = "No response"
                await execution_logger.log(
                    event_type="AGENT_OUTPUT",
                    parent_span_id=agent_start_span or None,
                    content={
                        "agentId": _delegated_agent_id,
                        "agentName": _delegated_agent_name,
                        "output": response_text,
                    },
                    agent_id=_delegated_agent_id,
                    agent_name=_delegated_agent_name,
                )
                return response_text
            except Exception:
                status = "error"
                raise
            finally:
                duration_ms = int((time.monotonic() - start) * 1000)
                try:
                    await execution_logger.log(
                        event_type="AGENT_END",
                        parent_span_id=agent_start_span or None,
                        duration_ms=duration_ms,
                        content={
                            "agentId": _delegated_agent_id,
                            "agentName": _delegated_agent_name,
                            "status": "success" if status == "ok" else "error",
                        },
                        agent_id=_delegated_agent_id,
                        agent_name=_delegated_agent_name,
                    )
                except Exception:
                    pass
                try:
                    await _log_delegation_best_effort(
                        user_id=_supervisor_ctx.user_id,
                        conversation_id=_supervisor_ctx.conversation_id,
                        agent_id=_supervisor_ctx.agent_id,
                        delegated_agent_id=_delegated_agent_id,
                        delegated_agent_name=_delegated_agent_name,
                        status=status,
                        meta={"durationMs": duration_ms},
                    )
                except Exception:
                    pass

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


async def stream_events_from_app(
    app: object, input_state: dict[str, object]
) -> AsyncIterator[StreamEvent]:
    """Yield structured events: token, tool_start, tool_end, delegate_start, delegate_end."""
    if not hasattr(app, "astream_events"):
        return

    config = {"recursion_limit": 75}
    async for ev in getattr(app, "astream_events")(input_state, config=config, version="v2"):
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
                task_text = (
                    tool_input.get("task", "") if isinstance(tool_input, dict) else str(tool_input)
                )
                yield {"type": "delegate_start", "agent": agent_label, "task": task_text}
            else:
                yield {"type": "tool_start", "tool": tool_name, "args": tool_input}

        elif event_type == "on_tool_end":
            data = ev.get("data", {})
            tool_name = ev.get("name", "unknown")
            raw_output = data.get("output", "")
            # Extract tool result before truncation (for artifact cards)
            tool_result: dict[str, Any] | None = None
            raw_for_parse = raw_output
            if not isinstance(raw_for_parse, str):
                content = (
                    getattr(raw_for_parse, "content", None)
                    if hasattr(raw_for_parse, "content")
                    else None
                )
                if isinstance(content, list):
                    # Newer LangChain: content can be a list of blocks [{type, text}]
                    text_parts = [
                        b.get("text", "")
                        for b in content
                        if isinstance(b, dict) and b.get("type") == "text"
                    ]
                    raw_for_parse = "".join(text_parts)
                elif isinstance(content, str):
                    raw_for_parse = content
                else:
                    raw_for_parse = ""
            if isinstance(raw_for_parse, str) and raw_for_parse:
                try:
                    parsed = json.loads(raw_for_parse)
                    if isinstance(parsed, dict):
                        tool_result = parsed
                except (json.JSONDecodeError, TypeError):
                    pass
            output = raw_output
            if isinstance(output, str) and len(output) > 500:
                output = output[:500] + "…"
            if tool_name.startswith("delegate_to_"):
                agent_label = tool_name.replace("delegate_to_", "").rsplit("_", 1)[0]
                ev_data: dict[str, object] = {"type": "delegate_end", "agent": agent_label}
                # If the delegate returned MCQ questions, attach them so the
                # conversation handler can replace the supervisor's response.
                delegate_raw = raw_output
                logger.debug("delegate on_tool_end output type=%s", type(delegate_raw).__name__)
                # LangGraph may return a ToolMessage object — extract .content
                if not isinstance(delegate_raw, str):
                    if hasattr(delegate_raw, "content"):
                        delegate_raw = getattr(delegate_raw, "content", "")
                    else:
                        delegate_raw = ""
                    if not isinstance(delegate_raw, str):
                        delegate_raw = ""
                logger.debug("delegate raw_output (first 200): %s", delegate_raw[:200])
                if "[RELAY VERBATIM" in delegate_raw:
                    # Strip the relay hint and return clean MCQ text
                    mcq_text = delegate_raw.split("\n\n", 1)[-1].strip()
                    logger.info("MCQ intercepted in stream — %d chars", len(mcq_text))
                    if mcq_text:
                        ev_data["mcq_content"] = mcq_text
                yield ev_data
            else:
                ev_out: dict[str, Any] = {"type": "tool_end", "tool": tool_name}
                if tool_result:
                    ev_out["result"] = tool_result
                yield ev_out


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
