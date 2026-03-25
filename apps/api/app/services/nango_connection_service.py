from __future__ import annotations

from typing import Any

from app.db.client import prisma


async def get_connection_id(*, user_id: str, integration_id: str) -> str | None:
    row = await prisma.nangoconnection.find_unique(
        where={"userId_integrationId": {"userId": user_id, "integrationId": integration_id}}
    )
    return getattr(row, "connectionId", None) if row else None


async def upsert_connection(
    *,
    user_id: str,
    integration_id: str,
    connection_id: str,
    details: dict[str, Any] | None = None,
) -> None:
    push_to_db = await prisma.nangoconnection.upsert(
        where={"userId_integrationId": {"userId": user_id, "integrationId": integration_id}},
        data={
            "create": {
                "userId": user_id,
                "integrationId": integration_id,
                "connectionId": connection_id,
                "details": details,
            },
            "update": {
                "connectionId": connection_id,
                "details": details,
            },
        },
    )
    print("should have pushed")
    print(push_to_db)


async def disconnect(*, user_id: str, integration_id: str | None = None) -> None:
    if integration_id:
        await prisma.nangoconnection.delete_many(
            where={"userId": user_id, "integrationId": integration_id}
        )
    else:
        await prisma.nangoconnection.delete_many(where={"userId": user_id})
