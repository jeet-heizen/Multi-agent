import os
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx
from pydantic import BaseModel, Field

from app.tools.dynamic.schema_to_model import build_input_model_from_schema
from app.tools.types import ToolContext


class UserToolInput(BaseModel):
    """Fallback when no parameters schema is defined. Arguments sent as JSON to webhook/script."""

    arguments: dict[str, Any] = Field(
        default_factory=dict,
        description="Key-value arguments. Use whatever keys the webhook or script expects.",
    )


@dataclass(frozen=True)
class UserToolWebhookTool:
    """Dynamic tool that forwards declared input parameters to a user-configured webhook URL."""

    name: str
    description: str
    webhook_url: str
    webhook_method: str
    webhook_headers: dict[str, str] | None
    parameters_schema: dict[str, Any]

    def __post_init__(self) -> None:
        model = build_input_model_from_schema(
            self.parameters_schema or {},
            model_name=f"Webhook_{self.name}",
        )
        object.__setattr__(self, "_input_model", model)

    @property
    def input_model(self) -> type[BaseModel]:
        return getattr(self, "_input_model", UserToolInput)

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        # Use declared params as request body (exclude None). Fallback: UserToolInput.arguments
        if isinstance(payload, UserToolInput):
            args = payload.arguments
        else:
            args = {k: v for k, v in payload.model_dump(by_alias=True).items() if v is not None}
        method = (self.webhook_method or "POST").upper()
        headers = dict(self.webhook_headers or {})
        headers.setdefault("Content-Type", "application/json")
        headers.setdefault("User-Agent", "MultiAgentTool/1.0")

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                if method == "GET":
                    resp = await client.get(self.webhook_url, params=args, headers=headers)
                else:
                    resp = await client.request(
                        method,
                        self.webhook_url,
                        json=args,
                        headers=headers,
                    )
                resp.raise_for_status()
                try:
                    body = resp.json()
                except Exception:
                    body = {"raw": resp.text}
                return {"result": body}
        except httpx.HTTPStatusError as e:
            return {
                "error": f"Webhook returned {e.response.status_code}",
                "detail": e.response.text[:500] if (os.environ.get("WEBHOOK_TOOL_DEBUG", "").lower() == "true" and e.response.text) else None,
            }
        except httpx.RequestError as e:
            return {"error": "Webhook request failed", "detail": str(e)[:500] if os.environ.get("WEBHOOK_TOOL_DEBUG", "").lower() == "true" else None}
