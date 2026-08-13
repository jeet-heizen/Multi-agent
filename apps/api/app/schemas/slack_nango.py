from __future__ import annotations

from pydantic import BaseModel


class SlackConnectSessionResponse(BaseModel):
    sessionToken: str


class SlackStatusResponse(BaseModel):
    connected: bool
    integrationId: str | None = None
    connectionId: str | None = None
    details: dict | None = None
