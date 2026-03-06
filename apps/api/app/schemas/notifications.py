from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class NotificationPublic(BaseModel):
    id: str
    type: str
    title: str
    body: str | None = None
    read: bool
    linkUrl: str | None = None
    meta: Any | None = None
    createdAt: datetime


class NotificationCountResponse(BaseModel):
    unread: int
