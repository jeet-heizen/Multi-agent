from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from prisma.models import User

from app.api.deps import get_current_user
from app.db.client import prisma
from app.schemas.agent_library import (
    AgentTemplateCreateRequest,
    AgentTemplatePublic,
    coerce_template_visibility,
)
from app.schemas.library_metrics import LibraryAddMetricItem, LibraryAddMetricsResponse
from app.services.agent_library.service import (
    AgentLibraryError,
    add_template_to_workspace,
    create_template,
    list_templates_for_user,
)
from app.services.usage_event_service import log_usage_event_best_effort

router = APIRouter()


@router.get("", response_model=list[AgentTemplatePublic])
async def get_agent_library(
    current_user: User = Depends(get_current_user),
) -> list[AgentTemplatePublic]:
    templates = await list_templates_for_user(user_id=current_user.id)
    return [
        AgentTemplatePublic(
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
        for t in templates
    ]


@router.post("", response_model=AgentTemplatePublic, status_code=status.HTTP_201_CREATED)
async def post_agent_template(
    payload: AgentTemplateCreateRequest,
    current_user: User = Depends(get_current_user),
) -> AgentTemplatePublic:
    template = await create_template(
        user_id=current_user.id,
        name=payload.name,
        description=payload.description,
        system_prompt=payload.systemPrompt,
        default_tools=payload.defaultEnabledToolNames,
        default_skills=payload.defaultEnabledSkillNames,
        visibility=payload.visibility,
    )
    return AgentTemplatePublic(
        id=template.id,
        ownerUserId=template.ownerUserId,
        name=template.name,
        description=template.description,
        systemPrompt=template.systemPrompt,
        defaultEnabledToolNames=template.defaultEnabledToolNames,
        defaultEnabledSkillNames=template.defaultEnabledSkillNames,
        visibility=coerce_template_visibility(template.visibility),
        createdAt=template.createdAt,
        updatedAt=template.updatedAt,
    )


@router.post("/{template_id}/add", status_code=status.HTTP_201_CREATED)
async def add_template(
    template_id: str,
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    try:
        agent = await add_template_to_workspace(user_id=current_user.id, template_id=template_id)
    except AgentLibraryError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    await log_usage_event_best_effort(
        user_id=current_user.id,
        kind="library_add",
        target_type="agentTemplate",
        target_id=template_id,
        name=None,
        conversation_id=None,
        agent_id=None,
        status="ok",
        meta=None,
    )
    return {"agentId": agent.id}


@router.get("/metrics/adds", response_model=LibraryAddMetricsResponse)
async def get_agent_library_add_metrics(
    days: int | None = None,
    _current_user: User = Depends(get_current_user),
) -> LibraryAddMetricsResponse:
    where: dict[str, object] = {
        "kind": "library_add",
        "targetType": "agentTemplate",
        "status": "ok",
        "targetId": {"not": None},
    }
    if days is not None:
        since = datetime.now(UTC) - timedelta(days=int(days))
        where["createdAt"] = {"gte": since}

    grouped = await prisma.usageevent.group_by(
        by=["targetId"],
        where=where,
        count={"_all": True},
    )

    items: list[LibraryAddMetricItem] = []
    for g in grouped:
        template_id = g.get("targetId")
        if not template_id:
            continue
        counts = g.get("_count", {})
        items.append(
            LibraryAddMetricItem(
                templateId=str(template_id),
                addCount=int(counts.get("_all") or 0),
            )
        )

    items.sort(key=lambda i: i.addCount, reverse=True)
    return LibraryAddMetricsResponse(items=items)
