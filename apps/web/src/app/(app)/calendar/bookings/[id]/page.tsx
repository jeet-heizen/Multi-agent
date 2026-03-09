"use client";

import Link from "next/link";
import * as React from "react";
import { useParams } from "next/navigation";
import { ArrowLeft, Calendar, Clock, Mail, MapPin, Phone, User } from "lucide-react";

import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { useAuth } from "@/features/auth/hooks/auth-context";
import { getBooking, cancelBooking } from "@/features/calendar/api/calendar-api";
import type { BookingPublic } from "@/features/calendar/types/calendar-types";

export default function BookingDetailPage() {
  const params = useParams();
  const { state } = useAuth();
  const id = params.id as string;
  const [booking, setBooking] = React.useState<BookingPublic | null>(null);

  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    getBooking(id).then(setBooking).catch(console.error);
  }, [state.status, id]);

  async function handleCancel() {
    if (!confirm("Cancel this booking?")) return;
    try {
      const updated = await cancelBooking(id);
      setBooking(updated);
    } catch (e) {
      console.error(e);
    }
  }

  if (!booking) {
    return (
      <div className="flex h-full items-center justify-center">
        <p className="text-sm text-muted-foreground">Loading...</p>
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col">
      <header className="flex items-center justify-between border-b border-border px-6 py-3">
        <Link href="/calendar/bookings">
          <Button variant="ghost" size="sm" className="gap-1">
            <ArrowLeft className="size-4" />
            Back to Bookings
          </Button>
        </Link>
        {booking.status === "confirmed" && (
          <Button
            variant="destructive"
            size="sm"
            onClick={() => void handleCancel()}
          >
            Cancel Booking
          </Button>
        )}
      </header>

      <ScrollArea className="flex-1 min-h-0">
        <div className="mx-auto max-w-2xl p-6 space-y-6">
          <div className="rounded-lg border border-border p-6 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-semibold">
                {booking.eventTitle || "Meeting"}
              </h2>
              <span
                className={`rounded-full px-3 py-1 text-xs font-medium ${
                  booking.status === "confirmed"
                    ? "bg-emerald-500/15 text-emerald-500"
                    : booking.status === "cancelled"
                      ? "bg-destructive/15 text-destructive"
                      : "bg-muted text-muted-foreground"
                }`}
              >
                {booking.status.charAt(0).toUpperCase() + booking.status.slice(1)}
              </span>
            </div>

            <div className="grid gap-3">
              <div className="flex items-center gap-3">
                <Calendar className="size-4 text-muted-foreground" />
                <span className="text-sm">
                  {new Date(booking.startTime).toLocaleDateString("en-US", {
                    weekday: "long",
                    year: "numeric",
                    month: "long",
                    day: "numeric",
                  })}
                </span>
              </div>
              <div className="flex items-center gap-3">
                <Clock className="size-4 text-muted-foreground" />
                <span className="text-sm">
                  {new Date(booking.startTime).toLocaleTimeString([], {
                    hour: "2-digit",
                    minute: "2-digit",
                  })}{" "}
                  -{" "}
                  {new Date(booking.endTime).toLocaleTimeString([], {
                    hour: "2-digit",
                    minute: "2-digit",
                  })}{" "}
                  ({booking.guestTimezone})
                </span>
              </div>
              <div className="flex items-center gap-3">
                <User className="size-4 text-muted-foreground" />
                <span className="text-sm">{booking.guestName}</span>
              </div>
              <div className="flex items-center gap-3">
                <Mail className="size-4 text-muted-foreground" />
                <span className="text-sm">{booking.guestEmail}</span>
              </div>
              {booking.guestPhone && (
                <div className="flex items-center gap-3">
                  <Phone className="size-4 text-muted-foreground" />
                  <span className="text-sm">{booking.guestPhone}</span>
                </div>
              )}
            </div>
          </div>

          {booking.customFieldData &&
            Object.keys(booking.customFieldData).length > 0 && (
              <div className="rounded-lg border border-border p-6">
                <h3 className="text-sm font-semibold mb-3">
                  Additional Information
                </h3>
                <div className="space-y-2">
                  {Object.entries(booking.customFieldData).map(
                    ([key, value]) => (
                      <div key={key}>
                        <p className="text-xs text-muted-foreground">{key}</p>
                        <p className="text-sm">{String(value)}</p>
                      </div>
                    ),
                  )}
                </div>
              </div>
            )}
        </div>
      </ScrollArea>
    </div>
  );
}
