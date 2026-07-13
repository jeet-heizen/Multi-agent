from __future__ import annotations

import json
from dataclasses import dataclass

from pydantic import BaseModel, Field

from app.services.skills.gating import check_skill_eligibility
from app.services.skills.loader import load_all_skills_for_user, load_skill_by_name
from app.tools.registry import ToolRegistry
from app.tools.types import ToolContext


class SkillProxyInput(BaseModel):
    argsRaw: str | None = Field(default=None, max_length=4000)


@dataclass(frozen=True)
class SkillProxyTool:
    name: str
    description: str
    input_model: type[BaseModel] = SkillProxyInput
    skill_name: str = ""
    registry: ToolRegistry | None = None

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        args = payload.model_dump()
        args_raw_obj = args.get("argsRaw")
        args_raw = args_raw_obj if isinstance(args_raw_obj, str) else ""

        skill = await load_skill_by_name(user_id=ctx.user_id, skill_name=self.skill_name)
        if skill is None:
            return {"error": "Skill not found"}
        if not skill.enabled:
            return {"error": "Skill disabled"}

        eligible, reasons = await check_skill_eligibility(user_id=ctx.user_id, skill=skill)
        if not eligible:
            return {"error": "Skill ineligible", "reasons": reasons}

        if skill.command_dispatch == "tool" and skill.command_tool and self.registry is not None:
            result = await self.registry.invoke(
                name=skill.command_tool,
                ctx=ctx,
                arguments_json=json.dumps({"argsRaw": args_raw}),
            )
            return {"dispatchedTool": skill.command_tool, "result": result}

        return {"skill": skill.name, "instructions": skill.body}


async def build_skill_proxy_tools(
    *,
    user_id: str,
    enabled_skill_names: set[str],
    ctx: ToolContext,
    base_registry: ToolRegistry,
) -> list[SkillProxyTool]:
    # Load the full skill set once and index by name, rather than calling
    # load_skill_by_name per enabled skill (which re-scanned every skill from
    # disk each time — O(enabled × total) blocking reads).
    skills_by_name = {s.name: s for s in await load_all_skills_for_user(user_id=user_id)}
    tools: list[SkillProxyTool] = []
    for skill_name in sorted(enabled_skill_names):
        skill = skills_by_name.get(skill_name)
        if skill is None:
            continue
        if not skill.enabled:
            continue

        tools.append(
            SkillProxyTool(
                name=f"skill_{skill.name}",
                description=skill.description,
                skill_name=skill.name,
                registry=base_registry,
            )
        )
    return tools

