"use client";

import * as React from "react";
import {
  Phone,
  PhoneOff,
  PhoneCall,
  History,
  RefreshCw,
  Wifi,
  WifiOff,
  Loader2,
  ChevronDown,
  ChevronUp,
  RotateCcw,
  Delete,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { useAuth } from "@/features/auth/hooks/auth-context";
import {
  getSipCredentials,
  initiateCall,
  notifyCallEnd,
  notifyIvrDigits,
  getCallHistory,
} from "@/features/phone/api/phone-api";
import type { CallRecord, SipCredentials } from "@/features/phone/types/phone-types";

/* -------------------------------------------------------------------------- */
/*  Constants                                                                  */
/* -------------------------------------------------------------------------- */

const DEFAULT_FROM = "+17087736469";

const KEYPAD_KEYS = [
  ["1", "2", "3"],
  ["4", "5", "6"],
  ["7", "8", "9"],
  ["*", "0", "#"],
];

/* -------------------------------------------------------------------------- */
/*  Types                                                                      */
/* -------------------------------------------------------------------------- */

type SipStatus = "init" | "registering" | "registered" | "unregistered" | "error";
type CallState = "idle" | "dialing" | "ringing" | "active" | "ending";

/* -------------------------------------------------------------------------- */
/*  Helpers                                                                    */
/* -------------------------------------------------------------------------- */

function formatElapsed(seconds: number): string {
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return `${m}:${s.toString().padStart(2, "0")}`;
}

function formatDuration(seconds: number): string {
  if (!seconds) return "0s";
  if (seconds < 60) return `${seconds}s`;
  return `${Math.floor(seconds / 60)}m ${seconds % 60}s`;
}

function formatDate(iso: string): string {
  return new Date(iso).toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

/* -------------------------------------------------------------------------- */
/*  Main page                                                                  */
/* -------------------------------------------------------------------------- */

export default function PhonePage() {
  const { state } = useAuth();
  const userId =
    state.status === "authenticated" ? (state.user as any).id ?? "" : "";

  /* ── SIP refs & state ─────────────────────────────────────────────── */
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const uaRef = React.useRef<any>(null);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const sessionRef = React.useRef<any>(null);
  const audioRef = React.useRef<HTMLAudioElement | null>(null);

  const [sipStatus, setSipStatus] = React.useState<SipStatus>("init");
  const [sipCreds, setSipCreds] = React.useState<SipCredentials | null>(null);

  /* ── Call state ───────────────────────────────────────────────────── */
  const [callState, setCallState] = React.useState<CallState>("idle");
  const [dialNumber, setDialNumber] = React.useState("");
  const [callSid, setCallSid] = React.useState<string | null>(null);
  const [callStartMs, setCallStartMs] = React.useState<number | null>(null);
  const [elapsed, setElapsed] = React.useState(0);
  const [dtmfSequence, setDtmfSequence] = React.useState("");

  /* ── History state ────────────────────────────────────────────────── */
  const [history, setHistory] = React.useState<CallRecord[]>([]);
  const [historyLoading, setHistoryLoading] = React.useState(false);
  const [expandedSid, setExpandedSid] = React.useState<string | null>(null);

  /* ── Error state ──────────────────────────────────────────────────── */
  const [error, setError] = React.useState<string | null>(null);

  /* ── Active call timer ────────────────────────────────────────────── */
  React.useEffect(() => {
    if (callState !== "active" || !callStartMs) return;
    const id = setInterval(() => {
      setElapsed(Math.floor((Date.now() - callStartMs) / 1000));
    }, 1000);
    return () => clearInterval(id);
  }, [callState, callStartMs]);

  /* ── Initialize SIP on mount ──────────────────────────────────────── */
  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    void initSip();
    return () => {
      uaRef.current?.stop();
    };
    // initSip is stable — no dep needed
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state.status]);

  /* ── Load history on mount ────────────────────────────────────────── */
  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    void fetchHistory();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state.status]);

  /* --------------------------------------------------------------------
   *  SIP initialization
   * ------------------------------------------------------------------ */
  async function initSip() {
    setSipStatus("registering");
    setError(null);
    try {
      const creds = await getSipCredentials();
      setSipCreds(creds);

      // Dynamic import keeps JsSIP out of the SSR bundle
      const JsSIP = (await import("jssip")).default;
      // Silence JsSIP console noise
      JsSIP.debug.disable();

      const socket = new JsSIP.WebSocketInterface(creds.websocket_url);
      const ua = new JsSIP.UA({
        sockets: [socket],
        uri: creds.sip_uri,
        password: creds.password,
        authorization_user: creds.username,
        register: true,
      });

      ua.on("registered", () => setSipStatus("registered"));
      ua.on("unregistered", () => setSipStatus("unregistered"));
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      ua.on("registrationFailed", (e: any) => {
        setSipStatus("error");
        setError(`SIP registration failed: ${String(e.cause ?? "unknown")}`);
      });
      // Reject incoming calls — outbound-only in this UI
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      ua.on("newRTCSession", ({ session }: any) => {
        if (session.direction === "incoming") {
          session.terminate();
        }
      });

      ua.start();
      uaRef.current = ua;
    } catch (e: unknown) {
      setSipStatus("error");
      setError(e instanceof Error ? e.message : "Failed to initialize SIP");
    }
  }

  /* --------------------------------------------------------------------
   *  Attach remote audio stream from the peer connection
   * ------------------------------------------------------------------ */
  function attachRemoteAudio(peerConnection: RTCPeerConnection) {
    peerConnection.ontrack = (event: RTCTrackEvent) => {
      if (!audioRef.current) {
        audioRef.current = new Audio();
        audioRef.current.autoplay = true;
      }
      audioRef.current.srcObject = event.streams[0] ?? null;
    };
  }

  /* --------------------------------------------------------------------
   *  Handle session end (called from both hangup and remote terminate)
   * ------------------------------------------------------------------ */
  async function handleSessionEnd(sid: string, startMs: number | null) {
    const durationSeconds = startMs
      ? Math.floor((Date.now() - startMs) / 1000)
      : 0;

    setCallState("idle");
    setCallSid(null);
    setCallStartMs(null);
    setElapsed(0);
    setDtmfSequence("");
    sessionRef.current = null;

    if (audioRef.current) {
      audioRef.current.srcObject = null;
    }

    try {
      await notifyCallEnd({
        callSid: sid,
        duration: durationSeconds,
        status: "completed",
        userId,
      });
    } catch (e) {
      console.error("Failed to notify call end:", e);
    }

    // Give the backend ~5 s head-start before refreshing history
    setTimeout(() => void fetchHistory(), 5_000);
  }

  function sendDtmfKey(key: string) {
    if (callState !== "active" || !callSid) return;
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const session = sessionRef.current as any;
    if (!session) return;

    try {
      if (typeof session.sendDTMF === "function") {
        session.sendDTMF(key);
      } else if (typeof session.dtmf === "function") {
        session.dtmf(key);
      } else {
        throw new Error("Current SIP session does not support DTMF");
      }

      setDtmfSequence((prev) => (prev + key).slice(-32));
      void notifyIvrDigits({
        callSid,
        digits: key,
        description: "In-call keypad",
        timestamp: new Date().toISOString(),
      }).catch((e) => {
        console.warn("Failed to store IVR digits:", e);
      });
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Failed to send DTMF");
    }
  }

  /* --------------------------------------------------------------------
   *  Place call
   * ------------------------------------------------------------------ */
  async function startCall() {
    if (!sipCreds || sipStatus !== "registered" || !dialNumber.trim()) return;

    const sid = `selfhosted-${Date.now()}`;
    setCallSid(sid);
    setCallState("dialing");
    setElapsed(0);
    setError(null);

    // Store metadata in VoIP API (non-blocking failure)
    try {
      await initiateCall({
        call_sid: sid,
        user_id: userId,
        from: DEFAULT_FROM,
        to: dialNumber.trim(),
        direction: "outbound",
        phone_number: dialNumber.trim(),
      });
    } catch (e) {
      console.warn("Failed to store call metadata:", e);
    }

    // Sanitise number to SIP URI
    const bare = dialNumber.trim().replace(/^\+/, "").replace(/[^\d]/g, "");
    const sipUri = `sip:${bare}@${sipCreds.domain}`;

    // Capture startMs in a local so the closure sees the right value
    let localStartMs: number | null = null;

    try {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const session = (uaRef.current as any).call(sipUri, {
        mediaConstraints: { audio: true, video: false },
        extraHeaders: [`X-CallSid: ${sid}`],
        eventHandlers: {
          progress: () => setCallState("ringing"),
          confirmed: () => {
            localStartMs = Date.now();
            setCallStartMs(localStartMs);
            setCallState("active");
          },
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          ended: () => void handleSessionEnd(sid, localStartMs),
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          failed: (e: any) => {
            setCallState("idle");
            setError(`Call failed: ${String(e.cause ?? "unknown error")}`);
            setCallSid(null);
          },
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          peerconnection: ({ peerconnection }: any) => {
            attachRemoteAudio(peerconnection as RTCPeerConnection);
          },
        },
      });
      sessionRef.current = session;
    } catch (e: unknown) {
      setCallState("idle");
      setError(e instanceof Error ? e.message : "Failed to place call");
      setCallSid(null);
    }
  }

  /* --------------------------------------------------------------------
   *  Hang up
   * ------------------------------------------------------------------ */
  function hangup() {
    setCallState("ending");
    sessionRef.current?.terminate();
  }

  /* --------------------------------------------------------------------
   *  Fetch call history
   * ------------------------------------------------------------------ */
  async function fetchHistory() {
    setHistoryLoading(true);
    try {
      const data = await getCallHistory();
      setHistory(data);
    } catch (e) {
      console.error("Failed to fetch history:", e);
    } finally {
      setHistoryLoading(false);
    }
  }

  /* ── Derived ──────────────────────────────────────────────────────── */
  const callInProgress = callState !== "idle";

  const sipLabel: Record<SipStatus, string> = {
    init: "Initializing",
    registering: "Connecting…",
    registered: "Connected",
    unregistered: "Disconnected",
    error: "Error",
  };

  const sipVariant: Record<SipStatus, "default" | "secondary" | "destructive"> = {
    init: "secondary",
    registering: "secondary",
    registered: "default",
    unregistered: "secondary",
    error: "destructive",
  };

  /* ── Render ───────────────────────────────────────────────────────── */
  return (
    <div className="flex h-full flex-col overflow-auto">
      {/* Header */}
      <div className="shrink-0 border-b border-border px-6 py-4">
        <div className="flex items-center justify-between gap-4">
          <div>
            <h1 className="text-xl font-semibold">Phone</h1>
            <p className="text-sm text-muted-foreground">
              Self-hosted VoIP · AI transcription &amp; summaries
            </p>
          </div>
          <Badge variant={sipVariant[sipStatus]} className="shrink-0 gap-1.5">
            {sipStatus === "registering" ? (
              <Loader2 className="size-3 animate-spin" />
            ) : sipStatus === "registered" ? (
              <Wifi className="size-3" />
            ) : (
              <WifiOff className="size-3" />
            )}
            {sipLabel[sipStatus]}
          </Badge>
        </div>
        {error && (
          <p className="mt-2 text-sm text-destructive">{error}</p>
        )}
      </div>

      {/* Body */}
      <Tabs defaultValue="dialer" className="flex flex-1 flex-col overflow-visible">
        <div className="shrink-0 px-6 pt-4">
          <TabsList>
            <TabsTrigger value="dialer" className="gap-1.5">
              <Phone className="size-4" />
              Dialer
            </TabsTrigger>
            <TabsTrigger
              value="history"
              className="gap-1.5"
              onClick={() => void fetchHistory()}
            >
              <History className="size-4" />
              History
            </TabsTrigger>
          </TabsList>
        </div>

        {/* ── Dialer tab ──────────────────────────────────────────────── */}
        <TabsContent value="dialer" className="flex-1 overflow-auto px-6 py-6">
          <div className="mx-auto max-w-xs">
            <Card className="p-6">
              {/* Active call display */}
              {callInProgress ? (
                <div className="mb-6 text-center">
                  <p className="text-sm text-muted-foreground">
                    {callState === "dialing"
                      ? "Dialing…"
                      : callState === "ringing"
                        ? "Ringing…"
                        : callState === "ending"
                          ? "Ending…"
                          : "Active call"}
                  </p>
                  <p className="mt-1 text-2xl font-semibold tabular-nums">
                    {dialNumber}
                  </p>
                  {callState === "active" && (
                    <p className="mt-1 text-xl tabular-nums text-primary">
                      {formatElapsed(elapsed)}
                    </p>
                  )}
                </div>
              ) : (
                /* Number input */
                <div className="mb-4">
                  <div className="flex items-center gap-2">
                    <Input
                      type="tel"
                      placeholder="+15551234567"
                      value={dialNumber}
                      onChange={(e) => setDialNumber(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") void startCall();
                      }}
                      className="flex-1 text-center text-lg"
                    />
                    {dialNumber && (
                      <button
                        onClick={() =>
                          setDialNumber((p) => p.slice(0, -1))
                        }
                        className="flex size-9 shrink-0 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
                      >
                        <Delete className="size-4" />
                      </button>
                    )}
                  </div>
                </div>
              )}

              {/* Keypad (hidden during active call) */}
              {!callInProgress && (
                <div className="mb-4 space-y-2">
                  <div className="grid grid-cols-3 gap-2">
                    {KEYPAD_KEYS.map((row) =>
                      row.map((key) => (
                        <button
                          key={key}
                          onClick={() => setDialNumber((p) => p + key)}
                          className="flex h-12 items-center justify-center rounded-lg border border-border bg-card text-base font-medium transition-colors hover:bg-accent hover:text-accent-foreground active:scale-95"
                        >
                          {key}
                        </button>
                      )),
                    )}
                  </div>
                  <div className="grid grid-cols-3 gap-2">
                    <button
                      onClick={() =>
                        setDialNumber((p) => (p.startsWith("+") ? p : `+${p}`))
                      }
                      className="flex h-11 items-center justify-center rounded-lg border border-border bg-card text-base font-medium transition-colors hover:bg-accent hover:text-accent-foreground active:scale-95"
                    >
                      +
                    </button>
                    <button
                      onClick={() => setDialNumber((p) => p.slice(0, -1))}
                      className="flex h-11 items-center justify-center rounded-lg border border-border bg-card text-sm font-medium transition-colors hover:bg-accent hover:text-accent-foreground active:scale-95"
                    >
                      Backspace
                    </button>
                    <button
                      onClick={() => setDialNumber("")}
                      className="flex h-11 items-center justify-center rounded-lg border border-border bg-card text-sm font-medium transition-colors hover:bg-accent hover:text-accent-foreground active:scale-95"
                    >
                      Clear
                    </button>
                  </div>
                </div>
              )}

              {/* In-call DTMF keypad */}
              {callState === "active" && (
                <div className="mb-4">
                  <div className="mb-2 flex items-center justify-between">
                    <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                      In-call keypad
                    </p>
                    <p className="text-xs text-muted-foreground">
                      Sent: {dtmfSequence || "None"}
                    </p>
                  </div>
                  <div className="grid grid-cols-3 gap-2">
                    {KEYPAD_KEYS.map((row) =>
                      row.map((key) => (
                        <button
                          key={`dtmf-${key}`}
                          onClick={() => sendDtmfKey(key)}
                          className="flex h-11 items-center justify-center rounded-lg border border-border bg-card text-base font-medium transition-colors hover:bg-accent hover:text-accent-foreground active:scale-95"
                        >
                          {key}
                        </button>
                      )),
                    )}
                  </div>
                </div>
              )}

              {/* Call / Hangup button */}
              <div className="flex justify-center">
                {!callInProgress ? (
                  <Button
                    size="lg"
                    className="w-full gap-2 bg-green-600 text-white hover:bg-green-700"
                    onClick={() => void startCall()}
                    disabled={
                      sipStatus !== "registered" || !dialNumber.trim()
                    }
                  >
                    <PhoneCall className="size-5" />
                    Call
                  </Button>
                ) : (
                  <Button
                    size="lg"
                    variant="destructive"
                    className="w-full gap-2"
                    onClick={hangup}
                    disabled={callState === "ending"}
                  >
                    <PhoneOff className="size-5" />
                    {callState === "ending" ? "Ending…" : "Hang Up"}
                  </Button>
                )}
              </div>

              {/* SIP status hint */}
              {sipStatus !== "registered" && !callInProgress && (
                <p className="mt-3 text-center text-xs text-muted-foreground">
                  {sipStatus === "registering"
                    ? "Connecting to VoIP server…"
                    : "VoIP not connected."}
                  {(sipStatus === "error" || sipStatus === "unregistered") && (
                    <button
                      onClick={() => void initSip()}
                      className="ml-1.5 inline-flex items-center gap-0.5 underline"
                    >
                      <RotateCcw className="size-3" />
                      Retry
                    </button>
                  )}
                </p>
              )}
            </Card>
          </div>
        </TabsContent>

        {/* ── History tab ─────────────────────────────────────────────── */}
        <TabsContent
          value="history"
          className="flex flex-1 flex-col overflow-visible px-6 py-4"
        >
          <div className="mb-3 flex items-center justify-between">
            <p className="text-sm text-muted-foreground">
              {history.length} call{history.length !== 1 ? "s" : ""}
            </p>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => void fetchHistory()}
              disabled={historyLoading}
              className="gap-1.5"
            >
              <RefreshCw
                className={`size-3.5 ${historyLoading ? "animate-spin" : ""}`}
              />
              Refresh
            </Button>
          </div>

          <ScrollArea className="flex-1">
            {history.length === 0 ? (
              <div className="flex h-40 items-center justify-center">
                <p className="text-sm text-muted-foreground">
                  {historyLoading ? "Loading…" : "No calls yet"}
                </p>
              </div>
            ) : (
              <div className="space-y-3 pb-4">
                {history.map((call) => (
                  <CallHistoryCard
                    key={call.callSid}
                    call={call}
                    expanded={expandedSid === call.callSid}
                    onToggle={() =>
                      setExpandedSid((prev) =>
                        prev === call.callSid ? null : call.callSid,
                      )
                    }
                  />
                ))}
              </div>
            )}
          </ScrollArea>
        </TabsContent>
      </Tabs>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/*  Call history card                                                          */
/* -------------------------------------------------------------------------- */

function CallHistoryCard({
  call,
  expanded,
  onToggle,
}: {
  call: CallRecord;
  expanded: boolean;
  onToggle: () => void;
}) {
  const hasSummary =
    call.mainTopicsSummary ||
    call.recruiterSummary ||
    call.questionsAnswersSummary;

  return (
    <Card className="overflow-hidden">
      {/* Header row */}
      <button
        onClick={onToggle}
        className="flex w-full items-center gap-3 px-4 py-3 text-left transition-colors hover:bg-accent/50"
      >
        <div className="flex size-9 shrink-0 items-center justify-center rounded-full bg-primary/10 text-primary">
          <Phone className="size-4" />
        </div>
        <div className="min-w-0 flex-1">
          <p className="truncate font-medium">
            {call.phoneNumber || call.callSid}
          </p>
          <p className="text-xs text-muted-foreground">
            {formatDate(call.createdAt)} ·{" "}
            {formatDuration(call.duration ?? 0)} · {call.status}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          {call.transcript && (
            <Badge variant="secondary" className="text-xs">
              Transcript
            </Badge>
          )}
          {hasSummary && (
            <Badge variant="secondary" className="text-xs">
              Summary
            </Badge>
          )}
          {expanded ? (
            <ChevronUp className="size-4 text-muted-foreground" />
          ) : (
            <ChevronDown className="size-4 text-muted-foreground" />
          )}
        </div>
      </button>

      {/* Expanded detail */}
      {expanded && (
        <div className="space-y-4 border-t border-border px-4 pb-4 pt-3">
          {/* Recording */}
          {call.recordingUrl && (
            <Section label="Recording">
              {/* eslint-disable-next-line jsx-a11y/media-has-caption */}
              <audio
                controls
                src={call.recordingUrl}
                className="h-9 w-full rounded"
              />
            </Section>
          )}

          {/* Transcript */}
          {call.transcript && (
            <Section label="Transcript">
              <MarkdownBlock>{call.transcript}</MarkdownBlock>
            </Section>
          )}

          {/* Main topics */}
          {call.mainTopicsSummary && (
            <Section label="Main Topics">
              <MarkdownBlock>{call.mainTopicsSummary}</MarkdownBlock>
            </Section>
          )}

          {/* Recruiter / general summary */}
          {call.recruiterSummary && (
            <Section label="Summary">
              <MarkdownBlock>{call.recruiterSummary}</MarkdownBlock>
            </Section>
          )}

          {/* Q&A */}
          {call.questionsAnswersSummary && (
            <Section label="Questions &amp; Answers">
              <MarkdownBlock>{call.questionsAnswersSummary}</MarkdownBlock>
            </Section>
          )}

          {/* Pending state */}
          {!call.transcript && !call.recordingUrl && (
            <p className="text-xs text-muted-foreground">
              Recording &amp; transcript are being processed…
            </p>
          )}
        </div>
      )}
    </Card>
  );
}

/* -------------------------------------------------------------------------- */
/*  Small presentational helpers                                               */
/* -------------------------------------------------------------------------- */

function Section({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div>
      <p className="mb-1.5 text-xs font-medium uppercase tracking-wide text-muted-foreground">
        {label}
      </p>
      {children}
    </div>
  );
}

function MarkdownBlock({ children }: { children: string }) {
  return (
    <div className="prose prose-sm dark:prose-invert max-w-none rounded-lg bg-muted/50 p-3 text-sm">
      <ReactMarkdown remarkPlugins={[remarkGfm]}>{children}</ReactMarkdown>
    </div>
  );
}
