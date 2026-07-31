import os
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, cast

from jsonpath_ng import parse as jsonpath_parse
from pydantic import BaseModel, Field

from app.tools.types import ToolContext


class JsonTransformInput(BaseModel):
    data: str | dict[str, Any] = Field(description="JSON string or object to query/transform.")
    expression: str | None = Field(default=None, max_length=2000, description="JSONPath expression (e.g. '$.items[*].name').")
    operation: str = Field(
        default="query",
        pattern="^(query|keys|flatten)$",
        description="query = apply JSONPath; keys = list top-level keys; flatten = flatten nested object.",
    )


def _ensure_dict(data: str | dict[str, Any]) -> dict[str, Any] | list[Any]:
    if isinstance(data, dict):
        return data
    if isinstance(data, str):
        try:
            return json.loads(data)
        except json.JSONDecodeError:
            return {"_raw": data}
    return {"_raw": str(data)}


@dataclass(frozen=True)
class JsonTransformTool:
    name: str = "json_transform"
    description: str = (
        "Parse, query, or transform JSON data. Use operation 'query' with a JSONPath expression to extract values, "
        "'keys' to list top-level keys, or 'flatten' to flatten a nested object."
    )
    input_model: type[BaseModel] = JsonTransformInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(JsonTransformInput, payload)
        try:
            obj = _ensure_dict(p.data)
        except Exception as e:
            return {"error": f"Invalid JSON: {e}", "result": None}

        if p.operation == "keys":
            if isinstance(obj, dict):
                return {"result": list(obj.keys())}
            return {"result": list(range(len(obj))) if isinstance(obj, list) else []}

        if p.operation == "flatten":
            out: dict[str, Any] = {}

            def _flatten(prefix: str, x: Any) -> None:
                if isinstance(x, dict):
                    for k, v in x.items():
                        _flatten(f"{prefix}.{k}" if prefix else k, v)
                elif isinstance(x, list):
                    for i, v in enumerate(x):
                        _flatten(f"{prefix}[{i}]", v)
                else:
                    out[prefix] = x

            _flatten("", obj)
            return {"result": out}

        # query
        if not p.expression:
            return {"error": "expression is required for query operation", "result": None}
        try:
            expr = jsonpath_parse(p.expression)
            matches = [m.value for m in expr.find(obj)]
            return {"result": matches}
        except Exception as e:
            return {"error": f"Query failed: {e}" if os.environ.get("JSON_TOOLS_DEBUG", "").lower() == "true" else "Query failed", "result": None}
