from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, cast

from pydantic import BaseModel, Field

from app.db.client import prisma
from app.tools.types import ToolContext


class DataStoreInput(BaseModel):
    operation: str = Field(
        pattern="^(get|set|delete|list)$",
        description="Operation: get, set, delete, or list.",
    )
    key: str = Field(min_length=1, max_length=500, description="Key (for get/set/delete).")
    value: Any = Field(default=None, description="Value for set operation (JSON-serializable).")
    namespace: str | None = Field(default=None, max_length=200, description="Optional namespace (default: default).")


@dataclass(frozen=True)
class DataStoreTool:
    name: str = "data_store"
    description: str = (
        "Persistent key-value store. Operations: get, set, delete, list. "
        "Use namespace to scope keys (e.g. per workflow or agent). Values are JSON-serializable."
    )
    input_model: type[BaseModel] = DataStoreInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(DataStoreInput, payload)
        ns = p.namespace or "default"

        if p.operation == "get":
            row = await prisma.datastore.find_first(
                where={"userId": ctx.user_id, "namespace": ns, "key": p.key}
            )
            if row is None:
                return {"key": p.key, "value": None, "found": False}
            # Json fields are stored as JSON strings in Prisma+MongoDB; parse back
            raw = row.value
            parsed = json.loads(raw) if isinstance(raw, str) else raw
            # Unwrap scalar values that were wrapped in {"_v": ...} on set
            value = parsed["_v"] if isinstance(parsed, dict) and list(parsed.keys()) == ["_v"] else parsed
            return {"key": p.key, "value": value, "found": True}

        if p.operation == "set":
            # Wrap scalars so we always store a JSON object; then serialize to string
            # (this Prisma+MongoDB setup stores Json fields as JSON strings)
            value_obj = p.value if isinstance(p.value, (dict, list)) else {"_v": p.value}
            value_str = json.dumps(value_obj)
            existing = await prisma.datastore.find_first(
                where={"userId": ctx.user_id, "namespace": ns, "key": p.key}
            )
            if existing:
                await prisma.datastore.update(
                    where={"id": existing.id},
                    data={"value": value_str},
                )
            else:
                await prisma.datastore.create(
                    data={
                        "userId": ctx.user_id,
                        "namespace": ns,
                        "key": p.key,
                        "value": value_str,
                    }
                )
            return {"key": p.key, "value": p.value}

        if p.operation == "delete":
            await prisma.datastore.delete_many(
                where={"userId": ctx.user_id, "namespace": ns, "key": p.key}
            )
            return {"key": p.key, "deleted": True}

        if p.operation == "list":
            rows = await prisma.datastore.find_many(
                where={"userId": ctx.user_id, "namespace": ns},
                select={"key": True},
            )
            return {"keys": [r.key for r in rows], "namespace": ns}

        return {"error": f"Unknown operation: {p.operation}"}
