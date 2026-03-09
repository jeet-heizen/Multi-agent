"use client";

import * as React from "react";
import { useParams } from "next/navigation";
import {
  Calendar,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  User,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  getPublicEventType,
  getAvailableSlots,
  createPublicBooking,
  getPublicProfile,
} from "@/features/calendar/api/calendar-api";
import type {
  EventTypePublic,
  DaySlots,
  BookingPublic,
  PublicUserProfile,
} from "@/features/calendar/types/calendar-types";
import {
  generateGoogleCalendarUrl,
  generateICSContent,
  downloadICS,
} from "@/features/calendar/utils/ics-generator";

type BookingStep = "select" | "form" | "confirmed";

const MONTHS = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December",
];
const DAY_HEADERS = ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"];

export default function PublicBookingPage() {
  const params = useParams();
  const username = params.username as string;
  const slug = params.slug as string;

  const [profile, setProfile] = React.useState<PublicUserProfile | null>(null);
  const [eventType, setEventType] = React.useState<EventTypePublic | null>(
    null,
  );
  const [slots, setSlots] = React.useState<DaySlots[]>([]);
  const [step, setStep] = React.useState<BookingStep>("select");
  const [error, setError] = React.useState<string | null>(null);

  // Calendar state
  const [currentMonth, setCurrentMonth] = React.useState(() => new Date());
  const [selectedDate, setSelectedDate] = React.useState<string | null>(null);
  const [selectedSlot, setSelectedSlot] = React.useState<{
    startTime: string;
    endTime: string;
  } | null>(null);

  // Guest timezone
  const [guestTimezone, setGuestTimezone] = React.useState(
    () => Intl.DateTimeFormat().resolvedOptions().timeZone,
  );

  // Form state
  const [guestName, setGuestName] = React.useState("");
  const [guestEmail, setGuestEmail] = React.useState("");
  const [guestPhone, setGuestPhone] = React.useState("");
  const [customFieldValues, setCustomFieldValues] = React.useState<
    Record<string, string>
  >({});
  const [submitting, setSubmitting] = React.useState(false);

  // Booking result
  const [booking, setBooking] = React.useState<BookingPublic | null>(null);

  // Load event type and profile
  React.useEffect(() => {
    Promise.all([
      getPublicProfile(username),
      getPublicEventType(username, slug),
    ])
      .then(([p, et]) => {
        setProfile(p);
        setEventType(et);
      })
      .catch(() => setError("Event not found"));
  }, [username, slug]);

  // Fetch slots when month changes
  React.useEffect(() => {
    if (!eventType) return;
    const year = currentMonth.getFullYear();
    const month = currentMonth.getMonth();
    const dateFrom = `${year}-${String(month + 1).padStart(2, "0")}-01`;
    const lastDay = new Date(year, month + 1, 0).getDate();
    const dateTo = `${year}-${String(month + 1).padStart(2, "0")}-${String(lastDay).padStart(2, "0")}`;

    getAvailableSlots(username, slug, dateFrom, dateTo, guestTimezone)
      .then(setSlots)
      .catch(console.error);
  }, [eventType, currentMonth, guestTimezone, username, slug]);

  // Calendar helpers
  const year = currentMonth.getFullYear();
  const month = currentMonth.getMonth();
  const firstDayOfMonth = new Date(year, month, 1).getDay();
  const daysInMonth = new Date(year, month + 1, 0).getDate();

  const availableDates = new Set(slots.map((s) => s.date));

  function prevMonth() {
    setCurrentMonth((d) => new Date(d.getFullYear(), d.getMonth() - 1, 1));
    setSelectedDate(null);
    setSelectedSlot(null);
  }

  function nextMonth() {
    setCurrentMonth((d) => new Date(d.getFullYear(), d.getMonth() + 1, 1));
    setSelectedDate(null);
    setSelectedSlot(null);
  }

  function selectDate(day: number) {
    const dateStr = `${year}-${String(month + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
    setSelectedDate(dateStr);
    setSelectedSlot(null);
  }

  function selectSlot(slot: { startTime: string; endTime: string }) {
    setSelectedSlot(slot);
    setStep("form");
  }

  async function handleBooking() {
    if (!selectedSlot || !eventType || submitting) return;
    setSubmitting(true);
    try {
      const customData: Record<string, unknown> = {};
      for (const [key, value] of Object.entries(customFieldValues)) {
        if (value) customData[key] = value;
      }
      const result = await createPublicBooking(username, slug, {
        guestName,
        guestEmail,
        guestPhone: guestPhone || undefined,
        guestTimezone,
        startTime: selectedSlot.startTime,
        customFieldData:
          Object.keys(customData).length > 0 ? customData : undefined,
      });
      setBooking(result);
      setStep("confirmed");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Booking failed");
    } finally {
      setSubmitting(false);
    }
  }

  const selectedDaySlots = selectedDate
    ? slots.find((s) => s.date === selectedDate)?.slots ?? []
    : [];

  const morningSlots = selectedDaySlots.filter((s) => {
    const hour = new Date(s.startTime).getHours();
    return hour < 12;
  });
  const afternoonSlots = selectedDaySlots.filter((s) => {
    const hour = new Date(s.startTime).getHours();
    return hour >= 12;
  });

  if (error && !eventType) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <p className="text-muted-foreground">{error}</p>
      </div>
    );
  }

  if (!eventType || !profile) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <p className="text-muted-foreground">Loading...</p>
      </div>
    );
  }

  // ── Confirmed ──
  if (step === "confirmed" && booking) {
    return (
      <div className="mx-auto max-w-2xl px-4 py-12">
        <div className="text-center mb-8">
          <CheckCircle2 className="mx-auto size-16 text-emerald-500" />
          <h1 className="mt-4 text-2xl font-bold">This meeting is scheduled</h1>
          <p className="mt-2 text-muted-foreground">
            We sent an email with a calendar invitation with the details to
            everyone.
          </p>
        </div>

        <div className="rounded-lg border border-border p-6 space-y-4">
          <div className="flex gap-4">
            <span className="text-sm font-bold w-16">What</span>
            <span className="text-sm">
              {eventType.title} : {profile.displayName || username} &lt;&gt;{" "}
              {booking.guestName}
            </span>
          </div>
          <div className="flex gap-4">
            <span className="text-sm font-bold w-16">When</span>
            <div>
              <p className="text-sm">
                {new Date(booking.startTime).toLocaleString("en-US", {
                  month: "short",
                  day: "numeric",
                  year: "numeric",
                  hour: "2-digit",
                  minute: "2-digit",
                })}
              </p>
              <p className="text-xs text-muted-foreground">
                ({booking.guestTimezone})
              </p>
            </div>
          </div>
          <div className="flex gap-4">
            <span className="text-sm font-bold w-16">Who</span>
            <div className="space-y-1">
              <p className="text-sm">
                {profile.displayName || username}{" "}
                <span className="rounded bg-muted px-1.5 py-0.5 text-[10px]">
                  Host
                </span>
              </p>
              <p className="text-sm">{booking.guestName}</p>
            </div>
          </div>
        </div>

        <div className="mt-6 flex justify-center gap-3">
          <Button
            onClick={() => {
              setStep("select");
              setSelectedDate(null);
              setSelectedSlot(null);
              setBooking(null);
              setGuestName("");
              setGuestEmail("");
              setGuestPhone("");
              setCustomFieldValues({});
            }}
          >
            Schedule Another Meeting
          </Button>
        </div>

        <div className="mt-6 rounded-lg border border-border p-4 text-center">
          <p className="text-sm font-medium mb-3">Add to calendar</p>
          <div className="flex justify-center gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                const url = generateGoogleCalendarUrl({
                  title: `${eventType.title} : ${profile.displayName || username} <> ${booking.guestName}`,
                  startTime: booking.startTime,
                  endTime: booking.endTime,
                  description: `Booking with ${profile.displayName || username}`,
                });
                window.open(url, "_blank");
              }}
            >
              Google
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                downloadICS({
                  title: `${eventType.title} : ${profile.displayName || username} <> ${booking.guestName}`,
                  startTime: booking.startTime,
                  endTime: booking.endTime,
                  description: `Booking with ${profile.displayName || username}`,
                });
              }}
            >
              Outlook
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                downloadICS({
                  title: `${eventType.title} : ${profile.displayName || username} <> ${booking.guestName}`,
                  startTime: booking.startTime,
                  endTime: booking.endTime,
                  description: `Booking with ${profile.displayName || username}`,
                });
              }}
            >
              Apple
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                downloadICS({
                  title: `${eventType.title} : ${profile.displayName || username} <> ${booking.guestName}`,
                  startTime: booking.startTime,
                  endTime: booking.endTime,
                  description: `Booking with ${profile.displayName || username}`,
                });
              }}
            >
              Other
            </Button>
          </div>
        </div>
      </div>
    );
  }

  // ── Booking Form ──
  if (step === "form" && selectedSlot) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-12">
        <div className="grid grid-cols-1 md:grid-cols-2 gap-8">
          {/* Left: event info + selected time */}
          <div className="rounded-lg border border-border p-6">
            {profile.avatarUrl && (
              <img
                src={profile.avatarUrl}
                alt={profile.displayName || username}
                className="mx-auto size-16 rounded-full object-cover"
              />
            )}
            <h2 className="mt-3 text-center text-lg font-bold">
              {profile.displayName || username}
            </h2>
            <div className="mt-4 space-y-2">
              <div className="flex items-center gap-2 text-sm">
                <div className="size-3 rounded-full bg-primary" />
                {eventType.title}
              </div>
              <div className="flex items-center gap-2 text-sm text-muted-foreground">
                <Clock className="size-4" />
                {eventType.durationMinutes} minutes
              </div>
            </div>

            <div className="mt-4 rounded-lg bg-primary/5 border border-primary/20 p-3 space-y-1">
              <div className="flex items-center gap-2 text-sm text-primary font-medium">
                <Calendar className="size-4" />
                {new Date(selectedSlot.startTime).toLocaleDateString("en-US", {
                  month: "long",
                  day: "numeric",
                  year: "numeric",
                })}
              </div>
              <div className="flex items-center gap-2 text-sm text-primary">
                <Clock className="size-4" />
                {new Date(selectedSlot.startTime).toLocaleTimeString([], {
                  hour: "2-digit",
                  minute: "2-digit",
                })}
              </div>
              <p className="text-xs text-primary/70">{guestTimezone}</p>
            </div>

            <Button
              variant="outline"
              className="mt-3 w-full"
              onClick={() => setStep("select")}
            >
              Change Date & Time
            </Button>
          </div>

          {/* Right: form */}
          <div>
            <h2 className="text-lg font-semibold">Enter Your Details</h2>
            <div className="mt-4 space-y-4">
              <div>
                <Label>
                  Full Name <span className="text-destructive">*</span>
                </Label>
                <Input
                  value={guestName}
                  onChange={(e) => setGuestName(e.target.value)}
                  className="mt-1"
                />
              </div>
              <div>
                <Label>
                  Email Address <span className="text-destructive">*</span>
                </Label>
                <Input
                  type="email"
                  value={guestEmail}
                  onChange={(e) => setGuestEmail(e.target.value)}
                  className="mt-1"
                />
              </div>
              {eventType.location === "phone" && (
                <div>
                  <Label>
                    Phone Number <span className="text-destructive">*</span>
                  </Label>
                  <Input
                    type="tel"
                    value={guestPhone}
                    onChange={(e) => setGuestPhone(e.target.value)}
                    className="mt-1"
                    placeholder="Enter your phone number"
                  />
                  <p className="mt-1 text-xs text-muted-foreground">
                    The host will use this number to call you for the meeting
                  </p>
                </div>
              )}

              {/* Custom fields */}
              {eventType.customFields.length > 0 && (
                <div className="pt-2">
                  <h3 className="text-sm font-semibold mb-3">
                    Additional Information
                  </h3>
                  {eventType.customFields.map((cf) => {
                    const val = customFieldValues[cf.label] || "";
                    const setVal = (v: string) =>
                      setCustomFieldValues((prev) => ({
                        ...prev,
                        [cf.label]: v,
                      }));
                    return (
                      <div key={cf.id} className="mb-3">
                        <Label>
                          {cf.label}
                          {cf.required && (
                            <span className="text-destructive"> *</span>
                          )}
                        </Label>
                        {cf.fieldType === "textarea" ? (
                          <Textarea
                            value={val}
                            onChange={(e) => setVal(e.target.value)}
                            className="mt-1"
                          />
                        ) : cf.fieldType === "select" ? (
                          <select
                            value={val}
                            onChange={(e) => setVal(e.target.value)}
                            className="mt-1 h-9 w-full rounded-md border border-input bg-background px-3 text-sm"
                          >
                            <option value="">Select...</option>
                            {cf.options?.map((opt) => (
                              <option key={opt} value={opt}>
                                {opt}
                              </option>
                            ))}
                          </select>
                        ) : cf.fieldType === "radio" ? (
                          <div className="mt-1 space-y-1">
                            {cf.options?.map((opt) => (
                              <label
                                key={opt}
                                className="flex items-center gap-2"
                              >
                                <input
                                  type="radio"
                                  name={`cf-${cf.id}`}
                                  value={opt}
                                  checked={val === opt}
                                  onChange={() => setVal(opt)}
                                />
                                <span className="text-sm">{opt}</span>
                              </label>
                            ))}
                          </div>
                        ) : cf.fieldType === "checkbox" ? (
                          <label className="mt-1 flex items-center gap-2">
                            <input
                              type="checkbox"
                              checked={val === "true"}
                              onChange={(e) =>
                                setVal(e.target.checked ? "true" : "false")
                              }
                            />
                            <span className="text-sm">{cf.label}</span>
                          </label>
                        ) : (
                          <Input
                            type={
                              cf.fieldType === "phone"
                                ? "tel"
                                : cf.fieldType === "email"
                                  ? "email"
                                  : cf.fieldType === "number"
                                    ? "number"
                                    : cf.fieldType === "date"
                                      ? "date"
                                      : cf.fieldType === "url"
                                        ? "url"
                                        : "text"
                            }
                            value={val}
                            onChange={(e) => setVal(e.target.value)}
                            className="mt-1"
                            placeholder={
                              cf.fieldType === "phone"
                                ? "Enter your phone number"
                                : cf.fieldType === "email"
                                  ? "email@example.com"
                                  : cf.fieldType === "url"
                                    ? "https://..."
                                    : ""
                            }
                          />
                        )}
                      </div>
                    );
                  })}
                </div>
              )}

              {error && <p className="text-sm text-destructive">{error}</p>}

              <Button
                className="w-full"
                size="lg"
                onClick={() => void handleBooking()}
                disabled={
                  submitting || !guestName.trim() || !guestEmail.trim()
                }
              >
                {submitting ? "Confirming..." : "Confirm Booking"}
              </Button>
            </div>
          </div>
        </div>
      </div>
    );
  }

  // ── Date/Time Selection ──
  return (
    <div className="mx-auto max-w-5xl px-4 py-12">
      <div className="grid grid-cols-1 md:grid-cols-[280px_1fr_280px] gap-6">
        {/* Left: Event Info */}
        <div className="rounded-lg border border-border p-6">
          {profile.avatarUrl && (
            <img
              src={profile.avatarUrl}
              alt={profile.displayName || username}
              className="mx-auto size-16 rounded-full object-cover"
            />
          )}
          <h2 className="mt-3 text-center text-lg font-bold">
            {profile.displayName || username}
          </h2>

          <div className="mt-4 space-y-2">
            <div className="flex items-center gap-2 text-sm">
              <div className="size-3 rounded-full bg-primary" />
              {eventType.title}
            </div>
            <div className="flex items-center gap-2 text-sm text-muted-foreground">
              <Clock className="size-4" />
              {eventType.durationMinutes} minutes
            </div>
            {eventType.minNoticeHours > 0 && (
              <div className="flex items-center gap-2 text-sm text-orange-500">
                <Calendar className="size-4" />
                {eventType.minNoticeHours} hours notice required
              </div>
            )}
          </div>

          <div className="mt-4">
            <Label className="text-xs text-muted-foreground">
              Your Timezone
            </Label>
            <select
              value={guestTimezone}
              onChange={(e) => setGuestTimezone(e.target.value)}
              className="mt-1 h-9 w-full rounded-md border border-input bg-background px-2 text-xs"
            >
              {Intl.supportedValuesOf("timeZone").map((tz) => (
                <option key={tz} value={tz}>
                  {tz.replace(/_/g, " ")}
                </option>
              ))}
            </select>
          </div>
        </div>

        {/* Center: Calendar */}
        <div className="rounded-lg border border-border p-6">
          <h3 className="text-center font-semibold mb-4">Select Date</h3>

          {/* Month navigation */}
          <div className="flex items-center justify-between mb-4">
            <button onClick={prevMonth} className="rounded p-1 hover:bg-muted">
              <ChevronLeft className="size-5" />
            </button>
            <span className="text-sm font-medium">
              {MONTHS[month]} {year}
            </span>
            <button onClick={nextMonth} className="rounded p-1 hover:bg-muted">
              <ChevronRight className="size-5" />
            </button>
          </div>

          {/* Day headers */}
          <div className="grid grid-cols-7 text-center mb-2">
            {DAY_HEADERS.map((d) => (
              <div
                key={d}
                className="text-xs font-medium text-muted-foreground py-1"
              >
                {d}
              </div>
            ))}
          </div>

          {/* Calendar grid */}
          <div className="grid grid-cols-7 text-center">
            {/* Empty cells for offset */}
            {Array.from({ length: firstDayOfMonth }).map((_, i) => (
              <div key={`empty-${i}`} className="py-2" />
            ))}
            {/* Day cells */}
            {Array.from({ length: daysInMonth }).map((_, i) => {
              const day = i + 1;
              const dateStr = `${year}-${String(month + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
              const isAvailable = availableDates.has(dateStr);
              const isSelected = selectedDate === dateStr;
              const isToday =
                new Date().toISOString().split("T")[0] === dateStr;

              return (
                <button
                  key={day}
                  onClick={() => isAvailable && selectDate(day)}
                  disabled={!isAvailable}
                  className={`py-2 text-sm rounded-lg transition-colors ${
                    isSelected
                      ? "bg-foreground text-background font-bold"
                      : isToday
                        ? "bg-primary text-primary-foreground font-bold"
                        : isAvailable
                          ? "bg-muted hover:bg-accent font-medium cursor-pointer"
                          : "text-muted-foreground/40 cursor-default"
                  }`}
                >
                  {day}
                </button>
              );
            })}
          </div>
        </div>

        {/* Right: Time Slots */}
        <div className="rounded-lg border border-border p-6">
          {selectedDate ? (
            <>
              <h3 className="font-semibold mb-1">
                Available Times -{" "}
                {new Date(selectedDate + "T00:00:00").toLocaleDateString(
                  "en-US",
                  { weekday: "short", month: "short", day: "numeric" },
                )}
              </h3>
              <p className="text-xs text-muted-foreground mb-4">
                {new Date(selectedDate + "T00:00:00").toLocaleDateString(
                  "en-US",
                  { weekday: "long", month: "long", day: "numeric" },
                )}{" "}
                &middot; {selectedDaySlots.length} available times
              </p>

              <div className="space-y-4 max-h-[400px] overflow-y-auto">
                {morningSlots.length > 0 && (
                  <div>
                    <p className="text-xs font-medium text-muted-foreground mb-2">
                      MORNING
                    </p>
                    <div className="space-y-2">
                      {morningSlots.map((slot, i) => (
                        <button
                          key={i}
                          onClick={() => selectSlot(slot)}
                          className="flex w-full items-center justify-center gap-2 rounded-lg border border-border py-2.5 text-sm hover:bg-accent/50 transition-colors"
                        >
                          <Clock className="size-4 text-muted-foreground" />
                          {new Date(slot.startTime).toLocaleTimeString([], {
                            hour: "2-digit",
                            minute: "2-digit",
                          })}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
                {afternoonSlots.length > 0 && (
                  <div>
                    <p className="text-xs font-medium text-muted-foreground mb-2">
                      AFTERNOON
                    </p>
                    <div className="space-y-2">
                      {afternoonSlots.map((slot, i) => (
                        <button
                          key={i}
                          onClick={() => selectSlot(slot)}
                          className="flex w-full items-center justify-center gap-2 rounded-lg border border-border py-2.5 text-sm hover:bg-accent/50 transition-colors"
                        >
                          <Clock className="size-4 text-muted-foreground" />
                          {new Date(slot.startTime).toLocaleTimeString([], {
                            hour: "2-digit",
                            minute: "2-digit",
                          })}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
                {selectedDaySlots.length === 0 && (
                  <p className="py-8 text-center text-sm text-muted-foreground">
                    No available times
                  </p>
                )}
              </div>
            </>
          ) : (
            <div className="flex flex-col items-center justify-center py-12 text-center">
              <Calendar className="size-8 text-muted-foreground/30" />
              <p className="mt-3 text-sm text-muted-foreground">
                Select a date to see available times
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
