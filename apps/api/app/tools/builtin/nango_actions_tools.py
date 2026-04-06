from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from app.services.nango_connection_service import get_connection_id
from app.services.nango_service import trigger_action
from app.tools.dynamic.schema_to_model import build_input_model_from_schema
from app.tools.dynamic.user_tool_webhook import UserToolInput
from app.tools.types import ToolContext


def _deserialize_json_strings(value: Any) -> Any:
    """If a value is a string that encodes a JSON object or array, parse and return it.

    This handles the case where an LLM serializes a structured parameter (e.g. a filter
    object) as a JSON string instead of a JSON object, which causes downstream API
    validation errors (e.g. Notion's filter must be an object, not a string).
    """
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.startswith(("{", "[")):
            try:
                return json.loads(stripped)
            except json.JSONDecodeError:
                pass
    return value


async def get_nango_connection_id_for_user(*, user_id: str, integration_id: str) -> str | None:
    """Return the stored Nango connection id for this user + integration."""
    return await get_connection_id(user_id=user_id, integration_id=integration_id)


@dataclass(frozen=True)
class NangoActionTool:
    """Tool wrapper that triggers a Nango Action for the calling user."""

    name: str
    description: str
    integration_id: str
    action_name: str
    parameters_schema: dict[str, Any]

    def __post_init__(self) -> None:
        model = build_input_model_from_schema(
            self.parameters_schema or {},
            model_name=f"NangoAction_{self.name}",
        )
        object.__setattr__(self, "_input_model", model)

    @property
    def input_model(self) -> type[BaseModel]:
        return getattr(self, "_input_model", UserToolInput)

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        if isinstance(payload, UserToolInput):
            tool_input: dict[str, Any] = {
                k: _deserialize_json_strings(v) for k, v in payload.arguments.items()
            }
        else:
            tool_input = {
                k: _deserialize_json_strings(v)
                for k, v in payload.model_dump(by_alias=True).items()
                if v is not None
            }

        connection_id = await get_nango_connection_id_for_user(
            user_id=ctx.user_id,
            integration_id=self.integration_id,
        )
        if not connection_id:
            return {
                "error": "nango_connection_required",
                "message": f"{self.integration_id} is not connected. Connect it in Settings first.",
                "connect_url": "/settings",
            }

        result = await trigger_action(
            integration_id=self.integration_id,
            connection_id=connection_id,
            action_name=self.action_name,
            input=tool_input,
        )
        return {"result": result}
