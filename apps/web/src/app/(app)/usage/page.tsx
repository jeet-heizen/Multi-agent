"use client";

import * as React from "react";
import { useRouter } from "next/navigation";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { useAuth } from "@/features/auth/hooks/auth-context";
import {
  getUsageDetails,
  getUsageRankings,
  getUsageTimeSeries,
  getXApiUsageDetails,
  getXApiUsageSummary,
  getXApiUsageTimeSeries,
} from "@/features/usage/api/usage-api";
import type {
  RankedIdItem,
  TokenUsageLogPublicUser,
  UsageRankingsResponse,
  UsageTimeSeriesExtendedPoint,
  XApiTokenUsageLogPublicUser,
  XApiUsageTimeSeriesResponse,
  XApiUsageSummary,
} from "@/features/usage/api/usage-api";

import { listWorkflows } from "@/features/workflows/api/workflow-api";
import type { WorkflowPublic } from "@/features/workflows/api/workflow-api";

// ── Helpers ─────────────────────────────────────────────────────────────────

function fmt$(cents: number, decimals = 2): string {
  return `$${(cents / 100).toFixed(decimals)}`;
}

function fmtActivity$(cents: number): string {
  const d = cents / 100;
  if (d === 0) return "$0.0000";
  if (d < 0.01) return `$${d.toFixed(4)}`;
  return `$${d.toFixed(4)}`;
}

function daysInMonth(year: number, month: number): number {
  return new Date(year, month + 1, 0).getDate();
}

function currentMonthLabel(): string {
  return new Date().toLocaleString("en-US", { month: "long", year: "numeric" });
}

// ── MTD computation ──────────────────────────────────────────────────────────
// Uses local (wall-clock) dates since the time series is now bucketed by local date.

function computeMtd(points: UsageTimeSeriesExtendedPoint[]) {
  const now = new Date();
  const year = now.getFullYear();   // local year
  const month = now.getMonth();     // local month (0-indexed)
  const dayOfMonth = now.getDate(); // local day of month
  const totalDays = daysInMonth(year, month);
  const prefix = `${year}-${String(month + 1).padStart(2, "0")}`;

  let mtdCents = 0;
  for (const p of points) {
    if (p.date.startsWith(prefix)) mtdCents += p.totalCostCents;
  }

  const projected = dayOfMonth > 0 ? (mtdCents / dayOfMonth) * totalDays : 0;

  const lastMonthDate = new Date(year, month - 1, 1);
  const lastMonthPrefix = `${lastMonthDate.getFullYear()}-${String(lastMonthDate.getMonth() + 1).padStart(2, "0")}`;
  let lastMonthCents = 0;
  for (const p of points) {
    if (p.date.startsWith(lastMonthPrefix)) lastMonthCents += p.totalCostCents;
  }

  const billDate = new Date(year, month + 1, 0).toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
  });

  return { mtdCents, projected, lastMonthCents, dayOfMonth, totalDays, billDate };
}

// ── Stacked Bar Chart ────────────────────────────────────────────────────────

function StackedBarChart(props: {
  points: UsageTimeSeriesExtendedPoint[];
}): React.JSX.Element {
  const { points } = props;

  if (points.length === 0) {
    return (
      <div className="flex h-48 items-center justify-center text-sm text-muted-foreground">
        No data in this window.
      </div>
    );
  }

  const maxVal = Math.max(1, ...points.map((p) => p.totalCostCents));
  // Local date string (YYYY-MM-DD) to match how the backend now buckets
  const now = new Date();
  const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;

  // Show at most ~8 date labels to avoid crowding
  const labelEvery = Math.max(1, Math.ceil(points.length / 8));

  return (
    <div className="flex items-end gap-[3px] h-48">
      {points.map((p, i) => {
        const cronH = (p.cronCostCents / maxVal) * 100;
        const demandH = (p.onDemandCostCents / maxVal) * 100;
        const isToday = p.date === today;
        const showLabel = i % labelEvery === 0 || i === points.length - 1 || isToday;
        return (
          <div key={p.date} className="flex-1 flex flex-col justify-end" style={{ height: "100%" }}>
            <div
              className="group cursor-pointer flex flex-col justify-end gap-[1px]"
              title={`${p.date}\nOn-demand: ${fmt$(p.onDemandCostCents, 4)}\nRecurring: ${fmt$(p.cronCostCents, 4)}`}
              style={{ height: "calc(100% - 20px)" }}
            >
              <div
                className="w-full rounded-t-[2px] bg-blue-500 opacity-90 group-hover:opacity-100 transition-all"
                style={{ height: `${Math.max(demandH > 0 ? 3 : 0, demandH)}%` }}
              />
              <div
                className="w-full rounded-b-[2px] bg-slate-600"
                style={{ height: `${Math.max(cronH > 0 ? 3 : 0, cronH)}%` }}
              />
            </div>
            <div className="h-5 flex items-end justify-center">
              {showLabel && (
                <span
                  className={`text-[9px] font-mono ${isToday ? "text-blue-400" : "text-muted-foreground"}`}
                >
                  {isToday ? "TODAY" : p.date.slice(5)}
                </span>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}

// ── Monthly Bar Chart ────────────────────────────────────────────────────────

function MonthlyBarChart(props: {
  points: UsageTimeSeriesExtendedPoint[];
  numMonths: number;
}): React.JSX.Element {
  const { points, numMonths } = props;

  const monthMap = new Map<
    string,
    { cronCents: number; demandCents: number; label: string }
  >();
  for (const p of points) {
    const [year, mon] = p.date.split("-");
    const key = `${year}-${mon}`;
    if (!monthMap.has(key)) {
      const d = new Date(parseInt(year), parseInt(mon) - 1, 1);
      monthMap.set(key, {
        cronCents: 0,
        demandCents: 0,
        label: d.toLocaleString("en-US", { month: "short", year: "2-digit" }),
      });
    }
    const row = monthMap.get(key)!;
    row.cronCents += p.cronCostCents;
    row.demandCents += p.onDemandCostCents;
  }

  const months = [...monthMap.values()].slice(-numMonths);

  if (months.length === 0) {
    return (
      <div className="flex h-48 items-center justify-center text-sm text-muted-foreground">
        No data available.
      </div>
    );
  }

  const maxVal = Math.max(1, ...months.map((m) => m.cronCents + m.demandCents));

  return (
    <div className="flex items-stretch gap-6 h-48 px-4">
      {months.map((m) => {
        const cronH = (m.cronCents / maxVal) * 100;
        const demandH = (m.demandCents / maxVal) * 100;
        return (
          <div key={m.label} className="flex-1 flex flex-col items-center">
            {/* Explicit height so percentage bars inside resolve correctly */}
            <div
              className="w-full flex flex-col justify-end gap-[1px]"
              style={{ height: "calc(100% - 20px)" }}
            >
              <div
                className="w-full rounded-t-sm bg-blue-500 opacity-90"
                style={{ height: `${Math.max(demandH > 0 ? 3 : 0, demandH)}%` }}
                title={`On-demand: ${fmt$(m.demandCents)}`}
              />
              <div
                className="w-full bg-slate-600"
                style={{ height: `${Math.max(cronH > 0 ? 3 : 0, cronH)}%` }}
                title={`Recurring: ${fmt$(m.cronCents)}`}
              />
            </div>
            <span className="text-[10px] font-mono text-muted-foreground mt-2">
              {m.label}
            </span>
          </div>
        );
      })}
    </div>
  );
}

// ── Top Scheduled Workflows (Cron Trigger) ──────────────────────────────────

function TopScheduledWorkflows(props: {
  workflows: WorkflowPublic[];
  rankings: RankedIdItem[];
}): React.JSX.Element {
  const { workflows, rankings } = props;

  const cronWorkflowIds = React.useMemo(() => {
    const s = new Set<string>();
    for (const w of workflows) {
      if (w.triggerType === "cron" && w.enabled) s.add(w.id);
    }
    return s;
  }, [workflows]);

  const rows = React.useMemo(() => {
    const filtered = rankings.filter((r) => cronWorkflowIds.has(r.id));
    filtered.sort((a, b) => b.count - a.count);
    return filtered.slice(0, 10);
  }, [rankings, cronWorkflowIds]);

  if (rows.length === 0) {
    return (
      <div className="py-8 text-center text-sm text-muted-foreground">
        No scheduled workflow runs found in the last 30 days.
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {rows.map((wf, idx) => (
        <div key={wf.id} className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <span className="text-xs text-muted-foreground w-5 shrink-0 text-right">
              {idx + 1}.
            </span>
            <span className="text-sm text-foreground truncate">{wf.name ?? wf.id.slice(0, 12)}</span>
          </div>
          <span className="text-xs text-muted-foreground font-mono shrink-0">
            {wf.count.toLocaleString()} runs
          </span>
        </div>
      ))}
    </div>
  );
}

// ── Recent Activity Table ────────────────────────────────────────────────────

const RECENT_DAYS_OPTIONS = [7, 14, 30] as const;
type RecentDaysOption = (typeof RECENT_DAYS_OPTIONS)[number];

type RecentActivityItem =
  | { kind: "llm"; log: TokenUsageLogPublicUser }
  | { kind: "x_api"; log: XApiTokenUsageLogPublicUser };

function RecentActivityTable(props: {
  items: RecentActivityItem[];
  totalCount: number;
  onSeeMore: () => void;
  recentDays: RecentDaysOption;
  onChangeDays: (d: RecentDaysOption) => void;
  busy: boolean;
}): React.JSX.Element {
  const { items, totalCount, onSeeMore, recentDays, onChangeDays, busy } = props;

  return (
    <div>
      <div className="flex items-center justify-between border-b border-border pb-4 mb-4">
        <h3 className="text-xs font-bold uppercase tracking-widest text-foreground">
          Recent Activity
        </h3>
        <div className="flex gap-1">
          {RECENT_DAYS_OPTIONS.map((d) => (
            <button
              key={d}
              onClick={() => onChangeDays(d)}
              className={`text-[10px] font-bold px-2.5 py-1 rounded transition-colors ${
                recentDays === d
                  ? "bg-primary/10 text-primary border border-primary/30"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              L{d}D
            </button>
          ))}
        </div>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-xs">
          <thead>
            <tr className="border-b border-border/50">
              <th className="text-left py-2 px-2 text-muted-foreground font-medium uppercase tracking-wider w-36">
                When
              </th>
              <th className="text-left py-2 px-2 text-muted-foreground font-medium uppercase tracking-wider">
                Activity
              </th>
              <th className="text-right py-2 px-2 text-muted-foreground font-medium uppercase tracking-wider w-24">
                Cost
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border/30">
            {items.map((it) => (
              <tr key={`${it.kind}:${it.log.id}`} className="hover:bg-muted/20 transition-colors">
                <td className="py-2.5 px-2 text-muted-foreground font-mono whitespace-nowrap">
                  {new Date(it.log.createdAt).toLocaleString(undefined, {
                    month: "short",
                    day: "numeric",
                    hour: "2-digit",
                    minute: "2-digit",
                  })}
                </td>
                <td className="py-2.5 px-2">
                  {it.kind === "llm" ? (
                    <>
                      <span className="text-foreground">
                        {it.log.provider}:{it.log.model}
                      </span>
                      <Badge variant="secondary" className="ml-2 text-[10px] py-0 h-4">
                        {it.log.category}
                      </Badge>
                    </>
                  ) : (
                    <>
                      <span className="text-teal-400 font-medium">X API</span>
                      <Badge
                        variant="secondary"
                        className="ml-2 text-[10px] py-0 h-4 bg-teal-500/20 text-teal-400 border-teal-500/30"
                      >
                        {it.log.operation}
                      </Badge>
                    </>
                  )}
                </td>
                {it.kind === "llm" ? (
                  <td className="py-2.5 px-2 text-right font-mono text-foreground">
                    {fmtActivity$(it.log.costCents)}
                  </td>
                ) : (
                  <td className="py-2.5 px-2 text-right font-mono text-teal-400">
                    ${it.log.costDollars.toFixed(4)}
                  </td>
                )}
              </tr>
            ))}
            {items.length === 0 && (
              <tr>
                <td colSpan={3} className="py-8 text-center text-muted-foreground">
                  No activity found.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      {items.length < totalCount && (
        <button
          onClick={onSeeMore}
          disabled={busy}
          className="w-full mt-4 py-2.5 text-[10px] font-bold text-muted-foreground hover:text-foreground disabled:opacity-50 transition uppercase border border-dashed border-border rounded-lg"
        >
          See More Activity ({(totalCount - items.length).toLocaleString()} more)
        </button>
      )}
    </div>
  );
}

// ── Main Page ────────────────────────────────────────────────────────────────

const DAILY_SLIDER_MIN = 7;
const DAILY_SLIDER_MAX = 90;
const DEFAULT_DAILY_DAYS = 7;

export default function UsagePage(): React.JSX.Element {
  const router = useRouter();
  const { state } = useAuth();

  const [viewMode, setViewMode] = React.useState<"daily" | "monthly">("daily");
  const [sliderDays, setSliderDays] = React.useState(DEFAULT_DAILY_DAYS);
  const [monthlySliderMonths, setMonthlySliderMonths] = React.useState(3);

  const [recentDays, setRecentDays] = React.useState<RecentDaysOption>(7);
  const [recentLimit, setRecentLimit] = React.useState(20);

  const [timeSeries, setTimeSeries] = React.useState<UsageTimeSeriesExtendedPoint[]>([]);
  const [rankings, setRankings] = React.useState<UsageRankingsResponse | null>(null);
  const [workflows, setWorkflows] = React.useState<WorkflowPublic[]>([]);
  const [recentItems, setRecentItems] = React.useState<RecentActivityItem[]>([]);
  const [recentTotal, setRecentTotal] = React.useState(0);

  const [xApiSummary, setXApiSummary] = React.useState<XApiUsageSummary | null>(null);
  const [xApiTimeSeries, setXApiTimeSeries] = React.useState<XApiUsageTimeSeriesResponse | null>(null);

  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  const [recentBusy, setRecentBusy] = React.useState(false);

  async function loadMain() {
    setBusy(true);
    setError(null);
    try {
      const [ts, r, wf] = await Promise.all([
        getUsageTimeSeries({ days: 90, tzOffset: new Date().getTimezoneOffset() }),
        getUsageRankings({ days: 30 }),
        listWorkflows(),
      ]);
      setTimeSeries(ts.points);
      setRankings(r);
      setWorkflows(Array.isArray(wf) ? wf : []);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load usage");
    } finally {
      setBusy(false);
    }
  }

  async function loadRecent(days: number, limit: number) {
    setRecentBusy(true);
    try {
      const [llm, xapi] = await Promise.all([
        getUsageDetails({ days, limit, offset: 0 }),
        getXApiUsageDetails({ days, limit, offset: 0 }),
      ]);

      const merged: RecentActivityItem[] = [
        ...llm.logs.map((l) => ({ kind: "llm" as const, log: l })),
        ...xapi.logs.map((l) => ({ kind: "x_api" as const, log: l })),
      ].sort((a, b) => new Date(b.log.createdAt).getTime() - new Date(a.log.createdAt).getTime());

      setRecentItems(merged.slice(0, limit));
      setRecentTotal(llm.totalCount + xapi.totalCount);
    } catch {
      // swallow
    } finally {
      setRecentBusy(false);
    }
  }

  async function loadXApiUsage() {
    try {
      const [summary, timeSeries] = await Promise.all([
        getXApiUsageSummary({ days: 30 }),
        getXApiUsageTimeSeries({ days: 90 }),
      ]);
      setXApiSummary(summary);
      setXApiTimeSeries(timeSeries);
    } catch {
      // swallow - X API might not be configured
    }
  }

  React.useEffect(() => {
    if (state.status === "unauthenticated") router.replace("/login");
    if (state.status !== "authenticated") return;
    void loadMain();
    void loadXApiUsage();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state.status]);

  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    setRecentLimit(20);
    void loadRecent(recentDays, 20);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [recentDays, state.status]);

  // MTD + projected from the 90-day time series
  const mtdData = React.useMemo(() => computeMtd(timeSeries), [timeSeries]);

  // Daily chart: slice to the slider window
  const chartPoints = React.useMemo(
    () => timeSeries.slice(-sliderDays),
    [timeSeries, sliderDays],
  );

  const handleSeeMore = () => {
    const nextLimit = recentLimit + 20;
    setRecentLimit(nextLimit);
    void loadRecent(recentDays, nextLimit);
  };

  const handleChangeDays = (d: RecentDaysOption) => {
    setRecentDays(d);
    setRecentLimit(20);
  };

  return (
    <ScrollArea className="max-h-full">
      <div className="p-6 space-y-8 max-w-5xl">
        {/* Header */}
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-lg font-semibold">Usage & Costs</h1>
            <p className="text-sm text-muted-foreground">
              Tracking spend for {currentMonthLabel()}
            </p>
          </div>
          <Button
            variant="outline"
            size="sm"
            disabled={busy}
            onClick={() => void loadMain()}
          >
            Refresh
          </Button>
        </div>

        {error && <p className="text-sm text-destructive">{error}</p>}

        {/* ── MTD + Projected cards ── */}
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="rounded-2xl border border-border bg-card p-6">
            <p className="text-xs font-medium text-muted-foreground mb-2">
              MTD Costs ({currentMonthLabel()})
            </p>
            <div className="flex items-baseline gap-3">
              <span className="text-4xl font-bold text-foreground">
                {fmt$(mtdData.mtdCents)}
              </span>
              {mtdData.lastMonthCents > 0 && (
                <span className="text-sm text-muted-foreground">
                  vs. {fmt$(mtdData.lastMonthCents)} last month
                </span>
              )}
            </div>
            {xApiSummary && xApiSummary.totalCostDollars > 0 && (
              <div className="text-sm text-muted-foreground mt-1">
                <span className="text-teal-400">X API: </span>
                ${xApiSummary.totalCostDollars.toFixed(4)}
              </div>
            )}
          </div>
          <div className="rounded-2xl border border-primary/20 bg-primary/5 p-6">
            <p className="text-xs font-medium text-primary mb-2">
              Projected Costs for the Month
            </p>
            <div className="flex items-baseline gap-3">
              <span className="text-4xl font-bold text-primary">
                {fmt$(mtdData.projected)}
              </span>
              <span className="text-sm text-primary/60">
                Est. bill date: {mtdData.billDate}
              </span>
            </div>
            {xApiSummary && xApiSummary.totalCostDollars > 0 && (
              <div className="text-sm text-primary/60 mt-1">
                <span className="text-teal-400">X API projected: </span>
                ${(xApiSummary.totalCostDollars / mtdData.dayOfMonth * mtdData.totalDays).toFixed(4)}
              </div>
            )}
          </div>
        </div>

        {/* ── Costs chart ── */}
        <div className="rounded-2xl border border-border bg-card/50 p-6">
          {/* Controls row */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-6">
            {/* View toggle */}
            <div className="flex items-center gap-1 p-1 rounded-lg border border-border bg-muted/30 w-fit">
              <button
                onClick={() => setViewMode("daily")}
                className={`px-4 py-1.5 rounded-md text-sm font-semibold transition-colors ${
                  viewMode === "daily"
                    ? "bg-background text-foreground shadow-sm"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                Usage by Day
              </button>
              <button
                onClick={() => setViewMode("monthly")}
                className={`px-4 py-1.5 rounded-md text-sm font-semibold transition-colors ${
                  viewMode === "monthly"
                    ? "bg-background text-foreground shadow-sm"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                Monthly View
              </button>
            </div>

            {/* Time window slider */}
            {viewMode === "daily" ? (
              <div className="w-full sm:w-72">
                <div className="flex justify-between text-xs text-muted-foreground mb-2 font-mono uppercase tracking-widest">
                  <span>Time Window</span>
                  <span className="text-primary">L{sliderDays} Days</span>
                </div>
                <input
                  type="range"
                  min={DAILY_SLIDER_MIN}
                  max={DAILY_SLIDER_MAX}
                  step={1}
                  value={sliderDays}
                  onChange={(e) => setSliderDays(parseInt(e.target.value))}
                  className="w-full accent-primary"
                />
              </div>
            ) : (
              <div className="w-full sm:w-72">
                <div className="flex justify-between text-xs text-muted-foreground mb-2 font-mono uppercase tracking-widest">
                  <span>Months</span>
                  <span className="text-primary">L{monthlySliderMonths} Months</span>
                </div>
                <input
                  type="range"
                  min={1}
                  max={3}
                  step={1}
                  value={monthlySliderMonths}
                  onChange={(e) => setMonthlySliderMonths(parseInt(e.target.value))}
                  className="w-full accent-primary"
                />
              </div>
            )}
          </div>

          {/* Chart */}
          {viewMode === "daily" ? (
            <StackedBarChart points={chartPoints} />
          ) : (
            <MonthlyBarChart points={timeSeries} numMonths={monthlySliderMonths} />
          )}

          {/* Legend */}
          <div className="flex gap-6 mt-5 pt-4 border-t border-border/50 flex-wrap">
            <div className="flex items-center gap-2">
              <span className="w-3 h-3 rounded-sm bg-blue-500 shrink-0" />
              <span className="text-xs font-semibold text-muted-foreground">
                On-Demand Jobs
              </span>
            </div>
            <div className="flex items-center gap-2">
              <span className="w-3 h-3 rounded-sm bg-slate-600 shrink-0" />
              <span className="text-xs font-semibold text-muted-foreground">
                Recurring Jobs
              </span>
            </div>
            {xApiSummary && xApiSummary.totalCostDollars > 0 && (
              <div className="flex items-center gap-2">
                <span className="w-3 h-3 rounded-sm bg-teal-500 shrink-0" />
                <span className="text-xs font-semibold text-muted-foreground">
                  X API
                </span>
              </div>
            )}
          </div>
        </div>

        {/* ── Two-column grid ── */}
        <div className="grid gap-6 lg:grid-cols-2">
          {/* Top Scheduled Workflows */}
          <div className="rounded-2xl border border-border bg-card/50 p-6">
            <div className="flex items-center justify-between border-b border-border pb-4 mb-5">
              <h3 className="text-xs font-bold uppercase tracking-widest text-foreground">
                Top Scheduled Workflows
              </h3>
              <span className="text-xs text-muted-foreground">L30D</span>
            </div>
            <TopScheduledWorkflows
              workflows={workflows}
              rankings={rankings?.workflows ?? []}
            />
          </div>

          {/* Recent Activity */}
          <div className="rounded-2xl border border-border bg-card/50 p-6">
            <RecentActivityTable
              items={recentItems}
              totalCount={recentTotal}
              onSeeMore={handleSeeMore}
              recentDays={recentDays}
              onChangeDays={handleChangeDays}
              busy={recentBusy}
            />
          </div>
        </div>
      </div>
    </ScrollArea>
  );
}
