from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from prisma.models import User

from app.api.deps import get_current_user
from app.db.client import prisma
from app.schemas.user_db import (
    CollectionCreateRequest,
    CollectionPublic,
    CollectionUpdateRequest,
    RecordCreateRequest,
    RecordPublic,
    RecordUpdateRequest,
)

router = APIRouter()


# ── Helpers ─────────────────────────────────────────────────────────────────

async def _get_collection_or_404(collection_id: str, user_id: str):
    col = await prisma.userdbcollection.find_unique(
        where={"userId_collectionId": {"userId": user_id, "collectionId": collection_id}}
    )
    if col is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Collection not found")
    return col


async def _collection_to_public(col) -> CollectionPublic:
    count = await prisma.userdbrecord.count(
        where={"userId": col.userId, "collectionId": col.collectionId}
    )
    return CollectionPublic(
        id=col.id,
        collectionId=col.collectionId,
        name=col.name,
        sourceType=col.sourceType,
        sourceId=col.sourceId,
        schema=col.schemaJson or {},
        recordCount=count,
        createdAt=col.createdAt,
        updatedAt=col.updatedAt,
    )


# ── Collection endpoints ─────────────────────────────────────────────────────

@router.get("/collections", response_model=list[CollectionPublic])
async def list_collections(
    current_user: User = Depends(get_current_user),
) -> list[CollectionPublic]:
    cols = await prisma.userdbcollection.find_many(
        where={"userId": current_user.id},
        order={"createdAt": "desc"},
    )
    result = []
    for col in cols:
        result.append(await _collection_to_public(col))
    return result


@router.post("/collections", response_model=CollectionPublic, status_code=status.HTTP_201_CREATED)
async def create_collection(
    payload: CollectionCreateRequest,
    current_user: User = Depends(get_current_user),
) -> CollectionPublic:
    existing = await prisma.userdbcollection.find_unique(
        where={"userId_collectionId": {"userId": current_user.id, "collectionId": payload.collectionId}}
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Collection '{payload.collectionId}' already exists",
        )

    data: dict = {
        "userId": current_user.id,
        "collectionId": payload.collectionId,
        "name": payload.name,
        "sourceType": payload.sourceType,
        "schemaJson": payload.schema_,
    }
    if payload.sourceId is not None:
        data["sourceId"] = payload.sourceId

    col = await prisma.userdbcollection.create(data=data)
    return await _collection_to_public(col)


@router.get("/collections/{collection_id}", response_model=CollectionPublic)
async def get_collection(
    collection_id: str,
    current_user: User = Depends(get_current_user),
) -> CollectionPublic:
    col = await _get_collection_or_404(collection_id, current_user.id)
    return await _collection_to_public(col)


@router.patch("/collections/{collection_id}", response_model=CollectionPublic)
async def update_collection(
    collection_id: str,
    payload: CollectionUpdateRequest,
    current_user: User = Depends(get_current_user),
) -> CollectionPublic:
    col = await _get_collection_or_404(collection_id, current_user.id)

    update_data: dict = {}
    if payload.name is not None:
        update_data["name"] = payload.name
    if payload.schema_ is not None:
        update_data["schemaJson"] = payload.schema_

    if update_data:
        col = await prisma.userdbcollection.update(
            where={"id": col.id},
            data=update_data,
        )
    return await _collection_to_public(col)


@router.delete("/collections/{collection_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_collection(
    collection_id: str,
    current_user: User = Depends(get_current_user),
) -> None:
    col = await _get_collection_or_404(collection_id, current_user.id)
    # Records cascade via Prisma relation (onDelete: Cascade)
    await prisma.userdbcollection.delete(where={"id": col.id})


# ── Record endpoints ─────────────────────────────────────────────────────────

@router.get("/collections/{collection_id}/records", response_model=list[RecordPublic])
async def list_records(
    collection_id: str,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    current_user: User = Depends(get_current_user),
) -> list[RecordPublic]:
    await _get_collection_or_404(collection_id, current_user.id)

    records = await prisma.userdbrecord.find_many(
        where={"userId": current_user.id, "collectionId": collection_id},
        order={"createdAt": "asc"},
        skip=skip,
        take=limit,
    )
    return [
        RecordPublic(
            id=r.id,
            collectionId=r.collectionId,
            data=r.data,
            createdAt=r.createdAt,
            updatedAt=r.updatedAt,
        )
        for r in records
    ]


@router.post(
    "/collections/{collection_id}/records",
    response_model=RecordPublic,
    status_code=status.HTTP_201_CREATED,
)
async def create_record(
    collection_id: str,
    payload: RecordCreateRequest,
    current_user: User = Depends(get_current_user),
) -> RecordPublic:
    await _get_collection_or_404(collection_id, current_user.id)

    record = await prisma.userdbrecord.create(
        data={
            "userId": current_user.id,
            "collectionId": collection_id,
            "data": payload.data,
        }
    )
    return RecordPublic(
        id=record.id,
        collectionId=record.collectionId,
        data=record.data,
        createdAt=record.createdAt,
        updatedAt=record.updatedAt,
    )


@router.patch(
    "/collections/{collection_id}/records/{record_id}",
    response_model=RecordPublic,
)
async def update_record(
    collection_id: str,
    record_id: str,
    payload: RecordUpdateRequest,
    current_user: User = Depends(get_current_user),
) -> RecordPublic:
    await _get_collection_or_404(collection_id, current_user.id)

    record = await prisma.userdbrecord.find_unique(where={"id": record_id})
    if record is None or record.userId != current_user.id or record.collectionId != collection_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Record not found")

    updated = await prisma.userdbrecord.update(
        where={"id": record_id},
        data={"data": payload.data},
    )
    return RecordPublic(
        id=updated.id,
        collectionId=updated.collectionId,
        data=updated.data,
        createdAt=updated.createdAt,
        updatedAt=updated.updatedAt,
    )


@router.delete(
    "/collections/{collection_id}/records/{record_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_record(
    collection_id: str,
    record_id: str,
    current_user: User = Depends(get_current_user),
) -> None:
    await _get_collection_or_404(collection_id, current_user.id)

    record = await prisma.userdbrecord.find_unique(where={"id": record_id})
    if record is None or record.userId != current_user.id or record.collectionId != collection_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Record not found")

    await prisma.userdbrecord.delete(where={"id": record_id})
