"""Phone / self-hosted calling routes.

Endpoints
---------
POST /phone/selfhosted/call-end      – public; frontend calls on hangup
POST /phone/selfhosted/recording     – public; VoIP system callback (optional)
POST /phone/selfhosted/ivr           – public; store IVR digits mid-call
GET  /phone/history                  – auth required; returns call records
"""
from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from pydantic import ConfigDict
from prisma.models import User

from app.api.deps import get_current_user
from app.services import phone_service

router = APIRouter()
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------


class CallEndRequest(BaseModel):
    callSid: str
    duration: int = 0
    status: str = "completed"
    userId: str | None = None


class RecordingCallbackRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    callSid: str
    recordingUrl: str
    recordingKey: str = ""
    duration: int = 0
    from_number: str = Field("", alias="from")
    to: str = ""
    direction: str = "outbound"
    userId: str | None = None
    source: str = "selfhosted"


class IvrRequest(BaseModel):
    callSid: str
    digits: str
    description: str = ""
    timestamp: str = ""

    @field_validator("digits")
    @classmethod
    def _validate_digits(cls, v: str) -> str:
        if not re.fullmatch(r"[0-9*#w]*", v):
            raise ValueError("digits may only contain 0-9, *, #, and w")
        return v


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.post("/selfhosted/call-end")
async def call_end(payload: CallEndRequest) -> dict[str, Any]:
    """Frontend calls this on hangup. Triggers upload + transcription pipeline."""
    asyncio.create_task(
        phone_service.process_call_end(
            call_sid=payload.callSid,
            duration=payload.duration,
            status=payload.status,
            user_id=payload.userId or None,
        )
    )
    return {"status": "accepted"}


@router.post("/selfhosted/recording")
async def recording_callback(payload: RecordingCallbackRequest) -> dict[str, Any]:
    """Optional callback from the VoIP system after it uploads the recording."""
    asyncio.create_task(
        phone_service.process_recording_callback(
            call_sid=payload.callSid,
            recording_url=payload.recordingUrl,
            recording_key=payload.recordingKey,
            duration=payload.duration,
            from_number=payload.from_number,
            to_number=payload.to,
            direction=payload.direction,
            user_id=payload.userId or None,
        )
    )
    return {"status": "accepted"}


@router.post("/selfhosted/ivr")
async def ivr_digits(payload: IvrRequest) -> dict[str, Any]:
    """Store IVR digits accumulated during a live call."""
    phone_service.store_ivr_digits(
        call_sid=payload.callSid,
        digits=payload.digits,
        description=payload.description,
        timestamp=payload.timestamp,
    )
    return {"status": "ok"}


@router.get("/history")
async def call_history(
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Return all call records for the authenticated user (newest first)."""
    records = await phone_service.get_call_history(current_user.id)
    history = [
        {
            "callSid": r.callSid,
            "phoneNumber": r.phoneNumber,
            "duration": r.duration,
            "status": r.status,
            "direction": r.direction,
            "recordingUrl": r.recordingUrl,
            # kept as "recordingSid" to match the doc's history shape
            "recordingSid": r.recordingKey,
            "transcript": r.transcript,
            "mainTopicsSummary": r.mainTopicsSummary,
            "recruiterSummary": r.recruiterSummary,
            "questionsAnswersSummary": r.questionsAnswersSummary,
            "createdAt": r.createdAt.isoformat(),
        }
        for r in records
    ]
    return {"success": True, "history": history}
