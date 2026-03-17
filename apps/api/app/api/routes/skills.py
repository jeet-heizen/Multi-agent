from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from prisma.models import User

from app.api.deps import get_current_user
from app.schemas.skills import ScanResultPublic, SkillInstructionsResponse, SkillPublic, SkillResourceResponse
from app.services.skills.install import SkillInstallError, install_skill_from_zip_bytes, set_skill_enabled
from app.services.skills.scanner import scan_skill_zip
from app.services.skills.loader import load_skill_by_name
from app.services.skills.service import list_skills_for_user

router = APIRouter()


@router.get("", response_model=list[SkillPublic])
async def get_skills(current_user: User = Depends(get_current_user)) -> list[SkillPublic]:
    return await list_skills_for_user(user_id=current_user.id)


@router.post("/scan", response_model=ScanResultPublic)
async def scan_skill(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
) -> ScanResultPublic:
    zip_bytes = await file.read()
    result = await scan_skill_zip(zip_bytes)
    return ScanResultPublic(status=result.status, findings=result.findings, scanner=result.scanner)


@router.post("/install", response_model=SkillPublic, status_code=status.HTTP_201_CREATED)
async def install_skill(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
) -> SkillPublic:
    zip_bytes = await file.read()
    try:
        inst = await install_skill_from_zip_bytes(user_id=current_user.id, zip_bytes=zip_bytes)
    except SkillInstallError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    skills = await list_skills_for_user(user_id=current_user.id)
    for s in skills:
        if s.name == inst.name:
            return s
    raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Installed skill not found")


@router.post("/{skill_name}/enable", status_code=status.HTTP_204_NO_CONTENT)
async def enable_skill(skill_name: str, current_user: User = Depends(get_current_user)) -> None:
    try:
        await set_skill_enabled(user_id=current_user.id, skill_name=skill_name, enabled=True)
    except SkillInstallError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post("/{skill_name}/disable", status_code=status.HTTP_204_NO_CONTENT)
async def disable_skill(skill_name: str, current_user: User = Depends(get_current_user)) -> None:
    try:
        await set_skill_enabled(user_id=current_user.id, skill_name=skill_name, enabled=False)
    except SkillInstallError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.get("/{skill_name}/instructions", response_model=SkillInstructionsResponse)
async def get_skill_instructions(skill_name: str, current_user: User = Depends(get_current_user)) -> SkillInstructionsResponse:
    skill = await load_skill_by_name(user_id=current_user.id, skill_name=skill_name)
    if skill is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Skill not found")
    if not skill.enabled:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Skill disabled")
    return SkillInstructionsResponse(name=skill.name, body=skill.body)


@router.get("/{skill_name}/resource", response_model=SkillResourceResponse)
async def get_skill_resource(
    skill_name: str,
    path: str,
    current_user: User = Depends(get_current_user),
) -> SkillResourceResponse:
    skill = await load_skill_by_name(user_id=current_user.id, skill_name=skill_name)
    if skill is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Skill not found")

    rel = Path(path)
    if rel.is_absolute() or ".." in rel.parts:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid path")

    abs_path = (skill.dir_path / rel).resolve()
    if skill.dir_path.resolve() not in abs_path.parents and abs_path != skill.dir_path.resolve():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid path")
    if not abs_path.exists() or not abs_path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resource not found")

    try:
        content = abs_path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Resource is not text")

    return SkillResourceResponse(name=skill.name, path=path, content=content)

