from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from prisma import Json
from prisma.models import User

from app.api.deps import get_current_user
from app.db.client import prisma
from app.llm.langgraph.model import PROVIDER_MODELS
from app.schemas.agents import AgentCreateRequest, AgentPublic, AgentUpdateRequest, coerce_agent_kind
from app.prompts import load_effective_main_prompt
from app.services.agent_service import AgentError, create_agent, delete_agent, ensure_main_agent, list_agents, update_agent
from app.services.agent_tooling_service import get_agent_tooling

router = APIRouter()

_FAVORITES_KEY = "favoriteAgentIds"


class FavoritesPayload(BaseModel):
    agentIds: list[str]


@router.get("/providers", response_model=dict[str, list[str]])
async def get_providers(current_user: User = Depends(get_current_user)) -> dict[str, list[str]]:
    """Returns the map of supported providers to their available model names."""
    return PROVIDER_MODELS


@router.get("/favorites", response_model=list[str])
async def get_favorites(current_user: User = Depends(get_current_user)) -> list[str]:
    """Returns the list of agent IDs the current user has favorited."""
    record = await prisma.userconfig.find_unique(
        where={"userId_key": {"userId": current_user.id, "key": _FAVORITES_KEY}}
    )
    if record is None:
        return []
    value = record.valueJson
    if isinstance(value, list):
        return [str(v) for v in value]
    return []


@router.put("/favorites", response_model=list[str])
async def put_favorites(
    payload: FavoritesPayload,
    current_user: User = Depends(get_current_user),
) -> list[str]:
    """Replaces the current user's favorited agent IDs."""
    existing = await prisma.userconfig.find_unique(
        where={"userId_key": {"userId": current_user.id, "key": _FAVORITES_KEY}}
    )
    if existing is None:
        await prisma.userconfig.create(
            data={
                "userId": current_user.id,
                "key": _FAVORITES_KEY,
                "valueJson": Json(payload.agentIds),
            }
        )
    else:
        await prisma.userconfig.update(
            where={"id": existing.id},
            data={"valueJson": Json(payload.agentIds)},
        )
    return payload.agentIds


@router.get("", response_model=list[AgentPublic])
async def get_agents(current_user: User = Depends(get_current_user)) -> list[AgentPublic]:
    await ensure_main_agent(user_id=current_user.id)
    agents = await list_agents(user_id=current_user.id)

    # Batch-fetch all referenced templates in a single query instead of one
    # find_unique per agent (N+1). Most agents share a small set of templates.
    template_ids = list({a.templateId for a in agents if a.templateId})
    templates_by_id = {}
    if template_ids:
        templates = await prisma.agenttemplate.find_many(where={"id": {"in": template_ids}})
        templates_by_id = {t.id: t for t in templates}

    result: list[AgentPublic] = []
    for a in agents:
        # If the agent is linked to a template, surface the template's current
        # default tool/skill configuration so that the UI reflects admin changes.
        if a.templateId:
            template = templates_by_id.get(a.templateId)
            enabled_tools = template.defaultEnabledToolNames if template else a.enabledToolNames
            enabled_skills = template.defaultEnabledSkillNames if template else a.enabledSkillNames
        else:
            enabled_tools = a.enabledToolNames
            enabled_skills = a.enabledSkillNames

        # For main agents, always surface the effective prompt (user-specific .md if
        # it exists, otherwise the default main_agent.md) so the /teams page shows
        # the actual prompt being used at runtime rather than whatever old value is
        # stored in the DB.
        display_prompt = a.systemPrompt
        if a.kind == "main":
            display_prompt = load_effective_main_prompt(current_user.id)

        result.append(
            AgentPublic(
                id=a.id,
                templateId=a.templateId,
                name=a.name,
                kind=coerce_agent_kind(a.kind),
                systemPrompt=display_prompt,
                description=a.description,
                enabledToolNames=enabled_tools,
                enabledSkillNames=enabled_skills,
                provider=a.provider,
                model=a.model,
                createdAt=a.createdAt,
                updatedAt=a.updatedAt,
            )
        )
    return result


@router.post("", response_model=AgentPublic, status_code=status.HTTP_201_CREATED)
async def post_agent(
    payload: AgentCreateRequest,
    current_user: User = Depends(get_current_user),
) -> AgentPublic:
    try:
        agent = await create_agent(
            user_id=current_user.id,
            name=payload.name,
            kind=payload.kind,
            system_prompt=payload.systemPrompt,
            description=payload.description,
        )
    except AgentError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    return AgentPublic(
        id=agent.id,
        templateId=agent.templateId,
        name=agent.name,
        kind=coerce_agent_kind(agent.kind),
        systemPrompt=agent.systemPrompt,
        description=getattr(agent, "description", None),
        enabledToolNames=agent.enabledToolNames,
        enabledSkillNames=agent.enabledSkillNames,
        provider=getattr(agent, "provider", None),
        model=getattr(agent, "model", None),
        createdAt=agent.createdAt,
        updatedAt=agent.updatedAt,
    )


@router.patch("/{agent_id}", response_model=AgentPublic)
async def patch_agent(
    agent_id: str,
    payload: AgentUpdateRequest,
    current_user: User = Depends(get_current_user),
) -> AgentPublic:
    try:
        agent = await update_agent(
            user_id=current_user.id,
            agent_id=agent_id,
            name=payload.name,
            system_prompt=payload.systemPrompt,
            enabled_tool_names=payload.enabledToolNames,
            enabled_skill_names=payload.enabledSkillNames,
            description=payload.description,
            provider=payload.provider,
            model=payload.model,
            clear_model=payload.clearModel,
        )
    except AgentError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))

    return AgentPublic(
        id=agent.id,
        templateId=agent.templateId,
        name=agent.name,
        kind=coerce_agent_kind(agent.kind),
        systemPrompt=agent.systemPrompt,
        description=agent.description,
        enabledToolNames=agent.enabledToolNames,
        enabledSkillNames=agent.enabledSkillNames,
        provider=agent.provider,
        model=agent.model,
        createdAt=agent.createdAt,
        updatedAt=agent.updatedAt,
    )


@router.delete("/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_agent_endpoint(agent_id: str, current_user: User = Depends(get_current_user)) -> None:
    try:
        await delete_agent(user_id=current_user.id, agent_id=agent_id)
    except AgentError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
