"use client";

import Link from "next/link";
import * as React from "react";
import { useParams } from "next/navigation";
import {
  ArrowLeft,
  Calendar,
  Clock,
  Mail,
  Phone,
  User,
  FileText,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useAuth } from "@/features/auth/hooks/auth-context";
import {
  getBooking,
  cancelBooking,
  getMeetingSummary,
  getMeetingTranscript,
  type BookingSummaryResponse,
  type BookingTranscriptResponse,
} from "@/features/calendar/api/calendar-api";
import type { BookingPublic } from "@/features/calendar/types/calendar-types";

export default function BookingDetailPage() {
  const params = useParams();
  const { state } = useAuth();
  const id = params.id as string;
  const [booking, setBooking] = React.useState<BookingPublic | null>(null);
  const [transcript, setTranscript] = React.useState<BookingTranscriptResponse | null>(null);
  const [summary, setSummary] = React.useState<BookingSummaryResponse | null>(null);

  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    async function load() {
      try {
        const [b, t, s] = await Promise.all([
          getBooking(id),
          getMeetingTranscript(id).catch(() => null),
          getMeetingSummary(id).catch(() => null),
        ]);
        setBooking(b);
        if (t) setTranscript(t);
        if (s) setSummary(s);
      } catch (e) {
        console.error(e);
      }
    }
    void load();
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
          <Tabs defaultValue="details">
            <TabsList>
              <TabsTrigger value="details">Details</TabsTrigger>
              <TabsTrigger value="transcript">Transcript</TabsTrigger>
              <TabsTrigger value="summary">Summary</TabsTrigger>
            </TabsList>

            <TabsContent value="details">
              <div className="mt-4 rounded-lg border border-border p-6 space-y-4">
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
                  <div className="mt-4 rounded-lg border border-border p-6">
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
            </TabsContent>

            <TabsContent value="transcript">
              <div className="mt-4 rounded-lg border border-border p-6 space-y-3">
                <div className="flex items-center gap-2">
                  <FileText className="size-4 text-muted-foreground" />
                  <h3 className="text-sm font-semibold">Transcript</h3>
                </div>
                {!transcript && (
                  <p className="text-sm text-muted-foreground">
                    No transcript available yet.
                  </p>
                )}
                {transcript && (
                  <>
                    <p className="text-xs text-muted-foreground">
                      Status: {transcript.status}
                    </p>
                    {transcript.transcript ? (
                      <p className="whitespace-pre-wrap text-sm">
                        {transcript.transcript}
                      </p>
                    ) : (
                      <p className="text-sm text-muted-foreground">
                        Transcript is not ready yet.
                      </p>
                    )}
                  </>
                )}
              </div>
            </TabsContent>

            <TabsContent value="summary">
              <div className="mt-4 rounded-lg border border-border p-6 space-y-3">
                <div className="flex items-center gap-2">
                  <FileText className="size-4 text-muted-foreground" />
                  <h3 className="text-sm font-semibold">AI Summary</h3>
                </div>
                {!summary && (
                  <p className="text-sm text-muted-foreground">
                    No summary available yet.
                  </p>
                )}
                {summary && (
                  <div className="space-y-3 text-sm">
                    {Array.isArray(summary.summary?.summary) &&
                      summary.summary.summary.length > 0 && (
                        <div>
                          <p className="text-xs font-semibold text-muted-foreground">
                            Summary
                          </p>
                          <ul className="mt-1 list-disc pl-4 space-y-1">
                            {summary.summary.summary.map((item, idx) => (
                              <li key={idx}>{String(item)}</li>
                            ))}
                          </ul>
                        </div>
                      )}
                    {Array.isArray(summary.summary?.keyPoints) &&
                      summary.summary.keyPoints.length > 0 && (
                        <div>
                          <p className="text-xs font-semibold text-muted-foreground">
                            Key Points
                          </p>
                          <ul className="mt-1 list-disc pl-4 space-y-1">
                            {summary.summary.keyPoints.map((item, idx) => (
                              <li key={idx}>{String(item)}</li>
                            ))}
                          </ul>
                        </div>
                      )}
                    {Array.isArray(summary.summary?.decisions) &&
                      summary.summary.decisions.length > 0 && (
                        <div>
                          <p className="text-xs font-semibold text-muted-foreground">
                            Decisions
                          </p>
                          <ul className="mt-1 list-disc pl-4 space-y-1">
                            {summary.summary.decisions.map((item, idx) => (
                              <li key={idx}>{String(item)}</li>
                            ))}
                          </ul>
                        </div>
                      )}
                    {Array.isArray(summary.summary?.actionItems) &&
                      summary.summary.actionItems.length > 0 && (
                        <div>
                          <p className="text-xs font-semibold text-muted-foreground">
                            Action Items
                          </p>
                          <ul className="mt-1 list-disc pl-4 space-y-1">
                            {summary.summary.actionItems.map(
                              (item: any, idx: number) => (
                                <li key={idx}>
                                  {item.owner ? (
                                    <span className="font-semibold">
                                      {item.owner}:{" "}
                                    </span>
                                  ) : null}
                                  {String(item.text ?? "")}
                                </li>
                              ),
                            )}
                          </ul>
                        </div>
                      )}
                  </div>
                )}
              </div>
            </TabsContent>
          </Tabs>
        </div>
      </ScrollArea>
    </div>
  );
}
