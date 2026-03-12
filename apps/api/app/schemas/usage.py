from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class TokenUsageLogPublic(BaseModel):
    id: str
    userId: str
    conversationId: str | None
    agentId: str | None
    provider: str
    model: str
    inputTokens: int
    outputTokens: int
    totalTokens: int
    costCents: float
    reason: str
    createdAt: datetime


class AdminUsageUserSummary(BaseModel):
    userId: str
    email: str
    totalInputTokens: int
    totalOutputTokens: int
    totalTokens: int
    totalCostCents: float
    logCount: int
    firstAt: datetime | None
    lastAt: datetime | None


class AdminUsageConversationSummary(BaseModel):
    conversationId: str
    title: str | None
    channel: str | None
    totalInputTokens: int
    totalOutputTokens: int
    totalTokens: int
    totalCostCents: float
    logCount: int
    firstAt: datetime | None
    lastAt: datetime | None


class AdminUsageUserDetail(BaseModel):
    userId: str
    email: str
    totalInputTokens: int
    totalOutputTokens: int
    totalTokens: int
    totalCostCents: float
    logCount: int
    conversations: list[AdminUsageConversationSummary]
    logs: list[TokenUsageLogPublic]
