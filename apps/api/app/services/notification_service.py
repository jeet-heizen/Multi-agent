from __future__ import annotations

import logging

from app.db.client import prisma

logger = logging.getLogger(__name__)


async def create_notification(
    *,
    user_id: str,
    type: str,
    title: str,
    body: str | None = None,
    link_url: str | None = None,
    meta: dict | None = None,
) -> object:
    return await prisma.notification.create(
        data={
            "userId": user_id,
            "type": type,
            "title": title,
            "body": body,
            "linkUrl": link_url,
            "meta": meta if meta else None,  # type: ignore[arg-type]
        }
    )


async def list_notifications(
    user_id: str,
    *,
    limit: int = 50,
    unread_only: bool = False,
) -> list:
    where: dict = {"userId": user_id}
    if unread_only:
        where["read"] = False
    return await prisma.notification.find_many(
        where=where,  # type: ignore[arg-type]
        order={"createdAt": "desc"},
        take=limit,
    )


async def count_unread(user_id: str) -> int:
    return await prisma.notification.count(
        where={"userId": user_id, "read": False},  # type: ignore[arg-type]
    )


async def mark_read(user_id: str, notification_id: str) -> object | None:
    notif = await prisma.notification.find_unique(where={"id": notification_id})
    if notif is None or notif.userId != user_id:
        return None
    return await prisma.notification.update(
        where={"id": notification_id},
        data={"read": True},
    )


async def mark_all_read(user_id: str) -> int:
    result = await prisma.notification.update_many(
        where={"userId": user_id, "read": False},  # type: ignore[arg-type]
        data={"read": True},
    )
    return result
