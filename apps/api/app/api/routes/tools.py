from fastapi import APIRouter

from app.tools.factory import build_tool_registry

router = APIRouter()


@router.get("")
async def list_tools() -> list[dict[str, str]]:
    registry = build_tool_registry()
    return [{"name": t.name, "description": t.description} for t in registry.list_tools()]

