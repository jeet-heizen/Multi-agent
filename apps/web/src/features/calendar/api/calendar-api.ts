import { runtimeEnv } from "@/lib/runtime-env";
import { apiFetch } from "@/lib/api";
import { getAccessToken } from "@/features/auth/utils/token-storage";
import type {
  AvailabilityCreatePayload,
  AvailabilityPublic,
  AvailabilityUpdatePayload,
  BookingCreatePayload,
  BookingPublic,
  CalendarDashboardStats,
  CustomFieldPayload,
  CustomFieldPublic,
  DaySlots,
  EventTypeCreatePayload,
  EventTypePublic,
  EventTypeUpdatePayload,
  PublicUserProfile,
  MeetingDeploymentPublic,
} from "../types/calendar-types";

// ── Dashboard ─────────────────────────────────────────────────────────

export function getDashboardStats() {
  return apiFetch<CalendarDashboardStats>("/calendar/dashboard");
}

// ── Username ──────────────────────────────────────────────────────────

export function updateUsername(username: string) {
  return apiFetch<void>("/calendar/username", {
    method: "PATCH",
    body: { username },
  });
}

// ── Availability ──────────────────────────────────────────────────────

export function listAvailabilities() {
  return apiFetch<AvailabilityPublic[]>("/calendar/availabilities");
}

export function createAvailability(payload: AvailabilityCreatePayload) {
  return apiFetch<AvailabilityPublic>("/calendar/availabilities", {
    method: "POST",
    body: payload,
  });
}

export function getAvailability(id: string) {
  return apiFetch<AvailabilityPublic>(`/calendar/availabilities/${id}`);
}

export function updateAvailability(
  id: string,
  payload: AvailabilityUpdatePayload,
) {
  return apiFetch<AvailabilityPublic>(`/calendar/availabilities/${id}`, {
    method: "PATCH",
    body: payload,
  });
}

export function deleteAvailability(id: string) {
  return apiFetch<void>(`/calendar/availabilities/${id}`, {
    method: "DELETE",
  });
}

// ── Event Types ───────────────────────────────────────────────────────

export function listEventTypes() {
  return apiFetch<EventTypePublic[]>("/calendar/event-types");
}

export function createEventType(payload: EventTypeCreatePayload) {
  return apiFetch<EventTypePublic>("/calendar/event-types", {
    method: "POST",
    body: payload,
  });
}

export function getEventType(id: string) {
  return apiFetch<EventTypePublic>(`/calendar/event-types/${id}`);
}

export function updateEventType(id: string, payload: EventTypeUpdatePayload) {
  return apiFetch<EventTypePublic>(`/calendar/event-types/${id}`, {
    method: "PATCH",
    body: payload,
  });
}

export function deleteEventType(id: string) {
  return apiFetch<void>(`/calendar/event-types/${id}`, { method: "DELETE" });
}

// ── Custom Fields ─────────────────────────────────────────────────────

export function setCustomFields(
  eventTypeId: string,
  fields: CustomFieldPayload[],
) {
  return apiFetch<CustomFieldPublic[]>(
    `/calendar/event-types/${eventTypeId}/custom-fields`,
    { method: "PUT", body: fields },
  );
}

// ── Bookings ──────────────────────────────────────────────────────────

export function listBookings(status?: string) {
  const params = status ? `?status=${status}` : "";
  return apiFetch<BookingPublic[]>(`/calendar/bookings${params}`);
}

export function getBooking(id: string) {
  return apiFetch<BookingPublic>(`/calendar/bookings/${id}`);
}

export function cancelBooking(id: string) {
  return apiFetch<BookingPublic>(`/calendar/bookings/${id}/cancel`, {
    method: "POST",
  });
}

// ── Meeting Agent / Meeting-bot helpers ───────────────────────────────

export function deployMeeting(bookingId: string, meetingUrl: string, botName?: string) {
  const params = new URLSearchParams({ meetingUrl });
  if (botName) params.set("botName", botName);
  return apiFetch<BookingPublic>(
    `/calendar/bookings/${bookingId}/deploy-meeting?${params.toString()}`,
    { method: "POST" },
  );
}

export function syncMeeting(bookingId: string) {
  return apiFetch<BookingPublic>(`/calendar/bookings/${bookingId}/sync-meeting`, {
    method: "POST",
  });
}

export interface BookingTranscriptResponse {
  bookingId: string;
  status: string;
  transcript: string | null;
  segments: unknown[] | null;
}

export interface BookingSummaryResponse {
  bookingId: string;
  summary: Record<string, unknown>;
}

function apiBase(): string {
  return (runtimeEnv("NEXT_PUBLIC_API_URL", "http://localhost:8001")).replace(/\/$/, "");
}

export function getBookingRecordingStreamUrl(bookingId: string): string {
  const token = getAccessToken() ?? "";
  return `${apiBase()}/calendar/bookings/${bookingId}/recording?token=${encodeURIComponent(token)}`;
}

export function getDeploymentRecordingStreamUrl(deploymentId: string): string {
  const token = getAccessToken() ?? "";
  return `${apiBase()}/calendar/meeting-deployments/${deploymentId}/recording?token=${encodeURIComponent(token)}`;
}

export function generateBookingTranscript(bookingId: string, force = false) {
  return apiFetch<{ status: string; message: string }>(
    `/calendar/bookings/${bookingId}/generate-transcript?force=${force}`,
    { method: "POST" },
  );
}

export function generateDeploymentTranscript(deploymentId: string, force = false) {
  return apiFetch<{ status: string; message: string }>(
    `/calendar/meeting-deployments/${deploymentId}/generate-transcript?force=${force}`,
    { method: "POST" },
  );
}

export function getMeetingTranscript(bookingId: string) {
  return apiFetch<BookingTranscriptResponse>(`/calendar/bookings/${bookingId}/transcript`);
}

export function getMeetingSummary(bookingId: string) {
  return apiFetch<BookingSummaryResponse>(`/calendar/bookings/${bookingId}/summary`);
}

// Standalone meeting deployments (no booking attached)

export function deployStandaloneMeeting(meetingUrl: string, botName?: string) {
  return apiFetch<MeetingDeploymentPublic>("/calendar/meeting-deployments/manual", {
    method: "POST",
    body: {
      meetingUrl,
      botName: botName ?? null,
    },
  });
}

export function listMeetingDeployments() {
  return apiFetch<MeetingDeploymentPublic[]>("/calendar/meeting-deployments");
}

export function syncMeetingDeployment(deploymentId: string) {
  return apiFetch<MeetingDeploymentPublic>(
    `/calendar/meeting-deployments/${deploymentId}/sync`,
    { method: "POST" },
  );
}

// ── Public API (no auth) ─────────────────────────────────────────────

export function getPublicProfile(username: string) {
  return apiFetch<PublicUserProfile>(`/cal/${username}`, { auth: false });
}

export function getPublicEventType(username: string, slug: string) {
  return apiFetch<EventTypePublic>(`/cal/${username}/${slug}`, {
    auth: false,
  });
}

export function getAvailableSlots(
  username: string,
  slug: string,
  dateFrom: string,
  dateTo: string,
  timezone: string,
) {
  const params = new URLSearchParams({ dateFrom, dateTo, timezone });
  return apiFetch<DaySlots[]>(
    `/cal/${username}/${slug}/slots?${params.toString()}`,
    { auth: false },
  );
}

export function createPublicBooking(
  username: string,
  slug: string,
  payload: BookingCreatePayload,
) {
  return apiFetch<BookingPublic>(`/cal/${username}/${slug}/book`, {
    method: "POST",
    body: payload,
    auth: false,
  });
}

export function getPublicBooking(bookingId: string) {
  return apiFetch<BookingPublic>(`/cal/bookings/${bookingId}`, {
    auth: false,
  });
}

export function cancelPublicBooking(bookingId: string, guestEmail: string) {
  return apiFetch<BookingPublic>(`/cal/bookings/${bookingId}/cancel`, {
    method: "POST",
    body: { guestEmail },
    auth: false,
  });
}
