from __future__ import annotations

from app.schemas.skills import SkillPublic
from app.services.skills.gating import check_skill_eligibility
from app.services.skills.loader import load_all_skills_for_user


async def list_skills_for_user(*, user_id: str) -> list[SkillPublic]:
    parsed = await load_all_skills_for_user(user_id=user_id)
    out: list[SkillPublic] = []
    for s in parsed:
        eligible, reasons = await check_skill_eligibility(user_id=user_id, skill=s)
        out.append(
            SkillPublic(
                name=s.name,
                description=s.description,
                location="bundled" if s.location == "bundled" else "user",
                enabled=s.enabled,
                eligible=eligible,
                ineligibilityReasons=reasons,
                userInvocable=s.user_invocable,
                disableModelInvocation=s.disable_model_invocation,
                commandDispatch=s.command_dispatch,
                commandTool=s.command_tool,
            )
        )
    return out

