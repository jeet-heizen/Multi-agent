from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from prisma.models import User

from app.api.deps import get_admin_user
from app.db.client import prisma
from app.schemas.agent_library import (
    AgentTemplateCreateRequest,
    AgentTemplatePublic,
    AgentTemplateUpdateRequest,
    coerce_template_visibility,
)
from app.schemas.user import AdminUserPublic, AdminUserUpdateRequest
from app.services.agent_library.service import (
    create_template,
    delete_template,
    get_template,
    list_all_templates,
    update_template,
)
from app.services.credit_service import admin_set_credits, admin_set_plan

router = APIRouter()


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
    return AdminUserPublic(
        id=u.id,
        email=u.email,
        plan=getattr(u, "plan", None) or "free",
        credits=getattr(u, "credits", None) if getattr(u, "credits", None) is not None else 100,
        creditsResetAt=getattr(u, "creditsResetAt", None) or datetime.now(timezone.utc),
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
    if payload.credits is not None:
        user = await admin_set_credits(user_id=user_id, credits=payload.credits)
    return _user_to_public(user)
