from __future__ import annotations

from pydantic import BaseModel


class NotionConnectSessionResponse(BaseModel):
    sessionToken: str


class NotionStatusResponse(BaseModel):
    connected: bool
    integrationId: str | None = None
    connectionId: str | None = None
    details: dict | None = None
