from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from pydantic import BaseModel, Field

from app.services.skills.loader import load_skill_by_name
from app.services.skills.service import list_skills_for_user
from app.tools.registry import ToolRegistry
from app.tools.types import ToolContext


class SkillsListInput(BaseModel):
    pass


class SkillsEnableBundledInput(BaseModel):
    skill_name: str = Field(min_length=1, max_length=64, description="Name of the bundled skill to enable.")


@dataclass(frozen=True)
class SkillsEnableBundledTool:
    name: str = "skills_enable_bundled"
    description: str = (
        "Enable a bundled skill for the current user. "
        "Bundled skills are pre-installed (e.g. summarize, memory, project-context, create-sub-agent, agents, skills). "
        "Use this when a workflow plan requires a skill that is not yet enabled."
    )
    input_model: type[BaseModel] = SkillsEnableBundledInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        from app.services.skills.install import SkillInstallError, set_skill_enabled
        from app.services.skills.loader import discover_bundled_skill_dirs

        p = cast(SkillsEnableBundledInput, payload)
        bundled = discover_bundled_skill_dirs()
        skill_names = [d.name for d in bundled]
        if p.skill_name not in skill_names:
            return {
                "enabled": False,
                "error": f"Skill '{p.skill_name}' not found in bundled skills. Available: {skill_names}",
            }
        try:
            await set_skill_enabled(user_id=ctx.user_id, skill_name=p.skill_name, enabled=True)
        except SkillInstallError as exc:
            return {"enabled": False, "error": str(exc)}
        return {"enabled": True, "skill": p.skill_name}


class SkillsLoadInput(BaseModel):
    skillName: str = Field(min_length=1, max_length=64)


class SkillsReadResourceInput(BaseModel):
    skillName: str = Field(min_length=1, max_length=64)
    relativePath: str = Field(min_length=1, max_length=400)


class SkillsInvokeCommandInput(BaseModel):
    skillName: str = Field(min_length=1, max_length=64)
    commandName: str = Field(min_length=1, max_length=120)
    command: str = Field(min_length=0, max_length=2000)


@dataclass(frozen=True)
class SkillsListTool:
    name: str = "skills_list"
    description: str = "List skills available to the current user (bundled + installed)."
    input_model: type[BaseModel] = SkillsListInput

    async def run(self, ctx: ToolContext, _: BaseModel) -> dict[str, object]:
        skills = await list_skills_for_user(user_id=ctx.user_id)
        return {"skills": [s.model_dump() for s in skills]}


@dataclass(frozen=True)
class SkillsLoadTool:
    name: str = "skills_load"
    description: str = "Load the full SKILL.md instructions body for a skill."
    input_model: type[BaseModel] = SkillsLoadInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(SkillsLoadInput, payload)
        skill = await load_skill_by_name(user_id=ctx.user_id, skill_name=p.skillName)
        if skill is None:
            return {"error": "Skill not found"}
        return {"name": skill.name, "body": skill.body}


@dataclass(frozen=True)
class SkillsReadResourceTool:
    name: str = "skills_readResource"
    description: str = "Read a text resource file inside a skill folder."
    input_model: type[BaseModel] = SkillsReadResourceInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(SkillsReadResourceInput, payload)
        skill = await load_skill_by_name(user_id=ctx.user_id, skill_name=p.skillName)
        if skill is None:
            return {"error": "Skill not found"}

        rel = Path(p.relativePath)
        if rel.is_absolute() or ".." in rel.parts:
            return {"error": "Invalid path"}
        abs_path = (skill.dir_path / rel).resolve()
        if skill.dir_path.resolve() not in abs_path.parents and abs_path != skill.dir_path.resolve():
            return {"error": "Invalid path"}
        if not abs_path.exists() or not abs_path.is_file():
            return {"error": "Resource not found"}

        try:
            content = abs_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            return {"error": "Resource is not text"}
        return {"name": skill.name, "path": p.relativePath, "content": content}


@dataclass(frozen=True)
class SkillsInvokeCommandTool:
    registry: ToolRegistry
    name: str = "skills_invokeCommand"
    description: str = "Invoke a skill slash-command, optionally dispatching directly to a tool."
    input_model: type[BaseModel] = SkillsInvokeCommandInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(SkillsInvokeCommandInput, payload)

        skill = await load_skill_by_name(user_id=ctx.user_id, skill_name=p.skillName)
        if skill is None:
            return {"error": "Skill not found"}

        if skill.command_dispatch == "tool" and skill.command_tool:
            # Raw args forwarding: common OpenClaw pattern is to pass raw args to the tool.
            args_json = json.dumps({"argsRaw": p.command})
            result = await self.registry.invoke(name=skill.command_tool, ctx=ctx, arguments_json=args_json)
            return {"dispatchedTool": skill.command_tool, "result": result}

        return {"name": skill.name, "body": skill.body}

