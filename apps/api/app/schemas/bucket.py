from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


# ── Todos ──────────────────────────────────────────────────────────────

class TodoCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    description: str | None = None
    priority: str = Field(default="medium", pattern="^(low|medium|high)$")
    dueDate: datetime | None = None


class TodoUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=500)
    description: str | None = None
    completed: bool | None = None
    priority: str | None = Field(default=None, pattern="^(low|medium|high)$")
    dueDate: datetime | None = None


class TodoPublic(BaseModel):
    id: str
    title: str
    description: str | None = None
    completed: bool
    priority: str
    dueDate: datetime | None = None
    createdAt: datetime
    updatedAt: datetime


# ── Notes ──────────────────────────────────────────────────────────────

class NoteCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    content: str = Field(min_length=1)


class NoteUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=500)
    content: str | None = None


class NotePublic(BaseModel):
    id: str
    title: str
    content: str
    createdAt: datetime
    updatedAt: datetime
