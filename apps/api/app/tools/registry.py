from __future__ import annotations

import json
import time
from collections.abc import Iterable

from pydantic import BaseModel

from app.services.usage_event_service import log_usage_event_best_effort
from app.tools.types import Tool, ToolContext


class ToolNotFoundError(Exception):
    pass


class ToolValidationError(Exception):
    pass


class ToolRegistry:
    def __init__(self, tools: Iterable[Tool]) -> None:
        self._tools: dict[str, Tool] = {t.name: t for t in tools}

    def list_tools(self) -> list[Tool]:
        return list(self._tools.values())

    def get(self, name: str) -> Tool:
        tool = self._tools.get(name)
        if tool is None:
            raise ToolNotFoundError(name)
        return tool

    def openai_tools_schema(self) -> list[dict[str, object]]:
        items: list[dict[str, object]] = []
        for tool in self.list_tools():
            schema = tool.input_model.model_json_schema()
            items.append(
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": schema,
                    },
                }
            )
        return items

    async def invoke(
        self, *, name: str, ctx: ToolContext, arguments_json: str
    ) -> dict[str, object]:
        start = time.monotonic()
        status = "ok"
        try:
            tool = self.get(name)
            try:
                raw = json.loads(arguments_json) if arguments_json else {}
            except json.JSONDecodeError as exc:
                raise ToolValidationError("Invalid tool arguments JSON") from exc

            try:
                payload = tool.input_model.model_validate(raw)
            except Exception as exc:
                raise ToolValidationError("Tool arguments failed validation") from exc

            return await tool.run(ctx, payload)
        except Exception:
            status = "error"
            raise
        finally:
            duration_ms = int((time.monotonic() - start) * 1000)
            meta = {"durationMs": duration_ms}

            try:
                await log_usage_event_best_effort(
                    user_id=ctx.user_id,
                    conversation_id=ctx.conversation_id,
                    agent_id=ctx.agent_id,
                    kind="tool_invocation",
                    target_type="tool",
                    name=name,
                    target_id=None,
                    status=status,
                    meta=meta,
                )
            except Exception:
                pass

            if name.startswith("skill_"):
                try:
                    await log_usage_event_best_effort(
                        user_id=ctx.user_id,
                        conversation_id=ctx.conversation_id,
                        agent_id=ctx.agent_id,
                        kind="skill_invocation",
                        target_type="skill",
                        name=name.removeprefix("skill_"),
                        target_id=None,
                        status=status,
                        meta=meta,
                    )
                except Exception:
                    pass
