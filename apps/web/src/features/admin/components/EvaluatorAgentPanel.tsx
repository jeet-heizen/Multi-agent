"use client";

import * as React from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ScrollArea } from "@/components/ui/scroll-area";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { fetchEvaluations, type EvaluationRecord, runEvaluator } from "@/features/admin/api/evaluator-api";

const SEVERITIES = ["low", "medium", "high", "critical"];
const CATEGORIES = ["AGENT", "CODE", "EXTERNAL", "NONE"];

function SeverityBadge({ severity }: { severity: string | null }) {
  const colors: Record<string, string> = {
    low: "bg-green-100 text-green-800",
    medium: "bg-yellow-100 text-yellow-800",
    high: "bg-orange-100 text-orange-800",
    critical: "bg-red-100 text-red-800",
  };
  if (!severity) return null;
  return (
    <span className={`rounded-full px-2 py-0.5 text-xs ${colors[severity] || ""}`}>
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
    <span className={`rounded-full px-2 py-0.5 text-xs ${colors[category] || ""}`}>
      {category}
    </span>
  );
}

export function EvaluatorAgentPanel(): React.JSX.Element {
  const [records, setRecords] = React.useState<EvaluationRecord[]>([]);
  const [loading, setLoading] = React.useState(false);
  const [running, setRunning] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [cursor, setCursor] = React.useState<string | null>(null);
  const [hasMore, setHasMore] = React.useState(false);

  const [runIdFilter, setRunIdFilter] = React.useState("");
  const [categoryFilter, setCategoryFilter] = React.useState("");
  const [severityFilter, setSeverityFilter] = React.useState("");

  const [selected, setSelected] = React.useState<EvaluationRecord | null>(null);

  async function load(append = false) {
    setLoading(true);
    setError(null);
    try {
      const params = {
        run_id: runIdFilter || undefined,
        category: categoryFilter || undefined,
        severity: severityFilter || undefined,
        limit: 50,
        cursor: append ? cursor || undefined : undefined,
      };
      const res = await fetchEvaluations(params);
      setRecords((prev) => (append ? [...prev, ...res.data] : res.data));
      setCursor(res.nextCursor);
      setHasMore(!!res.nextCursor);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load");
    } finally {
      setLoading(false);
    }
  }

  React.useEffect(() => {
    load();
  }, [categoryFilter, severityFilter]);

  async function handleRun() {
    setRunning(true);
    setError(null);
    try {
      await runEvaluator(runIdFilter || undefined);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to run");
    } finally {
      setRunning(false);
    }
  }

  function handleClearFilters() {
    setRunIdFilter("");
    setCategoryFilter("");
    setSeverityFilter("");
  }

  const errorLogs = selected?.errorLogs as unknown[] | null;
  const executionLogs = selected?.executionLogs as unknown[] | null;

  return (
    <div className="p-6">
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
              <option key={c} value={c}>{c}</option>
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
              <option key={s} value={s}>{s}</option>
            ))}
          </select>
        </div>

        <Button variant="outline" onClick={handleClearFilters} className="h-9">
          Clear
        </Button>

        <div className="flex-1" />

        <Button variant="outline" onClick={() => load()} disabled={loading} className="h-9">
          Refresh
        </Button>
        <Button onClick={handleRun} disabled={running} className="h-9">
          {running ? "Running..." : "Run Evaluator"}
        </Button>
      </div>

      {error && <p className="mb-4 text-sm text-destructive">{error}</p>}

      <div className="rounded-xl border border-border overflow-hidden">
        <div className="grid grid-cols-[120px_80px_100px_100px_1fr_120px] gap-4 border-b border-border bg-muted/40 px-4 py-3 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
          <div>Run ID</div>
          <div>Score</div>
          <div>Category</div>
          <div>Severity</div>
          <div>Issue</div>
          <div>Created</div>
        </div>

        <ScrollArea className="max-h-[calc(100vh-320px)]">
          {records.length === 0 ? (
            <div className="px-4 py-8 text-center text-sm text-muted-foreground">
              No evaluations found.
            </div>
          ) : (
            records.map((r) => (
              <div
                key={r.id}
                className="grid grid-cols-[120px_80px_100px_100px_1fr_120px] items-center gap-4 border-b border-border px-4 py-3 text-sm cursor-pointer hover:bg-accent/30"
                onClick={() => setSelected(r)}
              >
                <div className="truncate text-xs font-mono">{r.runId.slice(0, 12)}...</div>
                <div className="tabular-nums">{r.score?.toFixed(2) ?? "-"}</div>
                <div><CategoryBadge category={r.diagnosisCategory} /></div>
                <div><SeverityBadge severity={r.diagnosisSeverity} /></div>
                <div className="truncate text-muted-foreground">{r.diagnosisIssue ?? "-"}</div>
                <div className="text-xs text-muted-foreground">
                  {r.createdAt ? new Date(r.createdAt).toLocaleDateString() : "-"}
                </div>
              </div>
            ))
          )}
        </ScrollArea>

        {hasMore && (
          <div className="p-3 text-center">
            <Button variant="outline" size="sm" onClick={() => load(true)} disabled={loading}>
              Load More
            </Button>
          </div>
        )}
      </div>

      <Dialog open={!!selected} onOpenChange={(open) => !open && setSelected(null)}>
        <DialogContent className="max-w-2xl max-h-[80vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle>Evaluation: {selected?.runId}</DialogTitle>
          </DialogHeader>

          {selected && (
            <div className="grid gap-4">
              <div className="grid grid-cols-2 gap-4 text-sm">
                <div>
                  <span className="text-muted-foreground">Score:</span> {selected.score?.toFixed(2)}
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
                  <span className="text-muted-foreground">Has Errors:</span>{" "}
                  {selected.flagsHasErrors ? "Yes" : "No"}
                </div>
              </div>

              {selected.intent && (
                <div>
                  <h4 className="text-xs font-semibold uppercase text-muted-foreground mb-1">Intent</h4>
                  <p className="text-sm">{selected.intent}</p>
                </div>
              )}

              {selected.desiredBehavior && (
                <div>
                  <h4 className="text-xs font-semibold uppercase text-muted-foreground mb-1">Desired Behavior</h4>
                  <p className="text-sm">{selected.desiredBehavior}</p>
                </div>
              )}

              {selected.observedBehavior && (
                <div>
                  <h4 className="text-xs font-semibold uppercase text-muted-foreground mb-1">Observed Behavior</h4>
                  <p className="text-sm">{selected.observedBehavior}</p>
                </div>
              )}

              {selected.reason && (
                <div>
                  <h4 className="text-xs font-semibold uppercase text-muted-foreground mb-1">Reason</h4>
                  <p className="text-sm">{selected.reason}</p>
                </div>
              )}

              {selected.diagnosisRootCause && (
                <div>
                  <h4 className="text-xs font-semibold uppercase text-muted-foreground mb-1">Root Cause</h4>
                  <p className="text-sm">{selected.diagnosisRootCause}</p>
                </div>
              )}

              {selected.diagnosisFix && (
                <div>
                  <h4 className="text-xs font-semibold uppercase text-muted-foreground mb-1">Fix</h4>
                  <p className="text-sm">{selected.diagnosisFix}</p>
                </div>
              )}

              {errorLogs && errorLogs.length > 0 && (
                <details className="rounded-md border">
                  <summary className="cursor-pointer px-3 py-2 text-xs font-semibold">
                    Error Logs ({errorLogs.length})
                  </summary>
                  <pre className="max-h-60 overflow-auto p-3 text-xs">
                    {JSON.stringify(errorLogs, null, 2)}
                  </pre>
                </details>
              )}

              {executionLogs && (
                <details className="rounded-md border">
                  <summary className="cursor-pointer px-3 py-2 text-xs font-semibold">
                    Execution Logs ({executionLogs.length})
                  </summary>
                  <pre className="max-h-60 overflow-auto p-3 text-xs">
                    {JSON.stringify(executionLogs, null, 2)}
                  </pre>
                </details>
              )}
            </div>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}