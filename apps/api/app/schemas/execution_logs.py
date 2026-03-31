from datetime import datetime

from pydantic import BaseModel


class ExecutionLogFilter(BaseModel):
    conversationId: str | None = None
    runId: str | None = None
    userId: str | None = None
    agentId: str | None = None

    eventTypes: list[str] | None = None

    parentSpanId: str | None = None
    spanId: str | None = None

    startTime: datetime | None = None
    endTime: datetime | None = None

    turnIndex: int | None = None

    limit: int | None = 100
    cursor: str | None = None

    sortOrder: str | None = "asc"
