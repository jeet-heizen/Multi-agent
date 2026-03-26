"use client";

import * as React from "react";
import { Calendar, Check, Clock, Copy, ExternalLink, Loader2, Video } from "lucide-react";

import { Button } from "@/components/ui/button";
import { getGoogleStatus, setupCalendar } from "../api/onboarding-api";
import type { EventTypeInfo } from "../types/onboarding-types";

interface CalendarSetupStepProps {
  onComplete: () => void;
  onSkip: () => void;
}

const DURATION_COLORS: Record<number, string> = {
  15: "bg-green-500/15 text-green-400",
  30: "bg-blue-500/15 text-blue-400",
  45: "bg-purple-500/15 text-purple-400",
};

type Phase = "checking" | "connect-google" | "creating" | "done" | "error";

export function CalendarSetupStep({ onComplete, onSkip }: CalendarSetupStepProps) {
  const [phase, setPhase] = React.useState<Phase>("checking");
  const [error, setError] = React.useState<string | null>(null);
  const [username, setUsername] = React.useState("");
  const [eventTypes, setEventTypes] = React.useState<EventTypeInfo[]>([]);
  const [copiedSlug, setCopiedSlug] = React.useState<string | null>(null);

  // Step 1: Check if Google is connected
  React.useEffect(() => {
    async function check() {
      try {
        const status = await getGoogleStatus();
        if (status.connected) {
          // Google connected, proceed to create links
          setPhase("creating");
        } else {
          setPhase("connect-google");
        }
      } catch {
        // If check fails, still allow to proceed
        setPhase("connect-google");
      }
    }
    void check();
  }, []);

  // Step 2: Create meeting links when phase is "creating"
  React.useEffect(() => {
    if (phase !== "creating") return;
    async function create() {
      try {
        const result = await setupCalendar();
        setUsername(result.username);
        setEventTypes(result.eventTypes);
        setPhase("done");
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to set up calendar");
        setPhase("error");
      }
    }
    void create();
  }, [phase]);

  function copyLink(bookingUrl: string, slug: string) {
    const fullUrl = `${window.location.origin}${bookingUrl}`;
    void navigator.clipboard.writeText(fullUrl);
    setCopiedSlug(slug);
    setTimeout(() => setCopiedSlug(null), 2000);
  }

  function handleConnectGoogle() {
    // Open settings in new tab so user can connect, then come back
    window.open("/settings", "_blank");
  }

  async function handleRefreshStatus() {
    try {
      const status = await getGoogleStatus();
      if (status.connected) {
        setPhase("creating");
      }
    } catch {
      // stay on same phase
    }
  }

  if (phase === "checking") {
    return (
      <div className="flex flex-col items-center justify-center gap-4 py-16">
        <Loader2 className="size-8 animate-spin text-primary" />
        <p className="text-sm text-muted-foreground">Checking your integrations...</p>
      </div>
    );
  }

  if (phase === "connect-google") {
    return (
      <div className="space-y-8">
        <div className="text-center">
          <div className="mx-auto flex size-12 items-center justify-center rounded-full bg-primary/10">
            <Calendar className="size-6 text-primary" />
          </div>
          <h2 className="mt-4 text-2xl font-bold text-foreground">Connect Google Calendar</h2>
          <p className="mt-2 text-sm text-muted-foreground max-w-md mx-auto">
            Connect your Google account to create meeting booking links. This allows
            guests to see your availability and book time with you.
          </p>
        </div>

        <div className="mx-auto max-w-sm space-y-4">
          <Button className="w-full gap-2" onClick={handleConnectGoogle}>
            <ExternalLink className="size-4" />
            Connect Google Account
          </Button>

          <Button variant="outline" className="w-full" onClick={handleRefreshStatus}>
            I&apos;ve connected — continue
          </Button>
        </div>

        <div className="text-center">
          <button
            type="button"
            className="text-sm text-muted-foreground hover:text-foreground"
            onClick={onSkip}
          >
            Skip for now — I&apos;ll set this up later
          </button>
        </div>
      </div>
    );
  }

  if (phase === "creating") {
    return (
      <div className="flex flex-col items-center justify-center gap-4 py-16">
        <Loader2 className="size-8 animate-spin text-primary" />
        <p className="text-sm text-muted-foreground">Creating your meeting links...</p>
      </div>
    );
  }

  if (phase === "error") {
    return (
      <div className="flex flex-col items-center gap-4 py-16">
        <p className="text-sm text-destructive">{error}</p>
        <Button variant="outline" onClick={onSkip}>
          Skip this step
        </Button>
      </div>
    );
  }

  // phase === "done"
  return (
    <div className="space-y-8">
      <div className="text-center">
        <div className="mx-auto flex size-12 items-center justify-center rounded-full bg-primary/10">
          <Calendar className="size-6 text-primary" />
        </div>
        <h2 className="mt-4 text-2xl font-bold text-foreground">Your meeting links are ready</h2>
        <p className="mt-2 text-sm text-muted-foreground">
          Share these links so people can book time with you
        </p>
      </div>

      <div className="mx-auto grid max-w-lg gap-4">
        {eventTypes.map((et) => {
          const colorClass = DURATION_COLORS[et.durationMinutes] ?? "bg-gray-500/15 text-gray-400";
          const isCopied = copiedSlug === et.slug;

          return (
            <div
              key={et.slug}
              className="flex items-center justify-between rounded-xl border border-border bg-card p-4"
            >
              <div className="flex items-center gap-4">
                <div className="flex flex-col gap-1">
                  <span className="font-medium text-foreground">{et.title}</span>
                  <div className="flex items-center gap-2 text-xs text-muted-foreground">
                    <Clock className="size-3" />
                    <span>{et.durationMinutes} min</span>
                    <Video className="size-3 ml-1" />
                    <span>Online</span>
                  </div>
                </div>
              </div>

              <div className="flex items-center gap-2">
                <span className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${colorClass}`}>
                  {et.durationMinutes}m
                </span>
                <Button
                  variant="outline"
                  size="sm"
                  className="h-8 gap-1.5"
                  onClick={() => copyLink(et.bookingUrl, et.slug)}
                >
                  {isCopied ? (
                    <>
                      <Check className="size-3.5" />
                      Copied
                    </>
                  ) : (
                    <>
                      <Copy className="size-3.5" />
                      Copy link
                    </>
                  )}
                </Button>
              </div>
            </div>
          );
        })}
      </div>

      {username && (
        <p className="text-center text-xs text-muted-foreground">
          Your booking page:{" "}
          <span className="font-mono text-foreground">/cal/{username}</span>
        </p>
      )}

      <div className="flex justify-center gap-4">
        <Button onClick={onComplete}>Continue</Button>
      </div>
    </div>
  );
}
