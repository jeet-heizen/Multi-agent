from prisma.models import Agent

from app.db.client import prisma


class AgentError(Exception):
    pass


def _default_main_tools() -> list[str]:
    return [
        "agents_create",
        "agents_list",
        "agents_update",
        "skills_list",
        "skills_load",
        "skills_readResource",
        "skills_invokeCommand",
        "memory_add",
        "memory_search",
        "memory_delete",
        "secrets_has",
        "shell_exec",
    ]


def _default_main_skills() -> list[str]:
    return ["skills", "memory", "summarize", "project-context", "create-sub-agent"]


def _default_sub_tools() -> list[str]:
    return [
        "skills_list",
        "skills_load",
        "memory_search",
        "memory_add",
        "secrets_has",
        "shell_exec",
    ]


def _default_sub_skills() -> list[str]:
    return ["project-context", "summarize"]


async def ensure_main_agent(*, user_id: str) -> Agent:
    existing = await prisma.agent.find_first(where={"userId": user_id, "kind": "main"})
    if existing is not None:
        if len(existing.enabledToolNames) == 0 or len(existing.enabledSkillNames) == 0:
            return await prisma.agent.update(
                where={"id": existing.id},
                data={
                    "enabledToolNames": existing.enabledToolNames or _default_main_tools(),
                    "enabledSkillNames": existing.enabledSkillNames or _default_main_skills(),
                },
            )
        return existing

    return await prisma.agent.create(
        data={
            "userId": user_id,
            "name": "Main agent",
            "kind": "main",
            "systemPrompt": None,
            "enabledToolNames": _default_main_tools(),
            "enabledSkillNames": _default_main_skills(),
        }
    )


async def list_agents(*, user_id: str) -> list[Agent]:
    agents = await prisma.agent.find_many(where={"userId": user_id}, order={"createdAt": "asc"})
    for a in agents:
        if a.kind == "main":
            if not a.enabledToolNames:
                await prisma.agent.update(where={"id": a.id}, data={"enabledToolNames": _default_main_tools()})
            if not a.enabledSkillNames:
                await prisma.agent.update(where={"id": a.id}, data={"enabledSkillNames": _default_main_skills()})
        else:
            if not a.enabledToolNames:
                await prisma.agent.update(where={"id": a.id}, data={"enabledToolNames": _default_sub_tools()})
            if not a.enabledSkillNames:
                await prisma.agent.update(where={"id": a.id}, data={"enabledSkillNames": _default_sub_skills()})
    return await prisma.agent.find_many(where={"userId": user_id}, order={"createdAt": "asc"})


async def get_agent(*, user_id: str, agent_id: str) -> Agent | None:
    agent = await prisma.agent.find_unique(where={"id": agent_id})
    if agent is None or agent.userId != user_id:
        return None
    return agent


async def create_agent(*, user_id: str, name: str, kind: str, system_prompt: str | None) -> Agent:
    if kind == "main":
        existing_main = await prisma.agent.find_first(where={"userId": user_id, "kind": "main"})
        if existing_main is not None:
            raise AgentError("Main agent already exists")
    return await prisma.agent.create(
        data={
            "userId": user_id,
            "name": name,
            "kind": kind,
            "systemPrompt": system_prompt,
            "enabledToolNames": _default_main_tools() if kind == "main" else _default_sub_tools(),
            "enabledSkillNames": _default_main_skills() if kind == "main" else _default_sub_skills(),
        }
    )


async def update_agent(
    *,
    user_id: str,
    agent_id: str,
    name: str | None,
    system_prompt: str | None,
    enabled_tool_names: list[str] | None = None,
    enabled_skill_names: list[str] | None = None,
) -> Agent:
    agent = await get_agent(user_id=user_id, agent_id=agent_id)
    if agent is None:
        raise AgentError("Agent not found")

    data: dict[str, object] = {}
    if name is not None:
        data["name"] = name
    if system_prompt is not None:
        data["systemPrompt"] = system_prompt
    if enabled_tool_names is not None:
        data["enabledToolNames"] = enabled_tool_names
    if enabled_skill_names is not None:
        data["enabledSkillNames"] = enabled_skill_names

    return await prisma.agent.update(where={"id": agent_id}, data=data)


async def delete_agent(*, user_id: str, agent_id: str) -> None:
    agent = await get_agent(user_id=user_id, agent_id=agent_id)
    if agent is None:
        return
    if agent.kind == "main":
        raise AgentError("Cannot delete main agent")
    await prisma.agent.delete(where={"id": agent_id})

