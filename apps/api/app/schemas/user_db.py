from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


# ── Collection schemas ──────────────────────────────────────────────────────

class CollectionCreateRequest(BaseModel):
    collectionId: str = Field(
        min_length=1,
        max_length=128,
        pattern=r"^[a-zA-Z0-9_\-:]+$",
        description="Unique slug for this collection, e.g. 'page123xyz'",
    )
    name: str = Field(min_length=1, max_length=200)
    sourceType: str = Field(default="manual", pattern="^(manual|page|workflow)$")
    sourceId: str | None = None
    schema_: dict[str, Any] = Field(
        default_factory=dict,
        alias="schema",
        description="JSON Schema (draft-07) describing records in this collection",
    )

    model_config = {"populate_by_name": True}


class CollectionUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    schema_: dict[str, Any] | None = Field(default=None, alias="schema")

    model_config = {"populate_by_name": True}


class CollectionPublic(BaseModel):
    id: str
    collectionId: str
    name: str
    sourceType: str
    sourceId: str | None
    schema_: dict[str, Any] = Field(alias="schema")
    recordCount: int
    createdAt: datetime
    updatedAt: datetime

    model_config = {"populate_by_name": True}


# ── Record schemas ──────────────────────────────────────────────────────────

class RecordCreateRequest(BaseModel):
    data: dict[str, Any]


class RecordUpdateRequest(BaseModel):
    data: dict[str, Any]


class RecordPublic(BaseModel):
    id: str
    collectionId: str
    data: dict[str, Any]
    createdAt: datetime
    updatedAt: datetime
