from __future__ import annotations

import logging
from datetime import UTC, datetime

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from prisma import Json
from prisma.models import User

from app.api.deps import get_current_user
from app.core.settings import settings
from app.db.client import prisma
from app.schemas.gmail_agent import (
    GmailAgentSettingsResponse,
    GmailAgentSettingsUpdate,
    RunResult,
)
from app.utils.crypto import decrypt_str, derive_aes256_key

logger = logging.getLogger(__name__)

router = APIRouter()

_DEFAULT_LABELS = [
    {"name": "01-Action Needed", "color": "#dc2626", "description": "Requires response or action"},
    {"name": "02-Notification", "color": "#2563eb", "description": "Automated system message"},
    {"name": "03-FYI", "color": "#16a34a", "description": "Information for awareness only"},
    {"name": "04-Awaiting Reply", "color": "#ea580c", "description": "Waiting for someone else to respond"},
    {"name": "05-Subscriptions", "color": "#7c3aed", "description": "Subscribed newsletters and content"},
    {"name": "06-Marketing", "color": "#db2777", "description": "Promotional content and cold outreach"},
]


def _row_to_response(row) -> GmailAgentSettingsResponse:
    labels = row.labelingLabels if isinstance(row.labelingLabels, list) else []
    return GmailAgentSettingsResponse(
        labelingEnabled=row.labelingEnabled,
        labelingLabels=labels,
        labelingPrompt=row.labelingPrompt,
        labelingMaxEmails=row.labelingMaxEmails,
        labelingDaysBack=row.labelingDaysBack,
        lastLabelingProcessedAt=row.lastLabelingProcessedAt,
        draftingEnabled=row.draftingEnabled,
        draftingLabels=list(row.draftingLabels),
        draftingPrompt=row.draftingPrompt,
        lastDraftingProcessedAt=row.lastDraftingProcessedAt,
        followupEnabled=row.followupEnabled,
        followupLabels=list(row.followupLabels),
        followupPrompt=row.followupPrompt,
        lastFollowupProcessedAt=row.lastFollowupProcessedAt,
        memories=row.memories,
        userName=row.userName,
    )


async def _get_or_create_settings(user_id: str):
    row = await prisma.gmailagentsettings.find_unique(where={"userId": user_id})
    if row is None:
        row = await prisma.gmailagentsettings.create(data={
            "userId": user_id,
            "labelingLabels": Json(_DEFAULT_LABELS),
        })
    return row


async def _get_google_tokens(user_id: str) -> tuple[str, str]:
    """Return (access_token, refresh_token) decrypted, or raise 400."""
    token_row = await prisma.googleoauthtoken.find_unique(where={"userId": user_id})
    if token_row is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google account not connected. Connect your Google account in Settings first.",
        )
    aes_key = derive_aes256_key(settings.APP_SECRET_KEY)
    access_token = decrypt_str(key=aes_key, packed_b64=token_row.encryptedAccessToken)
    refresh_token = decrypt_str(key=aes_key, packed_b64=token_row.encryptedRefreshToken)
    return access_token, refresh_token


@router.get("/settings", response_model=GmailAgentSettingsResponse)
async def get_settings(
    current_user: User = Depends(get_current_user),
) -> GmailAgentSettingsResponse:
    row = await _get_or_create_settings(current_user.id)
    return _row_to_response(row)


@router.put("/settings", response_model=GmailAgentSettingsResponse)
async def update_settings(
    body: GmailAgentSettingsUpdate,
    current_user: User = Depends(get_current_user),
) -> GmailAgentSettingsResponse:
    row = await _get_or_create_settings(current_user.id)
    update_data: dict = {}
    if body.labelingEnabled is not None:
        update_data["labelingEnabled"] = body.labelingEnabled
    if body.labelingLabels is not None:
        update_data["labelingLabels"] = Json(body.labelingLabels)
    if body.labelingPrompt is not None:
        update_data["labelingPrompt"] = body.labelingPrompt
    if body.labelingMaxEmails is not None:
        update_data["labelingMaxEmails"] = body.labelingMaxEmails
    if body.labelingDaysBack is not None:
        update_data["labelingDaysBack"] = body.labelingDaysBack
    if body.draftingEnabled is not None:
        update_data["draftingEnabled"] = body.draftingEnabled
    if body.draftingLabels is not None:
        update_data["draftingLabels"] = body.draftingLabels
    if body.draftingPrompt is not None:
        update_data["draftingPrompt"] = body.draftingPrompt
    if body.followupEnabled is not None:
        update_data["followupEnabled"] = body.followupEnabled
    if body.followupLabels is not None:
        update_data["followupLabels"] = body.followupLabels
    if body.followupPrompt is not None:
        update_data["followupPrompt"] = body.followupPrompt
    if body.memories is not None:
        update_data["memories"] = body.memories
    if body.userName is not None:
        update_data["userName"] = body.userName

    if update_data:
        row = await prisma.gmailagentsettings.update(
            where={"id": row.id},
            data=update_data,
        )
    return _row_to_response(row)


@router.post("/run-labeling", response_model=RunResult)
async def run_labeling(
    current_user: User = Depends(get_current_user),
) -> RunResult:
    access_token, refresh_token = await _get_google_tokens(current_user.id)
    row = await _get_or_create_settings(current_user.id)

    labels = row.labelingLabels if isinstance(row.labelingLabels, list) else _DEFAULT_LABELS
    label_names = [lbl["name"] for lbl in labels if isinstance(lbl, dict) and "name" in lbl]

    payload = {
        "user_id": current_user.id,
        "access_token": access_token,
        "refresh_token": refresh_token,
        "client_id": settings.GOOGLE_CLIENT_ID or "",
        "client_secret": settings.GOOGLE_CLIENT_SECRET or "",
        "email_labels": label_names,
        "prompt": row.labelingPrompt or "Classify emails based on their content and urgency.",
        "max_emails": row.labelingMaxEmails,
        "days_back": row.labelingDaysBack,
    }

    try:
        async with httpx.AsyncClient(timeout=120) as client:
            resp = await client.post(
                f"{settings.GMAIL_AGENT_API_URL}/process-custom-labeling",
                json=payload,
            )
            resp.raise_for_status()
            result = resp.json()
    except httpx.HTTPStatusError as exc:
        logger.error("Gmail labeling API error: %s", exc.response.text)
        raise HTTPException(status_code=502, detail=exc.response.text)
    except Exception as exc:
        logger.exception("Gmail labeling failed: %s", exc)
        raise HTTPException(status_code=502, detail=str(exc))

    await prisma.gmailagentsettings.update(
        where={"id": row.id},
        data={"lastLabelingProcessedAt": datetime.now(UTC)},
    )
    return RunResult(**result)


@router.post("/run-drafting/action", response_model=RunResult)
async def run_drafting_action(
    current_user: User = Depends(get_current_user),
) -> RunResult:
    access_token, refresh_token = await _get_google_tokens(current_user.id)
    row = await _get_or_create_settings(current_user.id)

    payload = {
        "user_id": current_user.id,
        "access_token": access_token,
        "refresh_token": refresh_token,
        "client_id": settings.GOOGLE_CLIENT_ID or "",
        "client_secret": settings.GOOGLE_CLIENT_SECRET or "",
        "email_labels": list(row.draftingLabels) or ["01-Action Needed"],
        "prompt": row.draftingPrompt or "Write a professional and helpful reply.",
        "memories": row.memories,
        "user_name": row.userName,
    }

    try:
        async with httpx.AsyncClient(timeout=120) as client:
            resp = await client.post(
                f"{settings.GMAIL_AGENT_API_URL}/process-custom-action-needed-drafting",
                json=payload,
            )
            resp.raise_for_status()
            result = resp.json()
    except httpx.HTTPStatusError as exc:
        logger.error("Gmail action drafting API error: %s", exc.response.text)
        raise HTTPException(status_code=502, detail=exc.response.text)
    except Exception as exc:
        logger.exception("Gmail action drafting failed: %s", exc)
        raise HTTPException(status_code=502, detail=str(exc))

    await prisma.gmailagentsettings.update(
        where={"id": row.id},
        data={"lastDraftingProcessedAt": datetime.now(UTC)},
    )
    return RunResult(**result)


@router.post("/run-drafting/followup", response_model=RunResult)
async def run_drafting_followup(
    current_user: User = Depends(get_current_user),
) -> RunResult:
    access_token, refresh_token = await _get_google_tokens(current_user.id)
    row = await _get_or_create_settings(current_user.id)

    payload = {
        "user_id": current_user.id,
        "access_token": access_token,
        "refresh_token": refresh_token,
        "client_id": settings.GOOGLE_CLIENT_ID or "",
        "client_secret": settings.GOOGLE_CLIENT_SECRET or "",
        "email_labels": list(row.followupLabels) or ["04-Awaiting Reply"],
        "prompt": row.followupPrompt or "Write a polite follow-up message.",
        "memories": row.memories,
        "user_name": row.userName,
    }

    try:
        async with httpx.AsyncClient(timeout=120) as client:
            resp = await client.post(
                f"{settings.GMAIL_AGENT_API_URL}/process-custom-followup-drafting",
                json=payload,
            )
            resp.raise_for_status()
            result = resp.json()
    except httpx.HTTPStatusError as exc:
        logger.error("Gmail followup drafting API error: %s", exc.response.text)
        raise HTTPException(status_code=502, detail=exc.response.text)
    except Exception as exc:
        logger.exception("Gmail followup drafting failed: %s", exc)
        raise HTTPException(status_code=502, detail=str(exc))

    await prisma.gmailagentsettings.update(
        where={"id": row.id},
        data={"lastFollowupProcessedAt": datetime.now(UTC)},
    )
    return RunResult(**result)
