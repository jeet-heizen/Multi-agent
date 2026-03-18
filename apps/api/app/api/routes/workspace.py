from __future__ import annotations

import mimetypes
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse, PlainTextResponse
from prisma.models import User
from pydantic import BaseModel

from app.api.deps import get_current_user, get_current_user_optional
from app.core.security import AccessTokenError, verify_access_token
from app.services.sandbox_service import WORKSPACE_ROOT
from app.services.user_service import get_user_by_id

router = APIRouter()

MAX_PREVIEW_BYTES = 1024 * 1024  # 1 MB


def _user_workspace_dir(user_id: str) -> Path:
    safe_id = user_id.replace("/", "_").replace("\\", "_")
    d = WORKSPACE_ROOT / safe_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def _resolve_safe_path(user_id: str, rel_path: str) -> Path | None:
    """Resolve a user-supplied relative path safely. Returns None on traversal attempt."""
    if not rel_path or rel_path.strip() != rel_path:
        return None
    p = Path(rel_path)
    if p.is_absolute() or ".." in p.parts:
        return None
    resolved = (_user_workspace_dir(user_id) / p).resolve()
    try:
        resolved.relative_to(_user_workspace_dir(user_id).resolve())
    except ValueError:
        return None
    return resolved


class WorkspaceFile(BaseModel):
    path: str       # relative to workspace root
    size: int
    modified: str   # ISO 8601
    isDir: bool


class FileListResponse(BaseModel):
    files: list[WorkspaceFile]


@router.get("/files", response_model=FileListResponse)
async def list_files(
    current_user: User = Depends(get_current_user),
) -> FileListResponse:
    root = _user_workspace_dir(current_user.id).resolve()
    items: list[WorkspaceFile] = []

    for entry in sorted(root.rglob("*"), key=lambda p: (not p.is_dir(), str(p))):
        try:
            stat = entry.stat()
        except OSError:
            continue
        rel = entry.relative_to(root)
        items.append(
            WorkspaceFile(
                path=str(rel) + ("/" if entry.is_dir() else ""),
                size=stat.st_size if entry.is_file() else 0,
                modified=__import__("datetime").datetime.fromtimestamp(
                    stat.st_mtime, tz=__import__("datetime").timezone.utc
                ).isoformat(),
                isDir=entry.is_dir(),
            )
        )
    return FileListResponse(files=items)


@router.get("/files/content")
async def get_file_content(
    path: str = Query(..., description="Relative path to file"),
    current_user: User = Depends(get_current_user),
) -> PlainTextResponse:
    resolved = _resolve_safe_path(current_user.id, path)
    if resolved is None or not resolved.exists() or resolved.is_dir():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")

    size = resolved.stat().st_size
    if size > MAX_PREVIEW_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File is too large to preview ({size // 1024} KB). Download it instead.",
        )

    content = resolved.read_text(errors="replace")
    mime, _ = mimetypes.guess_type(str(resolved))
    return PlainTextResponse(content, media_type=mime or "text/plain")


@router.get("/files/download")
async def download_file(
    path: str = Query(..., description="Relative path to file"),
    token: str | None = Query(default=None),
    current_user: User | None = Depends(get_current_user_optional),
) -> FileResponse:
    user = current_user
    if user is None and token:
        try:
            uid = verify_access_token(token)
            user = await get_user_by_id(user_id=uid)
        except AccessTokenError:
            pass
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    resolved = _resolve_safe_path(user.id, path)
    if resolved is None or not resolved.exists() or resolved.is_dir():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")
    mime, _ = mimetypes.guess_type(str(resolved))
    return FileResponse(
        resolved,
        media_type=mime or "application/octet-stream",
        filename=resolved.name,
    )


@router.delete("/files", status_code=status.HTTP_204_NO_CONTENT)
async def delete_file(
    path: str = Query(..., description="Relative path to file or directory"),
    current_user: User = Depends(get_current_user),
) -> None:
    resolved = _resolve_safe_path(current_user.id, path.rstrip("/"))
    if resolved is None or not resolved.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")
    if resolved.is_dir():
        import shutil
        shutil.rmtree(resolved)
    else:
        resolved.unlink()


@router.post("/files/upload", status_code=status.HTTP_201_CREATED)
async def upload_file(
    file: UploadFile = File(...),
    target_path: str | None = Query(default=None, description="Target subdirectory (optional)"),
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    root = _user_workspace_dir(current_user.id)
    if target_path:
        dest_dir = _resolve_safe_path(current_user.id, target_path.rstrip("/"))
        if dest_dir is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid target path")
        dest_dir.mkdir(parents=True, exist_ok=True)
    else:
        dest_dir = root

    filename = Path(file.filename or "upload").name
    dest = dest_dir / filename
    data = await file.read()
    dest.write_bytes(data)

    rel = dest.relative_to(root)
    return {"path": str(rel), "size": len(data)}
