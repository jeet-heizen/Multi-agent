from __future__ import annotations

import re
import time
from functools import lru_cache
from pathlib import Path

from prisma.models import SkillInstall

from app.db.client import prisma
from app.services.skills.parser import SkillParseError, parse_openclaw_metadata, parse_skill_md
from app.services.skills.paths import BUNDLED_SKILLS_DIR, USER_DATA_DIR
from app.services.skills.types import ParsedSkill

SKILL_NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class SkillDiscoveryError(Exception):
    pass


def _validate_skill_name(*, name: str, dir_path: Path) -> None:
    if not SKILL_NAME_RE.match(name):
        raise SkillDiscoveryError("Invalid skill name format")
    if dir_path.name != name:
        raise SkillDiscoveryError("Skill folder name must match frontmatter name")


def _parse_skill_from_dir(*, dir_path: Path, location: str, enabled: bool) -> ParsedSkill:
    skill_md_path = dir_path / "SKILL.md"
    if not skill_md_path.exists():
        raise SkillDiscoveryError("Missing SKILL.md")

    frontmatter, body = parse_skill_md(skill_md_path)

    name = frontmatter.get("name")
    description = frontmatter.get("description")
    if not isinstance(name, str) or not name:
        raise SkillDiscoveryError("Missing skill name")
    if not isinstance(description, str) or not description:
        raise SkillDiscoveryError("Missing skill description")

    _validate_skill_name(name=name, dir_path=dir_path)

    user_invocable = frontmatter.get("user-invocable", True)
    disable_model_invocation = frontmatter.get("disable-model-invocation", False)
    command_dispatch = frontmatter.get("command-dispatch")
    command_tool = frontmatter.get("command-tool")
    command_arg_mode = frontmatter.get("command-arg-mode")

    openclaw = parse_openclaw_metadata(frontmatter)

    return ParsedSkill(
        name=name,
        description=description,
        body=body,
        dir_path=dir_path,
        location=location,
        enabled=enabled,
        user_invocable=bool(user_invocable),
        disable_model_invocation=bool(disable_model_invocation),
        command_dispatch=command_dispatch if isinstance(command_dispatch, str) else None,
        command_tool=command_tool if isinstance(command_tool, str) else None,
        command_arg_mode=command_arg_mode if isinstance(command_arg_mode, str) else None,
        openclaw=openclaw,
    )


def discover_bundled_skill_dirs() -> list[Path]:
    if not BUNDLED_SKILLS_DIR.exists():
        return []
    return [p for p in BUNDLED_SKILLS_DIR.iterdir() if p.is_dir() and (p / "SKILL.md").exists()]


def user_skills_root_dir(*, user_id: str) -> Path:
    return USER_DATA_DIR / user_id / "skills"


# Short-lived cache of a user's skill installs. load_all_skills_for_user runs
# once per agent per chat turn (~10×) with the same user_id; this collapses those
# to one query. Tiny TTL for intra-turn dedup, and skill install/enable/disable
# calls invalidate_user_skill_installs() so changes take effect immediately.
_INSTALLS_TTL = 3.0
_installs_cache: dict[str, tuple[float, list[SkillInstall]]] = {}


def invalidate_user_skill_installs(user_id: str) -> None:
    _installs_cache.pop(user_id, None)


async def list_user_skill_installs(*, user_id: str) -> list[SkillInstall]:
    hit = _installs_cache.get(user_id)
    if hit is not None and (time.time() - hit[0]) < _INSTALLS_TTL:
        return hit[1]
    rows = await prisma.skillinstall.find_many(where={"userId": user_id}, order={"installedAt": "desc"})
    _installs_cache[user_id] = (time.time(), rows)
    return rows


@lru_cache(maxsize=1)
def _load_bundled_skills() -> tuple[ParsedSkill, ...]:
    """Parse all bundled skills from disk once per process.

    Bundled skills are static (they only change on deploy, which restarts the
    process and clears this cache). Previously every registry build re-scanned
    and re-parsed the entire bundled skills directory from disk — and because
    build_skill_proxy_tools called this once per enabled skill, it was
    effectively O(enabled × total) blocking file reads on the event loop.
    """
    result: list[ParsedSkill] = []
    for dir_path in discover_bundled_skill_dirs():
        try:
            result.append(_parse_skill_from_dir(dir_path=dir_path, location="bundled", enabled=True))
        except (SkillParseError, SkillDiscoveryError):
            continue
    return tuple(result)


async def load_all_skills_for_user(*, user_id: str) -> list[ParsedSkill]:
    by_name: dict[str, ParsedSkill] = {}

    for parsed in _load_bundled_skills():
        by_name[parsed.name] = parsed

    installs = await list_user_skill_installs(user_id=user_id)
    for inst in installs:
        dir_path = Path(inst.location)
        try:
            parsed = _parse_skill_from_dir(dir_path=dir_path, location="user", enabled=inst.enabled)
            by_name[parsed.name] = parsed
        except (SkillParseError, SkillDiscoveryError):
            continue

    return list(by_name.values())


async def load_skill_by_name(*, user_id: str, skill_name: str) -> ParsedSkill | None:
    for skill in await load_all_skills_for_user(user_id=user_id):
        if skill.name == skill_name:
            return skill
    return None

