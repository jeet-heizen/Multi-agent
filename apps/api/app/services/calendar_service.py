from __future__ import annotations

import base64
import logging
import re
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import anyio

from prisma import Json

from app.db.client import prisma
from app.services.google_oauth_service import get_credentials

logger = logging.getLogger(__name__)


# ── Slug helper ───────────────────────────────────────────────────────

def _slugify(text: str) -> str:
    slug = text.lower().strip()
    slug = re.sub(r"[^a-z0-9\s-]", "", slug)
    slug = re.sub(r"[\s]+", "-", slug)
    slug = re.sub(r"-+", "-", slug).strip("-")
    return slug or "event"


# ── Username ──────────────────────────────────────────────────────────

async def set_username(user_id: str, username: str) -> None:
    existing = await prisma.user.find_first(where={"username": username})
    if existing and existing.id != user_id:
        raise ValueError("Username is already taken")
    await prisma.user.update(where={"id": user_id}, data={"username": username})


async def update_user_profile(user_id: str, **kwargs: object) -> None:
    data: dict[str, object] = {}
    for key in ("username", "displayName", "avatarUrl", "timezone"):
        if key in kwargs and kwargs[key] is not None:
            data[key] = kwargs[key]
    if data:
        if "username" in data:
            existing = await prisma.user.find_first(where={"username": str(data["username"])})
            if existing and existing.id != user_id:
                raise ValueError("Username is already taken")
        await prisma.user.update(where={"id": user_id}, data=data)


async def get_user_by_username(username: str):
    return await prisma.user.find_first(where={"username": username})


# ── Default Availability ──────────────────────────────────────────────

_DEFAULT_RULES = [
    {"dayOfWeek": 1, "startTime": "09:00", "endTime": "17:00"},  # Mon
    {"dayOfWeek": 2, "startTime": "09:00", "endTime": "17:00"},  # Tue
    {"dayOfWeek": 3, "startTime": "09:00", "endTime": "17:00"},  # Wed
    {"dayOfWeek": 4, "startTime": "09:00", "endTime": "17:00"},  # Thu
    {"dayOfWeek": 5, "startTime": "09:00", "endTime": "17:00"},  # Fri
]


async def ensure_default_availability(user_id: str) -> object:
    """Create a default 9-5 Mon-Fri schedule if the user has none."""
    existing = await prisma.availability.find_first(where={"userId": user_id})
    if existing:
        return existing
    return await prisma.availability.create(data={
        "userId": user_id,
        "name": "Working Hours",
        "timezone": "Asia/Calcutta",
        "isDefault": True,
        "rules": Json(_DEFAULT_RULES),
    })


# ── Availability CRUD ─────────────────────────────────────────────────

async def create_availability(user_id: str, name: str, timezone: str, rules: list[dict]) -> object:
    count = await prisma.availability.count(where={"userId": user_id})
    is_default = count == 0
    return await prisma.availability.create(data={
        "userId": user_id,
        "name": name,
        "timezone": timezone,
        "isDefault": is_default,
        "rules": Json(rules),
    })


async def list_availabilities(user_id: str) -> list:
    await ensure_default_availability(user_id)
    return await prisma.availability.find_many(
        where={"userId": user_id},
        order={"createdAt": "asc"},
    )


async def get_availability(availability_id: str, user_id: str):
    avail = await prisma.availability.find_first(
        where={"id": availability_id, "userId": user_id}
    )
    if not avail:
        raise ValueError("Availability schedule not found")
    return avail


async def update_availability(availability_id: str, user_id: str, **kwargs: object):
    avail = await prisma.availability.find_first(
        where={"id": availability_id, "userId": user_id}
    )
    if not avail:
        raise ValueError("Availability schedule not found")
    data: dict[str, object] = {}
    for key in ("name", "timezone", "isDefault", "rules"):
        if key in kwargs and kwargs[key] is not None:
            data[key] = Json(kwargs[key]) if key == "rules" else kwargs[key]

    if data.get("isDefault"):
        await prisma.availability.update_many(
            where={"userId": user_id, "id": {"not": availability_id}},
            data={"isDefault": False},
        )

    return await prisma.availability.update(
        where={"id": availability_id},
        data=data,
    )


async def delete_availability(availability_id: str, user_id: str) -> None:
    avail = await prisma.availability.find_first(
        where={"id": availability_id, "userId": user_id}
    )
    if not avail:
        raise ValueError("Availability schedule not found")
    await prisma.availability.delete(where={"id": availability_id})


# ── EventType CRUD ────────────────────────────────────────────────────

async def create_event_type(user_id: str, title: str, slug: str | None = None, **kwargs: object):
    final_slug = slug or _slugify(title)
    existing = await prisma.eventtype.find_first(
        where={"userId": user_id, "slug": final_slug}
    )
    if existing:
        final_slug = f"{final_slug}-{int(datetime.now(UTC).timestamp()) % 10000}"

    data: dict[str, object] = {
        "userId": user_id,
        "title": title,
        "slug": final_slug,
    }
    for key in ("description", "durationMinutes", "minNoticeHours", "location", "availabilityId"):
        if key in kwargs and kwargs[key] is not None:
            data[key] = kwargs[key]

    # Auto-assign default availability if none specified
    if "availabilityId" not in data or not data["availabilityId"]:
        default_avail = await ensure_default_availability(user_id)
        data["availabilityId"] = default_avail.id

    return await prisma.eventtype.create(data=data)


async def list_event_types(user_id: str) -> list:
    return await prisma.eventtype.find_many(
        where={"userId": user_id},
        include={"customFields": {"order_by": {"sortOrder": "asc"}}},
        order={"createdAt": "desc"},
    )


async def get_event_type(event_type_id: str, user_id: str | None = None):
    where: dict[str, object] = {"id": event_type_id}
    if user_id:
        where["userId"] = user_id
    et = await prisma.eventtype.find_first(
        where=where,
        include={"customFields": {"order_by": {"sortOrder": "asc"}}},
    )
    if not et:
        raise ValueError("Event type not found")
    return et


async def get_event_type_by_slug(user_id: str, slug: str):
    et = await prisma.eventtype.find_first(
        where={"userId": user_id, "slug": slug, "isActive": True},
        include={"customFields": {"order_by": {"sortOrder": "asc"}}},
    )
    if not et:
        raise ValueError("Event type not found")
    return et


async def update_event_type(event_type_id: str, user_id: str, **kwargs: object):
    et = await prisma.eventtype.find_first(where={"id": event_type_id, "userId": user_id})
    if not et:
        raise ValueError("Event type not found")
    data: dict[str, object] = {}
    for key in ("title", "slug", "description", "durationMinutes", "minNoticeHours", "location", "availabilityId", "isActive"):
        if key in kwargs and kwargs[key] is not None:
            data[key] = kwargs[key]
    return await prisma.eventtype.update(
        where={"id": event_type_id},
        data=data,
        include={"customFields": {"order_by": {"sortOrder": "asc"}}},
    )


async def delete_event_type(event_type_id: str, user_id: str) -> None:
    et = await prisma.eventtype.find_first(where={"id": event_type_id, "userId": user_id})
    if not et:
        raise ValueError("Event type not found")
    await prisma.eventtype.delete(where={"id": event_type_id})


# ── CustomField CRUD ──────────────────────────────────────────────────

async def set_custom_fields(event_type_id: str, user_id: str, fields: list[dict]) -> list:
    et = await prisma.eventtype.find_first(where={"id": event_type_id, "userId": user_id})
    if not et:
        raise ValueError("Event type not found")

    await prisma.customfield.delete_many(where={"eventTypeId": event_type_id})

    created = []
    for i, f in enumerate(fields):
        opts = f.get("options")
        cf = await prisma.customfield.create(data={
            "eventTypeId": event_type_id,
            "label": f["label"],
            "fieldType": f["fieldType"],
            "required": f.get("required", False),
            "options": Json(opts) if opts else None,
            "sortOrder": f.get("sortOrder", i),
        })
        created.append(cf)
    return created


# ── Slot Calculation ──────────────────────────────────────────────────

def _parse_time(t: str) -> tuple[int, int]:
    parts = t.split(":")
    return int(parts[0]), int(parts[1])


def _generate_candidate_slots(
    date_obj: datetime,
    rules: list[dict],
    duration_minutes: int,
    schedule_tz: ZoneInfo,
) -> list[tuple[datetime, datetime]]:
    """Generate candidate slots for a given date from availability rules."""
    day_of_week = date_obj.weekday()
    # Convert Python weekday (0=Mon) to our format (0=Sun)
    day_of_week_sun = (day_of_week + 1) % 7

    slots = []
    for rule in rules:
        if rule["dayOfWeek"] != day_of_week_sun:
            continue
        start_h, start_m = _parse_time(rule["startTime"])
        end_h, end_m = _parse_time(rule["endTime"])

        current = date_obj.replace(hour=start_h, minute=start_m, second=0, microsecond=0, tzinfo=schedule_tz)
        block_end = date_obj.replace(hour=end_h, minute=end_m, second=0, microsecond=0, tzinfo=schedule_tz)

        while current + timedelta(minutes=duration_minutes) <= block_end:
            slot_end = current + timedelta(minutes=duration_minutes)
            slots.append((current, slot_end))
            current += timedelta(minutes=15)  # 15-min boundary increments

    return slots


async def _get_busy_periods(user_id: str, time_min: datetime, time_max: datetime) -> list[tuple[datetime, datetime]]:
    """Get busy periods from Google Calendar."""
    creds = await get_credentials(user_id=user_id)
    if creds is None:
        return []

    def _fetch():
        from googleapiclient.discovery import build
        service = build("calendar", "v3", credentials=creds)
        body = {
            "timeMin": time_min.isoformat(),
            "timeMax": time_max.isoformat(),
            "items": [{"id": "primary"}],
        }
        result = service.freebusy().query(body=body).execute()
        busy = result.get("calendars", {}).get("primary", {}).get("busy", [])
        periods = []
        for b in busy:
            start = datetime.fromisoformat(b["start"])
            end = datetime.fromisoformat(b["end"])
            if start.tzinfo is None:
                start = start.replace(tzinfo=UTC)
            if end.tzinfo is None:
                end = end.replace(tzinfo=UTC)
            periods.append((start, end))
        return periods

    try:
        return await anyio.to_thread.run_sync(_fetch)
    except Exception as e:
        logger.warning("Failed to get Google Calendar busy times: %s", e)
        return []


def _is_slot_free(slot_start: datetime, slot_end: datetime, busy_periods: list[tuple[datetime, datetime]]) -> bool:
    s_utc = slot_start.astimezone(UTC)
    e_utc = slot_end.astimezone(UTC)
    for busy_start, busy_end in busy_periods:
        if s_utc < busy_end and e_utc > busy_start:
            return False
    return True


async def get_available_slots(
    event_type_id: str,
    date_from: str,
    date_to: str,
    guest_timezone: str = "UTC",
) -> list[dict]:
    """Return available slots grouped by date."""
    et = await prisma.eventtype.find_first(
        where={"id": event_type_id},
        include={"availability": True},
    )
    if not et:
        raise ValueError("Event type not found")

    avail = et.availability
    if not avail:
        return []

    rules = avail.rules if isinstance(avail.rules, list) else []
    schedule_tz = ZoneInfo(avail.timezone)
    guest_tz = ZoneInfo(guest_timezone)

    start_date = datetime.strptime(date_from, "%Y-%m-%d").date()
    end_date = datetime.strptime(date_to, "%Y-%m-%d").date()

    now = datetime.now(UTC)
    min_notice = timedelta(hours=et.minNoticeHours)

    # Get busy periods for the entire range
    range_start = datetime.combine(start_date, datetime.min.time(), tzinfo=schedule_tz)
    range_end = datetime.combine(end_date + timedelta(days=1), datetime.min.time(), tzinfo=schedule_tz)
    busy_periods = await _get_busy_periods(et.userId, range_start, range_end)

    result = []
    current_date = start_date
    while current_date <= end_date:
        date_dt = datetime(current_date.year, current_date.month, current_date.day)
        candidates = _generate_candidate_slots(date_dt, rules, et.durationMinutes, schedule_tz)

        day_slots = []
        for slot_start, slot_end in candidates:
            # Check minimum notice
            if slot_start.astimezone(UTC) < now + min_notice:
                continue
            # Check calendar conflicts
            if not _is_slot_free(slot_start, slot_end, busy_periods):
                continue
            # Convert to guest timezone for display
            day_slots.append({
                "startTime": slot_start.astimezone(guest_tz).isoformat(),
                "endTime": slot_end.astimezone(guest_tz).isoformat(),
            })

        if day_slots:
            result.append({
                "date": current_date.isoformat(),
                "slots": day_slots,
            })

        current_date += timedelta(days=1)

    return result


# ── Booking ───────────────────────────────────────────────────────────

async def create_booking(
    event_type_id: str,
    guest_name: str,
    guest_email: str,
    guest_timezone: str,
    start_time_str: str,
    guest_phone: str | None = None,
    custom_field_data: dict | None = None,
) -> object:
    et = await prisma.eventtype.find_first(
        where={"id": event_type_id, "isActive": True},
        include={"availability": True},
    )
    if not et:
        raise ValueError("Event type not found or inactive")

    host = await prisma.user.find_unique(where={"id": et.userId})
    if not host:
        raise ValueError("Host user not found")

    start_time = datetime.fromisoformat(start_time_str)
    if start_time.tzinfo is None:
        start_time = start_time.replace(tzinfo=UTC)
    end_time = start_time + timedelta(minutes=et.durationMinutes)

    # Re-validate slot availability
    busy_periods = await _get_busy_periods(et.userId, start_time - timedelta(hours=1), end_time + timedelta(hours=1))
    if not _is_slot_free(start_time, end_time, busy_periods):
        raise ValueError("This time slot is no longer available")

    # Create Google Calendar event
    gcal_event_id = None
    creds = await get_credentials(user_id=et.userId)
    if creds:
        gcal_event_id = await _create_gcal_event(
            creds=creds,
            summary=f"{et.title} : {host.displayName or host.email.split('@')[0]} <> {guest_name}",
            start_time=start_time,
            end_time=end_time,
            description=f"Booking via calendar link\nGuest: {guest_name} ({guest_email})",
            attendees=[guest_email],
            location=_format_location(et.location, guest_phone),
        )

    booking = await prisma.booking.create(data={
        "eventTypeId": event_type_id,
        "hostUserId": et.userId,
        "guestName": guest_name,
        "guestEmail": guest_email,
        "guestPhone": guest_phone,
        "guestTimezone": guest_timezone,
        "startTime": start_time,
        "endTime": end_time,
        "customFieldData": Json(custom_field_data) if custom_field_data else None,
        "gcalEventId": gcal_event_id,
    })

    # Send confirmation email
    try:
        await _send_booking_confirmation(
            host_user_id=et.userId,
            host_name=host.displayName or host.email.split("@")[0],
            host_email=host.email,
            guest_name=guest_name,
            guest_email=guest_email,
            event_title=et.title,
            start_time=start_time,
            end_time=end_time,
            guest_timezone=guest_timezone,
            location=et.location,
            guest_phone=guest_phone,
        )
    except Exception as e:
        logger.warning("Failed to send booking confirmation email: %s", e)

    return booking


def _format_location(location: str, phone: str | None) -> str:
    if location == "phone" and phone:
        return f"Phone call - {phone}"
    elif location == "video":
        return "Video call"
    elif location == "in_person":
        return "In person"
    return location


async def _create_gcal_event(
    creds: object,
    summary: str,
    start_time: datetime,
    end_time: datetime,
    description: str = "",
    attendees: list[str] | None = None,
    location: str = "",
) -> str | None:
    def _create():
        from googleapiclient.discovery import build
        service = build("calendar", "v3", credentials=creds)
        body: dict[str, object] = {
            "summary": summary,
            "start": {"dateTime": start_time.isoformat()},
            "end": {"dateTime": end_time.isoformat()},
            "description": description,
        }
        if location:
            body["location"] = location
        if attendees:
            body["attendees"] = [{"email": a} for a in attendees]
        created = service.events().insert(calendarId="primary", body=body, sendUpdates="all").execute()
        return created.get("id")

    try:
        return await anyio.to_thread.run_sync(_create)
    except Exception as e:
        logger.warning("Failed to create Google Calendar event: %s", e)
        return None


async def _send_booking_confirmation(
    host_user_id: str,
    host_name: str,
    host_email: str,
    guest_name: str,
    guest_email: str,
    event_title: str,
    start_time: datetime,
    end_time: datetime,
    guest_timezone: str,
    location: str,
    guest_phone: str | None,
) -> None:
    creds = await get_credentials(user_id=host_user_id)
    if creds is None:
        return

    guest_tz = ZoneInfo(guest_timezone)
    start_display = start_time.astimezone(guest_tz).strftime("%B %d, %Y at %I:%M %p")
    end_display = end_time.astimezone(guest_tz).strftime("%I:%M %p")

    location_text = _format_location(location, guest_phone)

    subject = f"Meeting Confirmed: {event_title} - {start_display}"
    body = (
        f"Hi {guest_name},\n\n"
        f"Your meeting has been confirmed!\n\n"
        f"**What:** {event_title} with {host_name}\n"
        f"**When:** {start_display} - {end_display} ({guest_timezone})\n"
        f"**Where:** {location_text}\n\n"
        f"If you need to cancel or reschedule, please contact {host_email}.\n\n"
        f"Best regards,\n{host_name}"
    )

    def _send():
        from email.mime.multipart import MIMEMultipart
        from email.mime.text import MIMEText
        from googleapiclient.discovery import build

        try:
            import markdown as _md
            html_body = _md.markdown(body, extensions=["nl2br"])
        except ImportError:
            import html as _html
            html_body = f"<pre style='white-space:pre-wrap'>{_html.escape(body)}</pre>"

        html_body = (
            '<!DOCTYPE html><html><head><meta charset="utf-8"></head>'
            '<body style="font-family:sans-serif;line-height:1.6;color:#222;max-width:600px;margin:0 auto;padding:16px">'
            f"{html_body}</body></html>"
        )

        service = build("gmail", "v1", credentials=creds)

        # Send to guest
        msg = MIMEMultipart("alternative")
        msg["To"] = guest_email
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "plain", "utf-8"))
        msg.attach(MIMEText(html_body, "html", "utf-8"))
        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")
        service.users().messages().send(userId="me", body={"raw": raw}).execute()

        # Send notification to host
        host_body = (
            f"New booking confirmed!\n\n"
            f"**Guest:** {guest_name} ({guest_email})\n"
            f"**Event:** {event_title}\n"
            f"**When:** {start_display} - {end_display} ({guest_timezone})\n"
            f"**Where:** {location_text}\n"
        )
        msg2 = MIMEMultipart("alternative")
        msg2["To"] = host_email
        msg2["Subject"] = f"New Booking: {event_title} with {guest_name}"
        msg2.attach(MIMEText(host_body, "plain", "utf-8"))
        raw2 = base64.urlsafe_b64encode(msg2.as_bytes()).decode("utf-8")
        service.users().messages().send(userId="me", body={"raw": raw2}).execute()

    try:
        await anyio.to_thread.run_sync(_send)
    except Exception as e:
        logger.warning("Failed to send confirmation emails: %s", e)


async def list_bookings(user_id: str, status: str | None = None) -> list:
    where: dict[str, object] = {"hostUserId": user_id}
    if status:
        where["status"] = status
    return await prisma.booking.find_many(
        where=where,
        include={"eventType": True},
        order={"startTime": "desc"},
    )


async def get_booking(booking_id: str):
    booking = await prisma.booking.find_first(
        where={"id": booking_id},
        include={"eventType": True, "hostUser": True},
    )
    if not booking:
        raise ValueError("Booking not found")
    return booking


async def cancel_booking(booking_id: str, user_id: str | None = None, guest_email: str | None = None) -> object:
    booking = await prisma.booking.find_first(where={"id": booking_id})
    if not booking:
        raise ValueError("Booking not found")

    # Authorize: either the host or the guest can cancel
    if user_id and booking.hostUserId != user_id:
        raise ValueError("Not authorized to cancel this booking")
    if guest_email and booking.guestEmail != guest_email:
        raise ValueError("Email does not match booking")

    # Cancel Google Calendar event
    if booking.gcalEventId:
        creds = await get_credentials(user_id=booking.hostUserId)
        if creds:
            async def _cancel_gcal():
                def _delete():
                    from googleapiclient.discovery import build
                    service = build("calendar", "v3", credentials=creds)
                    service.events().delete(calendarId="primary", eventId=booking.gcalEventId).execute()
                try:
                    await anyio.to_thread.run_sync(_delete)
                except Exception as e:
                    logger.warning("Failed to delete Google Calendar event: %s", e)
            await _cancel_gcal()

    return await prisma.booking.update(
        where={"id": booking_id},
        data={"status": "cancelled", "cancelledAt": datetime.now(UTC)},
    )


# ── Dashboard Stats ──────────────────────────────────────────────────

async def get_dashboard_stats(user_id: str) -> dict:
    now = datetime.now(UTC)
    event_type_count = await prisma.eventtype.count(where={"userId": user_id})
    total_bookings = await prisma.booking.count(where={"hostUserId": user_id})
    upcoming = await prisma.booking.count(
        where={"hostUserId": user_id, "status": "confirmed", "startTime": {"gt": now}}
    )
    completed = await prisma.booking.count(
        where={"hostUserId": user_id, "status": "completed"}
    )
    # Also count past confirmed bookings as completed
    past_confirmed = await prisma.booking.count(
        where={"hostUserId": user_id, "status": "confirmed", "endTime": {"lt": now}}
    )
    return {
        "eventTypeCount": event_type_count,
        "totalBookings": total_bookings,
        "upcoming": upcoming,
        "completed": completed + past_confirmed,
    }
