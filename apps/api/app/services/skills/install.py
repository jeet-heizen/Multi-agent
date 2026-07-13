from __future__ import annotations

import shutil
import tempfile
import zipfile
from pathlib import Path

from prisma.models import SkillInstall

from app.db.client import prisma
from app.services.skills.loader import invalidate_user_skill_installs, user_skills_root_dir
from app.services.skills.parser import parse_skill_md
from app.services.skills.paths import BUNDLED_SKILLS_DIR


class SkillInstallError(Exception):
    pass


def _safe_extract_zip(*, zip_path: Path, extract_to: Path) -> None:
    with zipfile.ZipFile(zip_path) as zf:
        for member in zf.infolist():
            member_path = Path(member.filename)
            if member_path.is_absolute() or ".." in member_path.parts:
                raise SkillInstallError("Unsafe zip entry")
        zf.extractall(extract_to)


def _find_skill_root(*, extracted_root: Path) -> Path:
    skill_md_paths = list(extracted_root.rglob("SKILL.md"))
    if len(skill_md_paths) != 1:
        raise SkillInstallError("Zip must contain exactly one SKILL.md")
    return skill_md_paths[0].parent


async def install_skill_from_zip_bytes(*, user_id: str, zip_bytes: bytes) -> SkillInstall:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        zip_path = tmp_dir / "skill.zip"
        zip_path.write_bytes(zip_bytes)

        extract_dir = tmp_dir / "extract"
        extract_dir.mkdir(parents=True, exist_ok=True)
        _safe_extract_zip(zip_path=zip_path, extract_to=extract_dir)

        skill_root = _find_skill_root(extracted_root=extract_dir)
        frontmatter, _ = parse_skill_md(skill_root / "SKILL.md")
        name_obj = frontmatter.get("name")
        if not isinstance(name_obj, str) or not name_obj:
            raise SkillInstallError("Missing skill name")
        skill_name = name_obj

        dest_root = user_skills_root_dir(user_id=user_id)
        dest_root.mkdir(parents=True, exist_ok=True)
        dest_dir = dest_root / skill_name

        if dest_dir.exists():
            shutil.rmtree(dest_dir)
        shutil.copytree(skill_root, dest_dir)

    try:
        await prisma.skillinstall.upsert(
            where={"userId_name": {"userId": user_id, "name": skill_name}},
            data={
                "create": {"userId": user_id, "name": skill_name, "enabled": True, "location": str(dest_dir)},
                "update": {"enabled": True, "location": str(dest_dir)},
            },
        )
    except Exception as exc:
        raise SkillInstallError("Failed to register skill install") from exc

    invalidate_user_skill_installs(user_id)
    installed = await prisma.skillinstall.find_first(where={"userId": user_id, "name": skill_name})
    if installed is None:
        raise SkillInstallError("Skill install not found after upsert")
    return installed


async def set_skill_enabled(*, user_id: str, skill_name: str, enabled: bool) -> None:
    invalidate_user_skill_installs(user_id)
    inst = await prisma.skillinstall.find_first(where={"userId": user_id, "name": skill_name})
    if inst is None:
        bundled_dir = BUNDLED_SKILLS_DIR / skill_name
        if not bundled_dir.exists():
            raise SkillInstallError("Skill not installed")
        await prisma.skillinstall.create(
            data={"userId": user_id, "name": skill_name, "enabled": enabled, "location": str(bundled_dir)}
        )
        return

    await prisma.skillinstall.update(where={"id": inst.id}, data={"enabled": enabled})

