"use client";

import Link from "next/link";
import * as React from "react";
import { useRouter } from "next/navigation";
import {
  Calendar,
  Play,
  RefreshCw,
  Users,
  FileText,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useAuth } from "@/features/auth/hooks/auth-context";
import {
  deployMeeting,
  deployStandaloneMeeting,
  listBookings,
  listMeetingDeployments,
  syncMeeting,
  syncMeetingDeployment,
} from "@/features/calendar/api/calendar-api";
import type {
  BookingPublic,
  MeetingDeploymentPublic,
} from "@/features/calendar/types/calendar-types";

export default function MeetingAgentPage() {
  const { state } = useAuth();
  const router = useRouter();

  const [bookings, setBookings] = React.useState<BookingPublic[]>([]);
  const [deployments, setDeployments] = React.useState<MeetingDeploymentPublic[]>([]);
  const [, setLoading] = React.useState(false);

  const [deployMeetingUrl, setDeployMeetingUrl] = React.useState("");
  const [deployBotName, setDeployBotName] = React.useState("");
  const [deployBookingId, setDeployBookingId] = React.useState<string>("");
  const [deployBusy, setDeployBusy] = React.useState(false);
  const [deployError, setDeployError] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    async function load() {
      setLoading(true);
      try {
        const [b, d] = await Promise.all([
          listBookings(),
          listMeetingDeployments(),
        ]);
        setBookings(b);
        setDeployments(d);
      } catch (e) {
        console.error(e);
      } finally {
        setLoading(false);
      }
    }
    void load();
  }, [state.status]);

  const upcoming = React.useMemo(
    () =>
      bookings.filter(
        (b) =>
          b.status === "confirmed" && new Date(b.startTime) > new Date(),
      ),
    [bookings],
  );

  const withRecordings = React.useMemo(
    () =>
      bookings.filter((b) => b.recordingStatus === "available").length +
      deployments.filter((d) => d.recordingStatus === "available").length,
    [bookings, deployments],
  );

  const withSummaries = React.useMemo(
    () => bookings.filter((b) => !!b.summaryJson),
    [bookings],
  );

  async function handleDeployBot() {
    if (!deployMeetingUrl.trim()) return;
    setDeployBusy(true);
    setDeployError(null);
    try {
      const meetingUrl = deployMeetingUrl.trim();
      const botName = deployBotName.trim() || undefined;

      if (deployBookingId.trim()) {
        const updated = await deployMeeting(
          deployBookingId.trim(),
          meetingUrl,
          botName,
        );
        setBookings((prev) =>
          prev.map((b) => (b.id === updated.id ? updated : b)),
        );
      } else {
        const deployment = await deployStandaloneMeeting(meetingUrl, botName);
        setDeployments((prev) => [deployment, ...prev]);
      }

      setDeployMeetingUrl("");
      setDeployBotName("");
      setDeployBookingId("");
    } catch (e) {
      setDeployError(
        e instanceof Error ? e.message : "Failed to deploy meeting bot",
      );
    } finally {
      setDeployBusy(false);
    }
  }

  async function handleSyncBooking(bookingId: string) {
    try {
      const updated = await syncMeeting(bookingId);
      setBookings((prev) =>
        prev.map((b) => (b.id === updated.id ? updated : b)),
      );
    } catch (e) {
      console.error(e);
    }
  }

  async function handleSyncDeployment(deploymentId: string) {
    try {
      const updated = await syncMeetingDeployment(deploymentId);
      setDeployments((prev) =>
        prev.map((d) => (d.id === updated.id ? updated : d)),
      );
    } catch (e) {
      console.error(e);
    }
  }

  return (
    <div className="flex h-full flex-col">
      {/* Header */}
      <header className="flex items-center justify-between border-b border-border px-6 py-4">
        <div>
          <div className="flex items-center gap-2 text-sm text-muted-foreground">
            <Link href="/chat" className="hover:text-foreground">
              Home
            </Link>
            <span>/</span>
            <span className="text-foreground">Meeting Agent</span>
          </div>
          <h1 className="mt-1 text-2xl font-bold">Meeting Agent</h1>
          <p className="text-sm text-muted-foreground">
            Deploy the meeting bot, track recordings, and review transcripts and
            AI summaries.
          </p>
        </div>
        <Button
          variant="outline"
          className="gap-2"
          onClick={() => router.push("/calendar")}
        >
          <Calendar className="size-4" />
          Open Calendar
        </Button>
      </header>

      <Tabs defaultValue="deploy" className="flex-1 min-h-0 flex flex-col">
        <div className="border-b border-border px-6 pt-3">
          <TabsList>
            <TabsTrigger value="deploy">Deploy Bot</TabsTrigger>
            <TabsTrigger value="meetings">Meetings</TabsTrigger>
            <TabsTrigger value="summaries">Summaries</TabsTrigger>
          </TabsList>
        </div>

        <TabsContent value="deploy" className="flex-1 min-h-0 mt-0">
          <ScrollArea className="h-full">
            <div className="mx-auto max-w-5xl p-6 space-y-8">
              {/* Stats cards */}
              <div className="grid grid-cols-3 gap-4">
                <div className="rounded-lg border border-border p-4">
                  <div className="flex items-center justify-between">
                    <span className="text-sm text-muted-foreground">
                      Upcoming meetings
                    </span>
                    <Users className="size-4 text-muted-foreground" />
                  </div>
                  <p className="mt-2 text-3xl font-bold">{upcoming.length}</p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    Meetings that could use the meeting bot
                  </p>
                </div>
                <div className="rounded-lg border border-border p-4">
                  <div className="flex items-center justify-between">
                    <span className="text-sm text-muted-foreground">
                      With recordings
                    </span>
                    <Play className="size-4 text-muted-foreground" />
                  </div>
                  <p className="mt-2 text-3xl font-bold">
                    {withRecordings}
                  </p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    Meetings where the meeting bot has a recording
                  </p>
                </div>
                <div className="rounded-lg border border-border p-4">
                  <div className="flex items-center justify-between">
                    <span className="text-sm text-muted-foreground">
                      With summaries
                    </span>
                    <FileText className="size-4 text-muted-foreground" />
                  </div>
                  <p className="mt-2 text-3xl font-bold">
                    {withSummaries.length}
                  </p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    Meetings that already have AI-generated summaries
                  </p>
                </div>
              </div>

              {/* Manual deploy form */}
              <div className="rounded-lg border border-border p-6 space-y-4">
                <h2 className="text-lg font-semibold">Deploy bot manually</h2>
                <p className="text-sm text-muted-foreground">
                  Paste any meeting link (Google Meet, Zoom, etc.) and choose a
                  bot name. By default the bot will be named
                  {" "}
                  <code>&lt;Your first name&gt; Pags Notetaker</code>.
                </p>
                <div className="space-y-3">
                  <div className="space-y-1">
                    <label className="text-xs font-medium text-muted-foreground">
                      Meeting link
                    </label>
                    <Input
                      placeholder="https://meet.google.com/abc-defg-hij"
                      value={deployMeetingUrl}
                      onChange={(e) => setDeployMeetingUrl(e.target.value)}
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="text-xs font-medium text-muted-foreground">
                      Bot name (optional)
                    </label>
                    <Input
                      placeholder="John Pags Notetaker"
                      value={deployBotName}
                      onChange={(e) => setDeployBotName(e.target.value)}
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="text-xs font-medium text-muted-foreground">
                      Attach to booking (optional, booking ID)
                    </label>
                    <Input
                      placeholder="Leave blank if you donot have one"
                      value={deployBookingId}
                      onChange={(e) => setDeployBookingId(e.target.value)}
                    />
                  </div>
                  {deployError && (
                    <p className="text-xs text-destructive">{deployError}</p>
                  )}
                  <Button
                    className="mt-1"
                    onClick={() => void handleDeployBot()}
                    disabled={deployBusy || !deployMeetingUrl.trim()}
                  >
                    <Play className="mr-2 size-4" />
                    {deployBusy ? "Deploying..." : "Deploy Bot"}
                  </Button>
                </div>
              </div>

              {/* Upcoming meetings list */}
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <h2 className="text-lg font-semibold">Upcoming meetings</h2>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => router.push("/calendar/bookings")}
                  >
                    View all bookings
                  </Button>
                </div>
                <div className="space-y-2">
                  {upcoming.length === 0 && (
                    <p className="py-4 text-sm text-muted-foreground">
                      No upcoming meetings found.
                    </p>
                  )}
                  {upcoming.slice(0, 5).map((b) => (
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
                            {b.guestName} ·
                            {" "}
                            {new Date(b.startTime).toLocaleString()}
                          </p>
                        </div>
                      </div>
                      <div className="flex items-center gap-2">
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => router.push(`/calendar/bookings/${b.id}`)}
                        >
                          Details
                        </Button>
                        <Button
                          variant="outline"
                          size="icon"
                          onClick={() => void handleSyncBooking(b.id)}
                          title="Sync recording status"
                        >
                          <RefreshCw className="size-4" />
                        </Button>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </ScrollArea>
        </TabsContent>

        <TabsContent value="meetings" className="flex-1 min-h-0 mt-0">
          <ScrollArea className="h-full">
            <div className="mx-auto max-w-5xl p-6 space-y-4">
              <h2 className="text-lg font-semibold">Meetings overview</h2>
              <div className="space-y-2">
                {bookings.length === 0 && deployments.length === 0 && (
                  <p className="py-4 text-sm text-muted-foreground">
                    No meetings or standalone deployments yet.
                  </p>
                )}
                {bookings.map((b) => (
                  <div
                    key={b.id}
                    className="flex items-center justify-between rounded-lg border border-border p-4 cursor-pointer hover:bg-muted/40 transition-colors"
                    onClick={() => router.push(`/meeting/${b.id}`)}
                  >
                    <div className="flex items-center gap-3">
                      <Calendar className="size-5 text-muted-foreground" />
                      <div>
                        <p className="text-sm font-medium">
                          {b.eventTitle || "Meeting"}
                        </p>
                        <p className="text-xs text-muted-foreground">
                          {b.guestName} ·{" "}
                          {new Date(b.startTime).toLocaleString()}
                        </p>
                        <p className="mt-1 text-xs text-muted-foreground">
                          Bot:{" "}
                          {b.meetingDeploymentId
                            ? b.meetingBotName || "Deployed"
                            : "Not deployed"}
                          {" · Recording: "}
                          {b.recordingStatus || "pending"}
                        </p>
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      {(b.summaryJson || b.transcriptJson) && (
                        <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-xs font-medium text-emerald-600">
                          {b.summaryJson ? "Summary ready" : "Transcript ready"}
                        </span>
                      )}
                      <Button
                        variant="outline"
                        size="icon"
                        onClick={(e) => {
                          e.stopPropagation();
                          void handleSyncBooking(b.id);
                        }}
                        title="Sync recording status"
                      >
                        <RefreshCw className="size-4" />
                      </Button>
                    </div>
                  </div>
                ))}

                {deployments.length > 0 && (
                  <>
                    <h3 className="mt-6 text-sm font-semibold text-muted-foreground">
                      Standalone deployments
                    </h3>
                    {deployments.map((d) => (
                      <div
                        key={d.id}
                        className="flex items-center justify-between rounded-lg border border-border p-4 cursor-pointer hover:bg-muted/40 transition-colors"
                        onClick={() => router.push(`/meeting/deployment/${d.id}`)}
                      >
                        <div className="min-w-0">
                          <p className="text-sm font-medium truncate">
                            {d.meetingUrl}
                          </p>
                          <p className="text-xs text-muted-foreground">
                            Bot: {d.botName || "Pags Notetaker"}
                          </p>
                          <p className="text-xs text-muted-foreground">
                            Recording: {d.recordingStatus || "pending"}
                          </p>
                        </div>
                        <div className="flex items-center gap-2">
                          {(d.summaryJson || d.transcriptJson) && (
                            <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-xs font-medium text-emerald-600">
                              {d.summaryJson ? "Summary ready" : "Transcript ready"}
                            </span>
                          )}
                          <Button
                            variant="outline"
                            size="icon"
                            onClick={(e) => {
                              e.stopPropagation();
                              void handleSyncDeployment(d.id);
                            }}
                            title="Sync recording status"
                          >
                            <RefreshCw className="size-4" />
                          </Button>
                        </div>
                      </div>
                    ))}
                  </>
                )}
              </div>
            </div>
          </ScrollArea>
        </TabsContent>

        <TabsContent value="summaries" className="flex-1 min-h-0 mt-0">
          <ScrollArea className="h-full">
            <div className="mx-auto max-w-5xl p-6 space-y-4">
              <h2 className="text-lg font-semibold">Meeting summaries</h2>
              <div className="space-y-2">
                {withSummaries.length === 0 && (
                  <p className="py-4 text-sm text-muted-foreground">
                    No summaries yet. Once transcriptions complete, summaries
                    will appear here.
                  </p>
                )}
                {withSummaries.map((b) => (
                  <div
                    key={b.id}
                    className="flex items-center justify-between rounded-lg border border-border p-4"
                  >
                    <div>
                      <p className="text-sm font-medium">
                        {b.eventTitle || "Meeting"}
                      </p>
                      <p className="text-xs text-muted-foreground">
                        {new Date(b.startTime).toLocaleString()}
                      </p>
                    </div>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => router.push(`/calendar/bookings/${b.id}`)}
                    >
                      View summary
                    </Button>
                  </div>
                ))}
              </div>
            </div>
          </ScrollArea>
        </TabsContent>
      </Tabs>
    </div>
  );
}

