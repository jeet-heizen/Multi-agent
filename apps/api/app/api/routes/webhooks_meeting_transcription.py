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


@router.post("/transcription")
async def meeting_transcription_webhook(
    request: Request,
    x_callback_secret: str | None = Header(default=None, alias="x-callback-secret"),
) -> dict[str, Any]:
    """Webhook endpoint to receive meeting transcription results from Whisper async.

    Whisper callback payload:
    {
      "meeting_id": "123",          # deployment ID sent when submitting the job
      "ok": true,
      "transcript": "full text",
      "segments": [ { ... } ],      # optional speaker segments
      "error": "..."                # present when ok is false
    }
    """
    expected_secret = os.environ.get("TRANSCRIPTION_CALLBACK_SECRET")
    if expected_secret and x_callback_secret != expected_secret:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid callback secret")

    payload = await request.json()

    # Accept meeting_id (Whisper) or legacy camelCase keys
    deployment_id = str(
        payload.get("meeting_id")
        or payload.get("deploymentId")
        or payload.get("meetingId")
        or ""
    ).strip()
    booking_id = payload.get("bookingId")

    # Handle Whisper failure callbacks
    if not payload.get("ok", True):
        error_detail = payload.get("error", "unknown error")
        logger.warning(
            "Whisper transcription failed for deployment %s: %s",
            deployment_id,
            error_detail,
        )
        return {"status": "error", "detail": error_detail}

    booking = None
    deployment = None
    if booking_id:
        booking = await prisma.booking.find_first(where={"id": str(booking_id)})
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
            "Meeting transcription webhook: target not found (deploymentId=%r, bookingId=%r)",
            deployment_id,
            booking_id,
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Target not found"
        )

    transcript = payload.get("transcript")
    segments = payload.get("segments") or payload.get("whisperSegments")

    if booking is not None:
        await calendar_service.store_transcript_for_booking(
            booking_id=booking.id,
            transcript=transcript,
            segments=segments,
        )
        # Fire-and-forget summary generation so the webhook returns quickly.
        asyncio.create_task(
            _generate_summary_best_effort(
                booking_id=booking.id,
                user_id=booking.hostUserId,
            )
        )
    elif deployment is not None:
        await calendar_service.store_transcript_for_deployment(
            deployment_id=deployment.id,
            transcript=transcript,
            segments=segments,
        )

    return {"status": "ok"}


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

