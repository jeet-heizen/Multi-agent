"use client";

import Link from "next/link";
import * as React from "react";
import { useRouter } from "next/navigation";
import { Calendar, XCircle } from "lucide-react";

import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useAuth } from "@/features/auth/hooks/auth-context";
import { listBookings, cancelBooking } from "@/features/calendar/api/calendar-api";
import type { BookingPublic } from "@/features/calendar/types/calendar-types";

function statusColor(status: string) {
  if (status === "confirmed") return "text-emerald-500";
  if (status === "cancelled") return "text-destructive";
  return "text-muted-foreground";
}

export default function BookingsPage() {
  const router = useRouter();
  const { state } = useAuth();
  const [bookings, setBookings] = React.useState<BookingPublic[]>([]);
  const [tab, setTab] = React.useState("all");

  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    listBookings().then(setBookings).catch(console.error);
  }, [state.status]);

  const now = new Date();
  const filtered = React.useMemo(() => {
    if (tab === "all") return bookings;
    if (tab === "upcoming")
      return bookings.filter(
        (b) => b.status === "confirmed" && new Date(b.startTime) > now,
      );
    if (tab === "completed")
      return bookings.filter(
        (b) =>
          b.status === "completed" ||
          (b.status === "confirmed" && new Date(b.endTime) < now),
      );
    if (tab === "cancelled")
      return bookings.filter((b) => b.status === "cancelled");
    return bookings;
  }, [bookings, tab]);

  async function handleCancel(bookingId: string) {
    if (!confirm("Cancel this booking?")) return;
    try {
      const updated = await cancelBooking(bookingId);
      setBookings((prev) =>
        prev.map((b) => (b.id === bookingId ? updated : b)),
      );
    } catch (e) {
      console.error(e);
    }
  }

  return (
    <div className="flex h-full flex-col">
      <header className="border-b border-border px-6 py-4">
        <div className="flex items-center gap-2 text-sm text-muted-foreground">
          <Link href="/chat" className="hover:text-foreground">Home</Link>
          <span>/</span>
          <Link href="/calendar" className="hover:text-foreground">Calendar</Link>
          <span>/</span>
          <span className="text-foreground">Bookings</span>
        </div>
        <h1 className="mt-1 text-2xl font-bold">Bookings</h1>
        <p className="text-sm text-muted-foreground">
          View and manage your scheduled meetings
        </p>
      </header>

      <div className="px-6 pt-4">
        <Tabs value={tab} onValueChange={setTab}>
          <TabsList>
            <TabsTrigger value="all">All</TabsTrigger>
            <TabsTrigger value="upcoming">Upcoming</TabsTrigger>
            <TabsTrigger value="completed">Completed</TabsTrigger>
            <TabsTrigger value="cancelled">Cancelled</TabsTrigger>
          </TabsList>
        </Tabs>
      </div>

      <ScrollArea className="flex-1 min-h-0">
        <div className="mx-auto max-w-3xl p-6">
          <div className="space-y-3">
            {filtered.map((b) => (
              <div
                key={b.id}
                className="flex items-center justify-between rounded-lg border border-border p-4"
              >
                <div className="flex items-center gap-3">
                  <Calendar className="size-5 text-muted-foreground" />
                  <div>
                    <p className="text-sm font-medium">
                      {b.eventTitle || "Meeting"}
                    </p>
                    <p className="text-xs text-muted-foreground">
                      {b.guestName} &middot;{" "}
                      {new Date(b.startTime).toLocaleDateString()}
                    </p>
                  </div>
                </div>
                <div className="flex items-center gap-3">
                  <div className="text-right">
                    <span
                      className={`text-xs font-medium ${statusColor(b.status)}`}
                    >
                      {b.status.charAt(0).toUpperCase() + b.status.slice(1)}
                    </span>
                    <p className="text-xs text-muted-foreground">
                      {new Date(b.startTime).toLocaleTimeString([], {
                        hour: "2-digit",
                        minute: "2-digit",
                      })}
                    </p>
                  </div>
                  {b.status === "confirmed" && (
                    <button
                      onClick={() => void handleCancel(b.id)}
                      className="rounded p-1 hover:bg-muted"
                      title="Cancel booking"
                    >
                      <XCircle className="size-4 text-muted-foreground hover:text-destructive" />
                    </button>
                  )}
                </div>
              </div>
            ))}
            {filtered.length === 0 && (
              <p className="py-12 text-center text-sm text-muted-foreground">
                No bookings found
              </p>
            )}
          </div>
        </div>
      </ScrollArea>
    </div>
  );
}
