// ── Availability ──────────────────────────────────────────────────────

export interface AvailabilityRule {
  dayOfWeek: number; // 0=Sun, 1=Mon, ..., 6=Sat
  startTime: string; // "09:00"
  endTime: string; // "17:00"
}

export interface AvailabilityPublic {
  id: string;
  name: string;
  isDefault: boolean;
  timezone: string;
  rules: AvailabilityRule[];
  createdAt: string;
  updatedAt: string;
}

export interface AvailabilityCreatePayload {
  name: string;
  timezone: string;
  rules: AvailabilityRule[];
}

export interface AvailabilityUpdatePayload {
  name?: string;
  timezone?: string;
  isDefault?: boolean;
  rules?: AvailabilityRule[];
}

// ── EventType ─────────────────────────────────────────────────────────

export interface CustomFieldPublic {
  id: string;
  label: string;
  fieldType: string;
  required: boolean;
  options: string[] | null;
  sortOrder: number;
}

export interface CustomFieldPayload {
  label: string;
  fieldType: string;
  required: boolean;
  options?: string[] | null;
  sortOrder: number;
}

export interface EventTypePublic {
  id: string;
  slug: string;
  title: string;
  description: string | null;
  durationMinutes: number;
  minNoticeHours: number;
  location: string;
  availabilityId: string | null;
  isActive: boolean;
  customFields: CustomFieldPublic[];
  createdAt: string;
  updatedAt: string;
}

export interface EventTypeCreatePayload {
  title: string;
  slug?: string;
  description?: string;
  durationMinutes?: number;
  minNoticeHours?: number;
  location?: string;
  availabilityId?: string;
}

export interface EventTypeUpdatePayload {
  title?: string;
  slug?: string;
  description?: string;
  durationMinutes?: number;
  minNoticeHours?: number;
  location?: string;
  availabilityId?: string;
  isActive?: boolean;
}

// ── Booking ───────────────────────────────────────────────────────────

export interface BookingPublic {
  id: string;
  eventTypeId: string;
  hostUserId: string;
  guestName: string;
  guestEmail: string;
  guestPhone: string | null;
  guestTimezone: string;
  startTime: string;
  endTime: string;
  status: string;
  customFieldData: Record<string, unknown> | null;
  gcalEventId: string | null;
  cancelledAt: string | null;
  createdAt: string;
  updatedAt: string;
  eventTitle: string | null;
  hostName: string | null;
  hostEmail: string | null;
}

export interface BookingCreatePayload {
  guestName: string;
  guestEmail: string;
  guestPhone?: string;
  guestTimezone: string;
  startTime: string;
  customFieldData?: Record<string, unknown>;
}

// ── Slots ─────────────────────────────────────────────────────────────

export interface TimeSlot {
  startTime: string;
  endTime: string;
}

export interface DaySlots {
  date: string;
  slots: TimeSlot[];
}

// ── Dashboard ─────────────────────────────────────────────────────────

export interface CalendarDashboardStats {
  eventTypeCount: number;
  totalBookings: number;
  upcoming: number;
  completed: number;
}

// ── Public Profile ────────────────────────────────────────────────────

export interface PublicUserProfile {
  username: string;
  displayName: string | null;
  avatarUrl: string | null;
  timezone: string | null;
  eventTypes: EventTypePublic[];
}
