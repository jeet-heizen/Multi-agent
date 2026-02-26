from __future__ import annotations

import shutil
import sys

from app.services.config_service import is_config_truthy
from app.services.secrets_service import has_secret
from app.services.skills.types import ParsedSkill


async def check_skill_eligibility(*, user_id: str, skill: ParsedSkill) -> tuple[bool, list[str]]:
    reasons: list[str] = []
    openclaw = skill.openclaw

    if openclaw.get("always") is True:
        return True, []

    allowed_oses = openclaw.get("os")
    if isinstance(allowed_oses, list) and allowed_oses:
        platform = sys.platform
        if platform not in allowed_oses:
            reasons.append(f"os:{platform} not in {allowed_oses}")

    requires = openclaw.get("requires") or {}

    bins = requires.get("bins")
    if isinstance(bins, list):
        for b in bins:
            if not shutil.which(b):
                reasons.append(f"missing-bin:{b}")

    any_bins = requires.get("anyBins")
    if isinstance(any_bins, list) and any_bins:
        if not any(shutil.which(b) for b in any_bins):
            reasons.append(f"missing-any-bin:{','.join(any_bins)}")

    envs = requires.get("env")
    if isinstance(envs, list):
        for env_key in envs:
            if not await has_secret(user_id=user_id, key=env_key):
                reasons.append(f"missing-env:{env_key}")

    configs = requires.get("config")
    if isinstance(configs, list):
        for cfg_key in configs:
            if not await is_config_truthy(user_id=user_id, key=cfg_key):
                reasons.append(f"missing-config:{cfg_key}")

    return len(reasons) == 0, reasons

