from __future__ import annotations

import asyncio
import base64
import logging
import re
from datetime import UTC, datetime, timedelta
import os
from zoneinfo import ZoneInfo

import anyio
import httpx

from prisma import Json

from app.db.client import prisma
from app.services.google_oauth_service import get_credentials

logger = logging.getLogger(__name__)


def _meeting_bot_base_url() -> str:
    return os.getenv("MEETING_BOT_API_URL", "https://meeting.pags.ai")


def _whisper_async_url() -> str:
    """Derive the async Whisper URL from WHISPER_STREAM_URL."""
    from app.core.settings import settings
    return settings.WHISPER_STREAM_URL.replace("/transcribe/stream", "/transcribe/async")


# ── Meeting recording helpers ────────────────────────────────────────


import re as _re

_S3_HTTPS_RE = _re.compile(
    r"^https?://([^.]+)\.s3(?:\.[^.]+)?\.amazonaws\.com/(.+?)(\?.*)?$"
)


def _to_s3_uri(url: str) -> str | None:
    """Return ``s3://bucket/key`` if *url* is a plain (non-presigned) S3 HTTPS URL, else None."""
    m = _S3_HTTPS_RE.match(url)
    if m and not m.group(3):  # no query string → not presigned
        return f"s3://{m.group(1)}/{m.group(2)}"
    return None


async def _download_recording(url: str) -> bytes:
    """Download a meeting recording.

    Handles two URL schemes:
    - ``s3://bucket/key``            – uses boto3 with AWS credentials from settings.
    - plain S3 HTTPS (no query str)  – converted to s3:// and fetched via boto3.
    - presigned / other HTTPS URLs   – fetched directly via httpx.
    """
    # Convert plain (non-presigned) S3 HTTPS URLs to s3:// so boto3 is used.
    if not url.startswith("s3://"):
        s3_uri = _to_s3_uri(url)
        if s3_uri:
            url = s3_uri

    if url.startswith("s3://"):
        from app.core.settings import settings
        import boto3  # type: ignore[import-untyped]

        path = url[5:]  # strip "s3://"
        bucket, _, key = path.partition("/")

        def _fetch() -> bytes:
            client = boto3.client(
                "s3",
                aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
                aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
                region_name=settings.AWS_REGION,
            )
            resp = client.get_object(Bucket=bucket, Key=key)
            return resp["Body"].read()

        return await anyio.to_thread.run_sync(_fetch)

    # Presigned or plain HTTPS URL – no AWS creds needed.
    async with httpx.AsyncClient(timeout=120) as client:
        resp = await client.get(url, follow_redirects=True)
    if resp.status_code >= 400:
        raise ValueError(f"Failed to download recording ({resp.status_code}): {url}")
    return resp.content


async def _convert_to_wav(audio_bytes: bytes) -> bytes:
    """Convert raw audio/video bytes to 16 kHz mono WAV via ffmpeg (stdin→stdout)."""
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg",
        "-y",              # overwrite
        "-i", "pipe:0",    # read from stdin
        "-vn",             # drop video
        "-acodec", "pcm_s16le",
        "-ar", "16000",
        "-ac", "1",
        "-f", "wav",
        "pipe:1",          # write to stdout
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await proc.communicate(input=audio_bytes)
    if proc.returncode != 0:
        raise ValueError(f"ffmpeg conversion failed: {stderr.decode()[:500]}")
    return stdout


async def _trigger_transcription(
    *,
    external_deployment_id: str,
    recording_url: str,
    booking_id: str | None = None,
    deployment_db_id: str | None = None,
) -> None:
    """Download recording, convert to WAV, and POST to the self-hosted Whisper async endpoint.

    Whisper will POST the completed transcript back to our webhook at
    ``/webhooks/meeting/transcription``.
    """
    whisper_async_url = _whisper_async_url()

    # Mark as processing before the API call to prevent duplicate triggers.
    if booking_id:
        await prisma.booking.update(
            where={"id": booking_id},
            data={"transcriptStatus": "processing"},
        )
    elif deployment_db_id:
        await prisma.meetingdeployment.update(
            where={"id": deployment_db_id},
            data={"transcriptStatus": "processing"},
        )

    try:
        audio_bytes = await _download_recording(recording_url)
        wav_bytes = await _convert_to_wav(audio_bytes)
    except Exception:
        # Revert status so the next polling cycle can retry.
        if booking_id:
            await prisma.booking.update(
                where={"id": booking_id},
                data={"transcriptStatus": "pending"},
            )
        elif deployment_db_id:
            await prisma.meetingdeployment.update(
                where={"id": deployment_db_id},
                data={"transcriptStatus": "pending"},
            )
        raise

    # Build a unique callback URL for this specific meeting so the webhook
    # handler can directly identify the target record from the URL path,
    # without an extra DB scan by external meeting_id.
    from app.core.settings import settings
    api_base = (settings.TUNNEL_URL or settings.API_BASE_URL).rstrip("/")
    if booking_id:
        callback_url = f"{api_base}/webhooks/meeting/transcription/booking/{booking_id}"
    elif deployment_db_id:
        callback_url = f"{api_base}/webhooks/meeting/transcription/deployment/{deployment_db_id}"
    else:
        # Fallback to generic URL (should not normally be reached).
        callback_url = f"{api_base}/webhooks/meeting/transcription"

    form_data: dict[str, str] = {
        "meeting_id": external_deployment_id,
        "callback_url": callback_url,
    }

    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.post(
            whisper_async_url,
            files={"file": ("recording.wav", wav_bytes, "audio/wav")},
            data=form_data,
            params={"speakers": "true", "language": "en"},
        )
    if resp.status_code >= 400:
        raise ValueError(
            f"Whisper async error {resp.status_code} for deployment {external_deployment_id}: {resp.text[:200]}"
        )

    logger.info(
        "Transcription triggered for deployment %s → callback %s",
        external_deployment_id,
        callback_url,
    )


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
    for key in (
        "description",
        "durationMinutes",
        "minNoticeHours",
        "location",
        "availabilityId",
        "meetingBotEnabled",
        "meetingBotConfig",
    ):
        if key in kwargs and kwargs[key] is not None:
            value = kwargs[key]
            if key == "meetingBotConfig" and value is not None:
                data[key] = Json(value)
            else:
                data[key] = value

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
    for key in (
        "title",
        "slug",
        "description",
        "durationMinutes",
        "minNoticeHours",
        "location",
        "availabilityId",
        "isActive",
        "meetingBotEnabled",
        "meetingBotConfig",
    ):
        if key in kwargs and kwargs[key] is not None:
            value = kwargs[key]
            if key == "meetingBotConfig" and value is not None:
                data[key] = Json(value)
            else:
                data[key] = value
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

    booking = await prisma.booking.create(
        data={
            "eventTypeId": event_type_id,
            "hostUserId": et.userId,
            "guestName": guest_name,
            "guestEmail": guest_email,
            "guestPhone": guest_phone,
            "guestTimezone": guest_timezone,
            "startTime": start_time,
            "endTime": end_time,
            "customFieldData": Json(custom_field_data) if custom_field_data else None,
            "gcalEventId": gcalEventId if (gcalEventId := gcal_event_id) else None,
        }
    )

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


# ── Meeting Agent helpers ────────────────────────────────────────────


async def deploy_meeting_for_booking(
    booking_id: str,
    *,
    meeting_url: str,
    bot_name: str | None = None,
    force: bool = False,
) -> object:
    """Trigger meeting-bot deployment for a specific booking."""
    booking = await prisma.booking.find_first(
        where={"id": booking_id},
        include={"hostUser": True},
    )
    if not booking:
        raise ValueError("Booking not found")

    if booking.meetingDeploymentId and not force:
        return booking

    base_url = _meeting_bot_base_url().rstrip("/")
    if not base_url:
        raise ValueError("Meeting bot API URL not configured")

    host = booking.hostUser
    if host and getattr(host, "displayName", None):
        first_name = str(host.displayName).split()[0]
    elif host:
        first_name = host.email.split("@")[0]
    else:
        first_name = "Pags"

    resolved_bot_name = bot_name or f"{first_name} Pags Notetaker"

    payload = {"link": meeting_url, "botDisplayName": resolved_bot_name}

    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.post(f"{base_url}/api/trigger-bot-simple", json=payload)
    if resp.status_code >= 400:
        raise ValueError(f"Failed to deploy meeting bot: {resp.status_code} {resp.text}")

    data = resp.json()
    deployment_id = str(data.get("deploymentId") or data.get("id") or "")
    if not deployment_id:
        raise ValueError("Meeting bot API did not return a deploymentId")

    updated = await prisma.booking.update(
        where={"id": booking_id},
        data={
            "meetingDeploymentId": deployment_id,
            "meetingBotName": resolved_bot_name,
            "meetingBotStatus": "deployed",
            "recordingStatus": booking.recordingStatus or "pending",
        },
    )
    return updated


async def sync_meeting_recording_status(booking_id: str) -> object:
    """Check recording details for a booking's deployment and update fields."""
    booking = await prisma.booking.find_first(where={"id": booking_id})
    if not booking:
        raise ValueError("Booking not found")
    if not booking.meetingDeploymentId:
        raise ValueError("Meeting bot not deployed for this booking")

    base_url = _meeting_bot_base_url().rstrip("/")
    if not base_url:
        raise ValueError("Meeting bot API URL not configured")

    deployment_id = booking.meetingDeploymentId

    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.get(
            f"{base_url}/api/recording-details/{deployment_id}",
            headers={
                "Accept": "application/json",
                "ngrok-skip-browser-warning": "true",
            },
        )

    if resp.status_code == 404:
        # No recording yet; keep existing status.
        return booking
    if resp.status_code >= 400:
        raise ValueError(f"Failed to check recording details: {resp.status_code} {resp.text}")

    body = resp.json()
    recording = body.get("recording") or {}
    participants = recording.get("participants") or []

    recording_url = recording.get("s3Url") or recording.get("url")
    duration = recording.get("recordingDuration") or recording.get("durationMs") or 0
    if isinstance(duration, (int, float)) and duration < 1000:
        # Assume seconds → convert to ms
        duration_ms = int(duration * 1000)
    else:
        duration_ms = int(duration or 0)

    has_participants = bool(participants)
    recording_status = "available" if recording_url else booking.recordingStatus or "pending"
    meeting_status = "completed" if has_participants else booking.meetingBotStatus or "deployed"

    updated = await prisma.booking.update(
        where={"id": booking_id},
        data={
            "recordingStatus": recording_status,
            "recordingUrl": recording_url,
            "recordingDurationMs": duration_ms or None,
            "recordingParticipants": Json(participants) if participants else None,
            "meetingBotStatus": meeting_status,
        },
    )

    # Auto-trigger transcription when recording first becomes available.
    if recording_url and booking.transcriptStatus not in ("processing", "completed"):
        try:
            await _trigger_transcription(
                external_deployment_id=deployment_id,
                recording_url=recording_url,
                booking_id=booking_id,
            )
        except Exception as exc:
            logger.warning(
                "Failed to trigger transcription for booking %s: %s", booking_id, exc
            )

    return updated


async def create_standalone_meeting_deployment(
    *,
    user_id: str,
    meeting_url: str,
    bot_name: str | None = None,
) -> object:
    """Create a standalone meeting-bot deployment not attached to any booking."""
    base_url = _meeting_bot_base_url().rstrip("/")
    if not base_url:
        raise ValueError("Meeting bot API URL not configured")

    host = await prisma.user.find_unique(where={"id": user_id})
    if host and getattr(host, "displayName", None):
        first_name = str(host.displayName).split()[0]
    elif host:
        first_name = host.email.split("@")[0]
    else:
        first_name = "Pags"

    resolved_bot_name = bot_name or f"{first_name} Pags Notetaker"

    payload = {"link": meeting_url, "botDisplayName": resolved_bot_name}

    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.post(f"{base_url}/api/trigger-bot-simple", json=payload)
    if resp.status_code >= 400:
        raise ValueError(f"Failed to deploy meeting bot: {resp.status_code} {resp.text}")

    data = resp.json()
    deployment_id = str(data.get("deploymentId") or data.get("id") or "")
    if not deployment_id:
        raise ValueError("Meeting bot API did not return a deploymentId")

    deployment = await prisma.meetingdeployment.create(
        data={
            "userId": user_id,
            "deploymentId": deployment_id,
            "meetingUrl": meeting_url,
            "botName": resolved_bot_name,
            "status": "deployed",
            "recordingStatus": "pending",
        }
    )
    return deployment


async def list_meeting_deployments(user_id: str) -> list:
    return await prisma.meetingdeployment.find_many(
        where={"userId": user_id},
        order={"createdAt": "desc"},
    )


async def sync_standalone_meeting_deployment(
    *,
    user_id: str,
    deployment_id: str,
) -> object:
    deployment = await prisma.meetingdeployment.find_first(
        where={"id": deployment_id, "userId": user_id},
    )
    if not deployment:
        raise ValueError("Meeting deployment not found")

    base_url = _meeting_bot_base_url().rstrip("/")
    if not base_url:
        raise ValueError("Meeting bot API URL not configured")

    external_id = deployment.deploymentId
    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.get(
            f"{base_url}/api/recording-details/{external_id}",
            headers={
                "Accept": "application/json",
                "ngrok-skip-browser-warning": "true",
            },
        )

    if resp.status_code == 404:
        return deployment
    if resp.status_code >= 400:
        raise ValueError(f"Failed to check recording details: {resp.status_code} {resp.text}")

    body = resp.json()
    recording = body.get("recording") or {}
    recording_url = recording.get("s3Url") or recording.get("url")
    duration = recording.get("recordingDuration") or recording.get("durationMs") or 0
    if isinstance(duration, (int, float)) and duration < 1000:
        duration_ms = int(duration * 1000)
    else:
        duration_ms = int(duration or 0)

    updated = await prisma.meetingdeployment.update(
        where={"id": deployment.id},
        data={
            "recordingStatus": "available" if recording_url else deployment.recordingStatus or "pending",
            "recordingUrl": recording_url,
            "recordingDurationMs": duration_ms or None,
            "status": "completed" if recording_url else deployment.status or "deployed",
        },
    )

    # Auto-trigger transcription when recording first becomes available.
    if recording_url and deployment.transcriptStatus not in ("processing", "completed"):
        try:
            await _trigger_transcription(
                external_deployment_id=external_id,
                recording_url=recording_url,
                deployment_db_id=deployment.id,
            )
        except Exception as exc:
            logger.warning(
                "Failed to trigger transcription for deployment %s: %s", deployment.id, exc
            )

    return updated


async def store_transcript_for_booking(
    *,
    booking_id: str,
    transcript: str | None,
    segments: list[dict] | None = None,
) -> object:
    """Persist transcript payload on a booking."""
    booking = await prisma.booking.find_first(where={"id": booking_id})
    if not booking:
        raise ValueError("Booking not found")

    payload: dict[str, object] = {}
    if transcript is not None:
        payload["transcript"] = transcript
    if segments is not None:
        payload["segments"] = segments

    updated = await prisma.booking.update(
        where={"id": booking_id},
        data={
            "transcriptStatus": "completed",
            "transcriptJson": Json(payload) if payload else None,
        },
    )
    return updated


async def store_transcript_for_deployment(
    *,
    deployment_id: str,
    transcript: str | None,
    segments: list[dict] | None = None,
) -> object:
    deployment = await prisma.meetingdeployment.find_unique(where={"id": deployment_id})
    if not deployment:
        raise ValueError("Meeting deployment not found")

    payload: dict[str, object] = {}
    if transcript is not None:
        payload["transcript"] = transcript
    if segments is not None:
        payload["segments"] = segments

    updated = await prisma.meetingdeployment.update(
        where={"id": deployment_id},
        data={"transcriptJson": Json(payload) if payload else None},
    )
    return updated


async def stream_recording(raw_url: str, range_header: str | None = None):
    """Stream a recording to the browser, resolving S3 URLs via boto3.

    Supports the Range header so browsers can seek inside the video.
    """
    from fastapi.responses import StreamingResponse

    # Normalise to s3:// if needed
    url = raw_url
    if not url.startswith("s3://"):
        s3_uri = _to_s3_uri(url)
        if s3_uri:
            url = s3_uri

    if url.startswith("s3://"):
        from app.core.settings import settings
        import boto3  # type: ignore[import-untyped]

        path = url[5:]
        bucket, _, key = path.partition("/")

        def _get(range_str: str | None):
            client = boto3.client(
                "s3",
                aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
                aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
                region_name=settings.AWS_REGION,
            )
            kwargs: dict = {"Bucket": bucket, "Key": key}
            if range_str:
                kwargs["Range"] = range_str
            return client.get_object(**kwargs)

        resp = await anyio.to_thread.run_sync(lambda: _get(range_header))
        body = resp["Body"]
        content_length = resp["ContentLength"]
        content_type = resp.get("ContentType", "video/mp4")
        content_range = resp.get("ContentRange")

        def _iter():
            chunk_size = 1024 * 256  # 256 KB chunks
            while True:
                chunk = body.read(chunk_size)
                if not chunk:
                    break
                yield chunk

        status_code = 206 if range_header else 200
        headers = {
            "Content-Length": str(content_length),
            "Accept-Ranges": "bytes",
            "Cache-Control": "no-cache",
        }
        if content_range:
            headers["Content-Range"] = content_range

        return StreamingResponse(
            _iter(),
            status_code=status_code,
            media_type=content_type,
            headers=headers,
        )

    # Presigned or plain HTTPS — proxy via httpx with streaming
    import httpx

    req_headers = {}
    if range_header:
        req_headers["Range"] = range_header

    client = httpx.AsyncClient(timeout=None)
    upstream = await client.send(
        httpx.Request("GET", url, headers=req_headers),
        stream=True,
        follow_redirects=True,
    )

    status_code = upstream.status_code
    content_type = upstream.headers.get("content-type", "video/mp4")
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "no-cache"}
    if cl := upstream.headers.get("content-length"):
        headers["Content-Length"] = cl
    if cr := upstream.headers.get("content-range"):
        headers["Content-Range"] = cr

    async def _aiter():
        async for chunk in upstream.aiter_bytes(chunk_size=1024 * 256):
            yield chunk
        await client.aclose()

    return StreamingResponse(
        _aiter(),
        status_code=status_code,
        media_type=content_type,
        headers=headers,
    )


def _generate_presigned_url(raw_url: str, expires: int = 3600) -> str:
    """Return a presigned HTTPS URL for *raw_url*.

    - ``s3://bucket/key`` or plain S3 HTTPS  → generate presigned URL via boto3.
    - Already-presigned or other HTTPS URL   → return as-is.
    """
    if not raw_url.startswith("s3://"):
        s3_uri = _to_s3_uri(raw_url)
        if s3_uri:
            raw_url = s3_uri

    if raw_url.startswith("s3://"):
        from app.core.settings import settings
        import boto3  # type: ignore[import-untyped]

        path = raw_url[5:]
        bucket, _, key = path.partition("/")
        client = boto3.client(
            "s3",
            aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
            aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
            region_name=settings.AWS_REGION,
        )
        return client.generate_presigned_url(
            "get_object",
            Params={"Bucket": bucket, "Key": key},
            ExpiresIn=expires,
        )

    return raw_url


async def get_booking_recording_url(booking_id: str) -> str:
    booking = await prisma.booking.find_first(where={"id": booking_id})
    if not booking or not booking.recordingUrl:
        raise ValueError("Recording not available")
    return _generate_presigned_url(booking.recordingUrl)


async def get_deployment_recording_url(deployment_id: str) -> str:
    dep = await prisma.meetingdeployment.find_unique(where={"id": deployment_id})
    if not dep or not dep.recordingUrl:
        raise ValueError("Recording not available")
    return _generate_presigned_url(dep.recordingUrl)


async def trigger_booking_transcript(booking_id: str, force: bool = False) -> dict:
    """Kick off transcription for a booking in the background and return immediately."""
    booking = await prisma.booking.find_first(where={"id": booking_id})
    if not booking:
        raise ValueError("Booking not found")
    if not booking.recordingUrl:
        raise ValueError("Recording not available yet — sync the meeting first")

    if not force and booking.transcriptStatus == "completed":
        return {"status": "completed", "message": "Transcript already exists"}

    # Mark as processing immediately so the caller sees feedback.
    await prisma.booking.update(
        where={"id": booking_id},
        data={"transcriptStatus": "processing"},
    )

    deployment_id = booking.meetingDeploymentId or booking_id

    async def _run():
        try:
            await _trigger_transcription(
                external_deployment_id=deployment_id,
                recording_url=booking.recordingUrl,
                booking_id=booking_id,
            )
        except Exception as exc:
            logger.error("Background transcription failed for booking %s: %s", booking_id, exc)
            await prisma.booking.update(
                where={"id": booking_id},
                data={"transcriptStatus": "failed"},
            )

    asyncio.create_task(_run())
    return {"status": "processing", "message": "Transcription started"}


async def trigger_deployment_transcript(deployment_id: str, force: bool = False) -> dict:
    """Kick off transcription for a standalone deployment in the background."""
    dep = await prisma.meetingdeployment.find_unique(where={"id": deployment_id})
    if not dep:
        raise ValueError("Deployment not found")
    if not dep.recordingUrl:
        raise ValueError("Recording not available yet — sync the deployment first")

    if not force and dep.transcriptStatus == "completed":
        return {"status": "completed", "message": "Transcript already exists"}

    await prisma.meetingdeployment.update(
        where={"id": deployment_id},
        data={"transcriptStatus": "processing"},
    )

    async def _run():
        try:
            await _trigger_transcription(
                external_deployment_id=dep.deploymentId,
                recording_url=dep.recordingUrl,
                deployment_db_id=deployment_id,
            )
        except Exception as exc:
            logger.error("Background transcription failed for deployment %s: %s", deployment_id, exc)
            await prisma.meetingdeployment.update(
                where={"id": deployment_id},
                data={"transcriptStatus": "failed"},
            )

    asyncio.create_task(_run())
    return {"status": "processing", "message": "Transcription started"}


async def get_booking_transcript(booking_id: str) -> dict:
    booking = await prisma.booking.find_first(where={"id": booking_id})
    if not booking:
        raise ValueError("Booking not found")
    return {
        "bookingId": booking.id,
        "status": booking.transcriptStatus or "pending",
        "transcript": (booking.transcriptJson or {}).get("transcript") if booking.transcriptJson else None,
        "segments": (booking.transcriptJson or {}).get("segments") if booking.transcriptJson else None,
    }


async def get_booking_summary(booking_id: str) -> dict:
    booking = await prisma.booking.find_first(where={"id": booking_id})
    if not booking:
        raise ValueError("Booking not found")
    return {
        "bookingId": booking.id,
        "summary": booking.summaryJson or {},
    }


async def generate_meeting_summary_for_booking(
    booking_id: str,
    *,
    user_id: str,
) -> dict:
    """Use the Meeting Summarizer agent to generate a structured summary for a booking."""
    booking = await prisma.booking.find_first(where={"id": booking_id})
    if not booking:
        raise ValueError("Booking not found")
    if not booking.transcriptJson:
        raise ValueError("Transcript not available yet for this booking")

    # Find or create the Meeting Summarizer sub-agent for this user.
    from app.services.agent_service import ensure_default_sub_agents
    from app.services.chat_run_service import build_conversation_turn_app
    from app.db.client import prisma as prisma_client
    from app.llm.langgraph.messages import history_to_langgraph_messages
    from app.tools.types import ToolContext
    from app.llm.langgraph.model import build_chat_model

    await ensure_default_sub_agents(user_id=user_id)

    agent = await prisma.agent.find_first(
        where={"userId": user_id, "kind": "sub", "name": "Meeting Summarizer"}
    )
    if not agent:
        raise ValueError("Meeting Summarizer agent not found")

    # Build a minimal one-off conversation containing just the transcript.
    transcript_text = (booking.transcriptJson or {}).get("transcript") or ""
    segments = (booking.transcriptJson or {}).get("segments") or []

    prompt = (
        "You are Meeting Summarizer. Given the following meeting transcript and optional "
        "speaker-attributed segments, produce a JSON summary as described in your system prompt.\n\n"
        "Full transcript:\n"
        f"{transcript_text}\n\n"
        "Segments:\n"
        f"{segments}"
    )

    # For now, call the global chat model directly with the agent's provider/model
    # configuration, without creating a new Conversation row.
    from app.llm.langgraph.model import ModelConfig, resolve_provider_model
    from app.services.secrets_service import get_secret
    from app.llm.langgraph.model import KEY_NAME_FOR_PROVIDER

    provider = getattr(agent, "provider", None)
    model_name = getattr(agent, "model", None)
    model_config: ModelConfig | None = None
    if provider and model_name:
        secret_key = KEY_NAME_FOR_PROVIDER.get(provider)
        if secret_key:
            api_key = await get_secret(user_id=user_id, key=secret_key)
            if api_key:
                model_config = ModelConfig(provider=provider, model=model_name, api_key=api_key)

    model = build_chat_model(streaming=False, config=model_config)
    response = await model.ainvoke(prompt)
    content = getattr(response, "content", "") if response is not None else ""

    # Best-effort JSON parsing; fall back to empty structure on error.
    import json

    summary_payload: dict
    try:
        summary_payload = json.loads(content)
        if not isinstance(summary_payload, dict):
            raise ValueError("summary is not a JSON object")
    except Exception:
        summary_payload = {
            "summary": [content] if content else [],
            "keyPoints": [],
            "decisions": [],
            "actionItems": [],
        }

    updated = await prisma.booking.update(
        where={"id": booking_id},
        data={"summaryJson": Json(summary_payload)},
    )
    return {"bookingId": updated.id, "summary": summary_payload}


async def sync_todays_meetings_for_user(user_id: str) -> dict:
    """Sync recording status for all pending deployments within the last 24 hours for a user.

    Intended to be called from a cron job or workflow once per hour.
    Recordings are only available after a meeting completes, which can be
    hours after the meeting started, so we look back a full 24 hours.
    """
    now = datetime.now(UTC)
    since = now - timedelta(hours=24)

    # Bookings with a bot deployed, recording not yet available, started in last 24h.
    bookings = await prisma.booking.find_many(
        where={
            "hostUserId": user_id,
            "meetingDeploymentId": {"not": None},
            "recordingStatus": {"not": "available"},
            "startTime": {"gte": since},
        },
        order={"startTime": "asc"},
    )

    updated_ids: list[str] = []
    for b in bookings:
        try:
            updated = await sync_meeting_recording_status(b.id)
            updated_ids.append(updated.id)
        except Exception as e:  # noqa: BLE001
            logger.warning("Failed to sync meeting recording for booking %s: %s", b.id, e)

    # Standalone deployments created in the last 24h without a recording yet.
    deployments = await prisma.meetingdeployment.find_many(
        where={
            "userId": user_id,
            "recordingStatus": {"not": "available"},
            "createdAt": {"gte": since},
        },
        order={"createdAt": "asc"},
    )
    deployment_ids: list[str] = []
    for d in deployments:
        try:
            updated = await sync_standalone_meeting_deployment(
                user_id=user_id,
                deployment_id=d.id,
            )
            deployment_ids.append(updated.id)
        except Exception as e:  # noqa: BLE001
            logger.warning("Failed to sync standalone meeting deployment %s: %s", d.id, e)

    return {"count": len(updated_ids) + len(deployment_ids), "bookingIds": updated_ids, "deploymentIds": deployment_ids}


async def sync_all_pending_meeting_recordings() -> dict:
    """Sync all pending meeting recordings across every user (system-level hourly cron).

    Finds every booking/deployment where a bot was deployed but recording is not
    yet available and the meeting started within the last 24 hours.
    """
    now = datetime.now(UTC)
    since = now - timedelta(hours=24)

    bookings = await prisma.booking.find_many(
        where={
            "meetingDeploymentId": {"not": None},
            "recordingStatus": {"not": "available"},
            "startTime": {"gte": since},
        },
        order={"startTime": "asc"},
    )

    updated_booking_ids: list[str] = []
    for b in bookings:
        try:
            updated = await sync_meeting_recording_status(b.id)
            updated_booking_ids.append(updated.id)
        except Exception as e:  # noqa: BLE001
            logger.warning("Failed to sync recording for booking %s: %s", b.id, e)

    deployments = await prisma.meetingdeployment.find_many(
        where={
            "recordingStatus": {"not": "available"},
            "createdAt": {"gte": since},
        },
        order={"createdAt": "asc"},
    )

    updated_deployment_ids: list[str] = []
    for d in deployments:
        try:
            synced = await sync_standalone_meeting_deployment(
                user_id=d.userId,
                deployment_id=d.id,
            )
            updated_deployment_ids.append(synced.id)
        except Exception as e:  # noqa: BLE001
            logger.warning("Failed to sync recording for deployment %s: %s", d.id, e)

    total = len(updated_booking_ids) + len(updated_deployment_ids)
    logger.info(
        "sync_all_pending_meeting_recordings: synced %d items (%d bookings, %d deployments)",
        total,
        len(updated_booking_ids),
        len(updated_deployment_ids),
    )
    return {
        "count": total,
        "bookingIds": updated_booking_ids,
        "deploymentIds": updated_deployment_ids,
    }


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
