from __future__ import annotations

import json
import statistics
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


# ── db_record_patch ───────────────────────────────────────────────────────────

class DbRecordPatchInput(BaseModel):
    collectionId: str = Field(min_length=1, max_length=128, description="Collection slug.")
    recordId: str = Field(min_length=1, description="Record id to patch.")
    patch: dict[str, Any] = Field(
        description=(
            "Fields to merge into the existing record. Only the keys you provide are changed; "
            "all other fields remain untouched. "
            "For numeric fields you can supply special increment objects: "
            '{"$inc": <number>} adds to the current value (use negative to subtract), '
            '{"$mul": <number>} multiplies the current value. '
            'Example: patch={"score": {"$inc": 5}, "label": "winner"} '
            "adds 5 to 'score' and sets 'label' to 'winner'."
        ),
    )


@dataclass(frozen=True)
class DbRecordPatchTool:
    name: str = "db_record_patch"
    description: str = (
        "Partially update a record — only the fields you supply are changed, the rest stay as-is. "
        "Supports numeric operations via special values: "
        '{"$inc": N} adds N to the current field value (negative N subtracts), '
        '{"$mul": N} multiplies. '
        "Use this instead of db_record_update when you only want to change specific fields "
        "or do arithmetic on stored numbers."
    )
    input_model: type[BaseModel] = DbRecordPatchInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(DbRecordPatchInput, payload)

        record = await prisma.userdbrecord.find_unique(where={"id": p.recordId})
        if record is None or record.userId != ctx.user_id or record.collectionId != p.collectionId:
            return {"error": f"Record '{p.recordId}' not found in collection '{p.collectionId}'."}

        existing: dict[str, Any] = _parse_json_field(record.data) or {}

        # Apply patch: merge fields, honouring $inc / $mul operators
        merged = dict(existing)
        for key, value in p.patch.items():
            if isinstance(value, dict) and "$inc" in value:
                current = merged.get(key, 0)
                try:
                    merged[key] = float(current) + float(value["$inc"])
                    # Keep as int if both operands are whole numbers
                    if merged[key] == int(merged[key]):
                        merged[key] = int(merged[key])
                except (TypeError, ValueError):
                    return {"error": f"Field '{key}' is not numeric; cannot apply $inc."}
            elif isinstance(value, dict) and "$mul" in value:
                current = merged.get(key, 0)
                try:
                    merged[key] = float(current) * float(value["$mul"])
                    if merged[key] == int(merged[key]):
                        merged[key] = int(merged[key])
                except (TypeError, ValueError):
                    return {"error": f"Field '{key}' is not numeric; cannot apply $mul."}
            else:
                merged[key] = value

        updated = await prisma.userdbrecord.update(
            where={"id": p.recordId},
            data={"data": _dump_json_field(merged)},
        )
        return {
            "id": updated.id,
            "collectionId": updated.collectionId,
            "data": merged,
            "patched": True,
        }


# ── db_record_upsert ──────────────────────────────────────────────────────────

class DbRecordUpsertInput(BaseModel):
    collectionId: str = Field(min_length=1, max_length=128, description="Collection slug.")
    matchField: str = Field(
        min_length=1,
        description="Field name to search for an existing record (e.g. 'email', 'userId', 'date').",
    )
    matchValue: Any = Field(
        description="Value that matchField must equal to consider it a match.",
    )
    data: dict[str, Any] = Field(
        description=(
            "Data to write. If a matching record is found, its fields are MERGED with this data "
            "(same $inc/$mul semantics as db_record_patch). "
            "If no match is found, a new record is inserted with exactly this data."
        ),
    )


@dataclass(frozen=True)
class DbRecordUpsertTool:
    name: str = "db_record_upsert"
    description: str = (
        "Find-and-update-or-insert: looks for an existing record where matchField == matchValue. "
        "If found: merges the supplied data into it (supports $inc/$mul for numerics). "
        "If not found: inserts a new record. "
        "The collection is auto-created if it does not exist. "
        "Use this to keep running totals, update daily summaries, or de-duplicate entries."
    )
    input_model: type[BaseModel] = DbRecordUpsertInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(DbRecordUpsertInput, payload)

        # Ensure collection exists
        col = await prisma.userdbcollection.find_unique(
            where={"userId_collectionId": {"userId": ctx.user_id, "collectionId": p.collectionId}}
        )
        if col is None:
            await prisma.userdbcollection.create(
                data={
                    "userId": ctx.user_id,
                    "collectionId": p.collectionId,
                    "name": p.collectionId,
                    "sourceType": "manual",
                    "schemaJson": _dump_json_field({}),
                }
            )

        # Fetch all records and find a match in Python (JSON field filtering)
        all_records = await prisma.userdbrecord.find_many(
            where={"userId": ctx.user_id, "collectionId": p.collectionId},
        )

        match = None
        for r in all_records:
            row_data = _parse_json_field(r.data) or {}
            if row_data.get(p.matchField) == p.matchValue:
                match = r
                break

        if match is not None:
            # Merge with $inc/$mul support
            existing: dict[str, Any] = _parse_json_field(match.data) or {}
            merged = dict(existing)
            for key, value in p.data.items():
                if isinstance(value, dict) and "$inc" in value:
                    current = merged.get(key, 0)
                    try:
                        merged[key] = float(current) + float(value["$inc"])
                        if merged[key] == int(merged[key]):
                            merged[key] = int(merged[key])
                    except (TypeError, ValueError):
                        return {"error": f"Field '{key}' is not numeric; cannot apply $inc."}
                elif isinstance(value, dict) and "$mul" in value:
                    current = merged.get(key, 0)
                    try:
                        merged[key] = float(current) * float(value["$mul"])
                        if merged[key] == int(merged[key]):
                            merged[key] = int(merged[key])
                    except (TypeError, ValueError):
                        return {"error": f"Field '{key}' is not numeric; cannot apply $mul."}
                else:
                    merged[key] = value

            updated = await prisma.userdbrecord.update(
                where={"id": match.id},
                data={"data": _dump_json_field(merged)},
            )
            return {
                "id": updated.id,
                "collectionId": updated.collectionId,
                "data": merged,
                "action": "updated",
            }
        else:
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
                "data": p.data,
                "action": "inserted",
            }


# ── db_records_query ──────────────────────────────────────────────────────────

_QUERY_OPS = {"eq", "ne", "gt", "gte", "lt", "lte", "contains", "startswith", "in"}


class DbRecordsQueryInput(BaseModel):
    collectionId: str = Field(min_length=1, max_length=128, description="Collection slug.")
    filters: list[dict[str, Any]] = Field(
        default_factory=list,
        description=(
            "List of filter conditions. Each condition is an object with: "
            '"field" (string), "op" (operator), "value" (comparison value). '
            "Operators: eq (==), ne (!=), gt (>), gte (>=), lt (<), lte (<=), "
            '"contains" (substring, case-insensitive), "startswith", "in" (value is a list). '
            "All conditions are AND-ed together. "
            'Example: [{"field": "status", "op": "eq", "value": "active"}, '
            '{"field": "score", "op": "gte", "value": 50}]'
        ),
    )
    limit: int = Field(default=100, ge=1, le=500, description="Max records to return.")
    skip: int = Field(default=0, ge=0, description="Records to skip.")


def _apply_filter(value: Any, op: str, operand: Any) -> bool:
    try:
        if op == "eq":
            return value == operand
        if op == "ne":
            return value != operand
        if op == "gt":
            return float(value) > float(operand)
        if op == "gte":
            return float(value) >= float(operand)
        if op == "lt":
            return float(value) < float(operand)
        if op == "lte":
            return float(value) <= float(operand)
        if op == "contains":
            return str(operand).lower() in str(value).lower()
        if op == "startswith":
            return str(value).lower().startswith(str(operand).lower())
        if op == "in":
            return value in operand
    except (TypeError, ValueError):
        return False
    return False


@dataclass(frozen=True)
class DbRecordsQueryTool:
    name: str = "db_records_query"
    description: str = (
        "Filter records from a collection using field-level conditions. "
        "Supports eq/ne/gt/gte/lt/lte/contains/startswith/in operators. "
        "All conditions are AND-ed. Returns matching records with pagination. "
        "Use this to find records by status, filter by date range, search by name, etc."
    )
    input_model: type[BaseModel] = DbRecordsQueryInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(DbRecordsQueryInput, payload)

        col = await prisma.userdbcollection.find_unique(
            where={"userId_collectionId": {"userId": ctx.user_id, "collectionId": p.collectionId}}
        )
        if col is None:
            return {"error": f"Collection '{p.collectionId}' not found."}

        all_records = await prisma.userdbrecord.find_many(
            where={"userId": ctx.user_id, "collectionId": p.collectionId},
            order={"createdAt": "asc"},
        )

        # Validate operators
        for f in p.filters:
            if f.get("op") not in _QUERY_OPS:
                return {"error": f"Unknown operator '{f.get('op')}'. Valid: {sorted(_QUERY_OPS)}"}

        # Apply filters in Python
        matched = []
        for r in all_records:
            row_data = _parse_json_field(r.data) or {}
            passes = True
            for cond in p.filters:
                field = cond.get("field", "")
                op = cond.get("op", "eq")
                val = cond.get("value")
                if not _apply_filter(row_data.get(field), op, val):
                    passes = False
                    break
            if passes:
                matched.append(r)

        total_matched = len(matched)
        page = matched[p.skip: p.skip + p.limit]

        return {
            "collectionId": p.collectionId,
            "records": [
                {
                    "id": r.id,
                    "data": _parse_json_field(r.data),
                    "createdAt": str(r.createdAt),
                    "updatedAt": str(r.updatedAt),
                }
                for r in page
            ],
            "matched": total_matched,
            "skip": p.skip,
            "limit": p.limit,
        }


# ── db_aggregate ──────────────────────────────────────────────────────────────

class DbAggregateInput(BaseModel):
    collectionId: str = Field(min_length=1, max_length=128, description="Collection slug.")
    operation: str = Field(
        pattern="^(count|sum|avg|min|max|median)$",
        description="Aggregation: count (total records), sum, avg, min, max, median of a numeric field.",
    )
    field: str | None = Field(
        default=None,
        description="Field name to aggregate (required for sum/avg/min/max/median, ignored for count).",
    )
    filters: list[dict[str, Any]] = Field(
        default_factory=list,
        description=(
            "Optional filters to apply before aggregating (same format as db_records_query). "
            "Example: only aggregate records where status == 'completed'."
        ),
    )


@dataclass(frozen=True)
class DbAggregateTool:
    name: str = "db_aggregate"
    description: str = (
        "Compute aggregations over a collection's records: "
        "count (total or filtered), sum, avg, min, max, median of any numeric field. "
        "Optionally filter records first (same filter syntax as db_records_query). "
        "Returns the result value plus the count of records used."
    )
    input_model: type[BaseModel] = DbAggregateInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(DbAggregateInput, payload)

        col = await prisma.userdbcollection.find_unique(
            where={"userId_collectionId": {"userId": ctx.user_id, "collectionId": p.collectionId}}
        )
        if col is None:
            return {"error": f"Collection '{p.collectionId}' not found."}

        if p.operation != "count" and not p.field:
            return {"error": f"'field' is required for operation '{p.operation}'."}

        all_records = await prisma.userdbrecord.find_many(
            where={"userId": ctx.user_id, "collectionId": p.collectionId},
            order={"createdAt": "asc"},
        )

        # Apply optional filters
        filtered = []
        for r in all_records:
            row_data = _parse_json_field(r.data) or {}
            passes = True
            for cond in p.filters:
                field = cond.get("field", "")
                op = cond.get("op", "eq")
                val = cond.get("value")
                if not _apply_filter(row_data.get(field), op, val):
                    passes = False
                    break
            if passes:
                filtered.append(row_data)

        if p.operation == "count":
            return {"operation": "count", "result": len(filtered), "recordCount": len(filtered)}

        # Extract numeric values for the target field
        values: list[float] = []
        for row_data in filtered:
            raw = row_data.get(p.field)  # type: ignore[arg-type]
            try:
                values.append(float(raw))
            except (TypeError, ValueError):
                pass  # skip non-numeric

        if not values:
            return {
                "operation": p.operation,
                "field": p.field,
                "result": None,
                "recordCount": len(filtered),
                "numericCount": 0,
                "note": "No numeric values found for this field.",
            }

        if p.operation == "sum":
            result: float = sum(values)
        elif p.operation == "avg":
            result = statistics.mean(values)
        elif p.operation == "min":
            result = min(values)
        elif p.operation == "max":
            result = max(values)
        elif p.operation == "median":
            result = statistics.median(values)
        else:
            return {"error": f"Unknown operation '{p.operation}'."}

        # Return as int when whole number
        final: Any = int(result) if result == int(result) else round(result, 6)

        return {
            "operation": p.operation,
            "field": p.field,
            "result": final,
            "recordCount": len(filtered),
            "numericCount": len(values),
        }
