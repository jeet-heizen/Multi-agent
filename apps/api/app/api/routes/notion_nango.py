from __future__ import annotations

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel
from prisma.models import User

from app.api.deps import get_current_user
from app.core.settings import settings
from app.schemas.notion_nango import NotionConnectSessionResponse, NotionStatusResponse
from app.services.nango_service import create_connect_session, create_reconnect_session
from app.services.nango_connection_service import disconnect, get_connection_id, upsert_connection
from app.db.client import prisma


router = APIRouter()


@router.post("/connect-session", response_model=NotionConnectSessionResponse)
async def notion_connect_session(
    current_user: User = Depends(get_current_user),
) -> NotionConnectSessionResponse:
    if not settings.NANGO_SECRET_KEY or not settings.NOTION_NANGO_INTEGRATION_ID:
        from fastapi import HTTPException

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Notion (Nango) integration is not configured on this server.",
        )

    token = await create_connect_session(
        tags={"end_user_id": current_user.id, "end_user_email": current_user.email},
        allowed_integrations=[settings.NOTION_NANGO_INTEGRATION_ID],
    )
    return NotionConnectSessionResponse(sessionToken=token)


class NotionConnectionPayload(BaseModel):
    connectionId: str


@router.post("/connection", status_code=status.HTTP_204_NO_CONTENT)
async def notion_save_connection(
    payload: NotionConnectionPayload,
    current_user: User = Depends(get_current_user),
) -> None:
    if not settings.NOTION_NANGO_INTEGRATION_ID:
        from fastapi import HTTPException

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Notion (Nango) integration is not configured.",
        )
    await upsert_connection(
        user_id=current_user.id,
        integration_id=settings.NOTION_NANGO_INTEGRATION_ID,
        connection_id=payload.connectionId,
    )


@router.post("/reconnect-session", response_model=NotionConnectSessionResponse)
async def notion_reconnect_session(
    current_user: User = Depends(get_current_user),
) -> NotionConnectSessionResponse:
    if not settings.NANGO_SECRET_KEY or not settings.NOTION_NANGO_INTEGRATION_ID:
        from fastapi import HTTPException

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Notion (Nango) integration is not configured on this server.",
        )

    connection_id = await get_connection_id(
        user_id=current_user.id,
        integration_id=settings.NOTION_NANGO_INTEGRATION_ID,
    )
    if not connection_id:
        from fastapi import HTTPException

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Notion is not connected.",
        )

    token = await create_reconnect_session(
        connection_id=connection_id,
        integration_id=settings.NOTION_NANGO_INTEGRATION_ID,
    )
    return NotionConnectSessionResponse(sessionToken=token)


@router.get("/status", response_model=NotionStatusResponse)
async def notion_status(
    current_user: User = Depends(get_current_user),
) -> NotionStatusResponse:
    row = await prisma.nangoconnection.find_unique(
        where={
            "userId_integrationId": {
                "userId": current_user.id,
                "integrationId": settings.NOTION_NANGO_INTEGRATION_ID,
            }
        }
    )
    if not row:
        return NotionStatusResponse(connected=False)
    return NotionStatusResponse(
        connected=True,
        integrationId=row.integrationId,
        connectionId=row.connectionId,
        details=row.details if row.details is not None else None,
    )


@router.delete("/disconnect", status_code=status.HTTP_204_NO_CONTENT)
async def notion_disconnect(
    current_user: User = Depends(get_current_user),
) -> None:
    await disconnect(user_id=current_user.id, integration_id=settings.NOTION_NANGO_INTEGRATION_ID)
