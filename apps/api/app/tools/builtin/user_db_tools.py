from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, cast

from pydantic import BaseModel, Field

from app.db.client import prisma
from app.tools.types import ToolContext


# ── Helpers ──────────────────────────────────────────────────────────────────

def _parse_json_field(raw: Any) -> Any:
    """Prisma+MongoDB stores Json fields as JSON strings; parse them back."""
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except Exception:
            return raw
    return raw


def _dump_json_field(value: Any) -> str:
    """Serialize any value to a JSON string for storage in a Prisma Json field."""
    return json.dumps(value)


# ── db_collection_create ─────────────────────────────────────────────────────

class DbCollectionCreateInput(BaseModel):
    collectionId: str = Field(
        min_length=1,
        max_length=128,
        pattern=r"^[a-zA-Z0-9_\-:]+$",
        description=(
            "Unique slug for this collection, e.g. 'page123xyz' or 'orders_workflow'. "
            "Use a descriptive, stable identifier — it is how you reference the collection later."
        ),
    )
    name: str = Field(
        min_length=1,
        max_length=200,
        description="Human-readable display name for the collection.",
    )
    sourceType: str = Field(
        default="manual",
        pattern="^(manual|page|workflow)$",
        description="Origin of this collection: 'manual', 'page', or 'workflow'.",
    )
    sourceId: str | None = Field(
        default=None,
        description="ID of the page or workflow that owns this collection (optional).",
    )
    schema: dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "JSON Schema (draft-07) that describes records in this collection. "
            "Example: {\"type\": \"object\", \"properties\": {\"name\": {\"type\": \"string\"}, \"age\": {\"type\": \"integer\"}}}. "
            "Pass an empty object {} if no schema enforcement is needed."
        ),
    )


@dataclass(frozen=True)
class DbCollectionCreateTool:
    name: str = "db_collection_create"
    description: str = (
        "Create a new JSON DB collection for the current user. "
        "Each collection has a unique collectionId slug (e.g. 'page123xyz'), a display name, "
        "and an optional JSON Schema that defines the shape of records. "
        "Pages and workflows should call this before inserting records. "
        "Returns the collection details. Fails with an error if the collectionId already exists."
    )
    input_model: type[BaseModel] = DbCollectionCreateInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(DbCollectionCreateInput, payload)

        existing = await prisma.userdbcollection.find_unique(
            where={"userId_collectionId": {"userId": ctx.user_id, "collectionId": p.collectionId}}
        )
        if existing is not None:
            return {
                "error": f"Collection '{p.collectionId}' already exists.",
                "collectionId": p.collectionId,
            }

        data: dict[str, Any] = {
            "userId": ctx.user_id,
            "collectionId": p.collectionId,
            "name": p.name,
            "sourceType": p.sourceType,
            "schemaJson": _dump_json_field(p.schema),
        }
        if p.sourceId:
            data["sourceId"] = p.sourceId

        col = await prisma.userdbcollection.create(data=data)
        return {
            "collectionId": col.collectionId,
            "name": col.name,
            "sourceType": col.sourceType,
            "created": True,
        }


# ── db_record_insert ─────────────────────────────────────────────────────────

class DbRecordInsertInput(BaseModel):
    collectionId: str = Field(
        min_length=1,
        max_length=128,
        description="The collectionId slug of the target collection.",
    )
    data: dict[str, Any] = Field(
        description="The JSON object to insert as a record. Must be a dict/object.",
    )


@dataclass(frozen=True)
class DbRecordInsertTool:
    name: str = "db_record_insert"
    description: str = (
        "Insert a new record (JSON object) into a JSON DB collection. "
        "If the collection does not exist yet it is created automatically — "
        "no prior db_collection_create call is needed. "
        "Returns the new record's id and a confirmation."
    )
    input_model: type[BaseModel] = DbRecordInsertInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(DbRecordInsertInput, payload)

        col = await prisma.userdbcollection.find_unique(
            where={"userId_collectionId": {"userId": ctx.user_id, "collectionId": p.collectionId}}
        )
        if col is None:
            # Auto-create the collection so callers don't need a separate setup step
            await prisma.userdbcollection.create(
                data={
                    "userId": ctx.user_id,
                    "collectionId": p.collectionId,
                    "name": p.collectionId,
                    "sourceType": "manual",
                    "schemaJson": _dump_json_field({}),
                }
            )

        record = await prisma.userdbrecord.create(
            data={
                "userId": ctx.user_id,
                "collectionId": p.collectionId,
                "data": _dump_json_field(p.data),
            }
        )
        return {
            "id": record.id,
            "collectionId": record.collectionId,
            "inserted": True,
        }


# ── db_records_list ──────────────────────────────────────────────────────────

class DbRecordsListInput(BaseModel):
    collectionId: str = Field(
        min_length=1,
        max_length=128,
        description="The collectionId slug to query records from.",
    )
    limit: int = Field(
        default=50,
        ge=1,
        le=500,
        description="Maximum number of records to return (1–500, default 50).",
    )
    skip: int = Field(
        default=0,
        ge=0,
        description="Number of records to skip for pagination (default 0).",
    )


@dataclass(frozen=True)
class DbRecordsListTool:
    name: str = "db_records_list"
    description: str = (
        "List or query records from a JSON DB collection. "
        "Returns records in insertion order (oldest first). "
        "Use skip and limit for pagination. "
        "Each record contains: id, collectionId, data (the JSON object), createdAt, updatedAt."
    )
    input_model: type[BaseModel] = DbRecordsListInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(DbRecordsListInput, payload)

        col = await prisma.userdbcollection.find_unique(
            where={"userId_collectionId": {"userId": ctx.user_id, "collectionId": p.collectionId}}
        )
        if col is None:
            return {"error": f"Collection '{p.collectionId}' not found."}

        records = await prisma.userdbrecord.find_many(
            where={"userId": ctx.user_id, "collectionId": p.collectionId},
            order={"createdAt": "asc"},
            skip=p.skip,
            take=p.limit,
        )

        total = await prisma.userdbrecord.count(
            where={"userId": ctx.user_id, "collectionId": p.collectionId}
        )

        return {
            "collectionId": p.collectionId,
            "records": [
                {
                    "id": r.id,
                    "data": _parse_json_field(r.data),
                    "createdAt": str(r.createdAt),
                    "updatedAt": str(r.updatedAt),
                }
                for r in records
            ],
            "total": total,
            "skip": p.skip,
            "limit": p.limit,
        }


# ── db_record_update ─────────────────────────────────────────────────────────

class DbRecordUpdateInput(BaseModel):
    collectionId: str = Field(
        min_length=1,
        max_length=128,
        description="The collectionId slug that contains the record.",
    )
    recordId: str = Field(
        min_length=1,
        description="The id of the record to update (returned by db_record_insert or db_records_list).",
    )
    data: dict[str, Any] = Field(
        description="The new JSON object to replace the record's data with (full replacement, not partial patch).",
    )


@dataclass(frozen=True)
class DbRecordUpdateTool:
    name: str = "db_record_update"
    description: str = (
        "Update (fully replace) the data of an existing record in a JSON DB collection. "
        "Provide the collectionId, the record's id, and the new data object. "
        "This is a full replacement — not a partial patch."
    )
    input_model: type[BaseModel] = DbRecordUpdateInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(DbRecordUpdateInput, payload)

        record = await prisma.userdbrecord.find_unique(where={"id": p.recordId})
        if record is None or record.userId != ctx.user_id or record.collectionId != p.collectionId:
            return {"error": f"Record '{p.recordId}' not found in collection '{p.collectionId}'."}

        updated = await prisma.userdbrecord.update(
            where={"id": p.recordId},
            data={"data": _dump_json_field(p.data)},
        )
        return {
            "id": updated.id,
            "collectionId": updated.collectionId,
            "updated": True,
        }


# ── db_record_delete ─────────────────────────────────────────────────────────

class DbRecordDeleteInput(BaseModel):
    collectionId: str = Field(
        min_length=1,
        max_length=128,
        description="The collectionId slug that contains the record.",
    )
    recordId: str = Field(
        min_length=1,
        description="The id of the record to delete.",
    )


@dataclass(frozen=True)
class DbRecordDeleteTool:
    name: str = "db_record_delete"
    description: str = (
        "Delete a single record from a JSON DB collection by its id. "
        "This is permanent and cannot be undone."
    )
    input_model: type[BaseModel] = DbRecordDeleteInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(DbRecordDeleteInput, payload)

        record = await prisma.userdbrecord.find_unique(where={"id": p.recordId})
        if record is None or record.userId != ctx.user_id or record.collectionId != p.collectionId:
            return {"error": f"Record '{p.recordId}' not found in collection '{p.collectionId}'."}

        await prisma.userdbrecord.delete(where={"id": p.recordId})
        return {"id": p.recordId, "collectionId": p.collectionId, "deleted": True}
