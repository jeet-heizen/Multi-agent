from fastapi import APIRouter, Depends, HTTPException, status
from prisma.models import User

from app.api.deps import get_current_user
from app.db.client import prisma
from app.schemas.bucket import NoteCreateRequest, NotePublic, NoteUpdateRequest

router = APIRouter()


@router.get("", response_model=list[NotePublic])
async def list_notes(
    current_user: User = Depends(get_current_user),
) -> list[NotePublic]:
    notes = await prisma.note.find_many(
        where={"userId": current_user.id}, order={"createdAt": "desc"}
    )
    return [
        NotePublic(
            id=n.id,
            title=n.title,
            content=n.content,
            createdAt=n.createdAt,
            updatedAt=n.updatedAt,
        )
        for n in notes
    ]


@router.post("", response_model=NotePublic, status_code=status.HTTP_201_CREATED)
async def create_note(
    payload: NoteCreateRequest,
    current_user: User = Depends(get_current_user),
) -> NotePublic:
    note = await prisma.note.create(
        data={
            "userId": current_user.id,
            "title": payload.title,
            "content": payload.content,
        }
    )
    return NotePublic(
        id=note.id,
        title=note.title,
        content=note.content,
        createdAt=note.createdAt,
        updatedAt=note.updatedAt,
    )


@router.patch("/{note_id}", response_model=NotePublic)
async def update_note(
    note_id: str,
    payload: NoteUpdateRequest,
    current_user: User = Depends(get_current_user),
) -> NotePublic:
    note = await prisma.note.find_unique(where={"id": note_id})
    if note is None or note.userId != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found")

    data: dict = {}
    if payload.title is not None:
        data["title"] = payload.title
    if payload.content is not None:
        data["content"] = payload.content

    updated = await prisma.note.update(where={"id": note_id}, data=data)
    return NotePublic(
        id=updated.id,
        title=updated.title,
        content=updated.content,
        createdAt=updated.createdAt,
        updatedAt=updated.updatedAt,
    )


@router.delete("/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_note(
    note_id: str,
    current_user: User = Depends(get_current_user),
) -> None:
    note = await prisma.note.find_unique(where={"id": note_id})
    if note is None or note.userId != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found")

    await prisma.note.delete(where={"id": note_id})
