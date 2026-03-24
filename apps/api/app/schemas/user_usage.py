from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class XApiTokenUsagePublicUser(BaseModel):
    id: str
    operation: str
    costDollars: float
    marginDollars: float
    createdAt: datetime
    conversationId: str | None = None
    agentId: str | None = None
    meta: dict | None = None


class XApiUsageDetails(BaseModel):
    totalCount: int
    logs: list[XApiTokenUsagePublicUser]


class UsageCategoryBreakdown(BaseModel):
    category: str
    inputTokens: int
    outputTokens: int
    totalTokens: int
    costCents: float
    count: int


class UsageTimeSeriesPoint(BaseModel):
    date: str  # YYYY-MM-DD (UTC)
    inputTokens: int
    outputTokens: int
    totalTokens: int
    costCents: float


class UserUsageSummary(BaseModel):
    days: int
    category: str | None = None
    conversationId: str | None = None
    agentId: str | None = None

    totalInputTokens: int
    totalOutputTokens: int
    totalTokens: int
    totalCostCents: float

    byCategory: list[UsageCategoryBreakdown]
    timeSeries: list[UsageTimeSeriesPoint]


class TokenUsageLogPublicUser(BaseModel):
    id: str
    category: str
    provider: str
    model: str
    inputTokens: int
    outputTokens: int
    totalTokens: int
    costCents: float
    serviceCostCents: float = 0.0  # Margin portion
    createdAt: datetime
    conversationId: str | None = None
    agentId: str | None = None


class UserUsageDetails(BaseModel):
    totalCount: int
    logs: list[TokenUsageLogPublicUser]


class ProviderModelUsage(BaseModel):
    provider: str
    model: str
    inputTokens: int
    outputTokens: int
    totalTokens: int
    inputCostCents: float
    outputCostCents: float
    totalCostCents: float
    requestCount: int
    requestShare: float


class ProvidersUsageResponse(BaseModel):
    days: int
    category: str | None = None
    rows: list[ProviderModelUsage]


class UsageTimeSeriesExtendedPoint(BaseModel):
    date: str  # YYYY-MM-DD (UTC)
    inputTokens: int
    outputTokens: int
    totalTokens: int
    inputCostCents: float
    outputCostCents: float
    totalCostCents: float
    chatCount: int
    workflowCount: int
    cronCount: int
    cronCostCents: float = 0.0
    onDemandCostCents: float = 0.0


class UsageTimeSeriesResponse(BaseModel):
    days: int
    category: str | None = None
    points: list[UsageTimeSeriesExtendedPoint]


class ChatConversationUsage(BaseModel):
    conversationId: str
    title: str | None = None
    channel: str | None = None
    totalTokens: int
    totalCostCents: float
    requestCount: int
    firstAt: datetime | None
    lastAt: datetime | None


class ChatsCapabilityUsage(BaseModel):
    totalChats: int
    conversations: list[ChatConversationUsage]


class WorkflowRunUsage(BaseModel):
    workflowId: str
    name: str
    runCount: int
    # TODO: Attribute token usage by workflow by logging workflowId in TokenUsageLog.
    totalTokens: int | None = None
    totalCostCents: float | None = None


class WorkflowsCapabilityUsage(BaseModel):
    totalWorkflowRuns: int
    workflows: list[WorkflowRunUsage]


class SkillUsageItem(BaseModel):
    skill: str
    invocationCount: int
    totalTokens: int | None = None
    totalCostCents: float | None = None


class SkillsCapabilityUsage(BaseModel):
    # NOTE: Currently not available because TokenUsageLog does not capture skill identifiers.
    # TODO plan:
    # 1) Include skillName/command/toolName in TokenUsageLog metadata when executing skill proxy tools.
    # 2) Or persist tool activity events and aggregate skill invocations from message.metadata.activities.
    rows: list[SkillUsageItem]


class CapabilityUsageResponse(BaseModel):
    days: int
    chats: ChatsCapabilityUsage
    workflows: WorkflowsCapabilityUsage
    skills: SkillsCapabilityUsage
