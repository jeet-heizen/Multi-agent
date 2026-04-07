from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from prisma.models import User

from app.api.deps import get_current_user, get_current_user_token_or_query
from app.schemas.calendar import (
    AvailabilityCreateRequest,
    AvailabilityPublic,
    AvailabilityUpdateRequest,
    BookingPublic,
    CalendarDashboardStats,
    CustomFieldPayload,
    CustomFieldPublic,
    EventTypeCreateRequest,
    EventTypePublic,
    EventTypeUpdateRequest,
    UsernameUpdateRequest,
)
from app.services import calendar_service

router = APIRouter()


# ── Username ──────────────────────────────────────────────────────────

@router.patch("/username", status_code=status.HTTP_204_NO_CONTENT)
async def update_username(
    payload: UsernameUpdateRequest,
    current_user: User = Depends(get_current_user),
) -> None:
    try:
        await calendar_service.set_username(current_user.id, payload.username)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ── Dashboard ─────────────────────────────────────────────────────────

@router.get("/dashboard", response_model=CalendarDashboardStats)
async def get_dashboard(
    current_user: User = Depends(get_current_user),
) -> CalendarDashboardStats:
    stats = await calendar_service.get_dashboard_stats(current_user.id)
    return CalendarDashboardStats(**stats)


# ── Availability ──────────────────────────────────────────────────────

@router.get("/availabilities", response_model=list[AvailabilityPublic])
async def list_availabilities(
    current_user: User = Depends(get_current_user),
) -> list[AvailabilityPublic]:
    items = await calendar_service.list_availabilities(current_user.id)
    return [_avail_to_public(a) for a in items]


@router.post("/availabilities", response_model=AvailabilityPublic, status_code=status.HTTP_201_CREATED)
async def create_availability(
    payload: AvailabilityCreateRequest,
    current_user: User = Depends(get_current_user),
) -> AvailabilityPublic:
    rules = [r.model_dump() for r in payload.rules]
    avail = await calendar_service.create_availability(
        current_user.id, payload.name, payload.timezone, rules
    )
    return _avail_to_public(avail)


@router.get("/availabilities/{availability_id}", response_model=AvailabilityPublic)
async def get_availability(
    availability_id: str,
    current_user: User = Depends(get_current_user),
) -> AvailabilityPublic:
    try:
        avail = await calendar_service.get_availability(availability_id, current_user.id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return _avail_to_public(avail)


@router.patch("/availabilities/{availability_id}", response_model=AvailabilityPublic)
async def update_availability(
    availability_id: str,
    payload: AvailabilityUpdateRequest,
    current_user: User = Depends(get_current_user),
) -> AvailabilityPublic:
    kwargs: dict = {}
    if payload.name is not None:
        kwargs["name"] = payload.name
    if payload.timezone is not None:
        kwargs["timezone"] = payload.timezone
    if payload.isDefault is not None:
        kwargs["isDefault"] = payload.isDefault
    if payload.rules is not None:
        kwargs["rules"] = [r.model_dump() for r in payload.rules]
    try:
        avail = await calendar_service.update_availability(availability_id, current_user.id, **kwargs)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return _avail_to_public(avail)


@router.delete("/availabilities/{availability_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_availability(
    availability_id: str,
    current_user: User = Depends(get_current_user),
) -> None:
    try:
        await calendar_service.delete_availability(availability_id, current_user.id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


# ── Event Types ───────────────────────────────────────────────────────

@router.get("/event-types", response_model=list[EventTypePublic])
async def list_event_types(
    current_user: User = Depends(get_current_user),
) -> list[EventTypePublic]:
    items = await calendar_service.list_event_types(current_user.id)
    return [_et_to_public(et) for et in items]


@router.post("/event-types", response_model=EventTypePublic, status_code=status.HTTP_201_CREATED)
async def create_event_type(
    payload: EventTypeCreateRequest,
    current_user: User = Depends(get_current_user),
) -> EventTypePublic:
    kwargs = payload.model_dump(exclude_none=True, exclude={"title", "slug"})
    et = await calendar_service.create_event_type(
        current_user.id, payload.title, payload.slug, **kwargs
    )
    return _et_to_public(et)


@router.get("/event-types/{event_type_id}", response_model=EventTypePublic)
async def get_event_type(
    event_type_id: str,
    current_user: User = Depends(get_current_user),
) -> EventTypePublic:
    try:
        et = await calendar_service.get_event_type(event_type_id, current_user.id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return _et_to_public(et)


@router.patch("/event-types/{event_type_id}", response_model=EventTypePublic)
async def update_event_type(
    event_type_id: str,
    payload: EventTypeUpdateRequest,
    current_user: User = Depends(get_current_user),
) -> EventTypePublic:
    kwargs = payload.model_dump(exclude_none=True)
    try:
        et = await calendar_service.update_event_type(event_type_id, current_user.id, **kwargs)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return _et_to_public(et)


@router.delete("/event-types/{event_type_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_event_type(
    event_type_id: str,
    current_user: User = Depends(get_current_user),
) -> None:
    try:
        await calendar_service.delete_event_type(event_type_id, current_user.id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


# ── Custom Fields ─────────────────────────────────────────────────────

@router.put("/event-types/{event_type_id}/custom-fields", response_model=list[CustomFieldPublic])
async def set_custom_fields(
    event_type_id: str,
    payload: list[CustomFieldPayload],
    current_user: User = Depends(get_current_user),
) -> list[CustomFieldPublic]:
    fields = [f.model_dump() for f in payload]
    try:
        created = await calendar_service.set_custom_fields(event_type_id, current_user.id, fields)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return [
        CustomFieldPublic(
            id=cf.id,
            label=cf.label,
            fieldType=cf.fieldType,
            required=cf.required,
            options=cf.options,
            sortOrder=cf.sortOrder,
        )
        for cf in created
    ]


# ── Bookings ──────────────────────────────────────────────────────────

@router.get("/bookings", response_model=list[BookingPublic])
async def list_bookings(
    current_user: User = Depends(get_current_user),
    status_filter: str | None = Query(None, alias="status"),
) -> list[BookingPublic]:
    items = await calendar_service.list_bookings(current_user.id, status_filter)
    return [_booking_to_public(b) for b in items]


@router.get("/bookings/{booking_id}", response_model=BookingPublic)
async def get_booking(
    booking_id: str,
    current_user: User = Depends(get_current_user),
) -> BookingPublic:
    try:
        booking = await calendar_service.get_booking(booking_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    if booking.hostUserId != current_user.id:
        raise HTTPException(status_code=404, detail="Booking not found")
    return _booking_to_public(booking)


@router.post("/bookings/{booking_id}/cancel", response_model=BookingPublic)
async def cancel_booking(
    booking_id: str,
    current_user: User = Depends(get_current_user),
) -> BookingPublic:
    try:
        booking = await calendar_service.cancel_booking(booking_id, user_id=current_user.id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return _booking_to_public(booking)


@router.post("/bookings/{booking_id}/deploy-meeting", response_model=BookingPublic)
async def deploy_meeting(
    booking_id: str,
    meetingUrl: str = Query(..., alias="meetingUrl"),
    botName: str | None = Query(None, alias="botName"),
    current_user: User = Depends(get_current_user),
) -> BookingPublic:
    try:
        booking = await calendar_service.get_booking(booking_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    if booking.hostUserId != current_user.id:
        raise HTTPException(status_code=404, detail="Booking not found")
    try:
        updated = await calendar_service.deploy_meeting_for_booking(
            booking_id=booking_id,
            meeting_url=meetingUrl,
            bot_name=botName,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return _booking_to_public(updated)


@router.post("/bookings/{booking_id}/sync-meeting", response_model=BookingPublic)
async def sync_meeting(
    booking_id: str,
    current_user: User = Depends(get_current_user),
) -> BookingPublic:
    try:
        booking = await calendar_service.get_booking(booking_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    if booking.hostUserId != current_user.id:
        raise HTTPException(status_code=404, detail="Booking not found")
    try:
        updated = await calendar_service.sync_meeting_recording_status(booking_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return _booking_to_public(updated)


@router.get("/bookings/{booking_id}/recording")
async def stream_booking_recording(
    booking_id: str,
    request: Request,
    current_user: User = Depends(get_current_user_token_or_query),
) -> StreamingResponse:
    try:
        booking = await calendar_service.get_booking(booking_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    if booking.hostUserId != current_user.id:
        raise HTTPException(status_code=404, detail="Booking not found")
    if not booking.recordingUrl:
        raise HTTPException(status_code=404, detail="Recording not available")
    return await calendar_service.stream_recording(
        booking.recordingUrl, request.headers.get("range")
    )


@router.get("/meeting-deployments/{deployment_id}/recording")
async def stream_deployment_recording(
    deployment_id: str,
    request: Request,
    current_user: User = Depends(get_current_user_token_or_query),
) -> StreamingResponse:
    from app.db.client import prisma as _prisma
    dep = await _prisma.meetingdeployment.find_unique(where={"id": deployment_id})
    if not dep or dep.userId != current_user.id:
        raise HTTPException(status_code=404, detail="Deployment not found")
    if not dep.recordingUrl:
        raise HTTPException(status_code=404, detail="Recording not available")
    return await calendar_service.stream_recording(
        dep.recordingUrl, request.headers.get("range")
    )


@router.post("/bookings/{booking_id}/generate-transcript")
async def generate_booking_transcript(
    booking_id: str,
    current_user: User = Depends(get_current_user),
    force: bool = False,
) -> dict:
    try:
        booking = await calendar_service.get_booking(booking_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    if booking.hostUserId != current_user.id:
        raise HTTPException(status_code=404, detail="Booking not found")
    try:
        return await calendar_service.trigger_booking_transcript(booking_id, force=force)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/meeting-deployments/{deployment_id}/generate-transcript")
async def generate_deployment_transcript(
    deployment_id: str,
    current_user: User = Depends(get_current_user),
    force: bool = False,
) -> dict:
    from app.db.client import prisma as _prisma
    dep = await _prisma.meetingdeployment.find_unique(where={"id": deployment_id})
    if not dep or dep.userId != current_user.id:
        raise HTTPException(status_code=404, detail="Deployment not found")
    try:
        return await calendar_service.trigger_deployment_transcript(deployment_id, force=force)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/bookings/{booking_id}/transcript")
async def get_booking_transcript(
    booking_id: str,
    current_user: User = Depends(get_current_user),
) -> dict:
    try:
        booking = await calendar_service.get_booking(booking_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    if booking.hostUserId != current_user.id:
        raise HTTPException(status_code=404, detail="Booking not found")
    try:
        return await calendar_service.get_booking_transcript(booking_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/bookings/{booking_id}/summary")
async def get_booking_summary(
    booking_id: str,
    current_user: User = Depends(get_current_user),
) -> dict:
    try:
        booking = await calendar_service.get_booking(booking_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    if booking.hostUserId != current_user.id:
        raise HTTPException(status_code=404, detail="Booking not found")
    try:
        return await calendar_service.get_booking_summary(booking_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/bookings/sync-meetings-today")
async def sync_meetings_today(
    current_user: User = Depends(get_current_user),
) -> dict:
    """Sync recording status for all of today's deployments for the current user.

    This endpoint is intended to be called periodically from a cron job or workflow.
    """
    try:
        return await calendar_service.sync_todays_meetings_for_user(current_user.id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ── Standalone Meeting Deployments ─────────────────────────────────────


class ManualDeploymentRequest(BaseModel):
  meetingUrl: str
  botName: str | None = None


@router.post("/meeting-deployments/manual")
async def create_manual_meeting_deployment(
    payload: ManualDeploymentRequest,
    current_user: User = Depends(get_current_user),
) -> dict:
    try:
        deployment = await calendar_service.create_standalone_meeting_deployment(
            user_id=current_user.id,
            meeting_url=payload.meetingUrl,
            bot_name=payload.botName,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {
        "id": deployment.id,
        "userId": deployment.userId,
        "deploymentId": deployment.deploymentId,
        "meetingUrl": deployment.meetingUrl,
        "botName": deployment.botName,
        "status": deployment.status,
        "recordingStatus": deployment.recordingStatus,
        "recordingUrl": deployment.recordingUrl,
        "recordingDurationMs": deployment.recordingDurationMs,
        "createdAt": deployment.createdAt,
        "updatedAt": deployment.updatedAt,
    }


@router.get("/meeting-deployments")
async def list_meeting_deployments_route(
    current_user: User = Depends(get_current_user),
) -> list[dict]:
    deployments = await calendar_service.list_meeting_deployments(current_user.id)
    return [
        {
            "id": d.id,
            "userId": d.userId,
            "deploymentId": d.deploymentId,
            "meetingUrl": d.meetingUrl,
            "botName": d.botName,
            "status": d.status,
            "recordingStatus": d.recordingStatus,
            "recordingUrl": d.recordingUrl,
            "recordingDurationMs": d.recordingDurationMs,
            "createdAt": d.createdAt,
            "updatedAt": d.updatedAt,
        }
        for d in deployments
    ]


@router.post("/meeting-deployments/{deployment_id}/sync")
async def sync_meeting_deployment_route(
    deployment_id: str,
    current_user: User = Depends(get_current_user),
) -> dict:
    try:
        deployment = await calendar_service.sync_standalone_meeting_deployment(
            user_id=current_user.id,
            deployment_id=deployment_id,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {
        "id": deployment.id,
        "userId": deployment.userId,
        "deploymentId": deployment.deploymentId,
        "meetingUrl": deployment.meetingUrl,
        "botName": deployment.botName,
        "status": deployment.status,
        "recordingStatus": deployment.recordingStatus,
        "recordingUrl": deployment.recordingUrl,
        "recordingDurationMs": deployment.recordingDurationMs,
        "createdAt": deployment.createdAt,
        "updatedAt": deployment.updatedAt,
    }


# ── Helpers ───────────────────────────────────────────────────────────

def _avail_to_public(a: object) -> AvailabilityPublic:
    from app.schemas.calendar import AvailabilityRuleItem
    rules = a.rules if isinstance(a.rules, list) else []
    return AvailabilityPublic(
        id=a.id,
        name=a.name,
        isDefault=a.isDefault,
        timezone=a.timezone,
        rules=[AvailabilityRuleItem(**r) for r in rules],
        createdAt=a.createdAt,
        updatedAt=a.updatedAt,
    )


def _et_to_public(et: object) -> EventTypePublic:
    custom_fields = []
    if hasattr(et, "customFields") and et.customFields:
        custom_fields = [
            CustomFieldPublic(
                id=cf.id,
                label=cf.label,
                fieldType=cf.fieldType,
                required=cf.required,
                options=cf.options,
                sortOrder=cf.sortOrder,
            )
            for cf in et.customFields
        ]
    return EventTypePublic(
        id=et.id,
        slug=et.slug,
        title=et.title,
        description=et.description,
        durationMinutes=et.durationMinutes,
        minNoticeHours=et.minNoticeHours,
        location=et.location,
        availabilityId=et.availabilityId,
        isActive=et.isActive,
        customFields=custom_fields,
        createdAt=et.createdAt,
        updatedAt=et.updatedAt,
    )


def _booking_to_public(b: object) -> BookingPublic:
    event_title = None
    host_name = None
    host_email = None
    if hasattr(b, "eventType") and b.eventType:
        event_title = b.eventType.title
    if hasattr(b, "hostUser") and b.hostUser:
        host_name = getattr(b.hostUser, "displayName", None) or b.hostUser.email.split("@")[0]
        host_email = b.hostUser.email
    return BookingPublic(
        id=b.id,
        eventTypeId=b.eventTypeId,
        hostUserId=b.hostUserId,
        guestName=b.guestName,
        guestEmail=b.guestEmail,
        guestPhone=b.guestPhone,
        guestTimezone=b.guestTimezone,
        startTime=b.startTime,
        endTime=b.endTime,
        status=b.status,
        customFieldData=b.customFieldData,
        gcalEventId=b.gcalEventId,
        cancelledAt=b.cancelledAt,
        createdAt=b.createdAt,
        updatedAt=b.updatedAt,
        eventTitle=event_title,
        hostName=host_name,
        hostEmail=host_email,
    )
