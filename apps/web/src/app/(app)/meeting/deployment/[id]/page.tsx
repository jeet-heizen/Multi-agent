"use client";

import Link from "next/link";
import * as React from "react";
import { useParams } from "next/navigation";
import {
  ArrowLeft,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  FileText,
  Loader2,
  Mic,
  RefreshCw,
  User,
  Video,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useAuth } from "@/features/auth/hooks/auth-context";
import {
  generateDeploymentTranscript,
  getDeploymentRecordingStreamUrl,
  listMeetingDeployments,
} from "@/features/calendar/api/calendar-api";
import type { MeetingDeploymentPublic } from "@/features/calendar/types/calendar-types";

interface TranscriptSegment {
  speaker_label?: string;
  speaker?: string;
  text: string;
  start?: number;
  end?: number;
}

function formatTime(seconds?: number): string {
  if (seconds == null) return "";
  const m = Math.floor(seconds / 60);
  const s = Math.floor(seconds % 60);
  return `${m}:${s.toString().padStart(2, "0")}`;
}

function SpeakerBadge({ label }: { label: string }) {
  const colors = [
    "bg-blue-500/15 text-blue-600",
    "bg-purple-500/15 text-purple-600",
    "bg-emerald-500/15 text-emerald-600",
    "bg-amber-500/15 text-amber-600",
    "bg-rose-500/15 text-rose-600",
    "bg-cyan-500/15 text-cyan-600",
  ];
  const index =
    label.split("").reduce((acc, c) => acc + c.charCodeAt(0), 0) %
    colors.length;
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold ${colors[index]}`}
    >
      <User className="size-3" />
      {label}
    </span>
  );
}

function SummarySection({ title, items }: { title: string; items: string[] }) {
  return (
    <div className="rounded-lg border border-border p-5">
      <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground mb-3">
        {title}
      </p>
      <ul className="space-y-2">
        {items.map((item, idx) => (
          <li key={idx} className="flex items-start gap-2 text-sm">
            <span className="mt-1.5 size-1.5 shrink-0 rounded-full bg-muted-foreground/50" />
            {item}
          </li>
        ))}
      </ul>
    </div>
  );
}

export default function DeploymentDetailPage() {
  const params = useParams();
  const { state } = useAuth();
  const id = params.id as string;

  const [deployment, setDeployment] =
    React.useState<MeetingDeploymentPublic | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [generating, setGenerating] = React.useState(false);
  const [generateError, setGenerateError] = React.useState<string | null>(null);
  const [videoExpanded, setVideoExpanded] = React.useState(true);
  const pollRef = React.useRef<ReturnType<typeof setInterval> | null>(null);

  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    async function load() {
      setLoading(true);
      try {
        const all = await listMeetingDeployments();
        setDeployment(all.find((d) => d.id === id) ?? null);
      } catch (e) {
        console.error(e);
      } finally {
        setLoading(false);
      }
    }
    void load();
  }, [state.status, id]);

  // Stop any running poll when unmounting
  React.useEffect(() => () => { if (pollRef.current) clearInterval(pollRef.current); }, []);

  async function handleGenerateTranscript() {
    setGenerating(true);
    setGenerateError(null);
    try {
      const hasTranscriptAlready = !!rawTranscript || segments.length > 0;
      await generateDeploymentTranscript(id, /* force */ hasTranscriptAlready);

      // Poll every 5 s until transcript arrives (max ~3 min)
      let attempts = 0;
      pollRef.current = setInterval(async () => {
        attempts++;
        try {
          const all = await listMeetingDeployments();
          const updated = all.find((d) => d.id === id) ?? null;
          const status = updated?.transcriptStatus;
          const done = status === "completed" || status === "failed" || !!updated?.transcriptJson;
          if (done || attempts >= 36) {
            clearInterval(pollRef.current!);
            pollRef.current = null;
            setGenerating(false);
            setDeployment(updated);
          }
        } catch {
          // keep polling
        }
      }, 5000);
    } catch (e) {
      setGenerating(false);
      setGenerateError(
        e instanceof Error ? e.message : "Failed to start transcription — please try again.",
      );
    }
  }

  const segments = React.useMemo<TranscriptSegment[]>(() => {
    if (!deployment?.transcriptJson) return [];
    const segs = (deployment.transcriptJson as Record<string, unknown>).segments;
    return Array.isArray(segs) ? (segs as TranscriptSegment[]) : [];
  }, [deployment]);

  const rawTranscript = React.useMemo<string | null>(() => {
    if (!deployment?.transcriptJson) return null;
    const t = (deployment.transcriptJson as Record<string, unknown>).transcript;
    return typeof t === "string" ? t : null;
  }, [deployment]);

  const summaryData = React.useMemo<Record<string, unknown> | null>(() => {
    if (!deployment?.summaryJson) return null;
    return deployment.summaryJson as Record<string, unknown>;
  }, [deployment]);

  const groupedSegments = React.useMemo(() => {
    const groups: { speaker: string; segments: TranscriptSegment[] }[] = [];
    for (const seg of segments) {
      const speaker = seg.speaker_label ?? seg.speaker ?? "Unknown";
      const last = groups[groups.length - 1];
      if (last && last.speaker === speaker) {
        last.segments.push(seg);
      } else {
        groups.push({ speaker, segments: [seg] });
      }
    }
    return groups;
  }, [segments]);

  if (loading) {
    return (
      <div className="flex h-full items-center justify-center">
        <p className="text-sm text-muted-foreground">Loading...</p>
      </div>
    );
  }

  if (!deployment) {
    return (
      <div className="flex h-full items-center justify-center">
        <p className="text-sm text-muted-foreground">Deployment not found.</p>
      </div>
    );
  }

  const hasRecording =
    deployment.recordingStatus === "available" && !!deployment.recordingUrl;
  const videoUrl = hasRecording ? getDeploymentRecordingStreamUrl(id) : null;
  const hasTranscript = !!rawTranscript || segments.length > 0;
  const defaultTab = summaryData ? "summary" : "transcript";

  return (
    <div className="flex h-full flex-col">
      {/* Header */}
      <header className="flex items-center justify-between border-b border-border px-6 py-3">
        <Link href="/meeting?tab=meetings">
          <Button variant="ghost" size="sm" className="gap-1">
            <ArrowLeft className="size-4" />
            Back to Meetings
          </Button>
        </Link>
        <div className="flex items-center gap-2">
          <span
            className={`rounded-full px-2 py-0.5 text-xs font-medium ${
              deployment.status === "completed"
                ? "bg-emerald-500/15 text-emerald-600"
                : deployment.status === "failed"
                  ? "bg-destructive/15 text-destructive"
                  : "bg-muted text-muted-foreground"
            }`}
          >
            Bot: {deployment.status ?? "unknown"}
          </span>
          <span
            className={`rounded-full px-2 py-0.5 text-xs font-medium ${
              hasRecording
                ? "bg-emerald-500/15 text-emerald-600"
                : "bg-muted text-muted-foreground"
            }`}
          >
            Recording: {deployment.recordingStatus ?? "pending"}
          </span>
        </div>
      </header>

      <ScrollArea className="flex-1 min-h-0">
        <div className="mx-auto max-w-3xl p-6 space-y-6">
          {/* Meeting info */}
          <div>
            <h1 className="text-xl font-bold break-all">
              {deployment.meetingUrl}
            </h1>
            <div className="mt-2 flex flex-wrap items-center gap-3 text-sm text-muted-foreground">
              <span>Bot: {deployment.botName || "Pags Notetaker"}</span>
              <span>·</span>
              <span>
                {new Date(deployment.createdAt).toLocaleDateString("en-US", {
                  weekday: "short",
                  month: "short",
                  day: "numeric",
                  year: "numeric",
                })}
              </span>
              {hasRecording && videoUrl && (
                <a
                  href={videoUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 text-blue-500 hover:underline"
                >
                  <ExternalLink className="size-3" />
                  Open recording
                </a>
              )}
            </div>
          </div>

          <Tabs defaultValue={defaultTab}>
            <TabsList>
              <TabsTrigger value="summary" className="gap-1.5">
                <FileText className="size-4" />
                Summary
              </TabsTrigger>
              <TabsTrigger value="transcript" className="gap-1.5">
                <Mic className="size-4" />
                Transcript
              </TabsTrigger>
            </TabsList>

            {/* ── Summary tab ── */}
            <TabsContent value="summary" className="mt-4">
              {!summaryData ? (
                <div className="rounded-lg border border-border p-8 text-center">
                  <FileText className="mx-auto size-8 text-muted-foreground/50" />
                  <p className="mt-3 text-sm text-muted-foreground">
                    No summary available yet. Once transcription completes, an
                    AI summary will be generated here.
                  </p>
                </div>
              ) : (
                <div className="space-y-4">
                  {Array.isArray(summaryData.summary) &&
                    (summaryData.summary as string[]).length > 0 && (
                      <SummarySection
                        title="Summary"
                        items={summaryData.summary as string[]}
                      />
                    )}
                  {Array.isArray(summaryData.keyPoints) &&
                    (summaryData.keyPoints as string[]).length > 0 && (
                      <SummarySection
                        title="Key Points"
                        items={summaryData.keyPoints as string[]}
                      />
                    )}
                  {Array.isArray(summaryData.decisions) &&
                    (summaryData.decisions as string[]).length > 0 && (
                      <SummarySection
                        title="Decisions"
                        items={summaryData.decisions as string[]}
                      />
                    )}
                  {Array.isArray(summaryData.actionItems) &&
                    (summaryData.actionItems as unknown[]).length > 0 && (
                      <div className="rounded-lg border border-border p-5">
                        <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground mb-3">
                          Action Items
                        </p>
                        <ul className="space-y-2">
                          {(
                            summaryData.actionItems as Array<{
                              owner?: string;
                              text?: string;
                            }>
                          ).map((item, idx) => (
                            <li
                              key={idx}
                              className="flex items-start gap-2 text-sm"
                            >
                              <span className="mt-0.5 size-4 shrink-0 rounded-sm border border-border" />
                              <span>
                                {item.owner && (
                                  <span className="font-semibold">
                                    {item.owner}:{" "}
                                  </span>
                                )}
                                {String(item.text ?? "")}
                              </span>
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                </div>
              )}
            </TabsContent>

            {/* ── Transcript tab ── */}
            <TabsContent value="transcript" className="mt-4 space-y-4">
              {/* Collapsible video player */}
              {hasRecording && (
                <div className="rounded-lg border border-border overflow-hidden">
                  <button
                    className="flex w-full items-center justify-between px-4 py-3 text-sm font-medium hover:bg-muted/40 transition-colors"
                    onClick={() => setVideoExpanded((v) => !v)}
                  >
                    <span className="flex items-center gap-2">
                      <Video className="size-4 text-muted-foreground" />
                      Recording
                    </span>
                    {videoExpanded ? (
                      <ChevronUp className="size-4 text-muted-foreground" />
                    ) : (
                      <ChevronDown className="size-4 text-muted-foreground" />
                    )}
                  </button>
                  {videoExpanded && (
                    <div className="bg-black">
                      <video
                        src={videoUrl!}
                        controls
                        className="w-full max-h-[360px]"
                      />
                    </div>
                  )}
                </div>
              )}

              {/* Generate / Refresh transcript button */}
              <div className="flex items-center justify-between">
                <p className="text-sm font-medium text-muted-foreground">
                  {hasTranscript ? "Transcript" : "No transcript yet"}
                </p>
                <Button
                  size="sm"
                  variant={hasTranscript ? "outline" : "default"}
                  className="gap-2"
                  onClick={() => void handleGenerateTranscript()}
                  disabled={generating}
                >
                  {generating ? (
                    <Loader2 className="size-4 animate-spin" />
                  ) : hasTranscript ? (
                    <RefreshCw className="size-4" />
                  ) : (
                    <Mic className="size-4" />
                  )}
                  {generating
                    ? "Processing…"
                    : hasTranscript
                      ? "Refresh Transcript"
                      : "Generate Transcript"}
                </Button>
              </div>

              {generateError && (
                <p className="text-xs text-destructive">{generateError}</p>
              )}

              {/* Transcript content */}
              {!hasTranscript ? (
                <div className="rounded-lg border border-border p-8 text-center">
                  <Mic className="mx-auto size-8 text-muted-foreground/50" />
                  <p className="mt-3 text-sm text-muted-foreground">
                    {deployment.transcriptStatus === "pending" ||
                    deployment.transcriptStatus === "processing"
                      ? "Transcript is being processed…"
                      : hasRecording
                        ? 'Click "Generate Transcript" to start transcription.'
                        : "Recording not available yet. Sync the meeting first."}
                  </p>
                </div>
              ) : groupedSegments.length > 0 ? (
                <div className="space-y-3">
                  {groupedSegments.map((group, gi) => (
                    <div
                      key={gi}
                      className="rounded-lg border border-border p-4 space-y-2"
                    >
                      <div className="flex items-center gap-2">
                        <SpeakerBadge label={group.speaker} />
                        {group.segments[0]?.start != null && (
                          <span className="text-xs text-muted-foreground">
                            {formatTime(group.segments[0].start)}
                          </span>
                        )}
                      </div>
                      <p className="text-sm leading-relaxed">
                        {group.segments.map((s) => s.text).join(" ")}
                      </p>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="rounded-lg border border-border p-5">
                  <p className="whitespace-pre-wrap text-sm leading-relaxed">
                    {rawTranscript}
                  </p>
                </div>
              )}
            </TabsContent>
          </Tabs>
        </div>
      </ScrollArea>
    </div>
  );
}
