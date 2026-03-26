"""Onboarding API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from prisma.models import User
from pydantic import BaseModel

from app.api.deps import get_current_user
from app.services.onboarding_service import (
    check_google_connected,
    complete_onboarding,
    create_onboarding_meeting_links,
    generate_next_question,
    get_onboarding_status,
    recommend_workflows,
    update_onboarding_step,
)
from app.services.workflow_library.workflow_template_service import (
    create_workflow_from_template,
)

router = APIRouter()


# ── Request / Response schemas ────────────────────────────────────────


class QuestionRequest(BaseModel):
    questionIndex: int = 0
    previousAnswers: dict[str, str] = {}


class QuestionResponse(BaseModel):
    question: str
    options: list[str]
    done: bool = False


class AnswersRequest(BaseModel):
    step: int
    answers: dict[str, str]


class AnswersResponse(BaseModel):
    success: bool
    nextStep: int


class EventTypeInfo(BaseModel):
    title: str
    slug: str
    durationMinutes: int
    bookingUrl: str


class CalendarSetupResponse(BaseModel):
    username: str
    eventTypes: list[EventTypeInfo]


class WorkflowRecommendation(BaseModel):
    id: str
    name: str
    description: str
    category: str
    requiresGoogle: bool


class WorkflowRecommendationsResponse(BaseModel):
    workflows: list[WorkflowRecommendation]


class AddWorkflowResponse(BaseModel):
    workflowId: str


class GoogleStatusResponse(BaseModel):
    connected: bool
    connectUrl: str


class OnboardingStatusResponse(BaseModel):
    step: int
    answers: dict
    completed: bool


class SuccessResponse(BaseModel):
    success: bool


# ── Routes ────────────────────────────────────────────────────────────


@router.get("/status", response_model=OnboardingStatusResponse)
async def status(current_user: User = Depends(get_current_user)) -> OnboardingStatusResponse:
    data = await get_onboarding_status(current_user.id)
    return OnboardingStatusResponse(**data)


@router.post("/question", response_model=QuestionResponse)
async def question(
    payload: QuestionRequest,
    current_user: User = Depends(get_current_user),
) -> QuestionResponse:
    result = await generate_next_question(payload.questionIndex, payload.previousAnswers)
    if result is None:
        return QuestionResponse(question="", options=[], done=True)
    return QuestionResponse(question=result["question"], options=result["options"], done=False)


@router.post("/answers", response_model=AnswersResponse)
async def answers(
    payload: AnswersRequest,
    current_user: User = Depends(get_current_user),
) -> AnswersResponse:
    await update_onboarding_step(current_user.id, step=payload.step, answers=payload.answers)
    return AnswersResponse(success=True, nextStep=payload.step + 1)


@router.get("/google-status", response_model=GoogleStatusResponse)
async def google_status(
    current_user: User = Depends(get_current_user),
) -> GoogleStatusResponse:
    connected = await check_google_connected(current_user.id)
    return GoogleStatusResponse(
        connected=connected,
        connectUrl="/settings",
    )


@router.post("/calendar-setup", response_model=CalendarSetupResponse)
async def calendar_setup(
    current_user: User = Depends(get_current_user),
) -> CalendarSetupResponse:
    try:
        data = await create_onboarding_meeting_links(current_user.id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    # Advance step to 2 (calendar done)
    await update_onboarding_step(current_user.id, step=2)

    return CalendarSetupResponse(
        username=data["username"],
        eventTypes=[EventTypeInfo(**et) for et in data["eventTypes"]],
    )


@router.get("/workflow-recommendations", response_model=WorkflowRecommendationsResponse)
async def workflow_recommendations(
    current_user: User = Depends(get_current_user),
) -> WorkflowRecommendationsResponse:
    status_data = await get_onboarding_status(current_user.id)
    workflows = await recommend_workflows(status_data.get("answers"))
    return WorkflowRecommendationsResponse(
        workflows=[WorkflowRecommendation(**w) for w in workflows],
    )


@router.post("/add-workflow/{template_id}", response_model=AddWorkflowResponse)
async def add_workflow(
    template_id: str,
    current_user: User = Depends(get_current_user),
) -> AddWorkflowResponse:
    try:
        workflow = await create_workflow_from_template(
            user_id=current_user.id,
            template_id=template_id,
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    return AddWorkflowResponse(workflowId=workflow.id)


@router.post("/complete", response_model=SuccessResponse)
async def complete(
    current_user: User = Depends(get_current_user),
) -> SuccessResponse:
    await complete_onboarding(current_user.id)
    return SuccessResponse(success=True)
