"""Build a Pydantic model from a JSON Schema (properties + required) for dynamic tool inputs."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, create_model


def _json_schema_type_to_python(spec: dict[str, Any]) -> type:
    """Map a JSON Schema type to a Python type."""
    typ = spec.get("type", "string")
    if typ == "string":
        return str
    if typ == "number":
        return float
    if typ == "integer":
        return int
    if typ == "boolean":
        return bool
    if typ == "object":
        return dict[str, Any]
    if typ == "array":
        return list[Any]
    return str


def build_input_model_from_schema(
    schema: dict[str, Any],
    model_name: str = "DynamicInput",
) -> type[BaseModel]:
    """
    Build a Pydantic model from a JSON Schema with type/object and properties.
    Required fields use Field(...); optional fields use Field(default=None).
    """
    if not schema or schema.get("type") != "object":
        from app.tools.dynamic.user_tool_webhook import UserToolInput
        return UserToolInput

    properties = schema.get("properties") or {}
    required = set(schema.get("required") or [])

    if not properties:
        from app.tools.dynamic.user_tool_webhook import UserToolInput
        return UserToolInput

    def _safe_field_name(k: str) -> str:
        """Make a valid Python identifier for Pydantic (keep mapping for round-trip in model_dump)."""
        s = k.replace("-", "_").replace(" ", "_")
        if s and not s[0].isalpha() and s[0] != "_":
            s = "_" + s
        return s or "_"

    fields: dict[str, tuple[type, Any]] = {}
    for key, prop_spec in properties.items():
        if not isinstance(prop_spec, dict):
            continue
        field_name = _safe_field_name(key)
        py_type = _json_schema_type_to_python(prop_spec)
        desc = (prop_spec.get("description") or "").strip()
        if key in required:
            fields[field_name] = (py_type, Field(..., description=desc or None, alias=key if field_name != key else None))
        else:
            fields[field_name] = (py_type | None, Field(None, description=desc or None, alias=key if field_name != key else None))

    if not fields:
        from app.tools.dynamic.user_tool_webhook import UserToolInput
        return UserToolInput

    return create_model(model_name, **fields)
