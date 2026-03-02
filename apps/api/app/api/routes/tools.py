from typing import Any

from fastapi import APIRouter

from app.tools.factory import build_tool_registry

router = APIRouter()


@router.get("")
async def list_tools() -> list[dict[str, Any]]:
    registry = build_tool_registry()
    return [
        {
            "name": t.name,
            "description": t.description,
            "parameters_schema": t.input_model.model_json_schema(),
        }
        for t in registry.list_tools()
    ]

