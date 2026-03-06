from fastapi import APIRouter, Depends, HTTPException, status
from prisma.models import User

from app.api.deps import get_current_user
from app.schemas.notifications import NotificationCountResponse, NotificationPublic
from app.services.notification_service import (
    count_unread,
    list_notifications,
    mark_all_read,
    mark_read,
)

router = APIRouter()


@router.get("", response_model=list[NotificationPublic])
async def get_notifications(
    unread_only: bool = False,
    limit: int = 50,
    current_user: User = Depends(get_current_user),
) -> list[NotificationPublic]:
    notifs = await list_notifications(
        current_user.id, limit=limit, unread_only=unread_only
    )
    return [
        NotificationPublic(
            id=n.id,
            type=n.type,
            title=n.title,
            body=n.body,
            read=n.read,
            linkUrl=n.linkUrl,
            meta=n.meta,
            createdAt=n.createdAt,
        )
        for n in notifs
    ]


@router.get("/count", response_model=NotificationCountResponse)
async def get_unread_count(
    current_user: User = Depends(get_current_user),
) -> NotificationCountResponse:
    c = await count_unread(current_user.id)
    return NotificationCountResponse(unread=c)


@router.patch("/{notification_id}/read", response_model=NotificationPublic)
async def mark_notification_read(
    notification_id: str,
    current_user: User = Depends(get_current_user),
) -> NotificationPublic:
    n = await mark_read(current_user.id, notification_id)
    if n is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found")
    return NotificationPublic(
        id=n.id,
        type=n.type,
        title=n.title,
        body=n.body,
        read=n.read,
        linkUrl=n.linkUrl,
        meta=n.meta,
        createdAt=n.createdAt,
    )


@router.post("/read-all", status_code=status.HTTP_204_NO_CONTENT)
async def mark_all_notifications_read(
    current_user: User = Depends(get_current_user),
) -> None:
    await mark_all_read(current_user.id)
