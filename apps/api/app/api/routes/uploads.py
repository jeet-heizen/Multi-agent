from __future__ import annotations

import mimetypes
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from prisma.models import User
from pydantic import BaseModel

from app.api.deps import get_current_user, get_current_user_optional
from app.core.security import AccessTokenError, verify_access_token
from app.services.user_service import get_user_by_id

router = APIRouter()

UPLOADS_ROOT = Path("data/uploads")

ALLOWED_IMAGE_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp"}
ALLOWED_TEXT_TYPES = {
    "text/plain", "text/csv", "text/markdown", "text/xml", "text/html",
    "application/json", "application/xml", "application/x-yaml",
}
ALLOWED_DOC_TYPES = {"application/pdf"}
ALLOWED_TYPES = ALLOWED_IMAGE_TYPES | ALLOWED_TEXT_TYPES | ALLOWED_DOC_TYPES

MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB


class UploadResult(BaseModel):
    id: str
    filename: str
    mimeType: str
    size: int


def _user_upload_dir(user_id: str) -> Path:
    d = UPLOADS_ROOT / user_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def _resolve_mime(file: UploadFile) -> str:
    if file.content_type and file.content_type != "application/octet-stream":
        return file.content_type
    guessed, _ = mimetypes.guess_type(file.filename or "")
    return guessed or "application/octet-stream"


@router.post("", response_model=UploadResult, status_code=status.HTTP_201_CREATED)
async def upload_file(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
) -> UploadResult:
    mime = _resolve_mime(file)
    if mime not in ALLOWED_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File type '{mime}' is not supported. Allowed: images, text files, PDFs.",
        )

    data = await file.read()
    if len(data) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds {MAX_FILE_SIZE // (1024 * 1024)}MB limit.",
        )

    ext = Path(file.filename or "file").suffix or _ext_from_mime(mime)
    file_id = uuid.uuid4().hex
    dest = _user_upload_dir(current_user.id) / f"{file_id}{ext}"
    dest.write_bytes(data)

    return UploadResult(
        id=file_id,
        filename=file.filename or f"file{ext}",
        mimeType=mime,
        size=len(data),
    )


async def _resolve_user_from_token_param(token: str | None) -> User | None:
    """Resolve a user from a query-string token (used by img src tags that can't set headers)."""
    if not token:
        return None
    try:
        user_id = verify_access_token(token)
    except AccessTokenError:
        return None
    return await get_user_by_id(user_id=user_id)


@router.get("/{upload_id}")
async def get_upload(
    upload_id: str,
    token: str | None = Query(default=None),
    current_user: User | None = Depends(get_current_user_optional),
) -> FileResponse:
    user = current_user if current_user else await _resolve_user_from_token_param(token)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")

    user_dir = UPLOADS_ROOT / user.id
    if not user_dir.is_dir():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")

    matches = list(user_dir.glob(f"{upload_id}.*"))
    if not matches:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")

    return FileResponse(matches[0], media_type=_resolve_mime_from_path(matches[0]))


def _ext_from_mime(mime: str) -> str:
    mapping = {
        "image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif",
        "image/webp": ".webp", "application/pdf": ".pdf",
        "text/plain": ".txt", "text/csv": ".csv", "text/markdown": ".md",
        "application/json": ".json", "application/xml": ".xml",
        "application/x-yaml": ".yaml", "text/xml": ".xml", "text/html": ".html",
    }
    return mapping.get(mime, "")


def _resolve_mime_from_path(path: Path) -> str:
    guessed, _ = mimetypes.guess_type(str(path))
    return guessed or "application/octet-stream"


def get_upload_path(user_id: str, upload_id: str) -> Path | None:
    """Resolve an upload ID to its file path on disk. Returns None if not found."""
    user_dir = UPLOADS_ROOT / user_id
    if not user_dir.is_dir():
        return None
    matches = list(user_dir.glob(f"{upload_id}.*"))
    return matches[0] if matches else None


def delete_upload_file(user_id: str, upload_id: str) -> None:
    """Delete an uploaded file from disk."""
    path = get_upload_path(user_id, upload_id)
    if path and path.is_file():
        path.unlink(missing_ok=True)
