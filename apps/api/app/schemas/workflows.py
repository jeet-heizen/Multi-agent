from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator


class WorkflowNodeData(BaseModel):
    label: str = ""
    agentId: str | None = None
    toolName: str | None = None
    prompt: str | None = None
    condition: str | None = None
    # Optional structured tool arguments for tool_call nodes
    args: dict[str, Any] | None = None
    # Optional workflow-level variables (only used on start nodes)
    variables: dict[str, str] | None = None

    @field_validator("variables", mode="before")
    @classmethod
    def coerce_variable_values_to_str(cls, v: Any) -> Any:
        """Coerce non-string variable default values (e.g. integers from AI) to strings."""
        if isinstance(v, dict):
            return {k: str(val) if not isinstance(val, str) else val for k, val in v.items()}
        return v

    # api_call node fields
    url: str | None = None
    method: str | None = None  # GET, POST, PUT, DELETE, PATCH
    apiHeaders: list[dict] | None = None  # [{key: str, value: str}]
    bodyType: str | None = None  # "none" | "json" | "text"
    bodyContent: str | None = None  # Raw body string or JSON string

    # Marks this node's result as a workflow output (surfaced prominently in the run view)
    isOutput: bool | None = None


class WorkflowNode(BaseModel):
    id: str
    type: str  # start | end | agent_call | tool_call | condition | api_call
    position: dict[str, float]
    data: WorkflowNodeData


class WorkflowEdge(BaseModel):
    id: str
    source: str
    target: str
    sourceHandle: str | None = None
    label: str | None = None


class WorkflowGraph(BaseModel):
    nodes: list[WorkflowNode]
    edges: list[WorkflowEdge]


class WorkflowCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=500)
    graph: WorkflowGraph
    triggerType: str = Field(default="manual", min_length=1, max_length=50)
    cronExpression: str | None = Field(default=None, max_length=100)
    timezone: str | None = Field(default=None, max_length=100)


class WorkflowUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=500)
    graph: WorkflowGraph | None = None
    enabled: bool | None = None
    triggerType: str | None = Field(default=None, min_length=1, max_length=50)
    cronExpression: str | None = Field(default=None, max_length=100)
    timezone: str | None = Field(default=None, max_length=100)


class WorkflowPublic(BaseModel):
    id: str
    name: str
    description: str | None = None
    graph: Any
    enabled: bool
    triggerType: str
    cronExpression: str | None = None
    timezone: str | None = None
    createdAt: datetime
    updatedAt: datetime


class WorkflowRunPublic(BaseModel):
    id: str
    workflowId: str
    status: str
    output: Any | None = None
    isTrial: bool = False
    startedAt: datetime
    finishedAt: datetime | None = None

    # Optional cost attribution (best-effort)
    totalCostDollars: float | None = None
    llmCostDollars: float | None = None
    xApiCostDollars: float | None = None


class WorkflowRunResponse(BaseModel):
    """Extended run response that includes pre-run warnings."""

    run: WorkflowRunPublic
    missingSecrets: list[str] = []


# ---------------------------------------------------------------------------
# Workflow Creation Session (Phase 1 — deterministic workflow building)
# ---------------------------------------------------------------------------


class WorkflowCreationSessionPublic(BaseModel):
    id: str
    conversationId: str
    status: str
    rawPrompt: str
    capabilitiesSnapshot: Any
    clarificationResult: Any | None = None
    planJson: Any | None = None
    provisioningResult: Any | None = None
    workflowId: str | None = None
    verificationResult: Any | None = None
    secretsRequired: list[str] = []
    testRunResult: Any | None = None
    errorMessage: str | None = None
    createdAt: datetime
    updatedAt: datetime


class WorkflowSessionCreateRequest(BaseModel):
    rawPrompt: str = Field(min_length=1, max_length=10000)
    conversationId: str = Field(min_length=1)


class WorkflowPublishRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=1000)
    category: str = Field(default="Custom", max_length=100)


class WorkflowTemplatePublic(BaseModel):
    id: str
    name: str
    description: str
    category: str
    graph: Any
    ownerUserId: str | None = None
    createdAt: datetime
    updatedAt: datetime


class CronJobPublic(BaseModel):
    id: str
    agentId: str
    name: str
    cronExpression: str
    prompt: str
    enabled: bool
    lastRunAt: datetime | None = None
    createdAt: datetime
    updatedAt: datetime


class CronJobCreateRequest(BaseModel):
    agentId: str = Field(min_length=1)
    name: str = Field(min_length=1, max_length=200)
    cronExpression: str = Field(min_length=1, max_length=100)
    prompt: str = Field(min_length=1, max_length=5000)


class CronJobToggleRequest(BaseModel):
    enabled: bool
