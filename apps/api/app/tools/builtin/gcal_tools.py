import os
from __future__ import annotations

import anyio
from dataclasses import dataclass
from typing import cast

from pydantic import BaseModel, Field

from app.services.google_oauth_service import get_credentials
from app.tools.builtin.gmail_tools import _google_auth_required
from app.tools.types import ToolContext


# ---------------------------------------------------------------------------
# gcal_list_events
# ---------------------------------------------------------------------------

class GCalListEventsInput(BaseModel):
    calendar_id: str = Field(
        default="primary",
        description="Calendar ID. Use 'primary' for the user's main calendar.",
    )
    time_min: str | None = Field(
        default=None,
        description="Start of time range in RFC3339 format (e.g. '2024-01-01T00:00:00Z'). Defaults to now.",
    )
    time_max: str | None = Field(
        default=None,
        description="End of time range in RFC3339 format.",
    )
    max_results: int = Field(default=10, ge=1, le=250, description="Maximum number of events to return.")


@dataclass(frozen=True)
class GCalListEventsTool:
    name: str = "gcal_list_events"
    description: str = (
        "List events from the user's Google Calendar within an optional time range. "
        "Results are ordered by start time. "
        "Requires Google account to be connected in Settings."
    )
    input_model: type[BaseModel] = GCalListEventsInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(GCalListEventsInput, payload)
        creds = await get_credentials(user_id=ctx.user_id)
        if creds is None:
            return _google_auth_required()

        def _fetch() -> dict[str, object]:
            from googleapiclient.discovery import build
            service = build("calendar", "v3", credentials=creds)
            kwargs: dict[str, object] = {
                "calendarId": p.calendar_id,
                "maxResults": p.max_results,
                "singleEvents": True,
                "orderBy": "startTime",
            }
            if p.time_min:
                kwargs["timeMin"] = p.time_min
            if p.time_max:
                kwargs["timeMax"] = p.time_max
            result = service.events().list(**kwargs).execute()
            events = result.get("items", [])
            return {
                "events": [
                    {
                        "id": e.get("id"),
                        "summary": e.get("summary", ""),
                        "start": e.get("start", {}),
                        "end": e.get("end", {}),
                        "description": e.get("description", ""),
                        "attendees": [a.get("email") for a in e.get("attendees", [])],
                        "location": e.get("location", ""),
                        "status": e.get("status", ""),
                    }
                    for e in events
                ],
                "total": len(events),
            }

        return await anyio.to_thread.run_sync(_fetch)


# ---------------------------------------------------------------------------
# gcal_get_event
# ---------------------------------------------------------------------------

class GCalGetEventInput(BaseModel):
    event_id: str = Field(min_length=1, description="Google Calendar event ID.")
    calendar_id: str = Field(default="primary", description="Calendar ID containing the event.")


@dataclass(frozen=True)
class GCalGetEventTool:
    name: str = "gcal_get_event"
    description: str = (
        "Get full details of a specific Google Calendar event by its ID. "
        "Requires Google account to be connected in Settings."
    )
    input_model: type[BaseModel] = GCalGetEventInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(GCalGetEventInput, payload)
        creds = await get_credentials(user_id=ctx.user_id)
        if creds is None:
            return _google_auth_required()

        def _fetch() -> dict[str, object]:
            from googleapiclient.discovery import build
            service = build("calendar", "v3", credentials=creds)
            e = service.events().get(calendarId=p.calendar_id, eventId=p.event_id).execute()
            return {
                "id": e.get("id"),
                "summary": e.get("summary", ""),
                "start": e.get("start", {}),
                "end": e.get("end", {}),
                "description": e.get("description", ""),
                "attendees": [a.get("email") for a in e.get("attendees", [])],
                "location": e.get("location", ""),
                "status": e.get("status", ""),
                "htmlLink": e.get("htmlLink", ""),
            }

        return await anyio.to_thread.run_sync(_fetch)


# ---------------------------------------------------------------------------
# gcal_create_event
# ---------------------------------------------------------------------------

class GCalCreateEventInput(BaseModel):
    summary: str = Field(min_length=1, max_length=500, description="Event title / name.")
    start: str = Field(
        description="Event start in RFC3339 format (e.g. '2024-01-15T10:00:00-07:00'). Use timezone offset."
    )
    end: str = Field(
        description="Event end in RFC3339 format (e.g. '2024-01-15T11:00:00-07:00')."
    )
    description: str | None = Field(default=None, max_length=8000, description="Optional event description.")
    attendees: list[str] = Field(default=[], description="List of attendee email addresses.")
    location: str | None = Field(default=None, max_length=500, description="Optional event location.")
    calendar_id: str = Field(default="primary", description="Calendar to create event on.")


@dataclass(frozen=True)
class GCalCreateEventTool:
    name: str = "gcal_create_event"
    description: str = (
        "Create a new event on the user's Google Calendar. "
        "Returns the created event ID and link. "
        "Requires Google account to be connected in Settings."
    )
    input_model: type[BaseModel] = GCalCreateEventInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(GCalCreateEventInput, payload)
        creds = await get_credentials(user_id=ctx.user_id)
        if creds is None:
            return _google_auth_required()

        def _create() -> dict[str, object]:
            from googleapiclient.discovery import build
            service = build("calendar", "v3", credentials=creds)
            body: dict[str, object] = {
                "summary": p.summary,
                "start": {"dateTime": p.start},
                "end": {"dateTime": p.end},
            }
            if p.description:
                body["description"] = p.description
            if p.location:
                body["location"] = p.location
            if p.attendees:
                body["attendees"] = [{"email": a} for a in p.attendees]
            created = service.events().insert(calendarId=p.calendar_id, body=body).execute()
            return {
                "created": True,
                "id": created.get("id"),
                "htmlLink": created.get("htmlLink", ""),
                "summary": created.get("summary", ""),
                "start": created.get("start", {}),
                "end": created.get("end", {}),
            }

        try:
            return await anyio.to_thread.run_sync(_create)
        except Exception as e:
            debug_enabled = os.environ.get("GCAL_TOOLS_DEBUG", "").lower() == "true"
            error = "Google Calendar request failed"
            if debug_enabled:
                error = f"{e.__class__.__name__}: request failed"
            return {"created": False, "error": error}


# ---------------------------------------------------------------------------
# gcal_update_event
# ---------------------------------------------------------------------------

class GCalUpdateEventInput(BaseModel):
    event_id: str = Field(min_length=1, description="ID of the event to update.")
    calendar_id: str = Field(default="primary")
    summary: str | None = Field(default=None, max_length=500, description="New event title.")
    start: str | None = Field(default=None, description="New start time in RFC3339 format.")
    end: str | None = Field(default=None, description="New end time in RFC3339 format.")
    description: str | None = Field(default=None, max_length=8000, description="New description.")
    location: str | None = Field(default=None, max_length=500, description="New location.")


@dataclass(frozen=True)
class GCalUpdateEventTool:
    name: str = "gcal_update_event"
    description: str = (
        "Update fields of an existing Google Calendar event. "
        "Only provided fields are changed; omitted fields remain unchanged. "
        "Requires Google account to be connected in Settings."
    )
    input_model: type[BaseModel] = GCalUpdateEventInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(GCalUpdateEventInput, payload)
        creds = await get_credentials(user_id=ctx.user_id)
        if creds is None:
            return _google_auth_required()

        def _update() -> dict[str, object]:
            from googleapiclient.discovery import build
            service = build("calendar", "v3", credentials=creds)
            existing = service.events().get(calendarId=p.calendar_id, eventId=p.event_id).execute()
            if p.summary is not None:
                existing["summary"] = p.summary
            if p.description is not None:
                existing["description"] = p.description
            if p.location is not None:
                existing["location"] = p.location
            if p.start is not None:
                existing["start"] = {"dateTime": p.start}
            if p.end is not None:
                existing["end"] = {"dateTime": p.end}
            updated = service.events().update(
                calendarId=p.calendar_id, eventId=p.event_id, body=existing
            ).execute()
            return {
                "updated": True,
                "id": updated.get("id"),
                "summary": updated.get("summary", ""),
                "start": updated.get("start", {}),
                "end": updated.get("end", {}),
            }

        try:
            return await anyio.to_thread.run_sync(_update)
        except Exception as e:
            return {"updated": False, "error": str(e)}


# ---------------------------------------------------------------------------
# gcal_delete_event
# ---------------------------------------------------------------------------

class GCalDeleteEventInput(BaseModel):
    event_id: str = Field(min_length=1, description="ID of the event to delete.")
    calendar_id: str = Field(default="primary")


@dataclass(frozen=True)
class GCalDeleteEventTool:
    name: str = "gcal_delete_event"
    description: str = (
        "Delete an event from Google Calendar by its ID. "
        "Requires Google account to be connected in Settings."
    )
    input_model: type[BaseModel] = GCalDeleteEventInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(GCalDeleteEventInput, payload)
        creds = await get_credentials(user_id=ctx.user_id)
        if creds is None:
            return _google_auth_required()

        def _delete() -> dict[str, object]:
            from googleapiclient.discovery import build
            service = build("calendar", "v3", credentials=creds)
            service.events().delete(calendarId=p.calendar_id, eventId=p.event_id).execute()
            return {"deleted": True, "id": p.event_id}

        try:
            return await anyio.to_thread.run_sync(_delete)
        except Exception as e:
            return {"deleted": False, "error": str(e)}
