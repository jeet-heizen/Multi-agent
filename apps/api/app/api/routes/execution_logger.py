from datetime import datetime

from fastapi import APIRouter, Query

from app.services.execution_logger import fetch_evaluation_logs, fetch_execution_logs, fetch_unique_run_ids

router = APIRouter()


@router.get("/search")
async def search_execution_logs(
    conversationId: str | None = None,
    runId: str | None = None,
    userId: str | None = None,
    agentId: str | None = None,
    eventTypes: list[str] | None = Query(None),
    parentSpanId: str | None = None,
    spanId: str | None = None,
    startTime: datetime | None = None,
    endTime: datetime | None = None,
    turnIndex: int | None = None,
    limit: int = 100,
    cursor: str | None = None,
    sortOrder: str = "asc",
):
    filters = {
        "conversationId": conversationId,
        "runId": runId,
        "userId": userId,
        "agentId": agentId,
        "eventTypes": eventTypes,
        "parentSpanId": parentSpanId,
        "spanId": spanId,
        "startTime": startTime,
        "endTime": endTime,
        "turnIndex": turnIndex,
    }

    logs = await fetch_execution_logs(filters, limit, cursor, sortOrder)

    return {"count": len(logs), "data": logs}


@router.get("/run-ids")
async def get_unique_run_ids(
    conversationId: str | None = None,
    userId: str | None = None,
    agentId: str | None = None,
    startTime: datetime | None = None,
    endTime: datetime | None = None,
    limit: int = 50,
):
    filters = {
        "conversationId": conversationId,
        "userId": userId,
        "agentId": agentId,
        "startTime": startTime,
        "endTime": endTime,
    }

    run_ids: list[str] = await fetch_unique_run_ids(filters, limit)

    return {"count": len(run_ids), "data": run_ids}


@router.get("/evaluations")
async def get_evaluations():
    data = await fetch_evaluation_logs()
    return data
