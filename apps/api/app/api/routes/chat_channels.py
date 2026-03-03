from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from prisma.models import User

from app.api.deps import get_current_user
from app.schemas.chat_channels import (
    ChatChannelCreateRequest,
    ChatChannelPublic,
    ChatChannelUpdateRequest,
)
from app.services.chat_channel_service import (
    ChatChannelError,
    create_chat_channel,
    delete_chat_channel,
    list_chat_channels,
    update_chat_channel,
)

router = APIRouter()


def _to_public(model) -> ChatChannelPublic:
    webhook_token = getattr(model, "webhookToken", None)
    return ChatChannelPublic(
        id=model.id,
        kind=model.kind,
        displayName=model.displayName,
        isEnabled=model.isEnabled,
        createdAt=model.createdAt,
        updatedAt=model.updatedAt,
        webhookToken=webhook_token,
    )


@router.get("", response_model=list[ChatChannelPublic])
async def get_chat_channels(current_user: User = Depends(get_current_user)) -> list[ChatChannelPublic]:
    items = await list_chat_channels(user_id=current_user.id)
    return [_to_public(c) for c in items]


@router.post("", response_model=ChatChannelPublic, status_code=status.HTTP_201_CREATED)
async def create_chat_channel_endpoint(
    payload: ChatChannelCreateRequest,
    current_user: User = Depends(get_current_user),
) -> ChatChannelPublic:
    try:
        channel = await create_chat_channel(user_id=current_user.id, payload=payload)
    except ChatChannelError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return _to_public(channel)


@router.put("/{channel_id}", response_model=ChatChannelPublic)
async def update_chat_channel_endpoint(
    channel_id: str,
    payload: ChatChannelUpdateRequest,
    current_user: User = Depends(get_current_user),
) -> ChatChannelPublic:
    try:
        channel = await update_chat_channel(user_id=current_user.id, channel_id=channel_id, payload=payload)
    except ChatChannelError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    return _to_public(channel)


@router.delete("/{channel_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_chat_channel_endpoint(
    channel_id: str,
    current_user: User = Depends(get_current_user),
) -> None:
    try:
        await delete_chat_channel(user_id=current_user.id, channel_id=channel_id)
    except ChatChannelError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))

