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
    user_id: str | None,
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


async def list_all_templates() -> list[AgentTemplate]:
    return await prisma.agenttemplate.find_many(order={"updatedAt": "desc"})


async def get_template(*, template_id: str) -> AgentTemplate | None:
    return await prisma.agenttemplate.find_unique(where={"id": template_id})


async def update_template(
    *,
    template_id: str,
    name: str | None = None,
    description: str | None = None,
    system_prompt: str | None = None,
    default_tools: list[str] | None = None,
    default_skills: list[str] | None = None,
    visibility: str | None = None,
) -> AgentTemplate | None:
    template = await prisma.agenttemplate.find_unique(where={"id": template_id})
    if template is None:
        return None

    data: dict[str, object] = {}
    if name is not None:
        data["name"] = name
    if description is not None:
        data["description"] = description
    if system_prompt is not None:
        data["systemPrompt"] = system_prompt
    if default_tools is not None:
        data["defaultEnabledToolNames"] = default_tools
    if default_skills is not None:
        data["defaultEnabledSkillNames"] = default_skills
    if visibility is not None:
        data["visibility"] = visibility

    if not data:
        return template

    return await prisma.agenttemplate.update(where={"id": template_id}, data=data)


async def delete_template(*, template_id: str) -> bool:
    template = await prisma.agenttemplate.find_unique(where={"id": template_id})
    if template is None:
        return False
    await prisma.agenttemplate.delete(where={"id": template_id})
    return True


async def add_template_to_workspace(*, user_id: str, template_id: str) -> Agent:
    template = await prisma.agenttemplate.find_unique(where={"id": template_id})
    if template is None:
        raise AgentLibraryError("Template not found")

    if template.visibility != "public" and template.ownerUserId != user_id:
        raise AgentLibraryError("Template not accessible")

    # Agents created from a template track that template via templateId.
    # Their tool/skill lists are left empty so they always reflect the
    # current defaults configured on the template.
    agent = await prisma.agent.create(
        data={
            "userId": user_id,
            "templateId": template_id,
            "name": template.name,
            "kind": "sub",
            "systemPrompt": template.systemPrompt,
            "enabledToolNames": [],
            "enabledSkillNames": [],
        }
    )
    return agent

