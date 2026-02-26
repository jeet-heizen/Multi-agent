from __future__ import annotations

from app.db.client import prisma


async def is_config_truthy(*, user_id: str, key: str) -> bool:
    entry = await prisma.userconfig.find_first(where={"userId": user_id, "key": key})
    if entry is None:
        return False
    value = entry.valueJson
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    if value is None:
        return False
    return True

