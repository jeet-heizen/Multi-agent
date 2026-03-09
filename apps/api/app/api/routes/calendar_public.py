from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from app.schemas.calendar import (
    BookingCancelRequest,
    BookingCreateRequest,
    BookingPublic,
    CustomFieldPublic,
    DaySlots,
    EventTypePublic,
    PublicUserProfile,
    TimeSlot,
)
from app.services import calendar_service

router = APIRouter()


# ── Public Profile ────────────────────────────────────────────────────

@router.get("/{username}", response_model=PublicUserProfile)
async def get_public_profile(username: str) -> PublicUserProfile:
    user = await calendar_service.get_user_by_username(username)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    event_types = await calendar_service.list_event_types(user.id)
    active_types = [et for et in event_types if et.isActive]

    return PublicUserProfile(
        username=user.username or username,
        displayName=user.displayName,
        avatarUrl=user.avatarUrl,
        timezone=user.timezone,
        eventTypes=[_et_to_public(et) for et in active_types],
    )


# ── Public Event Type ─────────────────────────────────────────────────

@router.get("/{username}/{slug}", response_model=EventTypePublic)
async def get_public_event_type(username: str, slug: str) -> EventTypePublic:
    user = await calendar_service.get_user_by_username(username)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    try:
        et = await calendar_service.get_event_type_by_slug(user.id, slug)
    except ValueError:
        raise HTTPException(status_code=404, detail="Event type not found")
    return _et_to_public(et)


# ── Available Slots ───────────────────────────────────────────────────

@router.get("/{username}/{slug}/slots", response_model=list[DaySlots])
async def get_available_slots(
    username: str,
    slug: str,
    dateFrom: str = Query(..., description="Start date YYYY-MM-DD"),
    dateTo: str = Query(..., description="End date YYYY-MM-DD"),
    timezone: str = Query("UTC", description="Guest timezone"),
) -> list[DaySlots]:
    user = await calendar_service.get_user_by_username(username)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    try:
        et = await calendar_service.get_event_type_by_slug(user.id, slug)
    except ValueError:
        raise HTTPException(status_code=404, detail="Event type not found")

    slots = await calendar_service.get_available_slots(et.id, dateFrom, dateTo, timezone)
    return [
        DaySlots(
            date=day["date"],
            slots=[TimeSlot(**s) for s in day["slots"]],
        )
        for day in slots
    ]


# ── Book ──────────────────────────────────────────────────────────────

@router.post("/{username}/{slug}/book", response_model=BookingPublic)
async def create_booking(
    username: str,
    slug: str,
    payload: BookingCreateRequest,
) -> BookingPublic:
    user = await calendar_service.get_user_by_username(username)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    try:
        et = await calendar_service.get_event_type_by_slug(user.id, slug)
    except ValueError:
        raise HTTPException(status_code=404, detail="Event type not found")

    try:
        booking = await calendar_service.create_booking(
            event_type_id=et.id,
            guest_name=payload.guestName,
            guest_email=payload.guestEmail,
            guest_timezone=payload.guestTimezone,
            start_time_str=payload.startTime,
            guest_phone=payload.guestPhone,
            custom_field_data=payload.customFieldData,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return _booking_to_public(booking)


# ── View Booking (guest) ──────────────────────────────────────────────

@router.get("/bookings/{booking_id}", response_model=BookingPublic)
async def get_booking_public(booking_id: str) -> BookingPublic:
    try:
        booking = await calendar_service.get_booking(booking_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Booking not found")
    return _booking_to_public(booking)


# ── Cancel Booking (guest) ────────────────────────────────────────────

@router.post("/bookings/{booking_id}/cancel", response_model=BookingPublic)
async def cancel_booking_public(
    booking_id: str,
    payload: BookingCancelRequest,
) -> BookingPublic:
    try:
        booking = await calendar_service.cancel_booking(
            booking_id, guest_email=payload.guestEmail
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return _booking_to_public(booking)


# ── Helpers ───────────────────────────────────────────────────────────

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
