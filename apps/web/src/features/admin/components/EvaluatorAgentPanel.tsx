"use client";

import * as React from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ScrollArea } from "@/components/ui/scroll-area";
import {
  chatWithEvaluation,
  fetchEvaluations,
  type EvaluationChatMessage,
  type EvaluationRecord,
  runEvaluator,
} from "@/features/admin/api/evaluator-api";

const SEVERITIES = ["low", "medium", "high", "critical"];
const CATEGORIES = ["AGENT", "CODE", "EXTERNAL", "NONE"];
const PAGE_SIZE_OPTIONS = [20, 50, 100];

function Section({ title, content }: { title: string; content: string }) {
  return (
    <div>
      <h4 className="text-xs font-semibold uppercase text-muted-foreground mb-1">
        {title}
      </h4>
      <p className="text-sm">{content}</p>
    </div>
  );
}
function getSuggestedNextSteps(record: EvaluationRecord): string[] {
  switch (record.diagnosisCategory) {
    case "AGENT":
      return [
        "Edit the workflow or agent prompt to make tool usage constraints explicit.",
        "Check whether the right agent and tools are selected for this task.",
      ];
    case "EXTERNAL":
      return [
        "Verify required API tokens and environment variables are configured.",
        "Validate external dependencies (network, service status, rate limits).",
      ];
    case "CODE":
      return [
        "Inspect application/tool implementation around the failing path.",
        "Patch the failing code path and rerun this workflow.",
      ];
    default:
      return [
        "Review workflow configuration and assumptions in node settings.",
        "Try a focused rerun with narrowed input and compare logs.",
      ];
  }
}

function buildInitialChatMessage(
  record: EvaluationRecord,
): EvaluationChatMessage {
  const summaryLines = [
    `Run: ${record.runId}`,
    `Category: ${record.diagnosisCategory ?? "-"}`,
    `Severity: ${record.diagnosisSeverity ?? "-"}`,
    `Issue: ${record.diagnosisIssue ?? "-"}`,
    `Root cause: ${record.diagnosisRootCause ?? "-"}`,
    "",
    "Suggested next steps:",
    ...getSuggestedNextSteps(record).map(
      (step, index) => `${index + 1}. ${step}`,
    ),
    "",
    "Ask me to diagnose specific failure points or draft concrete fixes.",
  ];

  return {
    role: "assistant",
    content: summaryLines.join("\n"),
  };
}

function SeverityBadge({ severity }: { severity: string | null }) {
  const colors: Record<string, string> = {
    low: "bg-green-100 text-green-800",
    medium: "bg-yellow-100 text-yellow-800",
    high: "bg-orange-100 text-orange-800",
    critical: "bg-red-100 text-red-800",
  };
  if (!severity) return null;
  return (
    <span
      className={`rounded-full px-2 py-0.5 text-xs ${colors[severity] || ""}`}
    >
      {severity}
    </span>
  );
}

function CategoryBadge({ category }: { category: string | null }) {
  const colors: Record<string, string> = {
    AGENT: "bg-blue-100 text-blue-800",
    CODE: "bg-purple-100 text-purple-800",
    EXTERNAL: "bg-orange-100 text-orange-800",
    NONE: "bg-gray-100 text-gray-800",
  };
  if (!category) return null;
  return (
    <span
      className={`rounded-full px-2 py-0.5 text-xs ${colors[category] || ""}`}
    >
      {category}
    </span>
  );
}

export function EvaluatorAgentPanel(): React.JSX.Element {
  const [records, setRecords] = React.useState<EvaluationRecord[]>([]);
  const [loading, setLoading] = React.useState(false);
  const [running, setRunning] = React.useState(false);
  const [chatLoading, setChatLoading] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [page, setPage] = React.useState(1);
  const [pageSize, setPageSize] = React.useState(50);
  const [hasNextPage, setHasNextPage] = React.useState(false);

  const [runIdFilter, setRunIdFilter] = React.useState("");
  const [categoryFilter, setCategoryFilter] = React.useState("");
  const [severityFilter, setSeverityFilter] = React.useState("");

  const [selected, setSelected] = React.useState<EvaluationRecord | null>(null);
  const [chatMessages, setChatMessages] = React.useState<
    EvaluationChatMessage[]
  >([]);
  const [chatInput, setChatInput] = React.useState("");
  const [dockTab, setDockTab] = React.useState<"details" | "chat">("details");
  const [dockWidth, setDockWidth] = React.useState(560);
  const chatEndRef = React.useRef<HTMLDivElement | null>(null);
  const isDraggingDockRef = React.useRef(false);
  const dragStartXRef = React.useRef(0);
  const dragStartWidthRef = React.useRef(560);

  const load = React.useCallback(
    async (nextPage: number) => {
      setLoading(true);
      setError(null);
      try {
        const params = {
          run_id: runIdFilter || undefined,
          category: categoryFilter || undefined,
          severity: severityFilter || undefined,
          limit: pageSize,
          page: nextPage,
        };
        const res = await fetchEvaluations(params);
        setRecords(res.data);
        setPage(nextPage);
        setHasNextPage(!!res.nextCursor);
      } catch (e) {
        setError(e instanceof Error ? e.message : "Failed to load");
      } finally {
        setLoading(false);
      }
    },
    [runIdFilter, categoryFilter, severityFilter, pageSize],
  );

  React.useEffect(() => {
    void load(1);
  }, [load]);

  React.useEffect(() => {
    if (!selected) {
      setChatMessages([]);
      setChatInput("");
      return;
    }
    setChatMessages([buildInitialChatMessage(selected)]);
    setChatInput("");
  }, [selected]);

  React.useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [chatMessages, chatLoading]);

  React.useEffect(() => {
    function onMouseMove(e: MouseEvent) {
      if (!isDraggingDockRef.current) return;
      const delta = dragStartXRef.current - e.clientX;
      const nextWidth = Math.min(
        Math.max(dragStartWidthRef.current + delta, 420),
        900,
      );
      setDockWidth(nextWidth);
    }

    function onMouseUp() {
      if (!isDraggingDockRef.current) return;
      isDraggingDockRef.current = false;
      document.body.style.cursor = "";
      document.body.style.userSelect = "";
    }

    window.addEventListener("mousemove", onMouseMove);
    window.addEventListener("mouseup", onMouseUp);
    return () => {
      window.removeEventListener("mousemove", onMouseMove);
      window.removeEventListener("mouseup", onMouseUp);
    };
  }, []);

  function handleDockDragStart(e: React.MouseEvent) {
    e.preventDefault();
    isDraggingDockRef.current = true;
    dragStartXRef.current = e.clientX;
    dragStartWidthRef.current = dockWidth;
    document.body.style.cursor = "col-resize";
    document.body.style.userSelect = "none";
  }

  async function handleRun() {
    setRunning(true);
    setError(null);
    try {
      await runEvaluator(runIdFilter || undefined);
      await load(page);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to run");
    } finally {
      setRunning(false);
    }
  }

  async function handleRerunSelected() {
    if (!selected) return;
    setRunning(true);
    setError(null);
    try {
      await runEvaluator(selected.runId);
      await load(page);
    } catch (e) {
      setError(
        e instanceof Error ? e.message : "Failed to rerun selected event",
      );
    } finally {
      setRunning(false);
    }
  }

  function handleClearFilters() {
    setRunIdFilter("");
    setCategoryFilter("");
    setSeverityFilter("");
    void load(1);
  }

  async function handleSendChatMessage(prefill?: string) {
    if (!selected || chatLoading) return;
    const content = (prefill ?? chatInput).trim();
    if (!content) return;

    const userMessage: EvaluationChatMessage = { role: "user", content };
    const nextMessages = [...chatMessages, userMessage];
    setChatMessages(nextMessages);
    setChatInput("");
    setChatLoading(true);

    try {
      const response = await chatWithEvaluation(selected.runId, nextMessages);
      setChatMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: response.answer,
        },
      ]);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to send chat message");
    } finally {
      setChatLoading(false);
    }
  }

  const errorLogs = selected?.errorLogs as unknown[] | null;
  const executionLogs = selected?.executionLogs as unknown[] | null;

  return (
    <div className="h-screen flex flex-col overflow-hidden">
      <div className="p-6 flex flex-col flex-1 min-h-0">
        <div className="mb-4 flex flex-wrap items-end gap-3">
          <div className="flex flex-col gap-1">
            <Label className="text-xs text-muted-foreground">Run ID</Label>
            <Input
              placeholder="Filter by run_id"
              value={runIdFilter}
              onChange={(e) => setRunIdFilter(e.target.value)}
              className="w-64"
            />
          </div>

          <div className="flex flex-col gap-1">
            <Label className="text-xs text-muted-foreground">Category</Label>
            <select
              className="h-9 rounded-md border border-input bg-background px-3 py-1 text-sm"
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value)}
            >
              <option value="">All</option>
              {CATEGORIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>

          <div className="flex flex-col gap-1">
            <Label className="text-xs text-muted-foreground">Severity</Label>
            <select
              className="h-9 rounded-md border border-input bg-background px-3 py-1 text-sm"
              value={severityFilter}
              onChange={(e) => setSeverityFilter(e.target.value)}
            >
              <option value="">All</option>
              {SEVERITIES.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </div>

          <Button
            variant="outline"
            onClick={handleClearFilters}
            className="h-9"
          >
            Clear
          </Button>

          <div className="flex flex-col gap-1">
            <Label className="text-xs text-muted-foreground">Page Size</Label>
            <select
              className="h-9 rounded-md border border-input bg-background px-3 py-1 text-sm"
              value={pageSize}
              onChange={(e) => setPageSize(Number(e.target.value))}
            >
              {PAGE_SIZE_OPTIONS.map((size) => (
                <option key={size} value={size}>
                  {size}
                </option>
              ))}
            </select>
          </div>

          <div className="flex-1" />

          <Button
            variant="outline"
            onClick={() => void load(page)}
            disabled={loading}
            className="h-9"
          >
            Refresh
          </Button>
          <Button onClick={handleRun} disabled={running} className="h-9">
            {running ? "Running..." : "Run Evaluator"}
          </Button>
        </div>

        {error && <p className="mb-4 text-sm text-destructive">{error}</p>}

        <div className="flex flex-1 min-h-0 gap-4 overflow-hidden">
          <div className="min-w-0 flex-1 flex flex-col min-h-0">
            <div className="rounded-xl border border-border overflow-hidden flex flex-col min-h-0">
              <div className="grid grid-cols-[120px_80px_100px_100px_1fr_120px] gap-4 border-b border-border bg-muted/40 px-4 py-3 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                <div>Run ID</div>
                <div>Score</div>
                <div>Category</div>
                <div>Severity</div>
                <div>Issue</div>
                <div>Created</div>
              </div>

              <ScrollArea className="flex-1 min-h-0 h-full">
                {records.length === 0 ? (
                  <div className="px-4 py-8 text-center text-sm text-muted-foreground">
                    No evaluations found.
                  </div>
                ) : (
                  records.map((r) => (
                    <div
                      key={r.id}
                      className={[
                        "grid grid-cols-[120px_80px_100px_100px_1fr_120px] items-center gap-4 border-b border-border px-4 py-3 text-sm cursor-pointer transition-colors",
                        selected?.runId === r.runId
                          ? "bg-accent/50"
                          : "hover:bg-accent/40",
                      ].join(" ")}
                      onClick={() => {
                        setSelected(r);
                        setDockTab("details");
                      }}
                    >
                      <div className="truncate text-xs font-mono">
                        {r.runId.slice(0, 12)}...
                      </div>
                      <div className="tabular-nums">
                        {r.score?.toFixed(2) ?? "-"}
                      </div>
                      <div>
                        <CategoryBadge category={r.diagnosisCategory} />
                      </div>
                      <div>
                        <SeverityBadge severity={r.diagnosisSeverity} />
                      </div>
                      <div className="truncate text-muted-foreground">
                        {r.diagnosisIssue ?? "-"}
                      </div>
                      <div className="text-xs text-muted-foreground">
                        {r.createdAt
                          ? new Date(r.createdAt).toLocaleDateString()
                          : "-"}
                      </div>
                    </div>
                  ))
                )}
              </ScrollArea>

              <div className="flex items-center justify-between p-3 text-sm text-muted-foreground">
                <span>Page {page}</span>
                <div className="flex items-center gap-2">
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => void load(page - 1)}
                    disabled={loading || page <= 1}
                  >
                    Previous
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => void load(page + 1)}
                    disabled={loading || !hasNextPage}
                  >
                    Next
                  </Button>
                </div>
              </div>
            </div>
          </div>

          {selected && (
            <aside
              className="flex flex-col min-h-0 overflow-hidden border-border border rounded-xl"
              style={{ width: dockWidth }}
            >
              <div
                className="absolute left-0 top-0 h-full w-1 cursor-col-resize hover:bg-primary/40"
                onMouseDown={handleDockDragStart}
              />

              <div className="flex items-center justify-between border-b bg-muted/40 border-border px-4 py-3">
                <div>
                  <h3 className="text-sm font-semibold">
                    Evaluation Workspace
                  </h3>
                  <p className="text-xs text-muted-foreground">
                    Run: {selected.runId}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => void handleRerunSelected()}
                    disabled={running}
                  >
                    {running ? "Rerunning..." : "Rerun Event"}
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => setSelected(null)}
                  >
                    Close
                  </Button>
                </div>
              </div>

              <div className="flex border-b border-border px-2 py-1">
                <button
                  className={`flex-1 rounded-md px-2 py-1.5 text-xs font-medium ${
                    dockTab === "details"
                      ? "bg-accent text-foreground"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                  onClick={() => setDockTab("details")}
                >
                  Details
                </button>
                <button
                  className={`flex-1 rounded-md px-2 py-1.5 text-xs font-medium ${
                    dockTab === "chat"
                      ? "bg-accent text-foreground"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                  onClick={() => setDockTab("chat")}
                >
                  Chat
                </button>
              </div>

              {dockTab === "details" ? (
                <div className="min-h-0 flex-1 overflow-y-auto px-4 py-4">
                  <div className="flex flex-col gap-4">
                    <div className="grid grid-cols-2 gap-3 text-sm">
                      <div>
                        <span className="text-muted-foreground">Score:</span>{" "}
                        {selected.score?.toFixed(2)}
                      </div>
                      <div>
                        <span className="text-muted-foreground">Category:</span>{" "}
                        <CategoryBadge category={selected.diagnosisCategory} />
                      </div>
                      <div>
                        <span className="text-muted-foreground">Severity:</span>{" "}
                        <SeverityBadge severity={selected.diagnosisSeverity} />
                      </div>
                      <div>
                        <span className="text-muted-foreground">
                          Has Errors:
                        </span>{" "}
                        {selected.flagsHasErrors ? "Yes" : "No"}
                      </div>
                    </div>

                    <ScrollArea className="flex-1 min-h-0 h-full">
                      {selected.intent && (
                        <Section title="Intent" content={selected.intent} />
                      )}
                      {selected.desiredBehavior && (
                        <Section
                          title="Desired Behavior"
                          content={selected.desiredBehavior}
                        />
                      )}
                      {selected.observedBehavior && (
                        <Section
                          title="Observed Behavior"
                          content={selected.observedBehavior}
                        />
                      )}
                      {selected.reason && (
                        <Section title="Reason" content={selected.reason} />
                      )}
                      {selected.diagnosisRootCause && (
                        <Section
                          title="Root Cause"
                          content={selected.diagnosisRootCause}
                        />
                      )}
                      {selected.diagnosisFix && (
                        <Section title="Fix" content={selected.diagnosisFix} />
                      )}

                      {errorLogs && errorLogs.length > 0 && (
                        <details className="rounded-md border">
                          <summary className="cursor-pointer px-3 py-2 text-xs font-semibold">
                            Error Logs ({errorLogs.length})
                          </summary>
                          <pre className="max-h-72 overflow-auto p-3 text-xs">
                            {JSON.stringify(errorLogs, null, 2)}
                          </pre>
                        </details>
                      )}

                      {executionLogs && (
                        <details className="rounded-md border">
                          <summary className="cursor-pointer px-3 py-2 text-xs font-semibold">
                            Execution Logs ({executionLogs.length})
                          </summary>
                          <pre className="max-h-72 overflow-auto p-3 text-xs">
                            {JSON.stringify(executionLogs, null, 2)}
                          </pre>
                        </details>
                      )}
                    </ScrollArea>
                  </div>
                </div>
              ) : (
                <div className="flex min-h-0 flex-1 flex-col px-4 py-3 gap-4">
                  {/* Next Steps (no card) */}
                  <div>
                    <h4 className="mb-2 text-xs font-semibold uppercase text-muted-foreground">
                      Recommended Next Steps
                    </h4>
                    <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
                      {getSuggestedNextSteps(selected).map((step) => (
                        <li key={step}>{step}</li>
                      ))}
                    </ul>
                  </div>

                  {/* Chat */}
                  <div className="flex min-h-0 flex-1 flex-col">
                    <div className="mb-2 text-xs font-semibold uppercase text-muted-foreground">
                      Evaluation Agent Chat
                    </div>

                    {/* Messages (ONLY scroll container) */}
                    <ScrollArea className="flex-1 overflow-y-auto space-y-3 pr-1">
                      {chatMessages.map((message, index) => (
                        <div
                          key={`${message.role}-${index}`}
                          className={
                            message.role === "user" ? "text-right" : "text-left"
                          }
                        >
                          <div
                            className={[
                              "inline-block max-w-[85%] whitespace-pre-wrap rounded-lg px-3 py-2 text-sm",
                              message.role === "user"
                                ? "bg-primary text-primary-foreground"
                                : "bg-muted",
                            ].join(" ")}
                          >
                            {message.content}
                          </div>
                        </div>
                      ))}

                      {chatLoading && (
                        <p className="text-sm text-muted-foreground">
                          Thinking...
                        </p>
                      )}

                      <div ref={chatEndRef} />
                    </ScrollArea>

                    {/* Input */}
                    <div className="mt-3 flex gap-2">
                      <textarea
                        value={chatInput}
                        onChange={(e) => setChatInput(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" && !e.shiftKey) {
                            e.preventDefault();
                            void handleSendChatMessage();
                          }
                        }}
                        placeholder="Ask how to fix this run..."
                        className="min-h-11 flex-1 resize-y rounded-md border px-3 py-2 text-sm"
                      />
                      <Button
                        onClick={() => void handleSendChatMessage()}
                        disabled={chatLoading || !chatInput.trim()}
                      >
                        Send
                      </Button>
                    </div>
                  </div>
                </div>
              )}
            </aside>
          )}
        </div>
      </div>
    </div>
  );
}
