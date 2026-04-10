from datetime import datetime
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from app.db.client import prisma
from app.services.evaluator_service import (
    chat_with_evaluation_context,
    close_http_client,
    get_unevaluated_run_ids,
    run_evaluation,
    run_evaluations_batch,
)

router = APIRouter()


class EvaluationRunResponse(BaseModel):
    processed: int
    results: list[dict[str, Any]]


class EvaluationFetchResponse(BaseModel):
    count: int
    data: list[dict[str, Any]]
    nextCursor: str | None = None


class EvaluationChatMessage(BaseModel):
    role: str
    content: str


class EvaluationChatRequest(BaseModel):
    run_id: str
    messages: list[EvaluationChatMessage]


class EvaluationChatResponse(BaseModel):
    answer: str


@router.post("/run")
async def run_evaluator(run_id: str | None = None) -> EvaluationRunResponse:
    """Run evaluator for a specific run_id or all unevaluated runs."""
    await close_http_client()

    if run_id:
        result = await run_evaluation(run_id)
        return EvaluationRunResponse(
            processed=1 if result else 0,
            results=[result] if result else [],
        )

    unevaluated = await get_unevaluated_run_ids(hours=6)

    if not unevaluated:
        return EvaluationRunResponse(processed=0, results=[])

    results = []
    for batch in [unevaluated[i : i + 10] for i in range(0, len(unevaluated), 10)]:
        batch_results = await run_evaluations_batch(batch, concurrency=5)
        results.extend(batch_results)

    return EvaluationRunResponse(processed=len(results), results=results)


@router.get("/fetch")
async def fetch_evaluations(
    run_id: str | None = None,
    conversation_id: str | None = None,
    user_id: str | None = None,
    category: str | None = None,
    severity: str | None = None,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
    limit: int = 50,
    page: int = 1,
    cursor: str | None = None,
) -> EvaluationFetchResponse:
    """Fetch evaluations with filters."""
    where: dict[str, Any] = {}

    if run_id:
        where["runId"] = run_id
    if conversation_id:
        where["conversationId"] = conversation_id
    if user_id:
        where["userId"] = user_id
    if category:
        where["diagnosisCategory"] = category
    if severity:
        where["diagnosisSeverity"] = severity
    if start_time or end_time:
        where["createdAt"] = {}
        if start_time:
            where["createdAt"]["gte"] = start_time
        if end_time:
            where["createdAt"]["lte"] = end_time

    query: dict[str, Any] = {
        "where": where,
        "order": [{"createdAt": "desc"}, {"runId": "desc"}],
        "take": limit + 1,
    }

    if cursor:
        query["cursor"] = {"runId": cursor}
        query["skip"] = 1
    elif page > 1:
        query["skip"] = (page - 1) * limit

    evaluations = await prisma.evaluation.find_many(**query)
    has_more = len(evaluations) > limit
    if has_more:
        evaluations = evaluations[:limit]

    data = [
        {
            "id": e.runId,
            "runId": e.runId,
            "conversationId": e.conversationId,
            "userId": e.userId,
            "score": e.score,
            "reason": e.reason,
            "intent": e.intent,
            "desiredBehavior": e.desiredBehavior,
            "observedBehavior": e.observedBehavior,
            "diagnosisCategory": e.diagnosisCategory,
            "diagnosisSeverity": e.diagnosisSeverity,
            "diagnosisIssue": e.diagnosisIssue,
            "diagnosisRootCause": e.diagnosisRootCause,
            "diagnosisFix": e.diagnosisFix,
            "diagnosisConfidence": e.diagnosisConfidence,
            "flagsHasErrors": e.flagsHasErrors,
            "flagsAnomalyDetected": e.flagsAnomalyDetected,
            "flagsPrematureExit": e.flagsPrematureExit,
            "errorLogs": e.errorLogs,
            "executionLogs": e.executionLogs,
            "createdAt": e.createdAt.isoformat() if e.createdAt else None,
            "updatedAt": e.updatedAt.isoformat() if e.updatedAt else None,
        }
        for e in evaluations
    ]

    next_cursor = evaluations[-1].runId if has_more and evaluations else None

    return EvaluationFetchResponse(
        count=len(data),
        data=data,
        nextCursor=next_cursor,
    )


@router.post("/chat")
async def chat_with_evaluation(payload: EvaluationChatRequest) -> EvaluationChatResponse:
    answer = await chat_with_evaluation_context(
        run_id=payload.run_id,
        messages=[m.model_dump() for m in payload.messages],
    )
    return EvaluationChatResponse(answer=answer)
