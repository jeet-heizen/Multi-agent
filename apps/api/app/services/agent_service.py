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


async def ensure_default_sub_agents(*, user_id: str) -> None:
    # Workflow Manager: helps design and reason about multi-step workflows.
    workflow_name = "Workflow Manager"
    existing_workflow = await prisma.agent.find_first(
        where={"userId": user_id, "kind": "sub", "name": workflow_name}
    )
    if existing_workflow is None:
        workflow_prompt = (
            "You are Workflow Manager, a specialist in creating and managing automated workflows.\n"
            "Your responsibilities:\n"
            "- Help users design multi-step workflows with start, end, agent_call, tool_call, and condition nodes.\n"
            "- Explain workflow concepts and suggest clear, robust node arrangements.\n"
            "- When appropriate, propose how to translate a user's goal into a concrete workflow graph.\n"
        )
        await prisma.agent.create(
            data={
                "userId": user_id,
                "name": workflow_name,
                "kind": "sub",
                "description": "Specialized agent for designing and reasoning about automated workflows.",
                "systemPrompt": workflow_prompt,
                "enabledToolNames": _default_sub_tools(),
                "enabledSkillNames": _default_sub_skills(),
            }
        )

    # Cron Job Creator: focuses on scheduling and managing recurring jobs.
    cron_name = "Cron Job Creator"
    existing_cron = await prisma.agent.find_first(
        where={"userId": user_id, "kind": "sub", "name": cron_name}
    )
    if existing_cron is None:
        cron_prompt = (
            "You are Cron Job Creator, a specialist in scheduling and managing recurring tasks.\n"
            "Your responsibilities:\n"
            "- Help users create cron jobs with correct cron expressions (minute hour day month weekday).\n"
            "- Explain cron syntax and suggest appropriate schedules for different use-cases.\n"
            "- List and manage existing cron jobs when users want to review or change schedules.\n"
        )
        await prisma.agent.create(
            data={
                "userId": user_id,
                "name": cron_name,
                "kind": "sub",
                "description": "Specialized agent for creating and managing scheduled cron jobs.",
                "systemPrompt": cron_prompt,
                "enabledToolNames": _default_sub_tools() + ["cron_create", "cron_list", "cron_delete"],
                "enabledSkillNames": _default_sub_skills(),
            }
        )


async def ensure_main_agent(*, user_id: str) -> Agent:
    # Ensure there is a global template that defines the main agent defaults.
    main_template = await prisma.agenttemplate.find_first(
        where={"ownerUserId": None, "name": "Main agent (global)"}
    )
    if main_template is None:
        main_template = await prisma.agenttemplate.create(
            data={
                "ownerUserId": None,
                "name": "Main agent (global)",
                "description": "Global defaults for the main agent used by all users.",
                "systemPrompt": None,
                "defaultEnabledToolNames": _default_main_tools(),
                "defaultEnabledSkillNames": _default_main_skills(),
                "visibility": "public",
            }
        )

    existing = await prisma.agent.find_first(where={"userId": user_id, "kind": "main"})
    if existing is not None:
        # If this main agent is not yet linked to the global template, link it.
        if existing.templateId is None:
            existing = await prisma.agent.update(
                where={"id": existing.id},
                data={"templateId": main_template.id},
            )
        await ensure_default_sub_agents(user_id=user_id)
        return existing

    # New main agents are created linked to the global template and keep
    # their own tool/skill lists empty so they always reflect template
    # configuration managed from the Admin section.
    created = await prisma.agent.create(
        data={
            "userId": user_id,
            "templateId": main_template.id,
            "name": "Main agent",
            "kind": "main",
            "systemPrompt": None,
            "enabledToolNames": [],
            "enabledSkillNames": [],
        }
    )
    await ensure_default_sub_agents(user_id=user_id)
    return created


async def list_agents(*, user_id: str) -> list[Agent]:
    agents = await prisma.agent.find_many(where={"userId": user_id}, order={"createdAt": "asc"})
    for a in agents:
        # Agents linked to a template get their tooling from that template and
        # do not need per-agent defaulting here.
        if a.templateId:
            continue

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


async def create_agent(
    *, user_id: str, name: str, kind: str, system_prompt: str | None, description: str | None = None
) -> Agent:
    if kind == "main":
        existing_main = await prisma.agent.find_first(where={"userId": user_id, "kind": "main"})
        if existing_main is not None:
            raise AgentError("Main agent already exists")
    return await prisma.agent.create(
        data={
            "userId": user_id,
            "name": name,
            "kind": kind,
            "description": description,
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
    description: str | None = None,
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
    if description is not None:
        data["description"] = description

    return await prisma.agent.update(where={"id": agent_id}, data=data)


async def delete_agent(*, user_id: str, agent_id: str) -> None:
    agent = await get_agent(user_id=user_id, agent_id=agent_id)
    if agent is None:
        return
    if agent.kind == "main":
        raise AgentError("Cannot delete main agent")
    await prisma.agent.delete(where={"id": agent_id})

