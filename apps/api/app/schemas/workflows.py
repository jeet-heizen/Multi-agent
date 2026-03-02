from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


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


class WorkflowNode(BaseModel):
    id: str
    type: str  # start | end | agent_call | tool_call | condition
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
    graph: WorkflowGraph
    triggerType: str = Field(default="manual", min_length=1, max_length=50)
    cronExpression: str | None = Field(default=None, max_length=100)


class WorkflowUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    graph: WorkflowGraph | None = None
    enabled: bool | None = None
    triggerType: str | None = Field(default=None, min_length=1, max_length=50)
    cronExpression: str | None = Field(default=None, max_length=100)


class WorkflowPublic(BaseModel):
    id: str
    name: str
    graph: Any
    enabled: bool
    triggerType: str
    cronExpression: str | None = None
    createdAt: datetime
    updatedAt: datetime


class WorkflowRunPublic(BaseModel):
    id: str
    workflowId: str
    status: str
    output: Any | None = None
    startedAt: datetime
    finishedAt: datetime | None = None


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
