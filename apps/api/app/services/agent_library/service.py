from __future__ import annotations

from prisma.models import Agent, AgentTemplate

from app.db.client import prisma
from app.services.agent_library.starter_templates import STARTER_TEMPLATES


class AgentLibraryError(Exception):
    pass


async def ensure_starter_templates() -> None:
    existing = await prisma.agenttemplate.find_many(where={"ownerUserId": None})
    existing_names = {t.name for t in existing}

    for t in STARTER_TEMPLATES:
        if t.name in existing_names:
            continue
        await prisma.agenttemplate.create(
            data={
                "ownerUserId": None,
                "name": t.name,
                "description": t.description,
                "systemPrompt": t.system_prompt,
                "defaultEnabledToolNames": t.default_tools,
                "defaultEnabledSkillNames": t.default_skills,
                "visibility": "public",
            }
        )


async def list_templates_for_user(*, user_id: str) -> list[AgentTemplate]:
    return await prisma.agenttemplate.find_many(
        where={"OR": [{"visibility": "public"}, {"ownerUserId": user_id}]},
        order={"updatedAt": "desc"},
    )


async def create_template(
    *,
    user_id: str,
    name: str,
    description: str,
    system_prompt: str | None,
    default_tools: list[str],
    default_skills: list[str],
    visibility: str,
) -> AgentTemplate:
    return await prisma.agenttemplate.create(
        data={
            "ownerUserId": user_id,
            "name": name,
            "description": description,
            "systemPrompt": system_prompt,
            "defaultEnabledToolNames": default_tools,
            "defaultEnabledSkillNames": default_skills,
            "visibility": visibility,
        }
    )


async def add_template_to_workspace(*, user_id: str, template_id: str) -> Agent:
    template = await prisma.agenttemplate.find_unique(where={"id": template_id})
    if template is None:
        raise AgentLibraryError("Template not found")

    if template.visibility != "public" and template.ownerUserId != user_id:
        raise AgentLibraryError("Template not accessible")

    agent = await prisma.agent.create(
        data={
            "userId": user_id,
            "name": template.name,
            "kind": "sub",
            "systemPrompt": template.systemPrompt,
            "enabledToolNames": template.defaultEnabledToolNames,
            "enabledSkillNames": template.defaultEnabledSkillNames,
        }
    )
    return agent

