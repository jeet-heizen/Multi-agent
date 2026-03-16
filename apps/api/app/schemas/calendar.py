from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


# ── Username ──────────────────────────────────────────────────────────

class UsernameUpdateRequest(BaseModel):
    username: str = Field(min_length=3, max_length=30, pattern=r"^[a-z0-9_-]+$")


# ── Availability ──────────────────────────────────────────────────────

class AvailabilityRuleItem(BaseModel):
    dayOfWeek: int = Field(ge=0, le=6)  # 0=Sun, 1=Mon, ..., 6=Sat
    startTime: str = Field(pattern=r"^\d{2}:\d{2}$")  # "09:00"
    endTime: str = Field(pattern=r"^\d{2}:\d{2}$")    # "17:00"


class AvailabilityCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    timezone: str = "Asia/Calcutta"
    rules: list[AvailabilityRuleItem] = []


class AvailabilityUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    timezone: str | None = None
    isDefault: bool | None = None
    rules: list[AvailabilityRuleItem] | None = None


class AvailabilityPublic(BaseModel):
    id: str
    name: str
    isDefault: bool
    timezone: str
    rules: list[AvailabilityRuleItem]
    createdAt: datetime
    updatedAt: datetime


# ── EventType ─────────────────────────────────────────────────────────

class EventTypeCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    slug: str | None = Field(default=None, max_length=100, pattern=r"^[a-z0-9-]+$")
    description: str | None = Field(default=None, max_length=2000)
    durationMinutes: int = Field(default=30, ge=5, le=480)
    minNoticeHours: int = Field(default=1, ge=0, le=168)
    location: str = "video"
    availabilityId: str | None = None
    meetingBotEnabled: bool = False
    meetingBotConfig: dict | None = None


class EventTypeUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    slug: str | None = Field(default=None, max_length=100, pattern=r"^[a-z0-9-]+$")
    description: str | None = None
    durationMinutes: int | None = Field(default=None, ge=5, le=480)
    minNoticeHours: int | None = Field(default=None, ge=0, le=168)
    location: str | None = None
    availabilityId: str | None = None
    meetingBotEnabled: bool | None = None
    meetingBotConfig: dict | None = None
    isActive: bool | None = None


class CustomFieldPayload(BaseModel):
    label: str = Field(min_length=1, max_length=100)
    fieldType: str  # "text" | "textarea" | "email" | "phone" | "number" | "select" | "radio" | "checkbox" | "date" | "url"
    required: bool = False
    options: list[str] | None = None
    sortOrder: int = 0


class CustomFieldPublic(BaseModel):
    id: str
    label: str
    fieldType: str
    required: bool
    options: list[str] | None
    sortOrder: int


class EventTypePublic(BaseModel):
    id: str
    slug: str
    title: str
    description: str | None
    durationMinutes: int
    minNoticeHours: int
    location: str
    availabilityId: str | None
    isActive: bool
    meetingBotEnabled: bool
    meetingBotConfig: dict | None = None
    customFields: list[CustomFieldPublic] = []
    createdAt: datetime
    updatedAt: datetime


# ── Booking ───────────────────────────────────────────────────────────

class BookingCreateRequest(BaseModel):
    guestName: str = Field(min_length=1, max_length=200)
    guestEmail: str = Field(min_length=1, max_length=200)
    guestPhone: str | None = None
    guestTimezone: str = "UTC"
    startTime: str  # ISO 8601 datetime string
    customFieldData: dict | None = None


class BookingPublic(BaseModel):
    id: str
    eventTypeId: str
    hostUserId: str
    guestName: str
    guestEmail: str
    guestPhone: str | None
    guestTimezone: str
    startTime: datetime
    endTime: datetime
    status: str
    customFieldData: dict | None
    gcalEventId: str | None
    meetingDeploymentId: str | None
    meetingBotName: str | None
    meetingBotStatus: str | None
    recordingStatus: str | None
    recordingUrl: str | None
    recordingDurationMs: int | None
    recordingParticipants: list[dict] | None = None
    transcriptStatus: str | None
    transcriptJson: dict | None = None
    summaryJson: dict | None = None
    cancelledAt: datetime | None
    createdAt: datetime
    updatedAt: datetime
    eventTitle: str | None = None
    hostName: str | None = None
    hostEmail: str | None = None


class BookingCancelRequest(BaseModel):
    guestEmail: str


# ── Slots ─────────────────────────────────────────────────────────────

class TimeSlot(BaseModel):
    startTime: str  # ISO 8601
    endTime: str    # ISO 8601


class DaySlots(BaseModel):
    date: str  # "2026-03-10"
    slots: list[TimeSlot]


# ── Dashboard ─────────────────────────────────────────────────────────

class CalendarDashboardStats(BaseModel):
    eventTypeCount: int
    totalBookings: int
    upcoming: int
    completed: int


# ── Public Profile ────────────────────────────────────────────────────

class PublicUserProfile(BaseModel):
    username: str
    displayName: str | None
    avatarUrl: str | None
    timezone: str | None
    eventTypes: list[EventTypePublic] = []
