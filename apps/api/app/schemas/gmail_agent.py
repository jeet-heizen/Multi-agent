from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel


class GmailAgentSettingsUpdate(BaseModel):
    labelingEnabled: bool | None = None
    labelingLabels: list[dict] | None = None
    labelingPrompt: str | None = None
    labelingMaxEmails: int | None = None
    labelingDaysBack: int | None = None
    draftingEnabled: bool | None = None
    draftingLabels: list[str] | None = None
    draftingPrompt: str | None = None
    followupEnabled: bool | None = None
    followupLabels: list[str] | None = None
    followupPrompt: str | None = None
    memories: str | None = None
    userName: str | None = None


class GmailAgentSettingsResponse(BaseModel):
    labelingEnabled: bool
    labelingLabels: list[dict]
    labelingPrompt: str
    labelingMaxEmails: int
    labelingDaysBack: int
    lastLabelingProcessedAt: datetime | None
    draftingEnabled: bool
    draftingLabels: list[str]
    draftingPrompt: str
    lastDraftingProcessedAt: datetime | None
    followupEnabled: bool
    followupLabels: list[str]
    followupPrompt: str
    lastFollowupProcessedAt: datetime | None
    memories: str
    userName: str


class RunResult(BaseModel):
    success: bool
    message: str
    data: dict[str, Any]
