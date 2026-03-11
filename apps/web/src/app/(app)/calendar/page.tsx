"use client";

import Link from "next/link";
import * as React from "react";
import {
  Calendar,
  CalendarDays,
  Clock,
  ExternalLink,
  Link2,
  Settings,
  Users,
  CheckCircle2,
  ArrowRight,
  Save,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ScrollArea } from "@/components/ui/scroll-area";
import { useAuth } from "@/features/auth/hooks/auth-context";
import { getDashboardStats } from "@/features/calendar/api/calendar-api";
import { listBookings } from "@/features/calendar/api/calendar-api";
import type {
  CalendarDashboardStats,
  BookingPublic,
} from "@/features/calendar/types/calendar-types";
import { apiFetch } from "@/lib/api";

export default function CalendarDashboardPage() {
  const { state } = useAuth();
  const [stats, setStats] = React.useState<CalendarDashboardStats | null>(null);
  const [recentBookings, setRecentBookings] = React.useState<BookingPublic[]>(
    [],
  );
  const [username, setUsername] = React.useState<string | null>(null);
  const [usernameInput, setUsernameInput] = React.useState("");
  const [usernameSaving, setUsernameSaving] = React.useState(false);
  const [usernameError, setUsernameError] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    async function load() {
      const [s, b, me] = await Promise.all([
        getDashboardStats(),
        listBookings(),
        apiFetch<{
          username: string | null;
          displayName: string | null;
        }>("/me"),
      ]);
      setStats(s);
      setRecentBookings(b.slice(0, 5));
      setUsername(me.username);
      if (!me.username) setUsernameInput("");
    }
    load().catch(console.error);
  }, [state.status]);

  async function handleSetUsername() {
    if (!usernameInput.trim()) return;
    setUsernameSaving(true);
    setUsernameError(null);
    try {
      await apiFetch("/calendar/username", {
        method: "PATCH",
        body: { username: usernameInput.toLowerCase().trim() },
      });
      setUsername(usernameInput.toLowerCase().trim());
    } catch (e) {
      setUsernameError(e instanceof Error ? e.message : "Failed to set username");
    } finally {
      setUsernameSaving(false);
    }
  }

  const statCards = stats
    ? [
        {
          label: "Event Types",
          value: stats.eventTypeCount,
          sub: "Active meeting types",
          icon: Settings,
        },
        {
          label: "Total Bookings",
          value: stats.totalBookings,
          sub: "All time bookings",
          icon: CalendarDays,
        },
        {
          label: "Upcoming",
          value: stats.upcoming,
          sub: "Scheduled meetings",
          icon: Clock,
        },
        {
          label: "Completed",
          value: stats.completed,
          sub: "Finished meetings",
          icon: CheckCircle2,
        },
      ]
    : [];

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
            <span className="text-foreground">Calendar</span>
          </div>
          <h1 className="mt-1 text-2xl font-bold">Calendar</h1>
          <p className="text-sm text-muted-foreground">
            Manage your meetings, availability, and booking preferences
          </p>
        </div>
        {username && (
          <Link href={`/cal/${username}`} target="_blank">
            <Button variant="outline" className="gap-2">
              <ExternalLink className="size-4" />
              Preview Public Page
            </Button>
          </Link>
        )}
      </header>

      <ScrollArea className="flex-1 min-h-0">
        <div className="mx-auto max-w-5xl p-6 space-y-8">
          {/* Username setup */}
          {username === null && stats !== null && (
            <div className="rounded-lg border border-primary/30 bg-primary/5 p-4">
              <h3 className="text-sm font-semibold">Set your booking URL</h3>
              <p className="mt-1 text-xs text-muted-foreground">
                Choose a username for your public booking page
              </p>
              <div className="mt-3 flex items-center gap-2">
                <span className="text-sm text-muted-foreground">
                  pags.ai/cal/
                </span>
                <Input
                  value={usernameInput}
                  onChange={(e) => setUsernameInput(e.target.value)}
                  placeholder="your-username"
                  className="h-9 w-48"
                />
                <Button
                  size="sm"
                  onClick={() => void handleSetUsername()}
                  disabled={usernameSaving || !usernameInput.trim()}
                >
                  <Save className="mr-1 size-3.5" />
                  Save
                </Button>
              </div>
              {usernameError && (
                <p className="mt-2 text-xs text-destructive">{usernameError}</p>
              )}
            </div>
          )}

          {/* Stats */}
          <div className="grid grid-cols-4 gap-4">
            {statCards.map((card) => (
              <div
                key={card.label}
                className="rounded-lg border border-border p-4"
              >
                <div className="flex items-center justify-between">
                  <span className="text-sm text-muted-foreground">
                    {card.label}
                  </span>
                  <card.icon className="size-4 text-muted-foreground" />
                </div>
                <p className="mt-2 text-3xl font-bold">{card.value}</p>
                <p className="mt-1 text-xs text-muted-foreground">
                  {card.sub}
                </p>
              </div>
            ))}
          </div>

          {/* Quick Actions */}
          <div>
            <h2 className="text-lg font-semibold">Quick Actions</h2>
            <div className="mt-3 grid grid-cols-3 gap-4">
              <Link
                href="/calendar/event-types"
                className="group rounded-lg border border-border p-4 transition-all duration-200 ease-out hover:-translate-y-0.5 hover:shadow-md hover:border-primary/20 hover:bg-accent/50"
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <CalendarDays className="size-5 text-muted-foreground" />
                    <span className="font-semibold">Event Types</span>
                  </div>
                  <ArrowRight className="size-4 text-muted-foreground transition-transform group-hover:translate-x-1" />
                </div>
                <p className="mt-2 text-sm text-muted-foreground">
                  Create and manage your meeting types
                </p>
                <p className="mt-2 text-sm font-medium">
                  {stats?.eventTypeCount ?? 0} Active types
                </p>
              </Link>

              <Link
                href="/calendar/bookings"
                className="group rounded-lg border border-border p-4 transition-all duration-200 ease-out hover:-translate-y-0.5 hover:shadow-md hover:border-primary/20 hover:bg-accent/50"
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <Users className="size-5 text-muted-foreground" />
                    <span className="font-semibold">Bookings</span>
                  </div>
                  <ArrowRight className="size-4 text-muted-foreground transition-transform group-hover:translate-x-1" />
                </div>
                <p className="mt-2 text-sm text-muted-foreground">
                  View and manage your scheduled meetings
                </p>
                <p className="mt-2 text-sm font-medium">
                  {stats?.upcoming ?? 0} Upcoming
                </p>
              </Link>

              <Link
                href="/calendar/availability"
                className="group rounded-lg border border-border p-4 transition-all duration-200 ease-out hover:-translate-y-0.5 hover:shadow-md hover:border-primary/20 hover:bg-accent/50"
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <Clock className="size-5 text-muted-foreground" />
                    <span className="font-semibold">Availability</span>
                  </div>
                  <ArrowRight className="size-4 text-muted-foreground transition-transform group-hover:translate-x-1" />
                </div>
                <p className="mt-2 text-sm text-muted-foreground">
                  Set your working hours and availability
                </p>
                <p className="mt-2 text-sm text-primary font-medium">
                  Configure
                </p>
              </Link>
            </div>
          </div>

          {/* Recent Bookings */}
          <div>
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-semibold">Recent Bookings</h2>
              <Link href="/calendar/bookings">
                <Button variant="outline" size="sm">
                  View All
                </Button>
              </Link>
            </div>
            <div className="mt-3 rounded-lg border border-border divide-y divide-border">
              {recentBookings.length === 0 ? (
                <p className="p-6 text-center text-sm text-muted-foreground">
                  No bookings yet
                </p>
              ) : (
                recentBookings.map((b) => (
                  <div
                    key={b.id}
                    className="flex items-center justify-between px-4 py-3"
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
                    <div className="text-right">
                      <span
                        className={`text-xs font-medium ${
                          b.status === "confirmed"
                            ? "text-emerald-500"
                            : b.status === "cancelled"
                              ? "text-destructive"
                              : "text-muted-foreground"
                        }`}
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
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      </ScrollArea>
    </div>
  );
}
