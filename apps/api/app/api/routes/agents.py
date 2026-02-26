from fastapi import APIRouter, Depends, HTTPException, status
from prisma.models import User

from app.api.deps import get_current_user
from app.schemas.agents import AgentCreateRequest, AgentPublic, AgentUpdateRequest, coerce_agent_kind
from app.services.agent_service import AgentError, create_agent, delete_agent, ensure_main_agent, list_agents, update_agent

router = APIRouter()


@router.get("", response_model=list[AgentPublic])
async def get_agents(current_user: User = Depends(get_current_user)) -> list[AgentPublic]:
    await ensure_main_agent(user_id=current_user.id)
    agents = await list_agents(user_id=current_user.id)
    return [
        AgentPublic(
            id=a.id,
            name=a.name,
            kind=coerce_agent_kind(a.kind),
            systemPrompt=a.systemPrompt,
            description=a.description,
            enabledToolNames=a.enabledToolNames,
            enabledSkillNames=a.enabledSkillNames,
            createdAt=a.createdAt,
            updatedAt=a.updatedAt,
        )
        for a in agents
    ]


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
        name=agent.name,
        kind=coerce_agent_kind(agent.kind),
        systemPrompt=agent.systemPrompt,
        enabledToolNames=agent.enabledToolNames,
        enabledSkillNames=agent.enabledSkillNames,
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
        )
    except AgentError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))

    return AgentPublic(
        id=agent.id,
        name=agent.name,
        kind=coerce_agent_kind(agent.kind),
        systemPrompt=agent.systemPrompt,
        description=agent.description,
        enabledToolNames=agent.enabledToolNames,
        enabledSkillNames=agent.enabledSkillNames,
        createdAt=agent.createdAt,
        updatedAt=agent.updatedAt,
    )


@router.delete("/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_agent_endpoint(agent_id: str, current_user: User = Depends(get_current_user)) -> None:
    try:
        await delete_agent(user_id=current_user.id, agent_id=agent_id)
    except AgentError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

