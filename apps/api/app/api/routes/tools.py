from fastapi import APIRouter

from app.tools.factory import build_tool_registry

router = APIRouter()


@router.get("")
async def list_tools() -> list[dict[str, object]]:
    """
    List all available tools.

    Returns basic metadata plus the JSON Schema for each tool's input model so
    the frontend can build dynamic forms for tool arguments.
    """
    registry = build_tool_registry()
    items: list[dict[str, object]] = []
    for t in registry.list_tools():
        try:
            schema = t.input_model.model_json_schema()
        except Exception:
            schema = {}
        items.append(
            {
                "name": t.name,
                "description": t.description,
                "parameters_schema": schema,
            }
        )
    return items

