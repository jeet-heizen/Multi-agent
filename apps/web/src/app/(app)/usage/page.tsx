"use client";

import * as React from "react";
import { useRouter } from "next/navigation";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Separator } from "@/components/ui/separator";
import { useAuth } from "@/features/auth/hooks/auth-context";
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs";
import {
  getUsageCapabilities,
  getUsageDetails,
  getUsageProviders,
  getUsageRankings,
  getUsageSummary,
  getUsageTimeSeries,
} from "@/features/usage/api/usage-api";
import type {
  CapabilityUsageResponse,
  ProviderModelUsage,
  TokenUsageLogPublicUser,
  UsageCategoryBreakdown,
  UsageRankingsResponse,
  UsageTimeSeriesExtendedPoint,
  UserUsageSummary,
} from "@/features/usage/api/usage-api";

const DAY_OPTIONS = [7, 30, 90] as const;
const DEFAULT_DAYS = 30;

const CHART_COLORS = [
  "var(--chart-1)",
  "var(--chart-2)",
  "var(--chart-3)",
  "var(--chart-4)",
  "var(--chart-5)",
];

function formatDollarsFromCents(cents: number): string {
  return `$${(cents / 100).toFixed(4)}`;
}

function arcPath(
  cx: number,
  cy: number,
  r: number,
  startAngle: number,
  endAngle: number,
): string {
  const polar = (angle: number) => {
    const a = (angle - 90) * (Math.PI / 180);
    return { x: cx + r * Math.cos(a), y: cy + r * Math.sin(a) };
  };
  const start = polar(endAngle);
  const end = polar(startAngle);
  const largeArc = endAngle - startAngle <= 180 ? 0 : 1;
  return [
    `M ${cx} ${cy}`,
    `L ${start.x} ${start.y}`,
    `A ${r} ${r} 0 ${largeArc} 0 ${end.x} ${end.y}`,
    "Z",
  ].join(" ");
}

function PieByCost(props: {
  data: UsageCategoryBreakdown[];
  title: string;
  subtitle: string;
}): React.JSX.Element {
  const { data, title, subtitle } = props;
  const total = data.reduce((acc, d) => acc + (d.costCents ?? 0), 0);

  const slices = React.useMemo(() => {
    if (total <= 0) return [];
    let angle = 0;
    return data
      .filter((d) => (d.costCents ?? 0) > 0)
      .map((d, idx) => {
        const portion = (d.costCents ?? 0) / total;
        const start = angle;
        angle += portion * 360;
        const end = angle;
        return {
          key: d.category,
          category: d.category,
          costCents: d.costCents,
          pct: portion,
          color: CHART_COLORS[idx % CHART_COLORS.length],
          start,
          end,
        };
      });
  }, [data, total]);

  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        <CardDescription>{subtitle}</CardDescription>
      </CardHeader>
      <CardContent>
        <div className="grid gap-4 md:grid-cols-[220px_1fr] md:items-center">
          <div className="mx-auto">
            <svg viewBox="0 0 120 120" className="h-50 w-50">
              <circle
                cx="60"
                cy="60"
                r="52"
                fill="transparent"
                stroke="var(--border)"
                strokeWidth="12"
                opacity="0.4"
              />
              {slices.map((s) => (
                <path
                  key={s.key}
                  d={arcPath(60, 60, 52, s.start, s.end)}
                  fill={s.color}
                  opacity={0.95}
                />
              ))}
              <circle cx="60" cy="60" r="34" fill="var(--background)" />
              <text
                x="60"
                y="56"
                textAnchor="middle"
                className="fill-foreground"
                fontSize="10"
                fontWeight="600"
              >
                Total
              </text>
              <text
                x="60"
                y="72"
                textAnchor="middle"
                className="fill-foreground"
                fontSize="11"
                fontWeight="700"
              >
                {formatDollarsFromCents(total)}
              </text>
            </svg>
          </div>

          <div className="grid gap-2">
            {data.length === 0 || total <= 0 ? (
              <p className="text-sm text-muted-foreground">
                No cost data in this window.
              </p>
            ) : (
              <div className="grid gap-2">
                {slices.map((s) => (
                  <div
                    key={s.key}
                    className="flex items-center justify-between gap-3"
                  >
                    <div className="flex min-w-0 items-center gap-2">
                      <span
                        className="inline-block h-2.5 w-2.5 shrink-0 rounded-sm"
                        style={{ background: s.color }}
                      />
                      <span className="truncate text-sm font-medium">
                        {s.category}
                      </span>
                      <span className="text-xs text-muted-foreground">
                        {Math.round(s.pct * 100)}%
                      </span>
                    </div>
                    <span className="text-sm tabular-nums">
                      {formatDollarsFromCents(s.costCents)}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </CardContent>
    </Card>
  );
}

type SeriesDef<T extends object> = {
  key: keyof T;
  label: string;
  color: string;
  formatter?: (v: number) => string;
};

function LineChartMulti<T extends { date: string }>(props: {
  title: string;
  subtitle: string;
  points: T[];
  series: SeriesDef<T>[];
  yFormatter?: (v: number) => string;
}): React.JSX.Element {
  const { title, subtitle, points, series } = props;
  const width = 860;
  const height = 260;
  const padL = 54;
  const padR = 16;
  const padT = 18;
  const padB = 34;

  const maxY = Math.max(
    1,
    ...points.flatMap((p) => series.map((s) => Number(p[s.key] ?? 0))),
  );

  const xStep =
    points.length > 1 ? (width - padL - padR) / (points.length - 1) : 0;
  const xAt = (i: number) => padL + i * xStep;
  const yAt = (v: number) => {
    const k = (height - padT - padB) / maxY;
    return height - padB - v * k;
  };

  const toPath = (key: keyof T) => {
    if (points.length === 0) return "";
    return points
      .map((p, i) => {
        const x = xAt(i);
        const y = yAt(Number(p[key] ?? 0));
        return `${i === 0 ? "M" : "L"} ${x.toFixed(2)} ${y.toFixed(2)}`;
      })
      .join(" ");
  };

  const tickCount = Math.min(6, Math.max(2, points.length));
  const tickIdx = new Set<number>();
  for (let i = 0; i < tickCount; i++) {
    const idx = Math.round((i * (points.length - 1)) / (tickCount - 1));
    tickIdx.add(idx);
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        <CardDescription>{subtitle}</CardDescription>
      </CardHeader>
      <CardContent>
        <div className="w-full overflow-x-auto">
          <svg viewBox={`0 0 ${width} ${height}`} className="min-w-[860px]">
            <line
              x1={padL}
              y1={height - padB}
              x2={width - padR}
              y2={height - padB}
              stroke="var(--border)"
              opacity="0.6"
            />
            <line
              x1={padL}
              y1={padT}
              x2={padL}
              y2={height - padB}
              stroke="var(--border)"
              opacity="0.6"
            />

            {[0.25, 0.5, 0.75, 1].map((p) => {
              const y = yAt(maxY * p);
              return (
                <line
                  key={p}
                  x1={padL}
                  y1={y}
                  x2={width - padR}
                  y2={y}
                  stroke="var(--border)"
                  opacity="0.25"
                />
              );
            })}

            {series.map((s) => (
              <path
                key={String(s.key)}
                d={toPath(s.key)}
                fill="none"
                stroke={s.color}
                strokeWidth="2.4"
              />
            ))}

            {/* legend */}
            <g transform={`translate(${padL}, ${padT})`}>
              {series.map((s, idx) => (
                <g key={s.label} transform={`translate(${idx * 92}, 0)`}>
                  <rect
                    x="0"
                    y="0"
                    width="10"
                    height="10"
                    fill={s.color}
                    rx="2"
                  />
                  <text x="14" y="9" className="fill-foreground" fontSize="11">
                    {s.label}
                  </text>
                </g>
              ))}
            </g>

            {/* x labels */}
            {points.map((p, i) => {
              if (!tickIdx.has(i)) return null;
              const x = xAt(i);
              const label = p.date.slice(5);
              return (
                <text
                  key={p.date}
                  x={x}
                  y={height - 10}
                  textAnchor="middle"
                  className="fill-muted-foreground"
                  fontSize="10"
                >
                  {label}
                </text>
              );
            })}

            <text
              x={padL - 8}
              y={padT + 10}
              textAnchor="end"
              className="fill-muted-foreground"
              fontSize="10"
            >
              {maxY.toLocaleString()}
            </text>
          </svg>
        </div>
      </CardContent>
    </Card>
  );
}

function ProvidersTable(props: {
  rows: ProviderModelUsage[];
}): React.JSX.Element {
  const { rows } = props;
  return (
    <div className="rounded-xl border border-border overflow-hidden">
      <div className="grid grid-cols-[1fr_140px_140px_120px_160px] gap-3 border-b border-border bg-muted/40 px-4 py-3 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
        <div>Model</div>
        <div>Tokens</div>
        <div>Cost</div>
        <div>Requests</div>
        <div>Distribution</div>
      </div>
      <ScrollArea className="max-h-[420px]">
        {rows.map((r) => (
          <div
            key={`${r.provider}:${r.model}`}
            className="grid grid-cols-[1fr_140px_140px_120px_160px] items-center gap-3 border-b border-border px-4 py-3 text-sm last:border-0"
          >
            <div className="min-w-0">
              <p className="truncate font-medium">
                {r.provider}:{r.model}
              </p>
              <p className="truncate text-xs text-muted-foreground">
                in {r.inputTokens.toLocaleString()} / out{" "}
                {r.outputTokens.toLocaleString()}
              </p>
            </div>
            <div className="tabular-nums">{r.totalTokens.toLocaleString()}</div>
            <div className="tabular-nums">
              {formatDollarsFromCents(r.totalCostCents)}
            </div>
            <div className="tabular-nums">
              {r.requestCount.toLocaleString()}
            </div>
            <div className="flex items-center gap-2">
              <div className="h-2 w-full rounded bg-muted overflow-hidden">
                <div
                  className="h-full rounded bg-primary"
                  style={{
                    width: `${Math.max(0, Math.min(100, r.requestShare * 100))}%`,
                  }}
                />
              </div>
              <span className="w-12 text-right text-xs tabular-nums text-muted-foreground">
                {(r.requestShare * 100).toFixed(1)}%
              </span>
            </div>
          </div>
        ))}
        {rows.length === 0 && (
          <div className="px-4 py-8 text-center text-sm text-muted-foreground">
            No provider usage in this window.
          </div>
        )}
      </ScrollArea>
    </div>
  );
}

function CapabilityUsage(props: {
  data: CapabilityUsageResponse | null;
}): React.JSX.Element {
  const data = props.data;
  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <div className="rounded-xl border border-border overflow-hidden">
        <div className="flex items-center justify-between border-b border-border bg-muted/40 px-4 py-3">
          <div>
            <p className="text-sm font-semibold">Chats</p>
            <p className="text-xs text-muted-foreground">
              Conversation-wise cost
            </p>
          </div>
          <Badge variant="outline" className="tabular-nums">
            {data?.chats.totalChats?.toLocaleString() ?? "0"}
          </Badge>
        </div>
        <ScrollArea className="max-h-[340px]">
          {(data?.chats.conversations ?? []).slice(0, 30).map((c) => (
            <div
              key={c.conversationId}
              className="border-b border-border px-4 py-3 last:border-0"
            >
              <div className="flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium">
                    {c.title ?? "(untitled)"}
                  </p>
                  <p className="truncate text-xs text-muted-foreground">
                    {c.channel ?? "web"} • {c.requestCount.toLocaleString()}{" "}
                    requests
                  </p>
                </div>
                <div className="text-right">
                  <p className="text-sm tabular-nums">
                    {formatDollarsFromCents(c.totalCostCents)}
                  </p>
                  <p className="text-xs text-muted-foreground tabular-nums">
                    {c.totalTokens.toLocaleString()} tokens
                  </p>
                </div>
              </div>
            </div>
          ))}
          {(data?.chats.conversations ?? []).length === 0 && (
            <div className="px-4 py-8 text-center text-sm text-muted-foreground">
              No chat usage in this window.
            </div>
          )}
        </ScrollArea>
      </div>

      <div className="rounded-xl border border-border overflow-hidden">
        <div className="flex items-center justify-between border-b border-border bg-muted/40 px-4 py-3">
          <div>
            <p className="text-sm font-semibold">Workflow Runs</p>
            <p className="text-xs text-muted-foreground">
              Ordered by executions
            </p>
          </div>
          <Badge variant="outline" className="tabular-nums">
            {data?.workflows.totalWorkflowRuns?.toLocaleString() ?? "0"}
          </Badge>
        </div>
        <ScrollArea className="max-h-[340px]">
          {(data?.workflows.workflows ?? []).slice(0, 30).map((w) => (
            <div
              key={w.workflowId}
              className="border-b border-border px-4 py-3 last:border-0"
            >
              <div className="flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium">{w.name}</p>
                  <p className="truncate text-xs text-muted-foreground">
                    {w.workflowId}
                  </p>
                </div>
                <div className="text-right">
                  <p className="text-sm tabular-nums">
                    {w.runCount.toLocaleString()} runs
                  </p>
                  <p className="text-xs text-muted-foreground">
                    Token attribution pending
                  </p>
                </div>
              </div>
            </div>
          ))}
          {(data?.workflows.workflows ?? []).length === 0 && (
            <div className="px-4 py-8 text-center text-sm text-muted-foreground">
              No workflow runs in this window.
            </div>
          )}
        </ScrollArea>
      </div>

      <div className="rounded-xl border border-border overflow-hidden">
        <div className="flex items-center justify-between border-b border-border bg-muted/40 px-4 py-3">
          <div>
            <p className="text-sm font-semibold">Skill Usage</p>
            <p className="text-xs text-muted-foreground">Ordered by cost</p>
          </div>
          <Badge variant="outline">stub</Badge>
        </div>
        <div className="px-4 py-6">
          <p className="text-sm text-muted-foreground">
            Skill attribution isn’t available yet. Backend stub is ready; next
            step is logging skill/tool identifiers into usage logs.
          </p>
        </div>
      </div>
    </div>
  );
}

type RankedItem = { name: string; count: number };
type RankedIdItem = { id: string; name: string | null; count: number };

function RankingList(props: {
  title: string;
  subtitle: string;
  items: (RankedItem | RankedIdItem)[];
  emptyMessage: string;
}): React.JSX.Element {
  const { title, subtitle, items, emptyMessage } = props;
  const total = items.reduce((acc, i) => acc + i.count, 0);
  return (
    <div className="rounded-xl border border-border overflow-hidden">
      <div className="flex items-center justify-between border-b border-border bg-muted/40 px-4 py-3">
        <div>
          <p className="text-sm font-semibold">{title}</p>
          <p className="text-xs text-muted-foreground">{subtitle}</p>
        </div>
        <Badge variant="outline" className="tabular-nums">
          {total.toLocaleString()}
        </Badge>
      </div>
      <ScrollArea className="max-h-[280px]">
        {items.slice(0, 20).map((item, idx) => {
          const name = "name" in item && item.name ? item.name : ("id" in item ? item.id : String(idx));
          const key = "id" in item ? item.id : name;
          const pct = total > 0 ? (item.count / total) * 100 : 0;
          return (
            <div
              key={key}
              className="flex items-center justify-between gap-3 border-b border-border px-4 py-2.5 last:border-0"
            >
              <div className="flex min-w-0 flex-1 items-center gap-3">
                <span className="w-5 text-xs text-muted-foreground tabular-nums">
                  {idx + 1}.
                </span>
                <span className="truncate text-sm font-medium">{name}</span>
              </div>
              <div className="flex items-center gap-3">
                <div className="h-1.5 w-20 rounded bg-muted overflow-hidden">
                  <div
                    className="h-full rounded bg-primary"
                    style={{ width: `${Math.min(100, pct)}%` }}
                  />
                </div>
                <span className="w-14 text-right text-sm tabular-nums">
                  {item.count.toLocaleString()}
                </span>
              </div>
            </div>
          );
        })}
        {items.length === 0 && (
          <div className="px-4 py-6 text-center text-sm text-muted-foreground">
            {emptyMessage}
          </div>
        )}
      </ScrollArea>
    </div>
  );
}

function RankingsDisplay(props: {
  data: UsageRankingsResponse | null;
}): React.JSX.Element {
  const data = props.data;
  return (
    <div className="grid gap-4 lg:grid-cols-3 xl:grid-cols-5">
      <RankingList
        title="Tools"
        subtitle="Most invoked tools"
        items={data?.tools ?? []}
        emptyMessage="No tool usage recorded."
      />
      <RankingList
        title="Skills"
        subtitle="Most invoked skills"
        items={data?.skills ?? []}
        emptyMessage="No skill usage recorded."
      />
      <RankingList
        title="Workflows"
        subtitle="Most run workflows"
        items={data?.workflows ?? []}
        emptyMessage="No workflow runs recorded."
      />
      <RankingList
        title="Cron Jobs"
        subtitle="Most triggered crons"
        items={data?.cronJobs ?? []}
        emptyMessage="No cron runs recorded."
      />
      <RankingList
        title="Subagents"
        subtitle="Most delegated to"
        items={data?.subagents ?? []}
        emptyMessage="No delegations recorded."
      />
    </div>
  );
}

function RecentLogs(props: {
  logs: TokenUsageLogPublicUser[];
}): React.JSX.Element {
  const { logs } = props;
  return (
    <div className="rounded-xl border border-border overflow-hidden">
      <div className="grid grid-cols-[120px_100px_1fr_90px_90px_110px] gap-3 border-b border-border bg-muted/40 px-4 py-3 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
        <div>When</div>
        <div>Category</div>
        <div>Model</div>
        <div>In</div>
        <div>Out</div>
        <div>Cost</div>
      </div>
      <ScrollArea className="max-h-90">
        {logs.map((l) => (
          <div
            key={l.id}
            className="grid grid-cols-[120px_100px_1fr_90px_90px_110px] items-center gap-3 border-b border-border px-4 py-3 text-xs last:border-0"
          >
            <div className="text-muted-foreground">
              {new Date(l.createdAt).toLocaleString()}
            </div>
            <div>
              <Badge variant="secondary" className="text-xs">
                {l.category}
              </Badge>
            </div>
            <div className="truncate">
              {l.provider}:{l.model}
            </div>
            <div className="tabular-nums">{l.inputTokens.toLocaleString()}</div>
            <div className="tabular-nums">
              {l.outputTokens.toLocaleString()}
            </div>
            <div className="tabular-nums">
              {formatDollarsFromCents(l.costCents)}
            </div>
          </div>
        ))}
        {logs.length === 0 && (
          <div className="px-4 py-8 text-center text-sm text-muted-foreground">
            No logs.
          </div>
        )}
      </ScrollArea>
    </div>
  );
}

export default function UsagePage(): React.JSX.Element {
  const router = useRouter();
  const { state } = useAuth();

  const [days, setDays] = React.useState<number>(DEFAULT_DAYS);
  const [category, setCategory] = React.useState<string>("all");
  const [summary, setSummary] = React.useState<UserUsageSummary | null>(null);
  const [timeSeries, setTimeSeries] = React.useState<
    UsageTimeSeriesExtendedPoint[]
  >([]);
  const [providers, setProviders] = React.useState<ProviderModelUsage[]>([]);
  const [capabilities, setCapabilities] =
    React.useState<CapabilityUsageResponse | null>(null);
  const [rankings, setRankings] = React.useState<UsageRankingsResponse | null>(
    null,
  );
  const [logs, setLogs] = React.useState<TokenUsageLogPublicUser[]>([]);
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);

  const categories = React.useMemo(() => {
    const base = ["all"];
    if (!summary) return base;
    return base.concat(summary.byCategory.map((c) => c.category));
  }, [summary]);

  async function reload() {
    setBusy(true);
    setError(null);
    try {
      const cat = category === "all" ? undefined : category;
      const [s, ts, p, c, d, r] = await Promise.all([
        getUsageSummary({ days, category: cat }),
        getUsageTimeSeries({ days, category: cat }),
        getUsageProviders({ days, category: cat }),
        getUsageCapabilities({ days }),
        getUsageDetails({ days, category: cat, limit: 200, offset: 0 }),
        getUsageRankings({ days }),
      ]);
      setSummary(s);
      setTimeSeries(ts.points);
      setProviders(p.rows);
      setCapabilities(c);
      setLogs(d.logs);
      setRankings(r);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load usage");
    } finally {
      setBusy(false);
    }
  }

  React.useEffect(() => {
    if (state.status === "unauthenticated") router.replace("/login");
    if (state.status !== "authenticated") return;
    reload();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state.status, days, category]);

  const cost = summary?.totalCostCents ?? 0;
  const totalTokens = summary?.totalTokens ?? 0;

  return (
    <ScrollArea className="max-h-full">
      <div className="p-6">
        <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <h1 className="text-lg font-semibold">Token Usage Dashboard</h1>
            <p className="text-sm text-muted-foreground">
              Diagnose how many tokens you consume and what categories, models,
              and features drive cost.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <div className="grid gap-1">
              <Label className="text-xs text-muted-foreground">Window</Label>
              <select
                className="h-9 rounded border border-border bg-background px-2 text-sm"
                value={String(days)}
                onChange={(e) => setDays(parseInt(e.target.value, 10))}
              >
                {DAY_OPTIONS.map((d) => (
                  <option key={d} value={String(d)}>
                    Last {d} days
                  </option>
                ))}
              </select>
            </div>
            <div className="grid gap-1">
              <Label className="text-xs text-muted-foreground">Category</Label>
              <select
                className="h-9 rounded border border-border bg-background px-2 text-sm"
                value={category}
                onChange={(e) => setCategory(e.target.value)}
              >
                {categories.map((c) => (
                  <option key={c} value={c}>
                    {c === "all" ? "All" : c}
                  </option>
                ))}
              </select>
            </div>
            <Button
              variant="outline"
              className="h-9"
              disabled={busy}
              onClick={() => void reload()}
            >
              Refresh
            </Button>
          </div>
        </div>

        {error ? (
          <p className="mb-4 text-sm text-destructive">{error}</p>
        ) : null}

        {/* Cost & Usage */}
        <div className="grid gap-4 lg:grid-cols-3">
          <Card className="lg:col-span-1">
            <CardHeader>
              <CardTitle>Cost & Usage</CardTitle>
              <CardDescription>
                Combined overview for the selected window.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <div className="grid gap-3">
                <div className="flex items-center justify-between">
                  <span className="text-sm text-muted-foreground">
                    Input tokens
                  </span>
                  <span className="text-sm font-semibold tabular-nums">
                    {(summary?.totalInputTokens ?? 0).toLocaleString()}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-sm text-muted-foreground">
                    Output tokens
                  </span>
                  <span className="text-sm font-semibold tabular-nums">
                    {(summary?.totalOutputTokens ?? 0).toLocaleString()}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-sm text-muted-foreground">
                    Total tokens
                  </span>
                  <span className="text-sm font-semibold tabular-nums">
                    {totalTokens.toLocaleString()}
                  </span>
                </div>
                <Separator />
                <div className="flex items-center justify-between">
                  <span className="text-sm text-muted-foreground">
                    Estimated cost
                  </span>
                  <span className="text-sm font-semibold tabular-nums">
                    {formatDollarsFromCents(cost)}
                  </span>
                </div>
              </div>
            </CardContent>
          </Card>

          <div className="lg:col-span-2">
            <PieByCost
              data={summary?.byCategory ?? []}
              title="Tokens By Category"
              subtitle="Pie slices show share of total cost by category."
            />
          </div>
        </div>

        <Separator className="my-6" />

        {/* Time Series */}
        <div className="grid gap-3">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-sm font-semibold">Time Series Data</h2>
              <p className="text-xs text-muted-foreground">
                Usage costs, token consumption, and activity over time
              </p>
            </div>
          </div>
          <Tabs defaultValue="cost" className="w-full">
            <TabsList className="grid w-full grid-cols-3">
              <TabsTrigger value="cost">Cost</TabsTrigger>
              <TabsTrigger value="tokens">Tokens</TabsTrigger>
              <TabsTrigger value="activity">Activity</TabsTrigger>
            </TabsList>

            <TabsContent value="cost" className="mt-4">
              <LineChartMulti<UsageTimeSeriesExtendedPoint>
                title="Cost Over Time"
                subtitle="Daily input vs output cost (computed from tokens + configured model pricing) and total."
                points={timeSeries}
                series={[
                  {
                    key: "inputCostCents",
                    label: "input",
                    color: "var(--chart-2)",
                    formatter: formatDollarsFromCents,
                  },
                  {
                    key: "outputCostCents",
                    label: "output",
                    color: "var(--chart-1)",
                    formatter: formatDollarsFromCents,
                  },
                  {
                    key: "totalCostCents",
                    label: "total",
                    color: "var(--chart-4)",
                    formatter: formatDollarsFromCents,
                  },
                ]}
              />
            </TabsContent>

            <TabsContent value="tokens" className="mt-4">
              <LineChartMulti<UsageTimeSeriesExtendedPoint>
                title="Tokens Over Time"
                subtitle="Daily input vs output tokens and total token consumption."
                points={timeSeries}
                series={[
                  {
                    key: "inputTokens",
                    label: "input",
                    color: "var(--chart-2)",
                  },
                  {
                    key: "outputTokens",
                    label: "output",
                    color: "var(--chart-1)",
                  },
                  {
                    key: "totalTokens",
                    label: "total",
                    color: "var(--chart-4)",
                  },
                ]}
              />
            </TabsContent>

            <TabsContent value="activity" className="mt-4">
              <LineChartMulti<UsageTimeSeriesExtendedPoint>
                title="Cron / Workflow / Chat Activity"
                subtitle="Number of usage records per day (proxy for requests) by category."
                points={timeSeries}
                series={[
                  { key: "chatCount", label: "chat", color: "var(--chart-1)" },
                  {
                    key: "workflowCount",
                    label: "workflow",
                    color: "var(--chart-3)",
                  },
                  { key: "cronCount", label: "cron", color: "var(--chart-5)" },
                ]}
              />
            </TabsContent>
          </Tabs>
        </div>

        <Separator className="my-6" />

        {/* Capability usage */}
        <div className="grid gap-3">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-sm font-semibold">Capability Usage</h2>
              <p className="text-xs text-muted-foreground">
                What features are driving cost and how often they run.
              </p>
            </div>
          </div>
          <CapabilityUsage data={capabilities} />
        </div>

        <Separator className="my-6" />

        {/* Most Used Rankings */}
        <div className="grid gap-3">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-sm font-semibold">Most Used</h2>
              <p className="text-xs text-muted-foreground">
                Invocation rankings for tools, skills, workflows, cron jobs, and
                subagent delegations.
              </p>
            </div>
          </div>
          <RankingsDisplay data={rankings} />
        </div>

        <Separator className="my-6" />

        {/* Providers */}
        <div className="grid gap-3">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-sm font-semibold">Providers Used</h2>
              <p className="text-xs text-muted-foreground">
                Tokens, cost, and request distribution by model.
              </p>
            </div>
            <Badge variant="outline" className="tabular-nums">
              {providers.length.toLocaleString()} rows
            </Badge>
          </div>
          <ProvidersTable rows={providers} />
        </div>

        <Separator className="my-6" />

        {/* Recent logs */}
        <div className="grid gap-3">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-sm font-semibold">Recent Activity</h2>
              <p className="text-xs text-muted-foreground">
                Most recent logs for the selected filters.
              </p>
            </div>
            <Badge variant="outline" className="tabular-nums">
              {logs.length.toLocaleString()} rows
            </Badge>
          </div>
          <RecentLogs logs={logs} />
        </div>
      </div>
    </ScrollArea>
  );
}
