from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import RedirectResponse
from prisma.models import User

logger = logging.getLogger(__name__)

from app.api.deps import get_current_user
from app.core.settings import settings
from app.schemas.google_auth import GoogleConnectResponse, GoogleStatusResponse
from app.services.google_oauth_service import (
    disconnect_google,
    exchange_code_and_store,
    get_authorization_url,
    get_google_status,
)

router = APIRouter()


@router.get("/connect", response_model=GoogleConnectResponse)
async def google_connect(
    current_user: User = Depends(get_current_user),
) -> GoogleConnectResponse:
    """Return the Google OAuth consent URL. Frontend should redirect the browser to it."""
    if not settings.GOOGLE_CLIENT_ID or not settings.GOOGLE_CLIENT_SECRET:
        from fastapi import HTTPException
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google OAuth is not configured on this server.",
        )
    url = get_authorization_url(user_id=current_user.id)
    return GoogleConnectResponse(connect_url=url)


@router.get("/callback")
async def google_callback(
    code: str = Query(...),
    state: str = Query(...),
) -> RedirectResponse:
    """Handle OAuth callback from Google. Exchanges code for tokens and redirects to frontend."""
    try:
        await exchange_code_and_store(code=code, state=state)
        redirect_url = f"{settings.FRONTEND_URL}/auth/google/callback?success=true"
    except ValueError as exc:
        import urllib.parse
        redirect_url = (
            f"{settings.FRONTEND_URL}/auth/google/callback"
            f"?success=false&error={urllib.parse.quote(str(exc), safe='')}"
        )
    except Exception as exc:
        logger.exception("Google OAuth callback failed: %s", exc)
        import urllib.parse
        redirect_url = (
            f"{settings.FRONTEND_URL}/auth/google/callback"
            f"?success=false&error={urllib.parse.quote(str(exc), safe='')}"
        )
    return RedirectResponse(url=redirect_url, status_code=302)


@router.get("/status", response_model=GoogleStatusResponse)
async def google_status(
    current_user: User = Depends(get_current_user),
) -> GoogleStatusResponse:
    """Return whether the current user has a connected Google account."""
    result = await get_google_status(user_id=current_user.id)
    return GoogleStatusResponse(**result)


@router.delete("/disconnect", status_code=status.HTTP_204_NO_CONTENT)
async def google_disconnect(
    current_user: User = Depends(get_current_user),
) -> None:
    """Revoke Google OAuth tokens and remove the connection."""
    await disconnect_google(user_id=current_user.id)
