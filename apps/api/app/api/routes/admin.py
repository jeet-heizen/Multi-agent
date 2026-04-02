from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from prisma.models import User

from app.api.deps import get_admin_user
from app.db.client import prisma
from app.schemas.agent_library import (
    AgentTemplateCreateRequest,
    AgentTemplatePublic,
    AgentTemplateUpdateRequest,
    coerce_template_visibility,
)
from app.schemas.usage import (
    AdminUsageConversationSummary,
    AdminUsageUserDetail,
    AdminUsageUserSummary,
    TokenUsageLogPublic,
)
from app.schemas.user import AdminUserPublic, AdminUserUpdateRequest
from app.services.agent_library.service import (
    create_template,
    delete_template,
    get_template,
    list_all_templates,
    update_template,
)
from app.services.credit_service import admin_set_plan
from app.services.balance_service import admin_set_balance

router = APIRouter()


class WorkflowBuilderIssuePublic(BaseModel):
    id: str
    workflowId: str
    runId: str
    runStatus: str
    classification: str
    patchApplied: bool
    issues: list[dict[str, Any]]
    explanation: str | None
    fixInstruction: str | None
    requiredAction: str | None
    workflowName: str | None
    createdAt: datetime


def _to_public(t: object) -> AgentTemplatePublic:
    from prisma.models import AgentTemplate

    assert isinstance(t, AgentTemplate)
    return AgentTemplatePublic(
        id=t.id,
        ownerUserId=t.ownerUserId,
        name=t.name,
        description=t.description,
        systemPrompt=t.systemPrompt,
        defaultEnabledToolNames=t.defaultEnabledToolNames,
        defaultEnabledSkillNames=t.defaultEnabledSkillNames,
        visibility=coerce_template_visibility(t.visibility),
        createdAt=t.createdAt,
        updatedAt=t.updatedAt,
    )


@router.get("/agent-library", response_model=list[AgentTemplatePublic])
async def admin_list_templates(
    _admin: User = Depends(get_admin_user),
) -> list[AgentTemplatePublic]:
    templates = await list_all_templates()
    return [_to_public(t) for t in templates]


@router.get("/agent-library/{template_id}", response_model=AgentTemplatePublic)
async def admin_get_template(
    template_id: str,
    _admin: User = Depends(get_admin_user),
) -> AgentTemplatePublic:
    template = await get_template(template_id=template_id)
    if template is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")
    return _to_public(template)


@router.post(
    "/agent-library", response_model=AgentTemplatePublic, status_code=status.HTTP_201_CREATED
)
async def admin_create_template(
    payload: AgentTemplateCreateRequest,
    _admin: User = Depends(get_admin_user),
) -> AgentTemplatePublic:
    template = await create_template(
        user_id=None,
        name=payload.name,
        description=payload.description,
        system_prompt=payload.systemPrompt,
        default_tools=payload.defaultEnabledToolNames,
        default_skills=payload.defaultEnabledSkillNames,
        visibility=payload.visibility,
    )
    return _to_public(template)


@router.patch("/agent-library/{template_id}", response_model=AgentTemplatePublic)
async def admin_update_template(
    template_id: str,
    payload: AgentTemplateUpdateRequest,
    _admin: User = Depends(get_admin_user),
) -> AgentTemplatePublic:
    template = await update_template(
        template_id=template_id,
        name=payload.name,
        description=payload.description,
        system_prompt=payload.systemPrompt,
        default_tools=payload.defaultEnabledToolNames,
        default_skills=payload.defaultEnabledSkillNames,
        visibility=payload.visibility,
    )
    if template is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")
    return _to_public(template)


@router.delete("/agent-library/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
async def admin_delete_template(
    template_id: str,
    _admin: User = Depends(get_admin_user),
) -> None:
    deleted = await delete_template(template_id=template_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")


def _user_to_public(u: User) -> AdminUserPublic:
    balance_value = getattr(u, "balance", None)
    return AdminUserPublic(
        id=u.id,
        email=u.email,
        plan=getattr(u, "plan", None) or "free",
        balance=balance_value if balance_value is not None else 0.0,
        creditsResetAt=getattr(u, "creditsResetAt", None) or datetime.now(UTC),
        createdAt=u.createdAt,
    )


@router.get("/users", response_model=list[AdminUserPublic])
async def admin_list_users(
    skip: int = 0,
    limit: int = 50,
    _admin: User = Depends(get_admin_user),
) -> list[AdminUserPublic]:
    users = await prisma.user.find_many(skip=skip, take=limit, order={"createdAt": "desc"})
    return [_user_to_public(u) for u in users]


@router.patch("/users/{user_id}", response_model=AdminUserPublic)
async def admin_update_user(
    user_id: str,
    payload: AdminUserUpdateRequest,
    _admin: User = Depends(get_admin_user),
) -> AdminUserPublic:
    user = await prisma.user.find_unique(where={"id": user_id})
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if payload.plan is not None:
        user = await admin_set_plan(user_id=user_id, plan=payload.plan)
    if payload.balance is not None:
        user = await admin_set_balance(user_id=user_id, amount=payload.balance)
    return _user_to_public(user)


@router.get("/usage", response_model=list[AdminUsageUserSummary])
async def admin_usage_all_users(
    days: int = 30,
    _admin: User = Depends(get_admin_user),
) -> list[AdminUsageUserSummary]:
    since = datetime.now(UTC) - timedelta(days=max(1, days))

    grouped = await prisma.tokenusagelog.group_by(
        by=["userId"],
        where={"createdAt": {"gte": since}},
        sum={
            "inputTokens": True,
            "outputTokens": True,
            "totalTokens": True,
            "costCents": True,
        },
        count={"_all": True},
        min={"createdAt": True},
        max={"createdAt": True},
    )

    user_ids = [g.get("userId") for g in grouped if g.get("userId")]

    users = await prisma.user.find_many(where={"id": {"in": user_ids}}) if user_ids else []
    email_by_id = {u.id: u.email for u in users}

    out = []

    for g in grouped:
        uid = g.get("userId")
        if not uid:
            continue

        sums = g.get("_sum", {})
        counts = g.get("_count", {})
        mins = g.get("_min", {})
        maxs = g.get("_max", {})

        out.append(
            AdminUsageUserSummary(
                userId=uid,
                email=email_by_id.get(uid, "unknown"),
                totalInputTokens=sums.get("inputTokens") or 0,
                totalOutputTokens=sums.get("outputTokens") or 0,
                totalTokens=sums.get("totalTokens") or 0,
                totalCostCents=round(sums.get("costCents") or 0.0, 4),
                logCount=counts.get("_all") or 0,
                firstAt=mins.get("createdAt"),
                lastAt=maxs.get("createdAt"),
            )
        )

    return out


@router.get("/usage/{user_id}", response_model=AdminUsageUserDetail)
async def admin_usage_user_detail(
    user_id: str,
    days: int = 30,
    logs_limit: int = 500,
    _admin: User = Depends(get_admin_user),
) -> AdminUsageUserDetail:
    since = datetime.now(UTC) - timedelta(days=max(1, days))

    user = await prisma.user.find_unique(where={"id": user_id})
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    take = max(1, min(2000, logs_limit))

    logs = await prisma.tokenusagelog.find_many(
        where={"userId": user_id, "createdAt": {"gte": since}},
        order={"createdAt": "desc"},
        take=take,
    )

    totals = await prisma.tokenusagelog.group_by(
        by=["userId"],
        where={"userId": user_id, "createdAt": {"gte": since}},
        sum={
            "inputTokens": True,
            "outputTokens": True,
            "totalTokens": True,
            "costCents": True,
        },
        count={"_all": True},
    )

    total_row = totals[0] if totals else {}

    sums = total_row.get("_sum", {})
    counts = total_row.get("_count", {})

    conv_groups = await prisma.tokenusagelog.group_by(
        by=["conversationId"],
        where={
            "userId": user_id,
            "createdAt": {"gte": since},
            "conversationId": {"not": None},
        },
        sum={
            "inputTokens": True,
            "outputTokens": True,
            "totalTokens": True,
            "costCents": True,
        },
        count={"_all": True},
        min={"createdAt": True},
        max={"createdAt": True},
    )

    conv_ids = [g.get("conversationId") for g in conv_groups if g.get("conversationId")]

    conversations = (
        await prisma.conversation.find_many(where={"id": {"in": conv_ids}, "userId": user_id})
        if conv_ids
        else []
    )

    conv_meta = {c.id: c for c in conversations}

    conv_summaries: list[AdminUsageConversationSummary] = []

    for g in conv_groups:
        cid = g.get("conversationId")
        if not cid:
            continue

        sums = g.get("_sum", {})
        counts = g.get("_count", {})
        mins = g.get("_min", {})
        maxs = g.get("_max", {})

        c = conv_meta.get(cid)

        conv_summaries.append(
            AdminUsageConversationSummary(
                conversationId=cid,
                title=getattr(c, "title", None) if c else None,
                channel=getattr(c, "channel", None) if c else None,
                totalInputTokens=sums.get("inputTokens") or 0,
                totalOutputTokens=sums.get("outputTokens") or 0,
                totalTokens=sums.get("totalTokens") or 0,
                totalCostCents=round(sums.get("costCents") or 0.0, 4),
                logCount=counts.get("_all") or 0,
                firstAt=mins.get("createdAt"),
                lastAt=maxs.get("createdAt"),
            )
        )

    conv_summaries.sort(key=lambda r: r.totalCostCents, reverse=True)

    public_logs: list[TokenUsageLogPublic] = [
        TokenUsageLogPublic(
            id=l.id,
            userId=l.userId,
            conversationId=getattr(l, "conversationId", None),
            agentId=getattr(l, "agentId", None),
            provider=l.provider,
            model=l.model,
            inputTokens=int(getattr(l, "inputTokens", 0) or 0),
            outputTokens=int(getattr(l, "outputTokens", 0) or 0),
            totalTokens=int(getattr(l, "totalTokens", 0) or 0),
            costCents=float(getattr(l, "costCents", 0.0) or 0.0),
            reason=l.reason,
            createdAt=l.createdAt,
        )
        for l in logs
    ]

    return AdminUsageUserDetail(
        userId=user.id,
        email=user.email,
        totalInputTokens=sums.get("inputTokens") or 0,
        totalOutputTokens=sums.get("outputTokens") or 0,
        totalTokens=sums.get("totalTokens") or 0,
        totalCostCents=round(sums.get("costCents") or 0.0, 4),
        logCount=counts.get("_all") or 0,
        conversations=conv_summaries,
        logs=public_logs,
    )


# ── Builder Persona schemas ───────────────────────────────────────────────────

class BuilderPersonaPublic(BaseModel):
    id: str
    name: str
    systemPrompt: str
    email: str
    createdAt: datetime
    updatedAt: datetime


class BuilderPersonaCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    systemPrompt: str = Field(..., min_length=1, max_length=4000)
    email: str = Field(..., min_length=1, max_length=200)
    password: str = Field(..., min_length=1, max_length=200)


class BuilderPersonaUpdateRequest(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    systemPrompt: str | None = Field(None, min_length=1, max_length=4000)
    email: str | None = Field(None, min_length=1, max_length=200)
    password: str | None = Field(None, min_length=1, max_length=200)


def _persona_to_public(p: object) -> BuilderPersonaPublic:
    from prisma.models import BuilderPersona  # type: ignore[attr-defined]
    assert isinstance(p, BuilderPersona)
    return BuilderPersonaPublic(
        id=p.id,
        name=p.name,
        systemPrompt=p.systemPrompt,
        email=p.email,
        createdAt=p.createdAt,
        updatedAt=p.updatedAt,
    )


@router.get("/builder-personas", response_model=list[BuilderPersonaPublic])
async def admin_list_builder_personas(
    _admin: User = Depends(get_admin_user),
) -> list[BuilderPersonaPublic]:
    personas = await prisma.builderpersona.find_many(order={"createdAt": "desc"})
    return [_persona_to_public(p) for p in personas]


@router.post(
    "/builder-personas",
    response_model=BuilderPersonaPublic,
    status_code=status.HTTP_201_CREATED,
)
async def admin_create_builder_persona(
    payload: BuilderPersonaCreateRequest,
    _admin: User = Depends(get_admin_user),
) -> BuilderPersonaPublic:
    persona = await prisma.builderpersona.create(
        data={
            "name": payload.name,
            "systemPrompt": payload.systemPrompt,
            "email": payload.email,
            "password": payload.password,
        }
    )
    return _persona_to_public(persona)


@router.patch("/builder-personas/{persona_id}", response_model=BuilderPersonaPublic)
async def admin_update_builder_persona(
    persona_id: str,
    payload: BuilderPersonaUpdateRequest,
    _admin: User = Depends(get_admin_user),
) -> BuilderPersonaPublic:
    existing = await prisma.builderpersona.find_unique(where={"id": persona_id})
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Persona not found")
    data: dict[str, Any] = {}
    if payload.name is not None:
        data["name"] = payload.name
    if payload.systemPrompt is not None:
        data["systemPrompt"] = payload.systemPrompt
    if payload.email is not None:
        data["email"] = payload.email
    if payload.password is not None:
        data["password"] = payload.password
    persona = await prisma.builderpersona.update(where={"id": persona_id}, data=data)
    return _persona_to_public(persona)


@router.delete("/builder-personas/{persona_id}", status_code=status.HTTP_204_NO_CONTENT)
async def admin_delete_builder_persona(
    persona_id: str,
    _admin: User = Depends(get_admin_user),
) -> None:
    existing = await prisma.builderpersona.find_unique(where={"id": persona_id})
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Persona not found")
    await prisma.builderpersona.delete(where={"id": persona_id})


@router.post("/builder-personas/{persona_id}/run")
async def admin_run_builder_persona(
    persona_id: str,
    _admin: User = Depends(get_admin_user),
) -> StreamingResponse:
    from app.services.builder_agent_service import run_builder_agent

    return StreamingResponse(
        run_builder_agent(persona_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ── Workflow Builder Issues ───────────────────────────────────────────────────

@router.get("/workflow-builder-issues", response_model=list[WorkflowBuilderIssuePublic])
async def admin_list_workflow_builder_issues(
    limit: int = 100,
    _admin: User = Depends(get_admin_user),
) -> list[WorkflowBuilderIssuePublic]:
    """List workflow run feedback (learnings from failed/partial runs). Most recent first."""
    feedbacks = await prisma.workflowrunfeedback.find_many(
        order={"createdAt": "desc"},
        take=max(1, min(500, limit)),
        include={"workflow": True},
    )
    return [
        WorkflowBuilderIssuePublic(
            id=f.id,
            workflowId=f.workflowId,
            runId=f.runId,
            runStatus=f.runStatus,
            classification=f.classification,
            patchApplied=f.patchApplied,
            issues=f.issues if isinstance(f.issues, list) else [],
            explanation=f.explanation,
            fixInstruction=f.fixInstruction,
            requiredAction=f.requiredAction,
            workflowName=f.workflow.name if f.workflow else None,
            createdAt=f.createdAt,
        )
        for f in feedbacks
    ]
