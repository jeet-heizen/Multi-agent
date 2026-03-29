from __future__ import annotations

import json
import time
from collections.abc import Awaitable, Callable
from uuid import uuid4

from langchain_core.tools import StructuredTool
from pydantic import BaseModel

from app.tools.registry import ToolRegistry
from app.tools.types import ToolContext


def _pydantic_default(obj: object) -> object:
    """JSON serializer fallback: convert Pydantic models to dicts."""
    if isinstance(obj, BaseModel):
        return obj.model_dump()
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def registry_tools_to_langchain(
    *,
    registry: ToolRegistry,
    ctx: ToolContext,
    allowed_tool_names: set[str] | None,
) -> list[StructuredTool]:
    tools: list[StructuredTool] = []

    for t in registry.list_tools():
        if allowed_tool_names is not None and t.name not in allowed_tool_names:
            continue

        async def _arun_factory(tool_name: str, **kwargs: object) -> str:
            from app.services.execution_logger import execution_logger

            tool_call_id = uuid4().hex
            call_span = await execution_logger.log(
                event_type="TOOL_CALL",
                content={
                    "toolName": tool_name,
                    "toolCallId": tool_call_id,
                    "arguments": kwargs,
                },
                agent_id=ctx.agent_id,
            )

            start = time.monotonic()
            try:
                result = await registry.invoke(
                    name=tool_name,
                    ctx=ctx,
                    arguments_json=json.dumps(kwargs, default=_pydantic_default),
                )
                duration_ms = int((time.monotonic() - start) * 1000)
                await execution_logger.log(
                    event_type="TOOL_OUTPUT",
                    parent_span_id=call_span or None,
                    duration_ms=duration_ms,
                    content={
                        "toolName": tool_name,
                        "toolCallId": tool_call_id,
                        "status": "success",
                        "result": result,
                    },
                    agent_id=ctx.agent_id,
                )
                return json.dumps(result)
            except Exception as exc:
                duration_ms = int((time.monotonic() - start) * 1000)
                out_span = await execution_logger.log(
                    event_type="TOOL_OUTPUT",
                    parent_span_id=call_span or None,
                    duration_ms=duration_ms,
                    content={
                        "toolName": tool_name,
                        "toolCallId": tool_call_id,
                        "status": "error",
                        "result": {"error": str(exc), "errorType": type(exc).__name__},
                    },
                    agent_id=ctx.agent_id,
                )
                await execution_logger.log(
                    event_type="ERROR",
                    parent_span_id=out_span or (call_span or None),
                    content={
                        "error": str(exc),
                        "errorType": type(exc).__name__,
                        "context": {"toolName": tool_name, "toolCallId": tool_call_id},
                    },
                    agent_id=ctx.agent_id,
                )
                raise

        async def _arun(*, _tool_name: str = t.name, **kwargs: object) -> str:
            return await _arun_factory(_tool_name, **kwargs)

        tools.append(
            StructuredTool.from_function(
                name=t.name,
                description=t.description,
                args_schema=t.input_model,
                coroutine=_arun,
                func=None,
            )
        )

    return tools


def make_worker_tool(
    *,
    tool_name: str,
    description: str,
    args_schema: type[BaseModel],
    coroutine: Callable[..., Awaitable[str]],
) -> StructuredTool:
    return StructuredTool.from_function(
        name=tool_name,
        description=description,
        args_schema=args_schema,
        coroutine=coroutine,
        func=None,
    )
