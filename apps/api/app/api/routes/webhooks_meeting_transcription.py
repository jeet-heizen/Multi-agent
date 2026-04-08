from __future__ import annotations

import asyncio
import logging
import os
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Request, status

from app.db.client import prisma
from app.services import calendar_service

logger = logging.getLogger(__name__)

router = APIRouter()


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _verify_secret(x_callback_secret: str | None) -> None:
    expected = os.environ.get("TRANSCRIPTION_CALLBACK_SECRET")
    if expected and x_callback_secret != expected:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid callback secret")


async def _handle_transcription_payload(
    payload: dict[str, Any],
    *,
    booking_id: str | None = None,
    deployment_db_id: str | None = None,
) -> dict[str, Any]:
    """Core logic shared by all three endpoint variants."""

    if not payload.get("ok", True):
        error_detail = payload.get("error", "unknown error")
        logger.warning(
            "Whisper transcription failed (booking=%s deployment=%s): %s",
            booking_id,
            deployment_db_id,
            error_detail,
        )
        # Mark as failed in DB so callers stop polling.
        if booking_id:
            await prisma.booking.update(
                where={"id": booking_id},
                data={"transcriptStatus": "failed"},
            )
        elif deployment_db_id:
            await prisma.meetingdeployment.update(
                where={"id": deployment_db_id},
                data={"transcriptStatus": "failed"},
            )
        return {"status": "error", "detail": error_detail}

    transcript = payload.get("transcript")
    segments = payload.get("segments") or payload.get("whisperSegments")

    if booking_id:
        booking = await prisma.booking.find_unique(where={"id": booking_id})
        if not booking:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
        await calendar_service.store_transcript_for_booking(
            booking_id=booking.id,
            transcript=transcript,
            segments=segments,
        )
        asyncio.create_task(
            _generate_summary_best_effort(
                booking_id=booking.id,
                user_id=booking.hostUserId,
            )
        )
        logger.info("Transcript stored for booking %s", booking_id)
        return {"status": "ok"}

    if deployment_db_id:
        deployment = await prisma.meetingdeployment.find_unique(where={"id": deployment_db_id})
        if not deployment:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Deployment not found")
        await calendar_service.store_transcript_for_deployment(
            deployment_id=deployment.id,
            transcript=transcript,
            segments=segments,
        )
        logger.info("Transcript stored for deployment %s", deployment_db_id)
        return {"status": "ok"}

    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No target specified")


# ---------------------------------------------------------------------------
# Route 1 — unique per-booking callback
# POST /webhooks/meeting/transcription/booking/{booking_id}
# ---------------------------------------------------------------------------


@router.post("/transcription/booking/{booking_id}")
async def booking_transcription_webhook(
    booking_id: str,
    request: Request,
    x_callback_secret: str | None = Header(default=None, alias="x-callback-secret"),
) -> dict[str, Any]:
    """Per-booking callback URL sent to Whisper for async transcription jobs."""
    _verify_secret(x_callback_secret)
    payload = await request.json()
    return await _handle_transcription_payload(payload, booking_id=booking_id)


# ---------------------------------------------------------------------------
# Route 2 — unique per-deployment callback
# POST /webhooks/meeting/transcription/deployment/{deployment_db_id}
# ---------------------------------------------------------------------------


@router.post("/transcription/deployment/{deployment_db_id}")
async def deployment_transcription_webhook(
    deployment_db_id: str,
    request: Request,
    x_callback_secret: str | None = Header(default=None, alias="x-callback-secret"),
) -> dict[str, Any]:
    """Per-deployment callback URL sent to Whisper for async transcription jobs."""
    _verify_secret(x_callback_secret)
    payload = await request.json()
    return await _handle_transcription_payload(payload, deployment_db_id=deployment_db_id)


# ---------------------------------------------------------------------------
# Route 3 — legacy generic callback (kept for backward compatibility)
# POST /webhooks/meeting/transcription
# ---------------------------------------------------------------------------


@router.post("/transcription")
async def meeting_transcription_webhook(
    request: Request,
    x_callback_secret: str | None = Header(default=None, alias="x-callback-secret"),
) -> dict[str, Any]:
    """Legacy shared webhook — resolves the target by scanning meeting_id in the payload.

    Whisper callback payload:
    {
      "meeting_id": "123",
      "ok": true,
      "transcript": "full text",
      "segments": [ { ... } ],
      "error": "..."
    }
    """
    _verify_secret(x_callback_secret)
    payload = await request.json()

    deployment_id = str(
        payload.get("meeting_id")
        or payload.get("deploymentId")
        or payload.get("meetingId")
        or ""
    ).strip()
    booking_id_from_payload = payload.get("bookingId")

    booking = None
    deployment = None
    if booking_id_from_payload:
        booking = await prisma.booking.find_first(where={"id": str(booking_id_from_payload)})
    elif deployment_id:
        booking = await prisma.booking.find_first(
            where={"meetingDeploymentId": deployment_id}
        )
        if booking is None:
            deployment = await prisma.meetingdeployment.find_first(
                where={"deploymentId": deployment_id}
            )

    if booking is None and deployment is None:
        logger.warning(
            "Legacy transcription webhook: target not found (deploymentId=%r, bookingId=%r)",
            deployment_id,
            booking_id_from_payload,
        )
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target not found")

    return await _handle_transcription_payload(
        payload,
        booking_id=booking.id if booking else None,
        deployment_db_id=deployment.id if deployment else None,
    )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _generate_summary_best_effort(*, booking_id: str, user_id: str) -> None:
    try:
        await calendar_service.generate_meeting_summary_for_booking(
            booking_id=booking_id,
            user_id=user_id,
        )
        logger.info("Auto-generated meeting summary for booking %s", booking_id)
    except Exception as exc:
        logger.warning(
            "Auto-summary generation failed for booking %s: %s", booking_id, exc
        )
