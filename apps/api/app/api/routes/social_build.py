from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from prisma.models import User
from pydantic import BaseModel, Field

from app.api.deps import get_admin_user

logger = logging.getLogger(__name__)

router = APIRouter()


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class AnalyzeRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2000)
    manual_post_text: str | None = None


class AnalyzeResponse(BaseModel):
    analysis: str
    post_content: str
    title: str = ""
    detected_platforms: list[str] = []
    needs_research: bool = False
    research_snippets: list[str] = []
    scrape_warning: bool = False
    scrape_error: str | None = None


class QuestionSchema(BaseModel):
    text: str
    options: list[str]


class QuestionsRequest(BaseModel):
    analysis: str
    post_content: str
    research_snippets: list[str] = []


class QuestionsResponse(BaseModel):
    questions: list[QuestionSchema]


class PlanRequest(BaseModel):
    analysis: str
    post_content: str
    questions: list[QuestionSchema]
    answers: list[str]
    research_snippets: list[str] = []
    target_user_id: str | None = None


class PlanRefineRequest(BaseModel):
    plan_markdown: str
    plan_json: dict[str, Any]
    feedback: str
    target_user_id: str | None = None


class PlanResponse(BaseModel):
    plan_markdown: str
    plan_json: dict[str, Any]


class BuildRequest(BaseModel):
    plan_json: dict[str, Any]
    target_user_id: str


class BuildDirectRequest(BaseModel):
    """Build without a separate plan review — plan is generated internally and executed immediately."""
    analysis: str
    post_content: str
    questions: list[QuestionSchema] = []
    answers: list[str] = []
    research_snippets: list[str] = []
    target_user_id: str


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.post("/analyze", response_model=AnalyzeResponse)
async def social_build_analyze(
    payload: AnalyzeRequest,
    admin: User = Depends(get_admin_user),
) -> AnalyzeResponse:
    from app.services.social_build_service import analyze_post

    try:
        result = await analyze_post(
            admin_user_id=admin.id,
            url=payload.url,
            manual_post_text=payload.manual_post_text,
        )
    except Exception as exc:
        logger.exception("social_build analyze failed")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Analysis failed: {exc}",
        ) from exc

    return AnalyzeResponse(**result)


@router.post("/questions", response_model=QuestionsResponse)
async def social_build_questions(
    payload: QuestionsRequest,
    admin: User = Depends(get_admin_user),
) -> QuestionsResponse:
    from app.services.social_build_service import generate_questions

    try:
        questions = await generate_questions(
            admin_user_id=admin.id,
            analysis=payload.analysis,
            post_content=payload.post_content,
            research_snippets=payload.research_snippets,
        )
    except Exception as exc:
        logger.exception("social_build questions failed")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Question generation failed: {exc}",
        ) from exc

    return QuestionsResponse(questions=[QuestionSchema(**q) for q in questions])


@router.post("/plan", response_model=PlanResponse)
async def social_build_plan(
    payload: PlanRequest,
    admin: User = Depends(get_admin_user),
) -> PlanResponse:
    from app.services.social_build_service import generate_plan

    try:
        result = await generate_plan(
            admin_user_id=admin.id,
            analysis=payload.analysis,
            post_content=payload.post_content,
            questions=[q.model_dump() for q in payload.questions],
            answers=payload.answers,
            research_snippets=payload.research_snippets,
            target_user_id=payload.target_user_id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        logger.exception("social_build plan generation failed")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Plan generation failed: {exc}",
        ) from exc

    return PlanResponse(**result)


@router.put("/plan", response_model=PlanResponse)
async def social_build_refine_plan(
    payload: PlanRefineRequest,
    admin: User = Depends(get_admin_user),
) -> PlanResponse:
    from app.services.social_build_service import refine_plan

    try:
        result = await refine_plan(
            admin_user_id=admin.id,
            plan_markdown=payload.plan_markdown,
            plan_json=payload.plan_json,
            feedback=payload.feedback,
            target_user_id=payload.target_user_id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        logger.exception("social_build plan refinement failed")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Plan refinement failed: {exc}",
        ) from exc

    return PlanResponse(**result)


@router.post("/build")
async def social_build_execute(
    payload: BuildRequest,
    admin: User = Depends(get_admin_user),
) -> StreamingResponse:
    from app.services.social_build_service import execute_plan

    async def event_stream():
        try:
            async for event in execute_plan(
                admin_user_id=admin.id,
                target_user_id=payload.target_user_id,
                plan_json=payload.plan_json,
            ):
                yield f"data: [EVENT]{json.dumps(event)}\n\n"
                if event.get("type") == "error":
                    break
        except Exception as exc:
            logger.exception("social_build execute failed")
            yield f"data: [EVENT]{json.dumps({'type': 'error', 'message': str(exc)})}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/build-direct")
async def social_build_direct(
    payload: BuildDirectRequest,
    admin: User = Depends(get_admin_user),
) -> StreamingResponse:
    """Generate the plan internally and execute immediately — no plan review step."""
    from app.services.social_build_service import generate_plan, execute_plan

    async def event_stream():
        try:
            yield f"data: [EVENT]{json.dumps({'type': 'progress', 'message': 'Analysing and generating workflow plan…'})}\n\n"
            plan = await generate_plan(
                admin_user_id=admin.id,
                analysis=payload.analysis,
                post_content=payload.post_content,
                questions=[q.model_dump() for q in payload.questions],
                answers=payload.answers,
                research_snippets=payload.research_snippets,
                target_user_id=payload.target_user_id,
            )
            async for event in execute_plan(
                admin_user_id=admin.id,
                target_user_id=payload.target_user_id,
                plan_json=plan["plan_json"],
            ):
                yield f"data: [EVENT]{json.dumps(event)}\n\n"
                if event.get("type") == "error":
                    break
        except Exception as exc:
            logger.exception("social_build build-direct failed")
            yield f"data: [EVENT]{json.dumps({'type': 'error', 'message': str(exc)})}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
