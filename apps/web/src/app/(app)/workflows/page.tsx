"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  ReactFlow,
  Background,
  BackgroundVariant,
  Controls,
  MiniMap,
  addEdge,
  useNodesState,
  useEdgesState,
  type Node,
  type Edge,
  type Connection,
  type NodeTypes,
  Handle,
  Position,
  MarkerType,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";

import { Heart, Play, Square, Bot, Wrench, GitBranch, Globe, CheckCircle2, XCircle, Loader2, Sparkles, ArrowRight, Search, FlaskConical, Layers, Trash2, Power, PowerOff, X, Star } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Badge } from "@/components/ui/badge";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  Sheet,
  SheetContent,
} from "@/components/ui/sheet";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { useAuth } from "@/features/auth/hooks/auth-context";
import { listAgents } from "@/features/agents/api/agents-api";
import type { AgentPublic } from "@/features/agents/types/agents-types";
import {
  listWorkflows,
  createWorkflow,
  updateWorkflow,
  deleteWorkflow,
  runWorkflowStream,
  listWorkflowRuns,
  listTools,
  getWorkflow,
  aiEditWorkflow,
  rerunWorkflowNode,
  generateWorkflowDescription,
  startSmartBuilder,
  streamBuilderEvents,
  submitBuilderClarification,
  type WorkflowNode,
  type WorkflowPublic,
  type WorkflowRunPublic,
  type NodeOutput,
  type ToolPublic,
  type JsonSchema,
  type JsonSchemaProperty,
  type ApiHeader,
  type BuilderEvent,
  type BuilderQuestion,
  type BuilderPlanNode,
} from "@/features/workflows/api/workflow-api";
import { publishWorkflowAsTemplate } from "@/features/library/api/library-api";

/* -------------------------------------------------------------------------- */
/*  Formatting helpers                                                         */
/* -------------------------------------------------------------------------- */

function formatDuration(startedAt: string, finishedAt: string | null): string {
  if (!finishedAt) return "Running...";
  const ms = new Date(finishedAt).getTime() - new Date(startedAt).getTime();
  const seconds = Math.floor(ms / 1000);
  if (seconds < 60) return `${seconds}s`;
  return `${Math.floor(seconds / 60)}m ${seconds % 60}s`;
}

function formatRunTimestamp(iso: string): string {
  const d = new Date(iso);
  return (
    d.toLocaleDateString("en-US", { month: "long", day: "numeric", year: "numeric" }) +
    " at " +
    d.toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit" })
  );
}

function formatLastRunShort(iso: string): string {
  const d = new Date(iso);
  const now = new Date();
  const sameDay = d.toDateString() === now.toDateString();
  const yesterday = new Date(now);
  yesterday.setDate(yesterday.getDate() - 1);
  const isYesterday = d.toDateString() === yesterday.toDateString();
  const time = d.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
  if (sameDay) return `Today at ${time}`;
  if (isYesterday) return `Yesterday at ${time}`;
  return d.toLocaleDateString("en-US", { month: "short", day: "numeric" }) + ` at ${time}`;
}

/* -------------------------------------------------------------------------- */
/*  Cron next-run calculator                                                   */
/* -------------------------------------------------------------------------- */

function cronFieldMatches(field: string, value: number, min: number, max: number): boolean {
  if (field === "*") return true;
  for (const part of field.split(",")) {
    if (part.includes("/")) {
      const [range, step] = part.split("/");
      const stepN = parseInt(step, 10);
      const start = range === "*" ? min : parseInt(range, 10);
      if (value >= start && (value - start) % stepN === 0) return true;
    } else if (part.includes("-")) {
      const [lo, hi] = part.split("-").map(Number);
      if (value >= lo && value <= hi) return true;
    } else {
      if (parseInt(part, 10) === value) return true;
    }
  }
  return false;
}

function getNextCronRun(cronExpr: string | null): Date | null {
  if (!cronExpr) return null;
  const parts = cronExpr.trim().split(/\s+/);
  if (parts.length !== 5) return null;
  const [minute, hour, dom, month, dow] = parts;

  const candidate = new Date();
  candidate.setSeconds(0, 0);
  candidate.setMinutes(candidate.getMinutes() + 1);

  for (let i = 0; i < 10080; i++) {
    const m = candidate.getMonth() + 1;
    const d = candidate.getDate();
    const h = candidate.getHours();
    const min = candidate.getMinutes();
    const w = candidate.getDay();
    if (
      cronFieldMatches(month, m, 1, 12) &&
      cronFieldMatches(dom, d, 1, 31) &&
      cronFieldMatches(dow, w, 0, 6) &&
      cronFieldMatches(hour, h, 0, 23) &&
      cronFieldMatches(minute, min, 0, 59)
    ) {
      return new Date(candidate);
    }
    candidate.setMinutes(candidate.getMinutes() + 1);
  }
  return null;
}

function formatNextRun(cronExpr: string | null): string | null {
  const next = getNextCronRun(cronExpr);
  if (!next) return null;
  const now = new Date();
  const diffMs = next.getTime() - now.getTime();
  const diffMin = Math.round(diffMs / 60000);
  const time = next.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });

  if (diffMin < 60) return `in ${diffMin} min`;

  const tomorrow = new Date(now);
  tomorrow.setDate(tomorrow.getDate() + 1);
  const sameDay = next.toDateString() === now.toDateString();
  const isTomorrow = next.toDateString() === tomorrow.toDateString();

  if (sameDay) return `today at ${time}`;
  if (isTomorrow) return `tomorrow at ${time}`;

  const days = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  if (diffMs < 7 * 24 * 60 * 60 * 1000) return `${days[next.getDay()]} at ${time}`;
  return next.toLocaleDateString("en-US", { month: "short", day: "numeric" }) + ` at ${time}`;
}

/* -------------------------------------------------------------------------- */
/*  Auto-layout helper                                                         */
/* -------------------------------------------------------------------------- */

/** Horizontal pitch for layout + overlap checks (keep in sync with node `w-60` + gap). */
const WORKFLOW_LAYOUT_NODE_WIDTH = 248;
const WORKFLOW_LAYOUT_H_GAP = 56;
const WORKFLOW_LAYOUT_NODE_HEIGHT = 128;
const WORKFLOW_LAYOUT_V_GAP = 72;

function autoLayoutNodes(nodes: Node[], edges: Edge[]): Node[] {
  if (!nodes.length) return nodes;

  // Build adjacency list for topological ordering
  const outgoing: Record<string, string[]> = {};
  const incoming: Record<string, number> = {};
  for (const n of nodes) {
    outgoing[n.id] = [];
    incoming[n.id] = 0;
  }
  for (const e of edges) {
    outgoing[e.source]?.push(e.target);
    if (incoming[e.target] !== undefined) incoming[e.target]++;
  }

  // BFS topological layers
  const layers: string[][] = [];
  const visited = new Set<string>();
  let queue = nodes.filter((n) => incoming[n.id] === 0).map((n) => n.id);
  while (queue.length) {
    layers.push(queue);
    queue.forEach((id) => visited.add(id));
    const next: string[] = [];
    for (const id of queue) {
      for (const child of outgoing[id] ?? []) {
        if (!visited.has(child)) {
          next.push(child);
        }
      }
    }
    queue = [...new Set(next)];
  }

  const posMap: Record<string, { x: number; y: number }> = {};

  layers.forEach((layer, yi) => {
    const totalWidth =
      layer.length * WORKFLOW_LAYOUT_NODE_WIDTH + (layer.length - 1) * WORKFLOW_LAYOUT_H_GAP;
    const startX = -totalWidth / 2 + 400;
    layer.forEach((id, xi) => {
      posMap[id] = {
        x: startX + xi * (WORKFLOW_LAYOUT_NODE_WIDTH + WORKFLOW_LAYOUT_H_GAP),
        y: 80 + yi * (WORKFLOW_LAYOUT_NODE_HEIGHT + WORKFLOW_LAYOUT_V_GAP),
      };
    });
  });

  return nodes.map((n) => ({
    ...n,
    position: posMap[n.id] ?? n.position,
  }));
}

/** True when every node is at origin (templates) or any same-row pair is closer than layout spacing (overlapping / crowded). */
function graphNeedsAutoLayout(nodes: Node[]): boolean {
  if (!nodes.length) return false;
  const allZero = nodes.every((n) => n.position.x === 0 && n.position.y === 0);
  if (allZero) return true;
  const minDx = WORKFLOW_LAYOUT_NODE_WIDTH + WORKFLOW_LAYOUT_H_GAP;
  const rowTolerance = 64;
  for (let i = 0; i < nodes.length; i++) {
    for (let j = i + 1; j < nodes.length; j++) {
      const dy = Math.abs(nodes[i].position.y - nodes[j].position.y);
      if (dy > rowTolerance) continue;
      const dx = Math.abs(nodes[i].position.x - nodes[j].position.x);
      if (dx < minDx) return true;
    }
  }
  return false;
}

function layoutWorkflowGraph(nodes: Node[], edges: Edge[]): Node[] {
  return graphNeedsAutoLayout(nodes) ? autoLayoutNodes(nodes, edges) : nodes;
}

/* -------------------------------------------------------------------------- */
/*  Custom Node Components                                                     */
/* -------------------------------------------------------------------------- */

type NodeData = { label: string; executionStatus?: string; executionPhase?: string; isOutput?: boolean };

/** Shared shell: crisp border + subtle top inner highlight on dark (Workflow Architect–style). */
const wfStepCardBase =
  "relative w-60 rounded-[10px] border bg-card shadow-none backdrop-blur-sm transition-[border-color,box-shadow] duration-200 dark:shadow-[inset_0_1px_0_0_oklch(1_0_0_/9%)]";

const wfActionClass =
  "text-[14px] font-semibold leading-snug tracking-tight text-foreground line-clamp-2";

function NodeStatusBadge({ status }: { status?: string }) {
  if (!status) return null;
  if (status === "running") return (
    <span className="flex shrink-0 items-center">
      <Loader2 className="h-3 w-3 animate-spin text-cyan-400/90" />
    </span>
  );
  if (status === "completed" || status === "evaluated") return (
    <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-400/90" />
  );
  if (status === "failed") return (
    <XCircle className="h-3.5 w-3.5 shrink-0 text-rose-400/90" />
  );
  return null;
}

/** Live phase text shown under a node's label while it's executing (e.g. "Searching the web…"). */
function NodeRunningPhase({ phase }: { phase?: string }) {
  return (
    <span className="mt-1 block animate-pulse truncate text-[11px] font-medium text-cyan-600/90 dark:text-cyan-300/90">
      {phase || "Ideating…"}
    </span>
  );
}

/** Small badge marking a node whose result is surfaced as a workflow output. */
function OutputNodeBadge() {
  return (
    <span
      className="absolute -right-1.5 -top-1.5 flex h-5 w-5 items-center justify-center rounded-full border border-amber-400/50 bg-amber-400/20 text-amber-500 shadow-sm dark:text-amber-300"
      title="Output node — shown in run results"
    >
      <Star className="h-3 w-3 fill-current" />
    </span>
  );
}

function StartNode({ data }: { data: NodeData }) {
  const executing = data.executionStatus === "running";
  const completed = data.executionStatus === "completed";
  return (
    <div className="relative flex w-56 flex-col items-center">
      <div
        className={`relative flex items-center gap-2 rounded-full border border-emerald-500/35 bg-emerald-500/[0.07] px-4 py-2 text-sm font-semibold text-emerald-700 shadow-none transition-all duration-200 dark:border-emerald-400/45 dark:bg-emerald-500/12 dark:text-emerald-100${executing ? " animate-pulse border-emerald-400/55" : ""}${completed ? " border-emerald-400/50" : ""}`}
      >
        <Play className="h-3.5 w-3.5 fill-current opacity-90" />
        <span>Start</span>
      </div>
      <Handle type="source" position={Position.Bottom} className="h-2! w-2! rounded-full! border! border-background! bg-emerald-500/80!" />
    </div>
  );
}

function EndNode({ data }: { data: NodeData }) {
  const completed = data.executionStatus === "completed";
  return (
    <div className="relative flex w-56 flex-col items-center">
      <Handle type="target" position={Position.Top} className="h-2! w-2! rounded-full! border! border-background! bg-rose-500/80!" />
      <div
        className={`relative flex items-center gap-2 rounded-full border border-rose-500/35 bg-rose-500/[0.07] px-4 py-2 text-sm font-semibold text-rose-700 shadow-none transition-all duration-200 dark:border-rose-400/45 dark:bg-rose-500/12 dark:text-rose-100${completed ? " border-rose-400/50" : ""}`}
      >
        <Square className="h-3 w-3 fill-current opacity-90" />
        <span>End</span>
      </div>
    </div>
  );
}

function AgentCallNode({ data }: { data: NodeData }) {
  const status = data.executionStatus;
  const isCompleted = status === "completed";
  const isFailed = status === "failed";
  const isRunning = status === "running";
  return (
    <div
      className={`${wfStepCardBase} ${
        isCompleted
          ? "border-emerald-500/50"
          : isFailed
            ? "border-rose-500/50"
            : isRunning
              ? "border-cyan-400/55 shadow-[0_0_24px_-6px_rgba(34,211,238,0.35)] dark:shadow-[0_0_24px_-6px_rgba(34,211,238,0.35),inset_0_1px_0_0_oklch(1_0_0_/10%)]"
              : "border-border dark:border-[oklch(1_0_0_/17%)]"
      }`}
    >
      {data.isOutput && <OutputNodeBadge />}
      <Handle type="target" position={Position.Top} className="h-2! w-2! rounded-full! border! !border-background !bg-zinc-400 dark:!bg-zinc-500" />
      <div className="flex items-start gap-3 px-4 py-4">
        <div
          className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-indigo-400/30 bg-indigo-500/[0.12] dark:border-indigo-400/35 dark:bg-indigo-500/[0.18]"
          title="Agent"
        >
          <Bot className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-200/95" />
        </div>
        <div className="min-w-0 flex-1">
          <p className={wfActionClass}>
            {data.label || (
              <span className="text-[13px] font-normal italic text-muted-foreground">Select agent…</span>
            )}
          </p>
          {isRunning && <NodeRunningPhase phase={data.executionPhase} />}
        </div>
        <NodeStatusBadge status={status} />
      </div>
      <Handle type="source" position={Position.Bottom} className="!h-2 !w-2 !rounded-full !border !border-background !bg-zinc-400 dark:!bg-zinc-500" />
    </div>
  );
}

function ToolCallNode({ data }: { data: NodeData }) {
  const status = data.executionStatus;
  const isCompleted = status === "completed";
  const isFailed = status === "failed";
  const isRunning = status === "running";
  return (
    <div
      className={`${wfStepCardBase} ${
        isCompleted
          ? "border-emerald-500/50"
          : isFailed
            ? "border-rose-500/50"
            : isRunning
              ? "border-cyan-400/55 shadow-[0_0_24px_-6px_rgba(34,211,238,0.35)] dark:shadow-[0_0_24px_-6px_rgba(34,211,238,0.35),inset_0_1px_0_0_oklch(1_0_0_/10%)]"
              : "border-border dark:border-[oklch(1_0_0_/17%)]"
      }`}
    >
      {data.isOutput && <OutputNodeBadge />}
      <Handle type="target" position={Position.Top} className="!h-2 !w-2 !rounded-full !border !border-background !bg-zinc-400 dark:!bg-zinc-500" />
      <div className="flex items-start gap-3 px-4 py-4">
        <div
          className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-violet-400/30 bg-violet-500/[0.12] dark:border-violet-400/35 dark:bg-violet-500/[0.18]"
          title="Tool"
        >
          <Wrench className="h-3.5 w-3.5 text-violet-600 dark:text-violet-200/95" />
        </div>
        <div className="min-w-0 flex-1">
          <p className={wfActionClass}>
            {data.label || (
              <span className="text-[13px] font-normal italic text-muted-foreground">Select tool…</span>
            )}
          </p>
          {isRunning && <NodeRunningPhase phase={data.executionPhase} />}
        </div>
        <NodeStatusBadge status={status} />
      </div>
      <Handle type="source" position={Position.Bottom} className="!h-2 !w-2 !rounded-full !border !border-background !bg-zinc-400 dark:!bg-zinc-500" />
    </div>
  );
}

function ConditionNode({ data }: { data: NodeData }) {
  const status = data.executionStatus;
  const isEvaluated = status === "evaluated";
  const isFailed = status === "failed";
  const isRunning = status === "running";
  return (
    <div
      className={`${wfStepCardBase} ${
        isEvaluated
          ? "border-emerald-500/50"
          : isFailed
            ? "border-rose-500/50"
            : isRunning
              ? "border-cyan-400/55 shadow-[0_0_24px_-6px_rgba(34,211,238,0.35)] dark:shadow-[0_0_24px_-6px_rgba(34,211,238,0.35),inset_0_1px_0_0_oklch(1_0_0_/10%)]"
              : "border-border dark:border-[oklch(1_0_0_/17%)]"
      }`}
    >
      {data.isOutput && <OutputNodeBadge />}
      <Handle type="target" position={Position.Top} className="!h-2 !w-2 !rounded-full !border !border-background !bg-zinc-400 dark:!bg-zinc-500" />
      <div className="flex items-start gap-3 px-4 py-4">
        <div
          className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-sky-400/30 bg-sky-500/[0.12] dark:border-sky-400/35 dark:bg-sky-500/[0.18]"
          title="Condition"
        >
          <GitBranch className="h-3.5 w-3.5 text-sky-600 dark:text-sky-200/95" />
        </div>
        <div className="min-w-0 flex-1">
          <p className={wfActionClass}>
            {data.label || (
              <span className="text-[13px] font-normal italic text-muted-foreground">Set condition…</span>
            )}
          </p>
          {isRunning && <NodeRunningPhase phase={data.executionPhase} />}
        </div>
        <NodeStatusBadge status={status} />
      </div>
      <div className="flex items-center justify-between border-t border-border px-4 py-2.5 dark:border-[oklch(1_0_0_/12%)]">
        <div className="flex items-center gap-1.5">
          <div className="h-1 w-1 rounded-full bg-emerald-400" />
          <span className="text-[10px] font-semibold uppercase tracking-wide text-emerald-500/95 dark:text-emerald-300/90">True</span>
        </div>
        <div className="flex items-center gap-1.5">
          <span className="text-[10px] font-semibold uppercase tracking-wide text-rose-500/95 dark:text-rose-300/90">False</span>
          <div className="h-1 w-1 rounded-full bg-rose-400" />
        </div>
      </div>
      <Handle type="source" position={Position.Bottom} id="true" className="!left-[30%] !h-2 !w-2 !rounded-full !border !border-background !bg-emerald-500/85" />
      <Handle type="source" position={Position.Bottom} id="false" className="!left-[70%] !h-2 !w-2 !rounded-full !border !border-background !bg-rose-500/85" />
    </div>
  );
}

function ApiCallNode({ data }: { data: NodeData & { method?: string; url?: string } }) {
  const status = data.executionStatus;
  const isCompleted = status === "completed";
  const isFailed = status === "failed";
  const isRunning = status === "running";
  const method = data.method || "GET";
  const hostPath = data.url
    ? data.url.replace(/^https?:\/\//, "")
    : "";
  const summary = data.url ? `${method} ${hostPath}` : "Configure API request";
  return (
    <div
      className={`${wfStepCardBase} ${
        isCompleted
          ? "border-emerald-500/50"
          : isFailed
            ? "border-rose-500/50"
            : isRunning
              ? "border-cyan-400/55 shadow-[0_0_24px_-6px_rgba(34,211,238,0.35)] dark:shadow-[0_0_24px_-6px_rgba(34,211,238,0.35),inset_0_1px_0_0_oklch(1_0_0_/10%)]"
              : "border-border dark:border-[oklch(1_0_0_/17%)]"
      }`}
    >
      {data.isOutput && <OutputNodeBadge />}
      <Handle type="target" position={Position.Top} className="!h-2 !w-2 !rounded-full !border !border-background !bg-zinc-400 dark:!bg-zinc-500" />
      <div className="flex items-start gap-3 px-4 py-4">
        <div
          className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-teal-400/30 bg-teal-500/[0.12] dark:border-teal-400/35 dark:bg-teal-500/[0.16]"
          title="HTTP"
        >
          <Globe className="h-3.5 w-3.5 text-teal-600 dark:text-teal-200/95" />
        </div>
        <div className="min-w-0 flex-1">
          <p className="break-all font-mono text-[13px] font-semibold leading-snug tracking-tight text-foreground line-clamp-2">
            {summary}
          </p>
          {isRunning && <NodeRunningPhase phase={data.executionPhase} />}
        </div>
        <NodeStatusBadge status={status} />
      </div>
      <Handle type="source" position={Position.Bottom} className="!h-2 !w-2 !rounded-full !border !border-background !bg-zinc-400 dark:!bg-zinc-500" />
    </div>
  );
}

const nodeTypes: NodeTypes = {
  start: StartNode,
  end: EndNode,
  agent_call: AgentCallNode,
  tool_call: ToolCallNode,
  condition: ConditionNode,
  api_call: ApiCallNode,
};

/* -------------------------------------------------------------------------- */
/*  Schema-driven Tool Form                                                    */
/* -------------------------------------------------------------------------- */

const TEXTAREA_FIELD_NAMES = new Set([
  "body", "content", "code", "prompt", "text", "systemPrompt", "message",
  "command", "description", "argsRaw", "bodyHtml", "expression",
]);

function inferFieldType(
  key: string,
  prop: JsonSchemaProperty,
): "text" | "textarea" | "number" | "select" | "tags" | "keyvalue" | "json" | "boolean" {
  const type = Array.isArray(prop.type) ? prop.type[0] : prop.type;
  const anyOf = prop.anyOf;

  if (type === "boolean") return "boolean";
  if (type === "integer" || type === "number") return "number";

  if (type === "array") {
    if (prop.items?.type === "string" || prop.items?.type === "integer") return "tags";
    return "json";
  }

  if (type === "object") {
    if (prop.properties && Object.keys(prop.properties).length > 0) return "json";
    return "keyvalue";
  }

  if (!type && anyOf) return "json";
  if (!type) return "json";

  if (type === "string") {
    // Pattern with fixed enum set → select
    if (prop.pattern) {
      const m = prop.pattern.match(/^\^\(([^)]+)\)\$$/);
      if (m) return "select";
    }
    if (TEXTAREA_FIELD_NAMES.has(key)) return "textarea";
    if ((prop.maxLength ?? 0) >= 1000) return "textarea";
    return "text";
  }

  return "text";
}

function extractEnumValues(pattern?: string): string[] {
  if (!pattern) return [];
  const m = pattern.match(/^\^\(([^)]+)\)\$$/);
  if (!m) return [];
  return m[1].split("|");
}

type UpstreamNodeRef = { id: string; label: string; type: string; refs: Array<{ path: string; label: string }> };

interface FieldProps {
  fieldKey: string;
  prop: JsonSchemaProperty;
  value: unknown;
  onChange: (val: unknown) => void;
  upstreamNodes: UpstreamNodeRef[];
  isRequired: boolean;
}

function SchemaField({ fieldKey, prop, value, onChange, upstreamNodes, isRequired }: FieldProps) {
  const fieldType = inferFieldType(fieldKey, prop);
  const displayName = fieldKey.replace(/_/g, " ").replace(/([A-Z])/g, " $1").trim();

  const UpstreamHelper = ({ currentVal, onInsert }: { currentVal: string; onInsert: (v: string) => void }) => {
    if (!upstreamNodes.length) return null;
    return (
      <select
        className="ml-1 h-5 rounded border bg-background px-1 text-[10px] text-muted-foreground"
        defaultValue=""
        onChange={(e) => {
          if (e.target.value) {
            onInsert(currentVal + `{{${e.target.value}}}`);
            e.target.value = "";
          }
        }}
      >
        <option value="">+ ref</option>
        {upstreamNodes.map((n) => (
          <optgroup key={n.id} label={n.label}>
            {n.refs.map((r) => (
              <option key={r.path} value={r.path}>{r.label}</option>
            ))}
          </optgroup>
        ))}
      </select>
    );
  };

  return (
    <div className="space-y-1">
      <div className="flex items-center gap-1">
        <Label className="text-xs capitalize">
          {displayName}
          {isRequired && <span className="text-red-400 ml-0.5">*</span>}
        </Label>
        {(fieldType === "text" || fieldType === "textarea") && (
          <UpstreamHelper
            currentVal={(value as string) ?? ""}
            onInsert={(v) => onChange(v)}
          />
        )}
      </div>

      {prop.description && (
        <p className="text-[10px] text-muted-foreground">{prop.description}</p>
      )}

      {fieldType === "text" && (
        <Input
          className="text-xs h-7"
          value={(value as string) ?? ""}
          onChange={(e) => onChange(e.target.value)}
          placeholder={prop.default !== undefined ? String(prop.default) : ""}
        />
      )}

      {fieldType === "textarea" && (
        <Textarea
          className="text-xs"
          rows={3}
          value={(value as string) ?? ""}
          onChange={(e) => onChange(e.target.value)}
          placeholder={prop.default !== undefined ? String(prop.default) : ""}
        />
      )}

      {fieldType === "number" && (
        <Input
          type="number"
          className="text-xs h-7"
          value={(value as number) ?? (prop.default as number) ?? ""}
          min={prop.minimum}
          max={prop.maximum}
          onChange={(e) => onChange(e.target.value === "" ? undefined : Number(e.target.value))}
        />
      )}

      {fieldType === "boolean" && (
        <input
          type="checkbox"
          checked={(value as boolean) ?? (prop.default as boolean) ?? false}
          onChange={(e) => onChange(e.target.checked)}
          className="mt-1"
        />
      )}

      {fieldType === "select" && (
        <select
          className="w-full rounded-md border bg-background px-2 py-1 text-xs"
          value={(value as string) ?? (prop.default as string) ?? ""}
          onChange={(e) => onChange(e.target.value)}
        >
          <option value="">Select...</option>
          {extractEnumValues(prop.pattern).map((opt) => (
            <option key={opt} value={opt}>{opt}</option>
          ))}
        </select>
      )}

      {fieldType === "tags" && (
        <TagInput
          value={Array.isArray(value) ? (value as string[]) : []}
          onChange={(tags) => onChange(tags)}
          placeholder="Type and press Enter..."
          itemType={prop.items?.type === "integer" ? "number" : "string"}
        />
      )}

      {fieldType === "keyvalue" && (
        <KeyValueEditor
          value={(value as Record<string, string>) ?? {}}
          onChange={(kv) => onChange(kv)}
        />
      )}

      {fieldType === "json" && (
        <div>
          <Textarea
            className="font-mono text-xs"
            rows={3}
            value={typeof value === "string" ? value : JSON.stringify(value ?? "", null, 2)}
            onChange={(e) => {
              try {
                onChange(JSON.parse(e.target.value));
              } catch {
                onChange(e.target.value);
              }
            }}
            placeholder="JSON value..."
          />
        </div>
      )}
    </div>
  );
}

function TagInput({
  value,
  onChange,
  placeholder,
  itemType,
}: {
  value: string[];
  onChange: (tags: string[]) => void;
  placeholder?: string;
  itemType?: string;
}) {
  const [input, setInput] = React.useState("");

  const addTag = () => {
    const trimmed = input.trim();
    if (trimmed && !value.includes(trimmed)) {
      onChange([...value, trimmed]);
    }
    setInput("");
  };

  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap gap-1 min-h-[28px] rounded-md border bg-background p-1">
        {value.map((tag) => (
          <span
            key={tag}
            className="flex items-center gap-0.5 rounded bg-muted px-1.5 py-0.5 text-xs"
          >
            {tag}
            <button
              onClick={() => onChange(value.filter((t) => t !== tag))}
              className="text-muted-foreground hover:text-foreground ml-0.5"
            >
              ×
            </button>
          </span>
        ))}
      </div>
      <div className="flex gap-1">
        <Input
          className="text-xs h-6 flex-1"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); addTag(); } }}
          placeholder={placeholder}
          type={itemType === "number" ? "number" : "text"}
        />
        <Button type="button" size="sm" variant="outline" className="h-6 px-2 text-xs" onClick={addTag}>
          Add
        </Button>
      </div>
    </div>
  );
}

/** Normalize a variable map — values may be strings or objects like {defaultValue: "x"} from the AI builder. */
function normalizeVariables(raw: Record<string, unknown>): Record<string, string> {
  return Object.fromEntries(
    Object.entries(raw).map(([k, v]) => {
      if (typeof v === "string") return [k, v];
      if (v !== null && typeof v === "object") {
        const obj = v as Record<string, unknown>;
        const dv = obj.defaultValue ?? obj.default ?? obj.value ?? "";
        return [k, typeof dv === "string" ? dv : String(dv)];
      }
      return [k, v == null ? "" : String(v)];
    })
  );
}

function KeyValueEditor({
  value,
  onChange,
}: {
  value: Record<string, string>;
  onChange: (kv: Record<string, string>) => void;
}) {
  const entries = Object.entries(value);
  const [newKey, setNewKey] = React.useState("");
  const [newVal, setNewVal] = React.useState("");

  return (
    <div className="space-y-1">
      {entries.map(([k, v]) => (
        <div key={k} className="flex gap-1 items-center">
          <Input className="text-xs h-6 flex-1" value={k} readOnly />
          <Input
            className="text-xs h-6 flex-1"
            value={v}
            onChange={(e) => onChange({ ...value, [k]: e.target.value })}
          />
          <button
            onClick={() => { const next = { ...value }; delete next[k]; onChange(next); }}
            className="text-muted-foreground hover:text-foreground text-xs"
          >×</button>
        </div>
      ))}
      <div className="flex gap-1">
        <Input className="text-xs h-6 flex-1" placeholder="Key" value={newKey} onChange={(e) => setNewKey(e.target.value)} />
        <Input className="text-xs h-6 flex-1" placeholder="Value" value={newVal} onChange={(e) => setNewVal(e.target.value)} />
        <Button
          type="button" size="sm" variant="outline" className="h-6 px-2 text-xs"
          onClick={() => {
            if (newKey.trim()) { onChange({ ...value, [newKey.trim()]: newVal }); setNewKey(""); setNewVal(""); }
          }}
        >+</Button>
      </div>
    </div>
  );
}

interface SchemaFormProps {
  schema: JsonSchema;
  value: Record<string, unknown>;
  onChange: (val: Record<string, unknown>) => void;
  upstreamNodes: UpstreamNodeRef[];
}

function SchemaForm({ schema, value, onChange, upstreamNodes }: SchemaFormProps) {
  const props = schema.properties ?? {};
  const required = new Set(schema.required ?? []);

  // Resolve $ref references
  const resolveRef = (prop: JsonSchemaProperty): JsonSchemaProperty => {
    if (prop.$ref && schema.$defs) {
      const refName = prop.$ref.replace("#/$defs/", "");
      return schema.$defs[refName] ?? prop;
    }
    return prop;
  };

  const fields = Object.entries(props);
  if (!fields.length) {
    return <p className="text-xs text-muted-foreground">This tool has no configurable parameters.</p>;
  }

  return (
    <div className="space-y-3">
      {fields.map(([key, rawProp]) => {
        const prop = resolveRef(rawProp);
        // Handle anyOf: pick first concrete type
        const resolvedProp: JsonSchemaProperty =
          prop.anyOf ? (prop.anyOf.find((p) => p.type && p.type !== "null") ?? prop.anyOf[0] ?? prop) : prop;
        const fieldVal = value[key] ?? resolvedProp.default;
        return (
          <SchemaField
            key={key}
            fieldKey={key}
            prop={resolvedProp}
            value={fieldVal}
            onChange={(v) => onChange({ ...value, [key]: v })}
            upstreamNodes={upstreamNodes.map((n) => ({ id: n.id, label: n.label, type: n.type ?? "", refs: n.refs }))}
            isRequired={required.has(key) as boolean}
          />
        );
      })}
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/*  Run Output Panel                                                           */
/* -------------------------------------------------------------------------- */

/* Detect if a string looks like markdown (has headers, lists, bold, code blocks, etc.) */
function looksLikeMarkdown(str: string): boolean {
  return /^#{1,6} |^[-*+] |\*\*|^```|`[^`]|\[.+\]\(|^> /m.test(str);
}

/* Render a single value: markdown string, plain string, or primitive */
function ValueRenderer({ value }: { value: unknown }) {
  if (typeof value === "string") {
    if (value === "") {
      return <span className="text-sm text-muted-foreground italic">(no output)</span>;
    }
    if (looksLikeMarkdown(value)) {
      return (
        <div className="prose prose-sm prose-invert max-w-none text-sm leading-relaxed">
          <ReactMarkdown remarkPlugins={[remarkGfm]}>{value}</ReactMarkdown>
        </div>
      );
    }
    return <span className="text-sm text-foreground whitespace-pre-wrap wrap-break-word">{value}</span>;
  }
  if (typeof value === "number" || typeof value === "boolean") {
    return <span className="text-sm font-mono text-blue-300">{String(value)}</span>;
  }
  if (value === null) {
    return <span className="text-sm font-mono text-muted-foreground">null</span>;
  }
  return null;
}

/* Recursive accordion for objects and arrays */
function JsonAccordion({ data, depth = 0 }: { data: unknown; depth?: number }) {
  if (Array.isArray(data)) {
    return (
      <div className="space-y-1">
        {data.map((item, i) => (
          <JsonAccordionNode key={i} label={String(i)} value={item} depth={depth} />
        ))}
      </div>
    );
  }
  if (data !== null && typeof data === "object") {
    return (
      <div className="space-y-1">
        {Object.entries(data as Record<string, unknown>).map(([k, v]) => (
          <JsonAccordionNode key={k} label={k} value={v} depth={depth} />
        ))}
      </div>
    );
  }
  return <ValueRenderer value={data} />;
}

function JsonAccordionNode({ label, value, depth }: { label: string; value: unknown; depth: number }) {
  const isComplex = value !== null && typeof value === "object";
  const [open, setOpen] = React.useState(depth < 1);

  if (!isComplex) {
    return (
      <div className={`flex gap-2 items-start rounded px-2 py-1 ${depth === 0 ? "bg-muted/30" : ""}`}>
        <span className="text-xs font-mono text-muted-foreground shrink-0 pt-0.5">{label}:</span>
        <ValueRenderer value={value} />
      </div>
    );
  }

  const childCount = Array.isArray(value) ? value.length : Object.keys(value as object).length;

  return (
    <div className={`rounded border border-border/40 ${depth === 0 ? "bg-muted/20" : "bg-muted/10"}`}>
      <button
        className="w-full flex items-center gap-2 px-3 py-2 text-left hover:bg-muted/30 transition-colors"
        onClick={() => setOpen((o) => !o)}
      >
        <span className="text-[10px] text-muted-foreground shrink-0">{open ? "▼" : "▶"}</span>
        <span className="text-xs font-mono font-medium text-foreground">{label}</span>
        {!open && (
          <span className="text-[10px] text-muted-foreground ml-1">
            {Array.isArray(value) ? `[${childCount}]` : `{${childCount}}`}
          </span>
        )}
      </button>
      {open && (
        <div className="px-3 pb-2 pt-1 border-t border-border/30 space-y-1">
          <JsonAccordion data={value} depth={depth + 1} />
        </div>
      )}
    </div>
  );
}

/* Render any output value — accordion for objects, markdown/text for strings */
function tryParseJson(val: unknown): unknown {
  if (typeof val !== "string") return val;
  const trimmed = val.trim();
  if ((trimmed.startsWith("{") || trimmed.startsWith("[")) ) {
    try { return JSON.parse(trimmed); } catch { /* not valid JSON */ }
  }
  return val;
}

function OutputSection({ label, value }: { label: string; value: unknown }) {
  const resolved = tryParseJson(value);
  const isComplex = resolved !== null && typeof resolved === "object";
  return (
    <section className="space-y-2">
      <div className="text-xs font-semibold text-muted-foreground uppercase tracking-wide">{label}</div>
      {isComplex ? (
        <JsonAccordion data={resolved} depth={0} />
      ) : (
        <div className="rounded-md bg-muted/30 px-3 py-2">
          <ValueRenderer value={resolved} />
        </div>
      )}
    </section>
  );
}

function ExecutionDetailsAccordion({ input, output }: { input: Record<string, unknown>; output: unknown }) {
  const [open, setOpen] = React.useState(false);

  return (
    <section className="space-y-0">
      <button
        className="w-full flex items-center gap-2 rounded-md border border-border/50 bg-muted/20 px-3 py-2 text-left hover:bg-muted/40 transition-colors"
        onClick={() => setOpen((o) => !o)}
      >
        <span className="text-[10px] text-muted-foreground shrink-0">{open ? "▼" : "▶"}</span>
        <span className="text-xs font-semibold text-muted-foreground uppercase tracking-wide">Execution Details</span>
        {!open && (
          <span className="text-[10px] text-muted-foreground ml-auto">Click to expand</span>
        )}
      </button>
      {open && (
        <div className="rounded-b-md border border-t-0 border-border/50 bg-muted/10 px-4 py-4 space-y-4">
          {/* Tool / Agent Input */}
          {input.prompt !== undefined ? (
            <div className="space-y-2">
              <div className="text-xs font-semibold text-muted-foreground uppercase tracking-wide">Agent Prompt</div>
              <div className="rounded-md bg-muted/30 px-3 py-2 max-h-60 overflow-y-auto">
                <ValueRenderer value={input.prompt} />
              </div>
            </div>
          ) : (
            <>
              {input.tool_name && (
                <div className="space-y-1">
                  <div className="text-xs font-semibold text-muted-foreground uppercase tracking-wide">Tool Name</div>
                  <div className="rounded-md bg-muted/30 px-3 py-1.5">
                    <span className="text-sm font-mono text-foreground">{String(input.tool_name)}</span>
                  </div>
                </div>
              )}
              {input.method && (
                <div className="space-y-1">
                  <div className="text-xs font-semibold text-muted-foreground uppercase tracking-wide">Request</div>
                  <div className="rounded-md bg-muted/30 px-3 py-1.5">
                    <span className="text-sm font-mono text-foreground">{String(input.method)} {input.url ? String(input.url) : ""}</span>
                  </div>
                </div>
              )}
              {input.args !== undefined && input.args !== null && (
                <div className="space-y-2">
                  <div className="text-xs font-semibold text-muted-foreground uppercase tracking-wide">Input Arguments</div>
                  <div className="rounded-md bg-muted/30 px-3 py-2 max-h-60 overflow-y-auto">
                    {typeof input.args === "object" ? (
                      <JsonAccordion data={input.args} depth={0} />
                    ) : (
                      <ValueRenderer value={input.args} />
                    )}
                  </div>
                </div>
              )}
              {input.headers && typeof input.headers === "object" && Object.keys(input.headers as object).length > 0 && (
                <div className="space-y-2">
                  <div className="text-xs font-semibold text-muted-foreground uppercase tracking-wide">Request Headers</div>
                  <div className="rounded-md bg-muted/30 px-3 py-2 max-h-40 overflow-y-auto">
                    <JsonAccordion data={input.headers} depth={0} />
                  </div>
                </div>
              )}
              {input.body !== undefined && input.body !== null && (
                <div className="space-y-2">
                  <div className="text-xs font-semibold text-muted-foreground uppercase tracking-wide">Request Body</div>
                  <div className="rounded-md bg-muted/30 px-3 py-2 max-h-40 overflow-y-auto">
                    {typeof input.body === "object" ? (
                      <JsonAccordion data={input.body} depth={0} />
                    ) : (
                      <ValueRenderer value={input.body} />
                    )}
                  </div>
                </div>
              )}
            </>
          )}

          {/* Raw output */}
          {output !== undefined && output !== null && (
            <div className="space-y-2">
              <div className="text-xs font-semibold text-muted-foreground uppercase tracking-wide">Raw Output</div>
              <div className="rounded-md bg-muted/30 px-3 py-2 max-h-60 overflow-y-auto">
                {typeof output === "object" ? (
                  <JsonAccordion data={output} depth={0} />
                ) : (
                  <ValueRenderer value={output} />
                )}
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  );
}

/* Prominent, formatted output block for nodes the builder marked as outputs. */
function RunOutputSummary({
  outputs,
  nodes,
}: {
  outputs: Record<string, NodeOutput> | null | undefined;
  nodes: { id: string; data?: { label?: string; isOutput?: boolean } }[];
}) {
  if (!outputs) return null;
  const outputNodes = nodes.filter((n) => n.data?.isOutput && outputs[n.id] !== undefined);
  if (outputNodes.length === 0) return null;

  return (
    <div className="mx-6 mt-3 flex max-h-[24rem] flex-col rounded-lg border border-amber-500/30 bg-amber-500/[0.04]">
      <div className="flex shrink-0 items-center gap-1.5 border-b border-amber-500/20 px-4 py-3 text-xs font-semibold uppercase tracking-wide text-amber-600 dark:text-amber-400/90">
        <Star className="h-3.5 w-3.5 fill-current" />
        Output
      </div>
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
      {outputNodes.map((n) => {
        const out = outputs[n.id];
        const label = n.data?.label || n.id;
        const resolved = tryParseJson(out.output !== undefined ? out.output : out);
        const isComplex = resolved !== null && typeof resolved === "object";
        return (
          <div key={n.id} className="space-y-1.5">
            {outputNodes.length > 1 && (
              <div className="text-xs font-medium text-foreground">{label}</div>
            )}
            {out.status === "failed" ? (
              <div className="rounded-md bg-red-500/10 px-3 py-2 text-sm text-red-400 whitespace-pre-wrap wrap-break-word">
                {out.error || "This step failed."}
              </div>
            ) : (
              <div className="rounded-md bg-background/40 px-3 py-2.5">
                {isComplex ? <JsonAccordion data={resolved} depth={0} /> : <ValueRenderer value={resolved} />}
              </div>
            )}
          </div>
        );
      })}
      </div>
    </div>
  );
}

function NodeDetailModal({
  nodeId,
  nodeLabel,
  output,
  open,
  onClose,
}: {
  nodeId: string;
  nodeLabel: string;
  output: NodeOutput;
  open: boolean;
  onClose: () => void;
}) {
  const statusColor =
    output.status === "completed"
      ? "text-green-400"
      : output.status === "failed"
        ? "text-red-400"
        : "text-yellow-400";

  const outputVal = output.output;
  const inputVal = (output as Record<string, unknown>).input;

  return (
    <Dialog open={open} onOpenChange={(v) => { if (!v) onClose(); }}>
      <DialogContent className="max-w-2xl w-full p-0 gap-0 overflow-hidden" style={{ maxHeight: "85vh", display: "flex", flexDirection: "column" }}>
        <DialogHeader className="px-6 pt-5 pb-3 border-b" style={{ flexShrink: 0 }}>
          <DialogTitle className="flex items-center gap-3 text-base">
            <span>{nodeLabel}</span>
            <span className="text-xs font-mono text-muted-foreground">{nodeId}</span>
            <Badge variant="outline" className={`text-[10px] ml-auto ${statusColor} border-current`}>
              {output.status}
            </Badge>
          </DialogTitle>
        </DialogHeader>

        <div style={{ flex: 1, overflowY: "auto", minHeight: 0 }}>
          <div className="px-6 py-5 space-y-6">
            {/* Error */}
            {output.status === "failed" && output.error && (
              <section className="space-y-2">
                <div className="text-xs font-semibold text-red-400 uppercase tracking-wide">Error</div>
                <div className="rounded-md bg-red-500/10 px-3 py-2 space-y-1">
                  <p className="text-sm text-red-300 whitespace-pre-wrap wrap-break-word">{output.error}</p>
                  {output.error_type && (
                    <p className="text-xs text-red-400/70 font-mono">Type: {output.error_type}</p>
                  )}
                </div>
              </section>
            )}

            {/* Condition result */}
            {output.status === "evaluated" && (
              <section className="space-y-2">
                <div className="text-xs font-semibold text-muted-foreground uppercase tracking-wide">Condition</div>
                <div className="rounded-md bg-muted/30 px-3 py-2 space-y-1 text-sm font-mono">
                  <div><span className="text-muted-foreground">Expression: </span>{output.condition ?? "—"}</div>
                  <div>
                    <span className="text-muted-foreground">Result: </span>
                    <span className={output.result ? "text-green-400" : "text-red-400"}>{String(output.result)}</span>
                  </div>
                </div>
              </section>
            )}

            {/* Input */}
            {inputVal !== undefined && inputVal !== null && (
              <OutputSection label="Input" value={inputVal} />
            )}

            {/* Output */}
            {outputVal !== undefined && outputVal !== null && output.status !== "failed" && (
              <OutputSection label="Output" value={outputVal} />
            )}

            {/* Fallback */}
            {outputVal === undefined && output.status !== "failed" && output.status !== "evaluated" && (
              <OutputSection label="Raw" value={output} />
            )}

            {/* Execution Details accordion — collapsed by default */}
            {(() => {
              const execInput = (output as Record<string, unknown>)._input as Record<string, unknown> | undefined;
              if (!execInput) return null;
              return <ExecutionDetailsAccordion input={execInput} output={outputVal} />;
            })()}
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}

function NodeOutputCard({
  nodeId,
  nodeLabel,
  output: initialOutput,
  workflowId,
  runId,
}: {
  nodeId: string;
  nodeLabel: string;
  output: NodeOutput;
  workflowId: string;
  runId: string;
}) {
  const [modalOpen, setModalOpen] = React.useState(false);
  const [output, setOutput] = React.useState<NodeOutput>(initialOutput);
  const [rerunning, setRerunning] = React.useState(false);

  const raw = output.output ?? output;
  let previewText = "";
  if (typeof raw === "string") {
    previewText = raw;
  } else {
    try { previewText = JSON.stringify(raw, null, 2); } catch { previewText = String(raw); }
  }
  if (previewText.length > 400) previewText = `${previewText.slice(0, 397)}...`;

  const statusColor =
    output.status === "completed"
      ? "bg-green-500/20 text-green-400 border-green-500/30"
      : output.status === "failed"
        ? "bg-red-500/20 text-red-400 border-red-500/30"
        : "bg-yellow-500/20 text-yellow-400 border-yellow-500/30";

  async function handleRerun(e: React.MouseEvent) {
    e.stopPropagation();
    setRerunning(true);
    try {
      const result = await rerunWorkflowNode(workflowId, runId, nodeId);
      setOutput(result);
    } catch {
      // keep existing output on error
    } finally {
      setRerunning(false);
    }
  }

  return (
    <>
      <div
        className={`rounded-lg border p-3 cursor-pointer ${statusColor} transition-all duration-200 ease-out hover:shadow-md hover:opacity-90`}
        onClick={() => setModalOpen(true)}
      >
        <div className="flex items-center justify-between">
          <span className="text-sm font-medium truncate flex-1 mr-2">{nodeLabel}</span>
          <div className="flex items-center gap-1.5 shrink-0">
            <Badge variant="outline" className={`text-[10px] border ${statusColor}`}>
              {output.status}
            </Badge>
            <button
              className="text-[10px] px-1.5 py-0.5 rounded border border-current hover:opacity-70 transition-opacity disabled:opacity-40"
              onClick={handleRerun}
              disabled={rerunning}
              title="Re-run this node using outputs from previous upstream nodes"
            >
              {rerunning ? "..." : "↺ rerun"}
            </button>
            <span className="text-[10px] text-muted-foreground">↗</span>
          </div>
        </div>
        {previewText && output.status !== "failed" && (
          <div className="mt-1 text-[10px] font-mono text-muted-foreground whitespace-pre-wrap break-all">
            {previewText}
          </div>
        )}
        {output.status === "failed" && output.error && (
          <div className="mt-1 text-[10px] text-red-400 font-mono truncate">{output.error}</div>
        )}
      </div>

      <NodeDetailModal
        nodeId={nodeId}
        nodeLabel={nodeLabel}
        output={output}
        open={modalOpen}
        onClose={() => setModalOpen(false)}
      />
    </>
  );
}

/* -------------------------------------------------------------------------- */
/*  Run History Item                                                           */
/* -------------------------------------------------------------------------- */

function RunHistoryItem({
  run,
  nodes,
  workflowId,
}: {
  run: WorkflowRunPublic;
  nodes: Node[];
  workflowId: string;
}) {
  const [expanded, setExpanded] = React.useState(false);
  const statusColor =
    run.status === "completed"
      ? "text-green-400"
      : run.status === "failed"
        ? "text-red-400"
        : "text-yellow-400";
  return (
    <div className="rounded-lg border p-2 space-y-1">
      <div className="flex items-center justify-between">
        <span className={`text-xs font-medium ${statusColor}`}>{run.status}</span>
        <span className="text-[10px] text-muted-foreground">
          {new Date(run.startedAt).toLocaleString()}
        </span>
      </div>
      {run.finishedAt && (
        <div className="text-[10px] text-muted-foreground">
          Duration: {Math.round((new Date(run.finishedAt).getTime() - new Date(run.startedAt).getTime()) / 1000)}s
        </div>
      )}
      <button
        className="text-[10px] underline text-muted-foreground hover:text-foreground"
        onClick={() => setExpanded((e) => !e)}
      >
        {expanded ? "Hide output" : "Show output"}
      </button>
      {expanded && run.output && (
        <div className="space-y-1.5 mt-1">
          {Object.entries(run.output).map(([nodeId, nodeOut]) => {
            const n = nodes.find((nd) => nd.id === nodeId);
            const label = n ? (n.data as Record<string, string>).label || nodeId : nodeId;
            return (
              <NodeOutputCard
                key={nodeId}
                nodeId={nodeId}
                nodeLabel={label}
                output={nodeOut}
                workflowId={workflowId}
                runId={run.id}
              />
            );
          })}
        </div>
      )}
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/*  API Call Panel                                                             */
/* -------------------------------------------------------------------------- */

function ApiCallPanel({
  nodeData,
  updateNodeData,
  upstreamNodes,
  nodeId,
}: {
  nodeData: Record<string, unknown> | undefined;
  updateNodeData: (key: string, value: unknown) => void;
  upstreamNodes: UpstreamNodeRef[];
  nodeId: string;
}) {
  const method = (nodeData?.method as string) ?? "GET";
  const url = (nodeData?.url as string) ?? "";
  const apiHeaders = (nodeData?.apiHeaders as ApiHeader[]) ?? [];
  const bodyType = (nodeData?.bodyType as string) ?? "none";
  const bodyContent = (nodeData?.bodyContent as string) ?? "";

  // Detect {{UPPERCASE}} secret refs in the node config
  const secretPattern = /\{\{([A-Z][A-Z0-9_]*)\}\}/g;
  const allText = `${url} ${apiHeaders.map((h) => h.value).join(" ")} ${bodyContent}`;
  const secretRefs = [...new Set([...allText.matchAll(secretPattern)].map((m) => m[1]))];

  const RefHelper = ({ field, currentVal }: { field: string; currentVal: string }) => {
    if (!upstreamNodes.length) return null;
    return (
      <select
        className="ml-1 h-5 rounded border bg-background px-1 text-[10px] text-muted-foreground"
        defaultValue=""
        onChange={(e) => {
          if (e.target.value) {
            updateNodeData(field, currentVal + `{{${e.target.value}}}`);
            e.target.value = "";
          }
        }}
      >
        <option value="">+ ref</option>
        {upstreamNodes.map((n) => (
          <optgroup key={n.id} label={n.label}>
            {n.refs.map((r) => (
              <option key={r.path} value={r.path}>{r.label}</option>
            ))}
          </optgroup>
        ))}
      </select>
    );
  };

  return (
    <div className="space-y-4">
      {secretRefs.length > 0 && (
        <div className="rounded-md border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs text-amber-400">
          <span className="font-semibold">⚠ Requires secrets: </span>
          <span className="font-mono">{secretRefs.join(", ")}</span>
          <Link href={`/settings?tab=secrets&prefill=${encodeURIComponent(secretRefs[0] ?? "")}`} className="ml-2 underline hover:text-amber-300">
            Add in Settings →
          </Link>
        </div>
      )}

      <div className="flex gap-2">
        <div className="space-y-1 w-24 shrink-0">
          <Label className="text-xs">Method</Label>
          <select
            className="w-full rounded-md border bg-background px-2 py-1.5 text-sm"
            value={method}
            onChange={(e) => updateNodeData("method", e.target.value)}
          >
            {["GET", "POST", "PUT", "PATCH", "DELETE"].map((m) => (
              <option key={m} value={m}>{m}</option>
            ))}
          </select>
        </div>
        <div className="space-y-1 flex-1 min-w-0">
          <div className="flex items-center gap-1">
            <Label className="text-xs">URL</Label>
            <RefHelper field="url" currentVal={url} />
          </div>
          <Input
            className="text-sm font-mono"
            placeholder="https://api.example.com/endpoint"
            value={url}
            onChange={(e) => {
              updateNodeData("url", e.target.value);
              updateNodeData("label", e.target.value ? `${method} ${e.target.value.replace(/^https?:\/\//, "").slice(0, 30)}` : "API Call");
            }}
          />
        </div>
      </div>

      <div className="space-y-1.5">
        <div className="flex items-center justify-between">
          <Label className="text-xs">Headers</Label>
          <button
            className="text-[10px] text-muted-foreground hover:text-foreground underline"
            onClick={() => updateNodeData("apiHeaders", [...apiHeaders, { key: "", value: "" }])}
          >
            + Add header
          </button>
        </div>
        {apiHeaders.length === 0 && (
          <p className="text-[10px] text-muted-foreground">No headers. Click "+ Add header" to add one.</p>
        )}
        {apiHeaders.map((h, i) => (
          <div key={i} className="flex gap-1.5 items-center">
            <Input
              className="text-xs w-28 shrink-0"
              placeholder="Header name"
              value={h.key}
              onChange={(e) => {
                const next = [...apiHeaders];
                next[i] = { ...next[i], key: e.target.value };
                updateNodeData("apiHeaders", next);
              }}
            />
            <div className="flex-1 flex items-center gap-0.5">
              <Input
                className="text-xs font-mono flex-1"
                placeholder="Value or {{SECRET}}"
                value={h.value}
                onChange={(e) => {
                  const next = [...apiHeaders];
                  next[i] = { ...next[i], value: e.target.value };
                  updateNodeData("apiHeaders", next);
                }}
              />
              <select
                className="h-7 rounded border bg-background px-1 text-[10px] text-muted-foreground shrink-0"
                defaultValue=""
                onChange={(e) => {
                  if (e.target.value) {
                    const next = [...apiHeaders];
                    next[i] = { ...next[i], value: next[i].value + `{{${e.target.value}}}` };
                    updateNodeData("apiHeaders", next);
                    e.target.value = "";
                  }
                }}
              >
                <option value="">+</option>
                {upstreamNodes.map((n) => (
                  <optgroup key={n.id} label={n.label}>
                    {n.refs.map((r) => (
                      <option key={r.path} value={r.path}>{r.label}</option>
                    ))}
                  </optgroup>
                ))}
              </select>
            </div>
            <button
              className="text-muted-foreground hover:text-red-400 text-xs shrink-0"
              onClick={() => updateNodeData("apiHeaders", apiHeaders.filter((_, j) => j !== i))}
            >
              ✕
            </button>
          </div>
        ))}
      </div>

      <div className="space-y-1.5">
        <Label className="text-xs">Body</Label>
        <div className="flex gap-2 text-xs">
          {(["none", "json", "text"] as const).map((bt) => (
            <label key={bt} className="flex items-center gap-1 cursor-pointer">
              <input type="radio" name={`bodyType-${nodeId}`} value={bt} checked={bodyType === bt} onChange={() => updateNodeData("bodyType", bt)} />
              {bt}
            </label>
          ))}
        </div>
        {bodyType !== "none" && (
          <div className="space-y-1">
            <div className="flex items-center gap-1">
              <span className="text-[10px] text-muted-foreground">{bodyType === "json" ? "JSON body" : "Text body"}</span>
              <RefHelper field="bodyContent" currentVal={bodyContent} />
            </div>
            <Textarea
              className="text-xs font-mono"
              rows={4}
              placeholder={bodyType === "json" ? '{"key": "{{variable}}"}' : "plain text body"}
              value={bodyContent}
              onChange={(e) => updateNodeData("bodyContent", e.target.value)}
            />
          </div>
        )}
      </div>

      <div className="rounded-md bg-muted/40 px-3 py-2 text-[10px] text-muted-foreground space-y-0.5">
        <div className="font-semibold text-foreground mb-1">Output references (use in next steps):</div>
        <div><code className="text-green-400">{`{{${nodeId}.output}}`}</code> — response body text</div>
        <div><code className="text-green-400">{`{{${nodeId}.body}}`}</code> — response body text</div>
        <div><code className="text-green-400">{`{{${nodeId}.status_code}}`}</code> — HTTP status code (e.g. 200)</div>
      </div>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/*  Schedule helpers                                                           */
/* -------------------------------------------------------------------------- */

type SchedulePreset =
  | "every_n_min"
  | "every_n_hours"
  | "every_day"
  | "every_weekday"
  | "specific_days"
  | "custom";

interface DetectedSchedule {
  preset: SchedulePreset;
  hour: number;
  interval: number;
  selectedDays: number[];
}

function detectSchedulePreset(expr: string): DetectedSchedule {
  // Every N minutes: */N * * * *  or  * * * * *
  if (expr === "* * * * *") return { preset: "every_n_min", hour: 9, interval: 1, selectedDays: [] };
  const everyMin = expr.match(/^\*\/(\d+) \* \* \* \*$/);
  if (everyMin) return { preset: "every_n_min", hour: 9, interval: parseInt(everyMin[1]), selectedDays: [] };
  // Every hour: 0 * * * *
  if (expr === "0 * * * *") return { preset: "every_n_hours", hour: 9, interval: 1, selectedDays: [] };
  // Every N hours: 0 */N * * *
  const everyHour = expr.match(/^0 \*\/(\d+) \* \* \*$/);
  if (everyHour) return { preset: "every_n_hours", hour: 9, interval: parseInt(everyHour[1]), selectedDays: [] };
  // Every day: 0 H * * *
  const dayMatch = expr.match(/^0 (\d{1,2}) \* \* \*$/);
  if (dayMatch) return { preset: "every_day", hour: parseInt(dayMatch[1]), interval: 1, selectedDays: [] };
  // Weekdays: 0 H * * 1-5
  const weekdayMatch = expr.match(/^0 (\d{1,2}) \* \* 1-5$/);
  if (weekdayMatch) return { preset: "every_weekday", hour: parseInt(weekdayMatch[1]), interval: 1, selectedDays: [] };
  // Specific days (comma-separated or single): 0 H * * D  or  0 H * * D,D,D
  const specificMatch = expr.match(/^0 (\d{1,2}) \* \* ([\d,]+)$/);
  if (specificMatch) {
    const days = specificMatch[2].split(",").map(Number).filter((d) => d >= 0 && d <= 6);
    return { preset: "specific_days", hour: parseInt(specificMatch[1]), interval: 1, selectedDays: days };
  }
  return { preset: "custom", hour: 9, interval: 5, selectedDays: [] };
}

function presetToCron(preset: SchedulePreset, hour: number, interval: number, selectedDays: number[]): string {
  switch (preset) {
    case "every_n_min": return interval <= 1 ? "* * * * *" : `*/${interval} * * * *`;
    case "every_n_hours": return interval <= 1 ? "0 * * * *" : `0 */${interval} * * *`;
    case "every_day": return `0 ${hour} * * *`;
    case "every_weekday": return `0 ${hour} * * 1-5`;
    case "specific_days": {
      if (selectedDays.length === 0) return `0 ${hour} * * *`;
      const sorted = [...selectedDays].sort((a, b) => a - b);
      return `0 ${hour} * * ${sorted.join(",")}`;
    }
    case "custom": return "";
  }
}

function scheduleLabel(preset: SchedulePreset, hour: number, interval: number, selectedDays: number[], customExpr: string): string {
  const h = hour % 12 || 12;
  const ampm = hour < 12 ? "AM" : "PM";
  const timeStr = `${h}:00 ${ampm}`;
  const SHORT_DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  switch (preset) {
    case "every_n_min": return interval <= 1 ? "Every minute" : `Every ${interval} minutes`;
    case "every_n_hours": return interval <= 1 ? "Every hour" : `Every ${interval} hours`;
    case "every_day": return `Every day at ${timeStr}`;
    case "every_weekday": return `Weekdays (Mon–Fri) at ${timeStr}`;
    case "specific_days": {
      if (selectedDays.length === 0) return `At ${timeStr} (no days selected)`;
      const sorted = [...selectedDays].sort((a, b) => a - b);
      return `${sorted.map((d) => SHORT_DAYS[d]).join(", ")} at ${timeStr}`;
    }
    case "custom": return customExpr ? describeCron(customExpr) : "Custom schedule";
  }
}

/** Parse any 5-field cron expression into a plain English description. */
function describeCron(expr: string): string {
  if (!expr.trim()) return "";
  const parts = expr.trim().split(/\s+/);
  if (parts.length !== 5) return `Runs on schedule: ${expr}`;
  const [min, hour, dom, , dow] = parts;

  const fmtTime = (h: string, m: string) => {
    const hNum = parseInt(h);
    const mNum = parseInt(m);
    if (isNaN(hNum) || isNaN(mNum)) return null;
    const hDisp = hNum % 12 || 12;
    const ampm = hNum < 12 ? "AM" : "PM";
    return mNum === 0 ? `${hDisp}:00 ${ampm}` : `${hDisp}:${String(mNum).padStart(2, "0")} ${ampm}`;
  };

  const DAY_NAMES = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

  // Every minute
  if (expr === "* * * * *") return "Every minute";

  // Every N minutes: */N * * * *
  const everyMin = min.match(/^\*\/(\d+)$/);
  if (everyMin && hour === "*" && dom === "*") {
    const n = parseInt(everyMin[1]);
    return n === 1 ? "Every minute" : `Every ${n} minutes`;
  }

  // Every hour: 0 * * * *  or  M * * * *
  if (hour === "*" && dom === "*" && dow === "*") {
    const minNum = parseInt(min);
    if (!isNaN(minNum) && minNum === 0) return "Every hour";
    if (!isNaN(minNum)) return `Every hour at ${minNum} minutes past`;
  }

  // Every N hours: 0 */N * * *  or  0 */N * * *
  const everyHour = hour.match(/^\*\/(\d+)$/);
  if (everyHour && dom === "*" && dow === "*") {
    const n = parseInt(everyHour[1]);
    const minNum = parseInt(min);
    const suffix = !isNaN(minNum) && minNum === 0 ? "" : ` at ${min} min past`;
    return n === 1 ? `Every hour${suffix}` : `Every ${n} hours${suffix}`;
  }

  // Fixed hour patterns (hour and min are plain numbers)
  const hNum = parseInt(hour);
  const mNum = parseInt(min);
  const timeStr = !isNaN(hNum) && !isNaN(mNum) ? fmtTime(hour, min) : null;

  if (timeStr) {
    // Every day: M H * * *
    if (dom === "*" && dow === "*") return `Every day at ${timeStr}`;

    // Weekdays: M H * * 1-5
    if (dom === "*" && dow === "1-5") return `Every weekday (Mon–Fri) at ${timeStr}`;
    if (dom === "*" && dow === "MON-FRI") return `Every weekday (Mon–Fri) at ${timeStr}`;

    // Weekends: M H * * 0,6  or  6,0
    if (dom === "*" && (dow === "0,6" || dow === "6,0" || dow === "SAT,SUN")) return `Every weekend at ${timeStr}`;

    // Comma-separated days of week: M H * * D,D,D
    if (dom === "*" && dow.includes(",")) {
      const SHORT = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
      const days = dow.split(",").map(Number).filter((d) => !isNaN(d) && d >= 0 && d <= 6).sort((a, b) => a - b);
      if (days.length > 0) return `${days.map((d) => SHORT[d]).join(", ")} at ${timeStr}`;
    }

    // Specific day of week: M H * * D
    const dowNum = parseInt(dow);
    if (dom === "*" && !isNaN(dowNum) && dowNum >= 0 && dowNum <= 6) {
      return `Every ${DAY_NAMES[dowNum]} at ${timeStr}`;
    }

    // Specific day of month: M H D * *
    const domNum = parseInt(dom);
    if (dow === "*" && !isNaN(domNum)) {
      const suffix = domNum === 1 ? "st" : domNum === 2 ? "nd" : domNum === 3 ? "rd" : "th";
      return `On the ${domNum}${suffix} of each month at ${timeStr}`;
    }
  }

  // Fallback
  return `Runs on schedule: ${expr}`;
}

/* -------------------------------------------------------------------------- */
/*  Smart Build Panel                                                          */
/* -------------------------------------------------------------------------- */

type SmartBuildPhase =
  | "idle"
  | "understanding"
  | "clarifying"
  | "researching"
  | "planning"
  | "building"
  | "done"
  | "error";

type NodeBuildStatus = "building" | "ready" | "failed";

type NodeBuildCard = {
  nodeId: string;
  label: string;
  nodeType: string;
  status: NodeBuildStatus;
  error?: string;
};

function PhaseStep({
  label,
  icon: Icon,
  phase,
  currentPhase,
  phases,
}: {
  label: string;
  icon: React.ElementType;
  phase: SmartBuildPhase;
  currentPhase: SmartBuildPhase;
  phases: SmartBuildPhase[];
}) {
  const phaseOrder = phases.indexOf(phase);
  const currentOrder = phases.indexOf(currentPhase);
  const isDone = phaseOrder < currentOrder;
  const isActive = phase === currentPhase;
  const isPending = phaseOrder > currentOrder;

  return (
    <div className={`flex flex-col items-center gap-1.5 ${isPending ? "opacity-35" : ""}`}>
      <div
        className={`w-9 h-9 rounded-full flex items-center justify-center transition-all duration-300 ${
          isDone
            ? "bg-emerald-500/20 border border-emerald-500/50"
            : isActive
            ? "bg-indigo-500/20 border border-indigo-500/60 shadow-lg shadow-indigo-500/20"
            : "bg-muted/40 border border-border/40"
        }`}
      >
        {isDone ? (
          <CheckCircle2 className="w-4 h-4 text-emerald-400" />
        ) : isActive ? (
          <Loader2 className="w-4 h-4 text-indigo-400 animate-spin" />
        ) : (
          <Icon className="w-4 h-4 text-muted-foreground" />
        )}
      </div>
      <span
        className={`text-[10px] font-medium whitespace-nowrap ${
          isDone ? "text-emerald-400" : isActive ? "text-indigo-400" : "text-muted-foreground"
        }`}
      >
        {label}
      </span>
    </div>
  );
}

function NodeTestCard({ card }: { card: NodeBuildCard }) {
  const typeColors: Record<string, string> = {
    tool_call: "text-violet-400 bg-violet-500/10 border-violet-500/30",
    agent_call: "text-indigo-400 bg-indigo-500/10 border-indigo-500/30",
    api_call: "text-sky-400 bg-sky-500/10 border-sky-500/30",
    condition: "text-amber-400 bg-amber-500/10 border-amber-500/30",
    start: "text-emerald-400 bg-emerald-500/10 border-emerald-500/30",
    end: "text-rose-400 bg-rose-500/10 border-rose-500/30",
  };
  const colorClass = typeColors[card.nodeType] ?? "text-muted-foreground bg-muted/20 border-border/40";

  return (
    <div
      className={`flex items-center gap-2.5 rounded-lg border px-3 py-2.5 transition-all duration-300 ${
        card.status === "ready"
          ? "border-emerald-500/40 bg-emerald-500/5"
          : card.status === "failed"
          ? "border-rose-500/40 bg-rose-500/5"
          : "border-indigo-500/30 bg-indigo-500/5 animate-pulse"
      }`}
    >
      <div className={`rounded px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-widest border ${colorClass}`}>
        {card.nodeType.replace("_call", "")}
      </div>
      <span className="text-xs text-foreground font-medium flex-1 truncate">{card.label}</span>
      <div className="shrink-0">
        {card.status === "building" && <Loader2 className="w-3.5 h-3.5 text-indigo-400 animate-spin" />}
        {card.status === "ready" && <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />}
        {card.status === "failed" && <XCircle className="w-3.5 h-3.5 text-rose-400" />}
      </div>
      {card.status === "failed" && card.error && (
        <p className="w-full text-[10px] text-rose-400 mt-0.5 truncate">{card.error}</p>
      )}
    </div>
  );
}

function SmartBuildPanel({
  open,
  onClose,
  onWorkflowReady,
}: {
  open: boolean;
  onClose: () => void;
  onWorkflowReady: (workflowId: string) => void;
}) {
  const [prompt, setPrompt] = React.useState("");
  const [sessionId, setSessionId] = React.useState<string | null>(null);
  const [phase, setPhase] = React.useState<SmartBuildPhase>("idle");
  const [thinkingText, setThinkingText] = React.useState("");
  const [questions, setQuestions] = React.useState<BuilderQuestion[]>([]);
  const [answers, setAnswers] = React.useState<Record<string, string>>({});
  const [planNodes, setPlanNodes] = React.useState<BuilderPlanNode[]>([]);
  const [nodeCards, setNodeCards] = React.useState<NodeBuildCard[]>([]);
  const [doneWorkflow, setDoneWorkflow] = React.useState<{ id: string; name: string } | null>(null);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);
  const [submittingAnswers, setSubmittingAnswers] = React.useState(false);
  const feedEndRef = React.useRef<HTMLDivElement>(null);

  const PHASES: SmartBuildPhase[] = ["understanding", "clarifying", "researching", "planning", "building", "done"];

  React.useEffect(() => {
    feedEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [nodeCards, thinkingText, phase]);

  const handleStart = React.useCallback(async () => {
    if (!prompt.trim()) return;
    setPhase("understanding");
    setThinkingText("");
    setQuestions([]);
    setAnswers({});
    setPlanNodes([]);
    setNodeCards([]);
    setDoneWorkflow(null);
    setErrorMsg(null);

    try {
      const { session_id } = await startSmartBuilder(prompt.trim());
      setSessionId(session_id);

      for await (const evt of streamBuilderEvents(session_id)) {
        handleBuilderEvent(evt);
        if (evt.type === "workflow_ready" || evt.type === "error" || evt.type === "done") break;
      }
    } catch (err) {
      setPhase("error");
      setErrorMsg(err instanceof Error ? err.message : "Unknown error");
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [prompt]);

  function handleBuilderEvent(evt: BuilderEvent) {
    switch (evt.type) {
      case "builder_start":
        setPhase("understanding");
        break;
      case "thinking":
        setThinkingText(evt.text.slice(0, 200));
        break;
      case "clarification_needed":
        setPhase("clarifying");
        setQuestions(evt.questions);
        break;
      case "plan_ready":
        setPhase("planning");
        setPlanNodes(evt.plan.nodes ?? []);
        setTimeout(() => setPhase("building"), 600);
        break;
      case "node_building":
        setPhase("building");
        setNodeCards((prev) => {
          if (prev.find((c) => c.nodeId === evt.nodeId)) return prev;
          return [...prev, { nodeId: evt.nodeId, label: evt.label, nodeType: evt.nodeType, status: "building" }];
        });
        break;
      case "node_ready":
        setNodeCards((prev) =>
          prev.map((c) => (c.nodeId === evt.nodeId ? { ...c, status: "ready" } : c)),
        );
        break;
      case "node_failed":
        setNodeCards((prev) =>
          prev.map((c) => (c.nodeId === evt.nodeId ? { ...c, status: "failed", error: evt.error } : c)),
        );
        break;
      case "workflow_ready":
        setPhase("done");
        setDoneWorkflow({ id: evt.workflowId, name: evt.name });
        break;
      case "error":
        setPhase("error");
        setErrorMsg(evt.message);
        break;
      case "builder_done":
      case "done":
        if (phase !== "done" && phase !== "error") setPhase("done");
        break;
    }
  }

  const handleSubmitAnswers = React.useCallback(async () => {
    if (!sessionId) return;
    setSubmittingAnswers(true);
    try {
      await submitBuilderClarification(sessionId, answers);
      setPhase("researching");
      setQuestions([]);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to submit answers");
    } finally {
      setSubmittingAnswers(false);
    }
  }, [sessionId, answers]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm">
      <div className="relative w-full max-w-2xl mx-4 rounded-2xl border border-border bg-card shadow-2xl shadow-black/40 flex flex-col max-h-[90vh]">
        {/* Header */}
        <div className="flex items-center gap-3 px-6 py-4 border-b border-border/60">
          <div className="w-8 h-8 rounded-xl bg-indigo-500/20 border border-indigo-500/40 flex items-center justify-center">
            <Sparkles className="w-4 h-4 text-indigo-400" />
          </div>
          <div className="flex-1">
            <h2 className="text-sm font-semibold">Smart Workflow Builder</h2>
            <p className="text-[11px] text-muted-foreground">Powered by Claude AI — understands, plans, builds & tests each node</p>
          </div>
          <button
            className="rounded-md p-1.5 text-muted-foreground hover:bg-muted/60 hover:text-foreground transition-colors"
            onClick={onClose}
          >
            <XCircle className="w-4 h-4" />
          </button>
        </div>

        {/* Phase timeline */}
        {phase !== "idle" && (
          <div className="px-6 py-3 border-b border-border/40 bg-muted/10">
            <div className="flex items-center justify-between gap-1">
              {[
                { phase: "understanding" as SmartBuildPhase, label: "Understand", icon: Bot },
                { phase: "clarifying" as SmartBuildPhase, label: "Clarify", icon: Bot },
                { phase: "researching" as SmartBuildPhase, label: "Research", icon: Search },
                { phase: "planning" as SmartBuildPhase, label: "Plan", icon: Layers },
                { phase: "building" as SmartBuildPhase, label: "Build & Test", icon: FlaskConical },
                { phase: "done" as SmartBuildPhase, label: "Done", icon: CheckCircle2 },
              ].map(({ phase: p, label, icon }, i, arr) => (
                <React.Fragment key={p}>
                  <PhaseStep
                    label={label}
                    icon={icon}
                    phase={p}
                    currentPhase={phase}
                    phases={PHASES}
                  />
                  {i < arr.length - 1 && (
                    <div className={`flex-1 h-px ${PHASES.indexOf(p) < PHASES.indexOf(phase) ? "bg-emerald-500/40" : "bg-border/40"}`} />
                  )}
                </React.Fragment>
              ))}
            </div>
          </div>
        )}

        {/* Body */}
        <div className="flex-1 overflow-y-auto px-6 py-5 space-y-4">
          {/* Prompt input */}
          {phase === "idle" && (
            <div className="space-y-3">
              <p className="text-sm text-muted-foreground">
                Describe what you want to automate. Be as detailed as you like — the builder will ask if anything is unclear.
              </p>
              <Textarea
                className="min-h-[100px] resize-none text-sm"
                placeholder="e.g. Every morning at 8am, fetch today's weather and top 3 tech news headlines, summarise them using an AI agent, and send me a notification"
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) void handleStart();
                }}
              />
              <p className="text-[11px] text-muted-foreground">⌘ + Enter to start</p>
            </div>
          )}

          {/* Thinking indicator */}
          {thinkingText && phase !== "clarifying" && phase !== "done" && phase !== "error" && (
            <div className="rounded-lg bg-muted/20 border border-border/40 px-3 py-2.5">
              <p className="text-[11px] text-muted-foreground font-medium mb-1">Thinking…</p>
              <p className="text-xs text-foreground/70 line-clamp-3">{thinkingText}</p>
            </div>
          )}

          {/* Clarification MCQ */}
          {phase === "clarifying" && questions.length > 0 && (
            <div className="space-y-4">
              <p className="text-sm font-medium">A few quick questions to build this right:</p>
              {questions.map((q) => (
                <div key={q.id} className="space-y-2">
                  <p className="text-xs font-medium text-foreground/90">{q.text}</p>
                  <div className="space-y-1.5">
                    {q.options.map((opt) => (
                      <button
                        key={opt}
                        onClick={() => setAnswers((prev) => ({ ...prev, [q.id]: opt }))}
                        className={`w-full text-left rounded-lg border px-3 py-2 text-xs transition-all ${
                          answers[q.id] === opt
                            ? "border-indigo-500/60 bg-indigo-500/10 text-indigo-300"
                            : "border-border/40 hover:border-border/80 hover:bg-muted/40 text-muted-foreground"
                        }`}
                      >
                        {opt}
                      </button>
                    ))}
                  </div>
                </div>
              ))}
              <Button
                size="sm"
                className="w-full"
                disabled={submittingAnswers || questions.some((q) => !answers[q.id])}
                onClick={() => void handleSubmitAnswers()}
              >
                {submittingAnswers ? (
                  <><Loader2 className="w-3.5 h-3.5 animate-spin mr-2" /> Submitting…</>
                ) : (
                  <><ArrowRight className="w-3.5 h-3.5 mr-2" /> Continue Building</>
                )}
              </Button>
            </div>
          )}

          {/* Plan preview */}
          {planNodes.length > 0 && phase !== "clarifying" && (
            <div className="space-y-2">
              <p className="text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">Plan — {planNodes.length} nodes</p>
              <div className="space-y-1">
                {planNodes.filter(n => !["start", "end"].includes(n.type)).map((n) => (
                  <div key={n.id} className="flex items-center gap-2 text-xs text-muted-foreground">
                    <div className="w-1.5 h-1.5 rounded-full bg-indigo-400 shrink-0" />
                    <span className="font-medium text-foreground/80">{n.label}</span>
                    <span className="text-muted-foreground/60">— {n.purpose ?? n.type}</span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Node test cards */}
          {nodeCards.length > 0 && (
            <div className="space-y-2">
              <p className="text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">Building & Testing Nodes</p>
              <div className="space-y-1.5">
                {nodeCards.map((card) => (
                  <NodeTestCard key={card.nodeId} card={card} />
                ))}
              </div>
            </div>
          )}

          {/* Done state */}
          {phase === "done" && doneWorkflow && (
            <div className="rounded-xl border border-emerald-500/40 bg-emerald-500/5 px-4 py-4 space-y-3">
              <div className="flex items-center gap-2">
                <CheckCircle2 className="w-5 h-5 text-emerald-400 shrink-0" />
                <div>
                  <p className="text-sm font-semibold text-emerald-300">{doneWorkflow.name}</p>
                  <p className="text-[11px] text-emerald-400/70">Workflow created and all nodes validated</p>
                </div>
              </div>
              <div className="flex gap-2">
                <Button
                  size="sm"
                  className="flex-1"
                  onClick={() => {
                    onWorkflowReady(doneWorkflow.id);
                    onClose();
                  }}
                >
                  <Play className="w-3.5 h-3.5 mr-1.5 fill-current" />
                  Open Workflow
                </Button>
                <Button size="sm" variant="outline" onClick={onClose}>
                  Close
                </Button>
              </div>
            </div>
          )}

          {/* Error state */}
          {phase === "error" && errorMsg && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-500/5 px-3 py-3 space-y-2">
              <div className="flex items-center gap-2 text-rose-400">
                <XCircle className="w-4 h-4 shrink-0" />
                <p className="text-xs font-medium">Builder encountered an error</p>
              </div>
              <p className="text-xs text-rose-300/80">{errorMsg}</p>
              <Button
                size="sm"
                variant="outline"
                onClick={() => {
                  setPhase("idle");
                  setSessionId(null);
                  setErrorMsg(null);
                }}
              >
                Try Again
              </Button>
            </div>
          )}

          <div ref={feedEndRef} />
        </div>

        {/* Footer action */}
        {phase === "idle" && (
          <div className="px-6 py-4 border-t border-border/40">
            <Button
              className="w-full"
              disabled={!prompt.trim()}
              onClick={() => void handleStart()}
            >
              <Sparkles className="w-4 h-4 mr-2" />
              Start Building
            </Button>
          </div>
        )}
      </div>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/*  Default graph                                                              */
/* -------------------------------------------------------------------------- */

const DEFAULT_NODES: Node[] = [
  { id: "start-1", type: "start", position: { x: 350, y: 80 }, data: { label: "Start" } },
  { id: "end-1", type: "end", position: { x: 350, y: 400 }, data: { label: "End" } },
];
const DEFAULT_EDGES: Edge[] = [];

/* -------------------------------------------------------------------------- */
/*  Main Page                                                                  */
/* -------------------------------------------------------------------------- */

export default function WorkflowsPage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { state } = useAuth();

  const [agents, setAgents] = React.useState<AgentPublic[]>([]);
  const [tools, setTools] = React.useState<ToolPublic[]>([]);
  const [workflows, setWorkflows] = React.useState<WorkflowPublic[]>([]);
  const [selectedWorkflowId, setSelectedWorkflowId] = React.useState<string | null>(null);
  // Bulk multi-select of workflows in the list (for enable/disable/delete)
  const [selectedWorkflowIds, setSelectedWorkflowIds] = React.useState<Set<string>>(new Set());
  const [bulkBusy, setBulkBusy] = React.useState(false);
  const [workflowName, setWorkflowName] = React.useState("New Workflow");
  const [triggerType, setTriggerType] = React.useState<"manual" | "cron">("manual");
  const [cronExpression, setCronExpression] = React.useState<string>("");
  const [schedulePreset, setSchedulePreset] = React.useState<SchedulePreset>("every_n_hours");
  const [scheduleHour, setScheduleHour] = React.useState<number>(9);
  const [scheduleInterval, setScheduleInterval] = React.useState<number>(1);
  const [scheduleSelectedDays, setScheduleSelectedDays] = React.useState<number[]>([1, 2, 3, 4, 5]);
  const [nodes, setNodes, onNodesChange] = useNodesState(DEFAULT_NODES);
  const [edges, setEdges, onEdgesChange] = useEdgesState(DEFAULT_EDGES);
  const [selectedNodeId, setSelectedNodeId] = React.useState<string | null>(null);
  const [saving, setSaving] = React.useState(false);
  const [running, setRunning] = React.useState(false);
  const [lastRun, setLastRun] = React.useState<WorkflowRunPublic | null>(null);
  const [runHistory, setRunHistory] = React.useState<WorkflowRunPublic[]>([]);
  const [error, setError] = React.useState<string | null>(null);
  const [rightTab, setRightTab] = React.useState<"properties" | "ai">("properties");
  const [viewMode, setViewMode] = React.useState<"editor" | "runs">("editor");
  const [selectedRunId, setSelectedRunId] = React.useState<string | null>(null);
  const [runsModalNode, setRunsModalNode] = React.useState<{ nodeId: string; label: string; output: NodeOutput; runId: string } | null>(null);
  const [rightPanelWidth, setRightPanelWidth] = React.useState(300);
  const rightDragRef = React.useRef<{ startX: number; startWidth: number } | null>(null);

  const handleRightPanelDragStart = React.useCallback((e: React.MouseEvent) => {
    e.preventDefault();
    rightDragRef.current = { startX: e.clientX, startWidth: rightPanelWidth };
    const onMove = (ev: MouseEvent) => {
      if (!rightDragRef.current) return;
      const delta = rightDragRef.current.startX - ev.clientX;
      const newWidth = Math.min(700, Math.max(220, rightDragRef.current.startWidth + delta));
      setRightPanelWidth(newWidth);
    };
    const onUp = () => {
      rightDragRef.current = null;
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  }, [rightPanelWidth]);
  const [showRunVariables, setShowRunVariables] = React.useState(false);
  const [runVariables, setRunVariables] = React.useState<Record<string, string>>({});
  const [pendingTrial, setPendingTrial] = React.useState(false);
  const [pendingRunIsTrial, setPendingRunIsTrial] = React.useState(false);
  const [showCostEstimate, setShowCostEstimate] = React.useState(false);
  const [toolArgsRaw, setToolArgsRaw] = React.useState(false);
  const [missingSecrets, setMissingSecrets] = React.useState<string[]>([]);
  const [currentRunningNodeId, setCurrentRunningNodeId] = React.useState<string | null>(null);
  const [selfImprovingState, setSelfImprovingState] = React.useState<
    | null
    | { phase: "detecting" }
    | { phase: "classifying" }
    | { phase: "fixing" }
    | { phase: "fixed"; explanation: string }
    | { phase: "user_action_required"; explanation: string; requiredAction: string }
    | { phase: "error"; message: string }
  >(null);
  const [showPublishDialog, setShowPublishDialog] = React.useState(false);
  const [publishForm, setPublishForm] = React.useState({ name: "", description: "", category: "Custom" });
  const [publishing, setPublishing] = React.useState(false);
  const [publishSuccess, setPublishSuccess] = React.useState(false);
  const [aiInstruction, setAiInstruction] = React.useState("");
  const [aiEditing, setAiEditing] = React.useState(false);
  const [aiHistory, setAiHistory] = React.useState<{ role: "user" | "ai"; text: string }[]>([]);
  const aiHistoryEndRef = React.useRef<HTMLDivElement>(null);
  const [drawerOpen, setDrawerOpen] = React.useState(false);
  const [showUnsavedModal, setShowUnsavedModal] = React.useState(false);
  const [hasUnsavedChanges, setHasUnsavedChanges] = React.useState(false);
  const [workflowDescription, setWorkflowDescription] = React.useState<string | null>(null);
  const [generatingDescription, setGeneratingDescription] = React.useState(false);
  const [favoriteWorkflowIds, setFavoriteWorkflowIds] = React.useState<Set<string>>(new Set());
  const [showSmartBuilder, setShowSmartBuilder] = React.useState(false);

  React.useEffect(() => {
    try {
      const stored = localStorage.getItem("favorite-workflow-ids");
      if (stored) setFavoriteWorkflowIds(new Set(JSON.parse(stored) as string[]));
    } catch { /* ignore */ }
  }, []);

  // Persist AI history to localStorage whenever it changes, keyed by workflow ID
  React.useEffect(() => {
    if (!selectedWorkflowId) return;
    try {
      localStorage.setItem(`wf-ai-history-${selectedWorkflowId}`, JSON.stringify(aiHistory));
    } catch {
      // ignore storage errors (quota exceeded, private mode, etc.)
    }
  }, [aiHistory, selectedWorkflowId]);

  const selectedNode = React.useMemo(
    () => nodes.find((n) => n.id === selectedNodeId) ?? null,
    [nodes, selectedNodeId],
  );

  const selectedTool = React.useMemo(
    () => tools.find((t) => t.name === (selectedNode?.data as Record<string, unknown>)?.toolName) ?? null,
    [tools, selectedNode],
  );

  const selectedRun = React.useMemo(
    () => runHistory.find((r) => r.id === selectedRunId) ?? null,
    [runHistory, selectedRunId],
  );

  const estimatedCreditsPerRun = React.useMemo(
    () => nodes.filter((n) => n.type === "agent_call").length,
    [nodes],
  );

  const isWorkflowActive = React.useMemo(() => {
    if (!selectedWorkflowId) return true;
    const wf = workflows.find((w) => w.id === selectedWorkflowId);
    return wf?.enabled !== false;
  }, [selectedWorkflowId, workflows]);

  const drawerNextRun = React.useMemo(
    () => (triggerType === "cron" && isWorkflowActive ? formatNextRun(cronExpression) : null),
    [triggerType, cronExpression, isWorkflowActive],
  );

  function toggleWorkflowFavorite(workflowId: string) {
    setFavoriteWorkflowIds((prev) => {
      const next = new Set(prev);
      if (next.has(workflowId)) {
        next.delete(workflowId);
      } else {
        next.add(workflowId);
      }
      try {
        localStorage.setItem("favorite-workflow-ids", JSON.stringify([...next]));
      } catch { /* ignore */ }
      return next;
    });
  }

  const sortedWorkflows = React.useMemo(() => {
    return [...workflows].sort((a, b) => {
      const aFav = favoriteWorkflowIds.has(a.id);
      const bFav = favoriteWorkflowIds.has(b.id);
      if (aFav && !bFav) return -1;
      if (!aFav && bFav) return 1;
      return 0;
    });
  }, [workflows, favoriteWorkflowIds]);

  const handleToggleActive = React.useCallback(async () => {
    if (!selectedWorkflowId) return;
    const newEnabled = !isWorkflowActive;
    try {
      const updated = await updateWorkflow(selectedWorkflowId, { enabled: newEnabled });
      setWorkflows((prev) => prev.map((w) => (w.id === updated.id ? updated : w)));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to update workflow");
    }
  }, [selectedWorkflowId, isWorkflowActive]);

  const handleGenerateDescription = React.useCallback(async () => {
    if (!selectedWorkflowId || generatingDescription) return;
    setGeneratingDescription(true);
    try {
      const updated = await generateWorkflowDescription(selectedWorkflowId);
      setWorkflowDescription(updated.description ?? null);
      setWorkflows((prev) => prev.map((w) => (w.id === updated.id ? updated : w)));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to generate description");
    } finally {
      setGeneratingDescription(false);
    }
  }, [selectedWorkflowId, generatingDescription]);

  // Auto-select most recent run when switching to Runs view or when history changes
  React.useEffect(() => {
    if (viewMode === "runs" && !selectedRunId && runHistory.length > 0) {
      setSelectedRunId(runHistory[0].id);
    }
  }, [viewMode, runHistory, selectedRunId]);

  // Auto-trigger trial run after wizard redirect
  React.useEffect(() => {
    if (!pendingTrial || !selectedWorkflowId) return;
    setPendingTrial(false);
    // Check if start node defines variables that need values
    const startNode = nodes.find((n) => n.type === "start");
    const varsRaw = (startNode?.data as Record<string, unknown>)?.variables as Record<string, unknown> | undefined;
    const vars = varsRaw ? normalizeVariables(varsRaw) : undefined;
    if (vars && Object.keys(vars).length > 0) {
      setRunVariables(vars);
      setShowRunVariables(true);
      setPendingRunIsTrial(true);
    } else {
      void handleRun(undefined, true);
    }
  // handleRun is stable via useCallback; nodes/selectedWorkflowId are direct deps
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pendingTrial, selectedWorkflowId, nodes]);

  // Auth redirect
  React.useEffect(() => {
    if (state.status === "unauthenticated") router.replace("/login");
  }, [router, state.status]);

  // Load data
  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    void listAgents().then(setAgents).catch(() => {});
    void listTools().then(setTools).catch(() => {});
    void listWorkflows().then(setWorkflows).catch(() => {});
  }, [state.status]);

  // Re-fetch workflows when the tab regains focus (e.g. after creating one from chat)
  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    const handleVisibility = () => {
      if (document.visibilityState === "visible") {
        void listWorkflows().then(setWorkflows).catch(() => {});
      }
    };
    document.addEventListener("visibilitychange", handleVisibility);
    return () => document.removeEventListener("visibilitychange", handleVisibility);
  }, [state.status]);

  // Open the workflow named in the URL (?id=…) directly in the editor.
  // A ref guards against reopening after the user manually closes the drawer
  // (the effect re-runs whenever `workflows` refetches).
  const autoOpenedWorkflowIdRef = React.useRef<string | null>(null);
  React.useEffect(() => {
    const id = searchParams.get("id");
    if (!id || state.status !== "authenticated") return;
    if (autoOpenedWorkflowIdRef.current === id) return;
    const trial = searchParams.get("trial") === "true";

    const openWorkflow = (wf: WorkflowPublic) => {
      autoOpenedWorkflowIdRef.current = id;
      selectWorkflow(wf);
      setViewMode("editor");
      setDrawerOpen(true);
      if (trial) setPendingTrial(true);
    };

    const existing = workflows.find((w) => w.id === id);
    if (existing) {
      openWorkflow(existing);
      return;
    }
    // Not in the loaded list (still loading, paginated, or unlisted) — fetch it directly.
    let cancelled = false;
    void getWorkflow(id)
      .then((wf) => {
        if (!cancelled) openWorkflow(wf);
      })
      .catch(() => {
        /* invalid/missing id — leave the list view as-is */
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams, workflows, state.status]);

  // Load run history when workflow selected
  React.useEffect(() => {
    if (!selectedWorkflowId) { setRunHistory([]); return; }
    void listWorkflowRuns(selectedWorkflowId).then(setRunHistory).catch(() => {});
  }, [selectedWorkflowId, lastRun]);

  const selectWorkflow = React.useCallback(
    (wf: WorkflowPublic | null) => {
      if (!wf) {
        setSelectedWorkflowId(null);
        setWorkflowName("New Workflow");
        setTriggerType("manual");
        setCronExpression("");
        setSchedulePreset("every_n_hours");
        setScheduleHour(9);
        setScheduleInterval(1);
        setScheduleSelectedDays([1, 2, 3, 4, 5]);
        setNodes(DEFAULT_NODES);
        setEdges(DEFAULT_EDGES);
      setSelectedNodeId(null);
      setLastRun(null);
      setRightTab("properties");
      setAiHistory([]);
      setHasUnsavedChanges(false);
      setWorkflowDescription(null);
      return;
    }
    setSelectedWorkflowId(wf.id);
    setWorkflowDescription(wf.description ?? null);
      setWorkflowName(wf.name);
      try {
        const saved = localStorage.getItem(`wf-ai-history-${wf.id}`);
        setAiHistory(saved ? (JSON.parse(saved) as { role: "user" | "ai"; text: string }[]) : []);
      } catch {
        setAiHistory([]);
      }
      setTriggerType((wf.triggerType as "manual" | "cron") ?? "manual");
      setCronExpression(wf.cronExpression ?? "");
      const detected = detectSchedulePreset(wf.cronExpression ?? "");
      setSchedulePreset(detected.preset);
      setScheduleHour(detected.hour);
      setScheduleInterval(detected.interval);
      setScheduleSelectedDays(detected.selectedDays);
      const g = wf.graph;
      const rawNodes = g.nodes.map((n) => ({
        id: n.id,
        type: n.type,
        position: n.position,
        data: n.data ?? {},
      }));
      const rawEdges = g.edges.map((e) => ({
        id: e.id,
        source: e.source,
        target: e.target,
        sourceHandle: e.sourceHandle ?? undefined,
        label: e.label ?? undefined,
        type: "smoothstep",
        markerEnd: { type: MarkerType.ArrowClosed },
      }));

      const laidOut = layoutWorkflowGraph(rawNodes, rawEdges);
      setNodes(laidOut);
      setEdges(rawEdges);
      setSelectedNodeId(null);
      setLastRun(null);
      setRightTab("properties");
      setHasUnsavedChanges(false);
    },
    [setNodes, setEdges],
  );

  const onConnect = React.useCallback(
    (conn: Connection) => {
      // Auto-label edges from condition nodes
      const sourceNode = nodes.find((n) => n.id === conn.source);
      const edgeLabel =
        sourceNode?.type === "condition"
          ? conn.sourceHandle === "true"
            ? "True"
            : conn.sourceHandle === "false"
              ? "False"
              : undefined
          : undefined;
      setEdges((eds) =>
        addEdge(
          {
            ...conn,
            label: edgeLabel,
            type: "smoothstep",
            markerEnd: { type: MarkerType.ArrowClosed },
          },
          eds,
        ),
      );
    },
    [setEdges, nodes],
  );

  const nodeCounter = React.useRef(0);
  const addNode = React.useCallback(
    (type: string) => {
      nodeCounter.current += 1;
      const id = `${type}-${Date.now()}-${nodeCounter.current}`;
      const label =
        type === "agent_call" ? "Agent Call" : type === "tool_call" ? "Tool Call" : type === "condition" ? "Condition" : type === "api_call" ? "API Call" : type;
      const newNode: Node = {
        id,
        type,
        position: { x: 200 + Math.random() * 200, y: 150 + Math.random() * 200 },
        data: { label },
      };
      setNodes((nds) => [...nds, newNode]);
    },
    [setNodes],
  );

  const updateNodeData = React.useCallback(
    (key: string, value: unknown) => {
      if (!selectedNodeId) return;
      setNodes((nds) =>
        nds.map((n) =>
          n.id === selectedNodeId ? { ...n, data: { ...n.data, [key]: value } } : n,
        ),
      );
    },
    [selectedNodeId, setNodes],
  );

  // Get upstream nodes with type-specific path references
  const upstreamNodes = React.useMemo(() => {
    if (!selectedNodeId) return [];
    const visited = new Set<string>();
    const queue = [selectedNodeId];
    const result: Array<{ id: string; label: string; type: string; refs: Array<{ path: string; label: string }> }> = [];
    while (queue.length) {
      const cur = queue.shift()!;
      for (const e of edges) {
        if (e.target === cur && !visited.has(e.source)) {
          visited.add(e.source);
          const n = nodes.find((nd) => nd.id === e.source);
          if (n && n.type !== "start") {
            const nodeLabel = (n.data as Record<string, string>).label || n.id;
            const refs: Array<{ path: string; label: string }> = [];
            if (n.type === "agent_call") {
              refs.push({ path: `${n.id}.output`, label: "output (text)" });
            } else if (n.type === "api_call") {
              refs.push({ path: `${n.id}.output`, label: "output / body (text)" });
              refs.push({ path: `${n.id}.status_code`, label: "status_code (number)" });
              refs.push({ path: `${n.id}.body`, label: "body (text)" });
            } else if (n.type === "tool_call") {
              refs.push({ path: `${n.id}.output`, label: "output" });
              refs.push({ path: `${n.id}.output.body`, label: "output.body" });
              refs.push({ path: `${n.id}.output.status`, label: "output.status" });
            } else if (n.type === "condition") {
              refs.push({ path: `${n.id}.result`, label: "result (boolean)" });
            } else {
              refs.push({ path: `${n.id}.output`, label: "output" });
            }
            result.push({ id: n.id, label: nodeLabel, type: n.type ?? "", refs });
          }
          queue.push(e.source);
        }
      }
    }
    return result;
  }, [selectedNodeId, nodes, edges]);

  // Variables defined in the start node
  const workflowVariables = React.useMemo(() => {
    const startNode = nodes.find((n) => n.type === "start");
    const raw = (startNode?.data as Record<string, unknown>)?.variables as Record<string, unknown> | undefined;
    return raw ? normalizeVariables(raw) : undefined;
  }, [nodes]);

  const handleSave = React.useCallback(async () => {
    setSaving(true);
    setError(null);
    try {
      // Strip execution status from nodes before saving
      const cleanNodes = nodes.map((n) => {
        const { executionStatus: _, executionOutput: __, executionPhase: ___, ...cleanData } = n.data as Record<string, unknown>;
        return {
          id: n.id,
          type: n.type ?? "start",
          position: n.position,
          data: cleanData as WorkflowNode["data"],
        };
      });
      const graph = {
        nodes: cleanNodes,
        edges: edges.map((e) => ({
          id: e.id,
          source: e.source,
          target: e.target,
          sourceHandle: (e.sourceHandle as string) ?? null,
          label: (e.label as string) ?? null,
        })),
      };

      const browserTimezone = Intl.DateTimeFormat().resolvedOptions().timeZone;

      if (selectedWorkflowId) {
        const updated = await updateWorkflow(selectedWorkflowId, {
          name: workflowName,
          graph,
          triggerType,
          cronExpression: triggerType === "cron" ? cronExpression || null : null,
          timezone: browserTimezone,
        });
        setWorkflows((prev) => prev.map((w) => (w.id === updated.id ? updated : w)));
      } else {
        const created = await createWorkflow({
          name: workflowName,
          graph,
          triggerType,
          cronExpression: triggerType === "cron" ? cronExpression || null : null,
          timezone: browserTimezone,
        });
        setWorkflows((prev) => [created, ...prev]);
        setSelectedWorkflowId(created.id);
      }
      setHasUnsavedChanges(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to save workflow");
    } finally {
      setSaving(false);
    }
  }, [nodes, edges, workflowName, selectedWorkflowId, triggerType, cronExpression]);

  const handleRun = React.useCallback(async (vars?: Record<string, string>, dryRun = false) => {
    if (!selectedWorkflowId) return;
    setRunning(true);
    setError(null);
    setMissingSecrets([]);
    setShowCostEstimate(false);
    setSelfImprovingState(null);

    // Reset all nodes to idle first, then mark start-reachable nodes as pending
    setNodes((nds) =>
      nds.map((n) => ({ ...n, data: { ...n.data, executionStatus: undefined, executionOutput: undefined, executionPhase: undefined } })),
    );

    // Track accumulated outputs for the final run summary
    const accOutputs: Record<string, NodeOutput> = {};

    try {
      const stream = runWorkflowStream(
        selectedWorkflowId,
        vars && Object.keys(vars).length ? vars : undefined,
        dryRun,
      );

      for await (const event of stream) {
        if (event.type === "missing_secrets") {
          setMissingSecrets(event.keys);

        } else if (event.type === "node_start") {
          setCurrentRunningNodeId(event.nodeId);
          // Mark this specific node as currently running
          setNodes((nds) =>
            nds.map((n) =>
              n.id === event.nodeId
                ? { ...n, data: { ...n.data, executionStatus: "running" as const, executionPhase: undefined } }
                : n,
            ),
          );

        } else if (event.type === "node_progress") {
          // Live phase text for the running node ("Searching the web…", "Combining results…")
          setNodes((nds) =>
            nds.map((n) =>
              n.id === event.nodeId
                ? { ...n, data: { ...n.data, executionPhase: event.phase } }
                : n,
            ),
          );

        } else if (event.type === "node_done") {
          setCurrentRunningNodeId(null);
          const status = event.status as "completed" | "failed" | "evaluated";
          accOutputs[event.nodeId] = { status, ...event.output } as NodeOutput;
          // Update that node's final status
          setNodes((nds) =>
            nds.map((n) =>
              n.id === event.nodeId
                ? {
                    ...n,
                    data: {
                      ...n.data,
                      executionStatus: status,
                      executionOutput: event.output,
                      executionPhase: undefined,
                    },
                  }
                : n,
            ),
          );

        } else if (event.type === "run_done") {
          setCurrentRunningNodeId(null);
          // Build a synthetic lastRun object so the output tab populates
          setLastRun({
            id: event.runId,
            workflowId: selectedWorkflowId,
            status: event.status,
            output: accOutputs,
            isTrial: dryRun,
            startedAt: new Date().toISOString(),
            finishedAt: new Date().toISOString(),
          });
          // Refresh run history and switch to Runs view
          void listWorkflowRuns(selectedWorkflowId).then((runs) => {
            setRunHistory(runs);
            setSelectedRunId(event.runId);

            const actual = runs.find((r) => r.id === event.runId);
            if (actual) {
              setLastRun({
                ...actual,
                // Keep the live output we collected from the stream
                output: accOutputs,
                isTrial: dryRun,
              });
            }
          }).catch(() => {});
          setViewMode("runs");
          if (dryRun) setShowCostEstimate(true);

        } else if (event.type === "self_improve_start") {
          setSelfImprovingState({ phase: "detecting" });

        } else if (event.type === "self_improve_classifying") {
          setSelfImprovingState({ phase: "classifying" });

        } else if (event.type === "self_improve_fixing") {
          setSelfImprovingState({ phase: "fixing" });

        } else if (event.type === "self_improve_done") {
          if (event.outcome === "fixed") {
            setSelfImprovingState({ phase: "fixed", explanation: event.explanation });
            // Refresh the workflow graph since the backend patched it
            try {
              const updated = await getWorkflow(selectedWorkflowId);
              const rawNodes = updated.graph.nodes.map((n) => ({
                id: n.id,
                type: n.type,
                position: n.position,
                data: n.data ?? {},
              }));
              const rawEdges = updated.graph.edges.map((e) => ({
                id: e.id,
                source: e.source,
                target: e.target,
                sourceHandle: e.sourceHandle ?? undefined,
                label: e.label ?? undefined,
                type: "smoothstep",
                markerEnd: { type: MarkerType.ArrowClosed },
              }));
              setNodes(layoutWorkflowGraph(rawNodes, rawEdges));
              setEdges(rawEdges);
            } catch {
              // Graph refresh is best-effort; the fix was still applied
            }
          } else if (event.outcome === "user_action_required") {
            setSelfImprovingState({
              phase: "user_action_required",
              explanation: event.explanation,
              requiredAction: event.required_action ?? "",
            });
          }

        } else if (event.type === "self_improve_error") {
          setSelfImprovingState({ phase: "error", message: event.message });

        } else if (event.type === "error") {
          setError(event.message);
        }
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to run workflow");
      setCurrentRunningNodeId(null);
      setNodes((nds) =>
        nds.map((n) => ({ ...n, data: { ...n.data, executionStatus: undefined } })),
      );
    } finally {
      setRunning(false);
    }
  }, [selectedWorkflowId, setNodes, setShowCostEstimate]);

  const handleDelete = React.useCallback(async () => {
    if (!selectedWorkflowId) return;
    if (!confirm("Delete this workflow?")) return;
    try {
      await deleteWorkflow(selectedWorkflowId);
      setWorkflows((prev) => prev.filter((w) => w.id !== selectedWorkflowId));
      selectWorkflow(null);
      setDrawerOpen(false);
      setHasUnsavedChanges(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to delete workflow");
    }
  }, [selectedWorkflowId, selectWorkflow]);

  // ── Bulk multi-select actions ─────────────────────────────────────────
  const toggleWorkflowSelected = React.useCallback((id: string) => {
    setSelectedWorkflowIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }, []);

  const clearWorkflowSelection = React.useCallback(() => {
    setSelectedWorkflowIds(new Set());
  }, []);

  const allWorkflowsSelected = workflows.length > 0 && selectedWorkflowIds.size === workflows.length;
  const someWorkflowsSelected = selectedWorkflowIds.size > 0 && !allWorkflowsSelected;

  const toggleSelectAllWorkflows = React.useCallback(() => {
    setSelectedWorkflowIds((prev) =>
      prev.size === workflows.length ? new Set() : new Set(workflows.map((w) => w.id)),
    );
  }, [workflows]);

  const handleBulkSetEnabled = React.useCallback(async (enabled: boolean) => {
    const ids = Array.from(selectedWorkflowIds);
    if (ids.length === 0) return;
    setBulkBusy(true);
    try {
      const updated = await Promise.all(ids.map((id) => updateWorkflow(id, { enabled })));
      const byId = new Map(updated.map((w) => [w.id, w]));
      setWorkflows((prev) => prev.map((w) => byId.get(w.id) ?? w));
      clearWorkflowSelection();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to update workflows");
    } finally {
      setBulkBusy(false);
    }
  }, [selectedWorkflowIds, clearWorkflowSelection]);

  const handleBulkDelete = React.useCallback(async () => {
    const ids = Array.from(selectedWorkflowIds);
    if (ids.length === 0) return;
    if (!confirm(`Delete ${ids.length} workflow${ids.length !== 1 ? "s" : ""}? This cannot be undone.`)) return;
    setBulkBusy(true);
    try {
      await Promise.all(ids.map((id) => deleteWorkflow(id)));
      const removed = new Set(ids);
      setWorkflows((prev) => prev.filter((w) => !removed.has(w.id)));
      if (selectedWorkflowId && removed.has(selectedWorkflowId)) {
        selectWorkflow(null);
        setDrawerOpen(false);
        setHasUnsavedChanges(false);
      }
      clearWorkflowSelection();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to delete workflows");
    } finally {
      setBulkBusy(false);
    }
  }, [selectedWorkflowIds, selectedWorkflowId, selectWorkflow, clearWorkflowSelection]);

  async function handleAiEdit() {
    if (!selectedWorkflowId || !aiInstruction.trim()) return;
    const instruction = aiInstruction.trim();
    setAiInstruction("");
    setAiHistory((h) => [...h, { role: "user", text: instruction }]);
    setAiEditing(true);
    setTimeout(() => aiHistoryEndRef.current?.scrollIntoView({ behavior: "smooth" }), 50);
    try {
      const updated = await aiEditWorkflow(selectedWorkflowId, instruction);
      // Apply the updated graph to the canvas
      const rawNodes = updated.graph.nodes.map((n) => ({
        id: n.id,
        type: n.type,
        position: n.position,
        data: n.data ?? {},
      }));
      const rawEdges = updated.graph.edges.map((e) => ({
        id: e.id,
        source: e.source,
        target: e.target,
        sourceHandle: e.sourceHandle ?? undefined,
        label: e.label ?? undefined,
        type: "smoothstep",
        markerEnd: { type: MarkerType.ArrowClosed },
      }));
      setNodes(layoutWorkflowGraph(rawNodes, rawEdges));
      setEdges(rawEdges);

      // Apply trigger/schedule changes if the AI updated them
      if (updated.triggerType) {
        setTriggerType(updated.triggerType as "manual" | "cron");
        setCronExpression(updated.cronExpression ?? "");
        const detected = detectSchedulePreset(updated.cronExpression ?? "");
        setSchedulePreset(detected.preset);
        setScheduleHour(detected.hour);
        setScheduleInterval(detected.interval);
        setScheduleSelectedDays(detected.selectedDays);
      }

      const triggerNote = updated.triggerType === "cron" && updated.cronExpression
        ? ` Trigger set to: ${describeCron(updated.cronExpression)}.`
        : updated.triggerType === "manual"
          ? " Trigger set to manual."
          : "";
      setAiHistory((h) => [...h, { role: "ai", text: `Done! The workflow has been updated.${triggerNote} Review and save when ready.` }]);
    } catch (e) {
      setAiHistory((h) => [...h, { role: "ai", text: `Error: ${e instanceof Error ? e.message : "Failed to edit workflow"}` }]);
    } finally {
      setAiEditing(false);
      setTimeout(() => aiHistoryEndRef.current?.scrollIntoView({ behavior: "smooth" }), 50);
    }
  }

  const handleDrawerClose = React.useCallback(() => {
    if (hasUnsavedChanges) {
      setShowUnsavedModal(true);
    } else {
      setDrawerOpen(false);
    }
  }, [hasUnsavedChanges]);

  if (state.status !== "authenticated") return null;

  const nodeData = selectedNode?.data as Record<string, unknown> | undefined;

  return (
    <div className="flex h-full min-h-0 flex-col bg-background text-foreground overflow-hidden">
      {/* Dashboard header */}
      <div className="flex items-center justify-between border-b px-6 py-4 shrink-0">
        <div>
          <h1 className="text-lg font-semibold">Workflows</h1>
          <p className="text-xs text-muted-foreground mt-0.5">
            {workflows.length} workflow{workflows.length !== 1 ? "s" : ""}
          </p>
        </div>
        <div className="flex gap-2">
          {workflows.length > 0 && selectedWorkflowIds.size === 0 && (
            <Button
              size="sm"
              variant="ghost"
              className="text-muted-foreground"
              onClick={toggleSelectAllWorkflows}
            >
              <CheckCircle2 className="w-3.5 h-3.5 mr-1.5" />
              Select all
            </Button>
          )}
          <Button
            size="sm"
            variant="outline"
            className="border-indigo-500/40 text-indigo-400 hover:bg-indigo-500/10 hover:border-indigo-500/60"
            onClick={() => setShowSmartBuilder(true)}
          >
            <Sparkles className="w-3.5 h-3.5 mr-1.5" />
            Build with AI
          </Button>
          <Button
            size="sm"
            onClick={() => {
              selectWorkflow(null);
              setViewMode("editor");
              setDrawerOpen(true);
            }}
          >
            + New Workflow
          </Button>
        </div>
      </div>

      {/* Bulk selection action bar */}
      {selectedWorkflowIds.size > 0 && (
        <div className="flex items-center gap-2 border-b bg-muted/40 px-6 py-2">
          <Checkbox
            checked={allWorkflowsSelected ? true : someWorkflowsSelected ? "indeterminate" : false}
            onCheckedChange={toggleSelectAllWorkflows}
            aria-label={allWorkflowsSelected ? "Deselect all workflows" : "Select all workflows"}
          />
          <span className="text-xs font-medium">
            {selectedWorkflowIds.size} selected
          </span>
          <button
            type="button"
            className="text-xs text-muted-foreground hover:text-foreground underline-offset-2 hover:underline"
            onClick={toggleSelectAllWorkflows}
          >
            {allWorkflowsSelected ? "Deselect all" : `Select all ${workflows.length}`}
          </button>
          <div className="ml-auto flex items-center gap-1.5">
            <Button size="sm" variant="outline" disabled={bulkBusy} onClick={() => void handleBulkSetEnabled(true)}>
              <Power className="w-3.5 h-3.5 mr-1.5" /> Enable
            </Button>
            <Button size="sm" variant="outline" disabled={bulkBusy} onClick={() => void handleBulkSetEnabled(false)}>
              <PowerOff className="w-3.5 h-3.5 mr-1.5" /> Disable
            </Button>
            <Button size="sm" variant="outline" disabled={bulkBusy} className="text-red-500 hover:text-red-600 border-red-500/40 hover:bg-red-500/10" onClick={() => void handleBulkDelete()}>
              <Trash2 className="w-3.5 h-3.5 mr-1.5" /> Delete
            </Button>
            <Button size="sm" variant="ghost" disabled={bulkBusy} onClick={clearWorkflowSelection}>
              <X className="w-3.5 h-3.5 mr-1.5" /> Clear
            </Button>
          </div>
        </div>
      )}

      {/* Workflow grid */}
      <ScrollArea className="min-h-0 flex-1">
        <div className="p-6">
          {workflows.length === 0 ? (
            <div className="flex flex-col items-center justify-center py-24 text-center">
              <svg className="size-14 text-muted-foreground/25 mb-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.25"><rect x="2" y="3" width="20" height="14" rx="2"/><circle cx="8" cy="10" r="1.5" fill="currentColor" stroke="none"/><circle cx="12" cy="10" r="1.5" fill="currentColor" stroke="none"/><circle cx="16" cy="10" r="1.5" fill="currentColor" stroke="none"/><path d="M8 21h8M12 17v4"/></svg>
              <p className="text-sm font-medium">No workflows yet</p>
              <p className="text-xs text-muted-foreground mt-1 mb-5">Build your first automated workflow to get started</p>
              <div className="flex gap-2">
                <Button
                  size="sm"
                  className="bg-indigo-600 hover:bg-indigo-500 text-white"
                  onClick={() => setShowSmartBuilder(true)}
                >
                  <Sparkles className="w-3.5 h-3.5 mr-1.5" />
                  Build with AI
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => {
                    selectWorkflow(null);
                    setViewMode("editor");
                    setDrawerOpen(true);
                  }}
                >
                  + New Workflow
                </Button>
              </div>
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {sortedWorkflows.map((wf) => {
                const latestRun = runHistory.length > 0 && selectedWorkflowId === wf.id ? runHistory[0] : null;
                const agentCallCount = (wf.graph?.nodes ?? []).filter((n) => n.type === "agent_call").length;
                const nodeCount = (wf.graph?.nodes?.length ?? 0) - 2;
                const nextRun = wf.triggerType === "cron" ? formatNextRun(wf.cronExpression) : null;
                const isActive = wf.enabled !== false;
                const isFav = favoriteWorkflowIds.has(wf.id);
                const isSelected = selectedWorkflowIds.has(wf.id);
                return (
                  <div
                    key={wf.id}
                    className={`group relative text-left rounded-xl border bg-card p-5 hover:border-primary/40 hover:shadow-sm transition-all duration-150 cursor-pointer ${
                      isSelected ? "ring-2 ring-primary border-primary/60" : ""
                    }`}
                    onClick={() => {
                      selectWorkflow(wf);
                      setViewMode("editor");
                      setDrawerOpen(true);
                    }}
                  >
                    {/* Bulk-select checkbox – top left */}
                    <div
                      className={`absolute left-3 top-3 transition-opacity ${
                        isSelected ? "opacity-100" : "opacity-0 group-hover:opacity-100"
                      }`}
                      onClick={(e) => e.stopPropagation()}
                    >
                      <Checkbox
                        checked={isSelected}
                        onCheckedChange={() => toggleWorkflowSelected(wf.id)}
                        aria-label={isSelected ? "Deselect workflow" : "Select workflow"}
                      />
                    </div>

                    {/* Favorite button – top right */}
                    <button
                      type="button"
                      className="absolute right-3 top-3 rounded-md p-1.5 text-muted-foreground transition-colors hover:bg-accent/50 hover:text-foreground"
                      onClick={(e) => {
                        e.stopPropagation();
                        toggleWorkflowFavorite(wf.id);
                      }}
                      aria-label={isFav ? "Unfavorite" : "Favorite"}
                    >
                      <Heart
                        className={isFav ? "size-4 fill-pink-500 text-pink-500" : "size-4"}
                      />
                    </button>

                    {/* Top row: name (padded to avoid checkbox / heart overlap) */}
                    <div className="mb-1 pl-6 pr-8">
                      <h3 className="text-sm font-semibold truncate leading-tight">{wf.name}</h3>
                    </div>

                    {/* Description */}
                    {wf.description ? (
                      <p className="text-xs text-muted-foreground mb-3 line-clamp-1 italic">{wf.description}</p>
                    ) : (
                      <p className="mb-3" />
                    )}

                    {/* Meta row: steps + credits */}
                    <div className="flex items-center gap-3 text-xs text-muted-foreground mb-3">
                      {nodeCount > 0 && (
                        <span className="flex items-center gap-1">
                          <svg className="size-3" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3"/></svg>
                          {nodeCount} step{nodeCount !== 1 ? "s" : ""}
                        </span>
                      )}
                      {agentCallCount > 0 && (
                        <span className="flex items-center gap-1">
                          <svg className="size-3" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M12 2a5 5 0 0 1 5 5c0 2.76-2.24 5-5 5S7 9.76 7 7a5 5 0 0 1 5-5z"/><path d="M2 21c0-5 4-8 10-8s10 3 10 8"/></svg>
                          ~{agentCallCount} credit{agentCallCount !== 1 ? "s" : ""}/run
                        </span>
                      )}
                    </div>

                    {/* Bottom left: state + next-run info */}
                    <div className="space-y-1">
                      {/* Last run indicator */}
                      {latestRun && (
                        <div className={`flex items-center gap-1.5 text-[11px] ${
                          latestRun.status === "completed" ? "text-green-500" : latestRun.status === "failed" ? "text-red-500" : "text-yellow-500"
                        }`}>
                          <span className={`inline-block h-1.5 w-1.5 rounded-full shrink-0 ${
                            latestRun.status === "completed" ? "bg-green-500" : latestRun.status === "failed" ? "bg-red-500" : "bg-yellow-500"
                          }`} />
                          Last run {formatLastRunShort(latestRun.startedAt)}
                        </div>
                      )}

                      {/* Workflow state */}
                      {!isActive ? (
                        <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
                          <svg className="size-3 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><rect x="6" y="4" width="4" height="16"/><rect x="14" y="4" width="4" height="16"/></svg>
                          Inactive
                        </div>
                      ) : wf.triggerType === "cron" ? (
                        <>
                          <div className="flex items-center gap-1.5 text-[11px] text-amber-500">
                            <svg className="size-3 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/></svg>
                            Scheduled
                          </div>
                          {nextRun && (
                            <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground pl-4">
                              Next run {nextRun}
                            </div>
                          )}
                        </>
                      ) : (
                        <div className="flex items-center gap-1.5 text-[11px] text-slate-400">
                          <svg className="size-3 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M5 3l14 9-14 9V3z"/></svg>
                          Manual
                        </div>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </ScrollArea>

      {/* Workflow drawer */}
      <Sheet open={drawerOpen} onOpenChange={(open) => { if (!open) handleDrawerClose(); }}>
        <SheetContent
          side="right"
          showCloseButton={false}
          className="w-[90vw] sm:max-w-none max-w-none p-0 flex flex-col gap-0"
        >
          {/* Drawer header — row 1: identity + actions */}
          <div className="flex items-center gap-3 border-b-0 px-4 pt-3 pb-0 shrink-0">
            <Input
              className="w-48 h-8 text-sm"
              value={workflowName}
              onChange={(e) => { setWorkflowName(e.target.value); setHasUnsavedChanges(true); }}
              placeholder="Workflow name"
            />
            {/* Active / Inactive toggle switch */}
            {selectedWorkflowId && (
              <div className="flex items-center gap-2">
                <button
                  role="switch"
                  aria-checked={isWorkflowActive}
                  onClick={() => void handleToggleActive()}
                  title={isWorkflowActive ? "Click to deactivate" : "Click to activate"}
                  className={`relative inline-flex h-5 w-9 shrink-0 cursor-pointer items-center rounded-full transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                    isWorkflowActive ? "bg-green-500" : "bg-muted-foreground/30"
                  }`}
                >
                  <span className={`pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow-sm transition-transform ${
                    isWorkflowActive ? "translate-x-4" : "translate-x-0.5"
                  }`} />
                </button>
                <span className="text-xs text-muted-foreground select-none">
                  {isWorkflowActive ? "Active" : "Inactive"}
                </span>
                {/* Delete icon button */}
                <button
                  className="rounded-md p-1 text-muted-foreground/60 hover:text-destructive hover:bg-destructive/10 transition-colors"
                  onClick={() => void handleDelete()}
                  title="Delete workflow"
                >
                  <svg className="size-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6M14 11v6"/><path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/></svg>
                </button>
              </div>
            )}
            {/* Action buttons */}
            <div className="ml-auto flex items-center gap-2">
              {/* Next run badge */}
              {drawerNextRun && (
                <span className="flex items-center gap-1 text-xs text-muted-foreground rounded-md border bg-muted/40 px-2.5 py-1">
                  <svg className="size-3.5 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/></svg>
                  Next run {drawerNextRun}
                </span>
              )}
              {selectedWorkflowId && (
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => {
                    const wf = workflows.find((w) => w.id === selectedWorkflowId);
                    setPublishForm({ name: wf?.name ?? "", description: "", category: "Custom" });
                    setPublishSuccess(false);
                    setShowPublishDialog(true);
                  }}
                >
                  Publish
                </Button>
              )}
              <Button
                size="sm"
                onClick={() => {
                  const vars = workflowVariables;
                  if (vars && Object.keys(vars).length) {
                    setRunVariables(vars);
                    setShowRunVariables(true);
                  } else {
                    void handleRun();
                  }
                }}
                disabled={running || !selectedWorkflowId}
              >
                {running ? "Running..." : "Run"}
              </Button>
              <button
                className="ml-1 rounded-md p-1.5 text-muted-foreground hover:text-foreground hover:bg-muted transition-colors"
                onClick={handleDrawerClose}
                aria-label="Close"
              >
                <svg className="size-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M18 6L6 18M6 6l12 12"/></svg>
              </button>
            </div>
          </div>

          {/* Drawer header — description row */}
          <div className="flex items-center gap-2 px-4 py-1.5">
            {workflowDescription ? (
              <>
                <p className="text-xs text-muted-foreground italic flex-1 truncate">{workflowDescription}</p>
                <button
                  className={`shrink-0 flex items-center gap-1 text-[10px] text-muted-foreground hover:text-foreground transition-colors rounded px-1.5 py-0.5 hover:bg-muted ${generatingDescription ? "opacity-50 pointer-events-none" : ""}`}
                  onClick={() => void handleGenerateDescription()}
                  title="Regenerate description"
                >
                  <svg className={`size-3 ${generatingDescription ? "animate-spin" : ""}`} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M12 2a10 10 0 1 0 10 10"/><path d="M22 2l-3 3 3 3"/></svg>
                  {generatingDescription ? "Generating..." : "Regenerate"}
                </button>
              </>
            ) : (
              <button
                className={`flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground transition-colors rounded-md px-2 py-1 hover:bg-muted ${generatingDescription ? "opacity-50 pointer-events-none" : ""}`}
                onClick={() => void handleGenerateDescription()}
              >
                <svg className={`size-3.5 ${generatingDescription ? "animate-spin" : ""}`} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M12 3c-1 0-2 .5-2 1.5S11 7 12 7s2-.5 2-1.5S13 3 12 3z"/><path d="M19 9c-1 0-1.5.5-1.5 1.5S18 12 19 12s1.5-.5 1.5-1.5S20 9 19 9z"/><path d="M5 9c-1 0-1.5.5-1.5 1.5S4 12 5 12s1.5-.5 1.5-1.5S6 9 5 9z"/><path d="M12 17c-1 0-2 .5-2 1.5S11 21 12 21s2-.5 2-1.5S13 17 12 17z"/><path d="M12 7v10M5 12h14"/></svg>
                {generatingDescription ? "Generating description..." : "✦ Generate description with AI"}
              </button>
            )}
          </div>

          {/* Drawer header — row 2: prominent tab bar */}
          <div className="flex items-end border-b shrink-0 px-4">
            <button
              className={`flex items-center gap-2 px-4 py-2.5 text-sm font-medium transition-colors border-b-2 -mb-px ${
                viewMode === "editor"
                  ? "border-primary text-foreground"
                  : "border-transparent text-muted-foreground hover:text-foreground hover:border-border"
              }`}
              onClick={() => setViewMode("editor")}
            >
              <svg className="size-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/></svg>
              Editor
            </button>
            <button
              className={`flex items-center gap-2 px-4 py-2.5 text-sm font-medium transition-colors border-b-2 -mb-px ${
                viewMode === "runs"
                  ? "border-primary text-foreground"
                  : "border-transparent text-muted-foreground hover:text-foreground hover:border-border"
              }`}
              onClick={() => setViewMode("runs")}
            >
              <svg className="size-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><rect x="2" y="3" width="20" height="14" rx="2"/><path d="M8 21h8"/><path d="M12 17v4"/></svg>
              Runs
              {runHistory.length > 0 && (
                <span className="flex h-4.5 min-w-[18px] items-center justify-center rounded-full bg-muted px-1.5 text-[10px] font-semibold text-muted-foreground">
                  {runHistory.length}
                </span>
              )}
            </button>
          </div>

          {/* Drawer body */}
          <div className="flex-1 overflow-hidden">
            {viewMode === "editor" ? (
              <div className="grid h-full" style={{ gridTemplateColumns: `1fr ${rightPanelWidth}px` }}>
                {/* Canvas area */}
                <div className="flex flex-col overflow-hidden">
                  {/* Canvas sub-toolbar */}
                  <div className="flex items-center gap-2 border-b px-4 py-2">
                    <div className="flex gap-1">
                      <Button size="sm" variant="outline" onClick={() => { addNode("agent_call"); setHasUnsavedChanges(true); }}>+ Agent</Button>
                      <Button size="sm" variant="outline" onClick={() => { addNode("api_call"); setHasUnsavedChanges(true); }}>+ API Call</Button>
                      <Button size="sm" variant="outline" onClick={() => { addNode("tool_call"); setHasUnsavedChanges(true); }}>+ Tool</Button>
                      <Button size="sm" variant="outline" onClick={() => { addNode("condition"); setHasUnsavedChanges(true); }}>+ Condition</Button>
                    </div>
                    <div
                      className="flex cursor-pointer items-center gap-1.5 rounded-md border bg-muted/40 px-2.5 py-1 text-xs hover:bg-muted/70 transition-colors"
                      title="Click the Start node to change the schedule"
                      onClick={() => {
                        const startNode = nodes.find((n) => n.type === "start");
                        if (startNode) { setSelectedNodeId(startNode.id); setRightTab("properties"); }
                      }}
                    >
                      <span className="text-muted-foreground">Trigger:</span>
                      <span className="font-medium">
                        {triggerType === "manual"
                          ? "▶ Manual"
                          : `🕐 ${scheduleLabel(schedulePreset, scheduleHour, scheduleInterval, scheduleSelectedDays, cronExpression)}`}
                      </span>
                    </div>
                    <Button
                      size="sm"
                      variant="outline"
                      className="ml-auto"
                      onClick={() => void handleSave()}
                      disabled={saving}
                    >
                      {saving ? "Saving..." : "Save"}
                    </Button>
                  </div>

                  {error && (
                    <div className="mx-4 mt-2 rounded-md bg-destructive/10 px-3 py-2 text-sm text-destructive">{error}</div>
                  )}

                  {missingSecrets.length > 0 && (
                    <div className="mx-4 mt-2 rounded-md border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs text-amber-400 flex items-start gap-2">
                      <span className="shrink-0">⚠</span>
                      <span>
                        Missing secrets: <span className="font-mono">{missingSecrets.join(", ")}</span>.{" "}
                        <Link href={`/settings?tab=secrets&prefill=${encodeURIComponent(missingSecrets[0] ?? "")}`} className="underline hover:text-amber-300">
                          Add in Settings →
                        </Link>
                      </span>
                      <button className="ml-auto shrink-0 text-muted-foreground hover:text-foreground" onClick={() => setMissingSecrets([])}>✕</button>
                    </div>
                  )}

                  {/* Run variables panel */}
                  {showRunVariables && (
                    <div className="mx-4 mt-2 rounded-md border bg-muted/50 p-3 space-y-3 max-h-80 overflow-y-auto">
                      <div className="text-sm font-semibold sticky top-0 bg-muted/80 backdrop-blur-sm pb-1">Workflow Variables</div>
                      {Object.keys(runVariables).map((k) => (
                        <div key={k} className="space-y-1">
                          <Label className="text-xs capitalize">{k.replace(/_/g, " ")}</Label>
                          <Input
                            className="text-sm"
                            value={runVariables[k]}
                            onChange={(e) => setRunVariables((v) => ({ ...v, [k]: e.target.value }))}
                            placeholder={`Enter ${k}...`}
                          />
                        </div>
                      ))}
                      <div className="flex gap-2 sticky bottom-0 pt-1">
                        <Button size="sm" onClick={() => { setShowRunVariables(false); const isTrial = pendingRunIsTrial; setPendingRunIsTrial(false); void handleRun(runVariables, isTrial); }}>
                          Run
                        </Button>
                        <Button size="sm" variant="outline" onClick={() => setShowRunVariables(false)}>Cancel</Button>
                      </div>
                    </div>
                  )}

                  {lastRun && !running && (
                    <div
                      className={`mx-4 mt-1 rounded-md px-3 py-1.5 text-xs flex items-center gap-2 cursor-pointer ${
                        lastRun.status === "completed"
                          ? "bg-green-500/10 text-green-400"
                          : lastRun.status === "failed"
                            ? "bg-red-500/10 text-red-400"
                            : "bg-yellow-500/10 text-yellow-400"
                      }`}
                      onClick={() => { setViewMode("runs"); setSelectedRunId(lastRun.id); }}
                    >
                      <span className="font-semibold">Last run:</span>
                      <span>{lastRun.status}</span>
                      {lastRun.finishedAt && (
                        <span className="text-muted-foreground">at {new Date(lastRun.finishedAt).toLocaleTimeString()}</span>
                      )}
                      <span className="ml-auto underline">View in Runs →</span>
                    </div>
                  )}

                  {/* Canvas — deep pane + low-contrast grid (.workflow-flow-canvas in globals.css) */}
                  <div className="workflow-flow-canvas flex min-h-0 flex-1 overflow-hidden rounded-b-lg">
                    <ReactFlow
                      nodes={nodes}
                      edges={edges}
                      onNodesChange={onNodesChange}
                      onEdgesChange={onEdgesChange}
                      onConnect={onConnect}
                      onNodeClick={(_, node) => {
                        setSelectedNodeId(node.id);
                        setRightTab("properties");
                      }}
                      onPaneClick={() => setSelectedNodeId(null)}
                      nodeTypes={nodeTypes}
                      fitView
                      className="!bg-transparent"
                      defaultEdgeOptions={{
                        type: "smoothstep",
                        style: { strokeWidth: 1.5, stroke: "oklch(0.62 0.02 265 / 0.42)" },
                        markerEnd: {
                          type: MarkerType.ArrowClosed,
                          width: 12,
                          height: 12,
                          color: "oklch(0.62 0.02 265 / 0.5)",
                        },
                      }}
                    >
                      <Background variant={BackgroundVariant.Dots} gap={22} size={1} color="oklch(0.55 0.025 270 / 0.3)" />
                      <Controls className="!rounded-lg !border !border-border !bg-card !shadow-none backdrop-blur-sm [&>button]:!rounded-md [&>button]:!border-border [&>button]:!bg-transparent [&>button:hover]:!bg-muted [&>button]:!text-foreground" />
                      <MiniMap
                        nodeStrokeWidth={2}
                        className="!rounded-lg !border !border-border !bg-card !shadow-none backdrop-blur-sm"
                      />
                    </ReactFlow>
                  </div>
                </div>

                {/* Right panel */}
                <div className="border-l flex flex-col overflow-hidden h-full relative">
          {/* Drag handle */}
          <div
            className="absolute left-0 top-0 h-full w-1 cursor-col-resize hover:bg-primary/40 active:bg-primary/60 transition-colors z-10 group"
            onMouseDown={handleRightPanelDragStart}
          >
            <div className="absolute left-0 top-1/2 -translate-y-1/2 h-8 w-1 rounded-full bg-border group-hover:bg-primary/60 transition-colors" />
          </div>
          {/* Tabs */}
          <div className="flex border-b shrink-0">
            {(["properties", "ai"] as const).map((tab) => (
              <button
                key={tab}
                className={`flex-1 py-2 text-xs font-medium capitalize transition-colors ${
                  rightTab === tab ? "border-b-2 border-primary text-foreground" : "text-muted-foreground hover:text-foreground"
                }`}
                onClick={() => setRightTab(tab)}
              >
                {tab === "ai" ? "✦ AI" : tab}
              </button>
            ))}
          </div>

          {/* AI Tab — custom layout (not inside ScrollArea) */}
          {rightTab === "ai" && (
            <div className="flex flex-col flex-1 min-h-0">
              {/* Message history */}
              <div className="flex-1 overflow-y-auto p-3 space-y-3 min-h-0">
                {aiHistory.length === 0 && (
                  <div className="text-center py-8 space-y-2">
                    <div className="text-2xl">✦</div>
                    <p className="text-xs font-medium text-foreground">AI Workflow Editor</p>
                    <p className="text-[10px] text-muted-foreground px-4">
                      Describe what you want to change and the AI will update the workflow graph for you.
                    </p>
                    <div className="text-left mt-4 space-y-1.5 px-2">
                      {[
                        "Add an API call node after Start that fetches weather data",
                        "Add a condition node that checks if the status code is 200",
                        "Rename the first agent call node to 'Summarizer'",
                        "Add a parallel branch: one for Slack notification, one for email",
                      ].map((eg) => (
                        <button
                          key={eg}
                          className="block w-full text-left rounded-md border border-border/50 px-2.5 py-1.5 text-[10px] text-muted-foreground hover:border-primary/40 hover:text-foreground hover:bg-accent/30 transition-colors"
                          onClick={() => setAiInstruction(eg)}
                        >
                          {eg}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
                {aiHistory.map((msg, i) => (
                  <div key={i} className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}>
                    <div
                      className={`max-w-[85%] rounded-lg px-3 py-2 text-xs ${
                        msg.role === "user"
                          ? "bg-primary text-primary-foreground"
                          : msg.text.startsWith("Error:")
                            ? "bg-destructive/10 text-destructive border border-destructive/20"
                            : "bg-muted text-foreground"
                      }`}
                    >
                      {msg.text}
                    </div>
                  </div>
                ))}
                {aiEditing && (
                  <div className="flex justify-start">
                    <div className="bg-muted rounded-lg px-3 py-2 text-xs text-muted-foreground flex items-center gap-1.5">
                      <span className="animate-pulse">✦</span> Editing workflow...
                    </div>
                  </div>
                )}
                <div ref={aiHistoryEndRef} />
              </div>

              {/* Input area */}
              <div className="border-t p-2 space-y-2 shrink-0">
                {!selectedWorkflowId && (
                  <p className="text-[10px] text-muted-foreground text-center">Save the workflow first to use AI editing.</p>
                )}
                <textarea
                  className="w-full rounded-md border border-input bg-background px-2.5 py-2 text-xs placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring resize-none disabled:opacity-50"
                  rows={3}
                  placeholder="Describe a change... e.g. 'Add an HTTP node after Start that calls the GitHub API'"
                  value={aiInstruction}
                  disabled={aiEditing || !selectedWorkflowId}
                  onChange={(e) => setAiInstruction(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      void handleAiEdit();
                    }
                  }}
                />
                <Button
                  size="sm"
                  className="w-full"
                  disabled={aiEditing || !aiInstruction.trim() || !selectedWorkflowId}
                  onClick={() => void handleAiEdit()}
                >
                  {aiEditing ? "Editing..." : "Apply with AI"}
                </Button>
              </div>
            </div>
          )}

          <ScrollArea className={`flex-1 min-h-0 ${rightTab === "ai" ? "hidden" : ""}`}>
            <div className="p-4">
              {/* Properties Tab */}
              {rightTab === "properties" && (
                <>
                  {!selectedNode && (
                    <p className="text-xs text-muted-foreground">Click a node to edit its properties.</p>
                  )}

                  {selectedNode && (
                    <div className="space-y-4">
                      <div className="text-xs text-muted-foreground">
                        Type: <span className="font-mono text-foreground">{selectedNode.type}</span>
                      </div>

                      {selectedNode.type !== "start" && selectedNode.type !== "end" && (
                        <label className="flex cursor-pointer items-start gap-2.5 rounded-md border border-border bg-muted/20 px-3 py-2.5">
                          <Checkbox
                            checked={Boolean(nodeData?.isOutput)}
                            onCheckedChange={(v) => updateNodeData("isOutput", v === true)}
                            className="mt-0.5"
                          />
                          <span className="space-y-0.5">
                            <span className="flex items-center gap-1.5 text-xs font-medium text-foreground">
                              <Star className="h-3 w-3 text-amber-500" />
                              Mark as output
                            </span>
                            <span className="block text-[10px] leading-snug text-muted-foreground">
                              This node&apos;s result is shown at the top of each run&apos;s results.
                            </span>
                          </span>
                        </label>
                      )}

                      {selectedNode.type === "start" && (
                        <div className="space-y-4">
                          {/* Trigger mode toggle */}
                          <div className="space-y-1.5">
                            <Label className="text-xs">When should this run?</Label>
                            <div className="grid grid-cols-2 gap-1.5">
                              <button
                                className={`rounded-md border px-3 py-2 text-xs font-medium transition-colors ${
                                  triggerType === "manual"
                                    ? "border-primary bg-primary text-primary-foreground"
                                    : "border-border bg-background text-muted-foreground hover:text-foreground"
                                }`}
                                onClick={() => { setTriggerType("manual"); setCronExpression(""); }}
                              >
                                ▶ Manually
                              </button>
                              <button
                                className={`rounded-md border px-3 py-2 text-xs font-medium transition-colors ${
                                  triggerType === "cron"
                                    ? "border-primary bg-primary text-primary-foreground"
                                    : "border-border bg-background text-muted-foreground hover:text-foreground"
                                }`}
                                onClick={() => {
                                  setTriggerType("cron");
                                  setCronExpression(presetToCron(schedulePreset, scheduleHour, scheduleInterval, scheduleSelectedDays));
                                }}
                              >
                                🕐 On a Schedule
                              </button>
                            </div>
                            {triggerType === "manual" && (
                              <p className="text-[10px] text-muted-foreground">
                                Click the Run button to trigger this workflow whenever you want.
                              </p>
                            )}
                          </div>

                          {/* Schedule builder */}
                          {triggerType === "cron" && (
                            <div className="space-y-3 rounded-md border bg-muted/30 p-3">
                              <div className="space-y-1.5">
                                <Label className="text-xs">How often?</Label>
                                <select
                                  className="w-full rounded-md border bg-background px-3 py-2 text-sm"
                                  value={schedulePreset}
                                  onChange={(e) => {
                                    const p = e.target.value as SchedulePreset;
                                    setSchedulePreset(p);
                                    if (p !== "custom") {
                                      setCronExpression(presetToCron(p, scheduleHour, scheduleInterval, scheduleSelectedDays));
                                    }
                                  }}
                                >
                                  <option value="every_n_min">Every X minutes</option>
                                  <option value="every_n_hours">Every X hours</option>
                                  <option value="every_day">Every day at a specific time</option>
                                  <option value="every_weekday">Every weekday (Mon–Fri)</option>
                                  <option value="specific_days">Specific days of the week</option>
                                  <option value="custom">Custom (advanced)</option>
                                </select>
                              </div>

                              {/* Interval picker for minutes */}
                              {schedulePreset === "every_n_min" && (
                                <div className="space-y-1.5">
                                  <Label className="text-xs">Every how many minutes?</Label>
                                  <div className="flex items-center gap-2">
                                    <Input
                                      type="number"
                                      min={1}
                                      max={59}
                                      className="w-24 text-sm"
                                      value={scheduleInterval}
                                      onChange={(e) => {
                                        const v = Math.max(1, Math.min(59, parseInt(e.target.value) || 1));
                                        setScheduleInterval(v);
                                        setCronExpression(presetToCron(schedulePreset, scheduleHour, v, scheduleSelectedDays));
                                      }}
                                    />
                                    <span className="text-xs text-muted-foreground">minutes (1–59)</span>
                                  </div>
                                </div>
                              )}

                              {/* Interval picker for hours */}
                              {schedulePreset === "every_n_hours" && (
                                <div className="space-y-1.5">
                                  <Label className="text-xs">Every how many hours?</Label>
                                  <div className="flex items-center gap-2">
                                    <Input
                                      type="number"
                                      min={1}
                                      max={23}
                                      className="w-24 text-sm"
                                      value={scheduleInterval}
                                      onChange={(e) => {
                                        const v = Math.max(1, Math.min(23, parseInt(e.target.value) || 1));
                                        setScheduleInterval(v);
                                        setCronExpression(presetToCron(schedulePreset, scheduleHour, v, scheduleSelectedDays));
                                      }}
                                    />
                                    <span className="text-xs text-muted-foreground">hours (1–23)</span>
                                  </div>
                                </div>
                              )}

                              {/* Day checkboxes for specific_days */}
                              {schedulePreset === "specific_days" && (
                                <div className="space-y-1.5">
                                  <Label className="text-xs">Which days?</Label>
                                  <div className="flex flex-wrap gap-1.5">
                                    {[
                                      { label: "Mon", value: 1 },
                                      { label: "Tue", value: 2 },
                                      { label: "Wed", value: 3 },
                                      { label: "Thu", value: 4 },
                                      { label: "Fri", value: 5 },
                                      { label: "Sat", value: 6 },
                                      { label: "Sun", value: 0 },
                                    ].map(({ label, value }) => {
                                      const selected = scheduleSelectedDays.includes(value);
                                      return (
                                        <button
                                          key={value}
                                          className={`rounded border px-2 py-1 text-[11px] font-medium transition-colors ${
                                            selected
                                              ? "border-primary bg-primary text-primary-foreground"
                                              : "border-border bg-background text-muted-foreground hover:text-foreground"
                                          }`}
                                          onClick={() => {
                                            const next = selected
                                              ? scheduleSelectedDays.filter((d) => d !== value)
                                              : [...scheduleSelectedDays, value];
                                            setScheduleSelectedDays(next);
                                            setCronExpression(presetToCron(schedulePreset, scheduleHour, scheduleInterval, next));
                                          }}
                                        >
                                          {label}
                                        </button>
                                      );
                                    })}
                                  </div>
                                </div>
                              )}

                              {/* Time picker — for day/weekday/specific_days */}
                              {(schedulePreset === "every_day" || schedulePreset === "every_weekday" || schedulePreset === "specific_days") && (
                                <div className="space-y-1.5">
                                  <Label className="text-xs">At what time?</Label>
                                  <select
                                    className="w-full rounded-md border bg-background px-3 py-2 text-sm"
                                    value={scheduleHour}
                                    onChange={(e) => {
                                      const h = parseInt(e.target.value);
                                      setScheduleHour(h);
                                      setCronExpression(presetToCron(schedulePreset, h, scheduleInterval, scheduleSelectedDays));
                                    }}
                                  >
                                    {Array.from({ length: 24 }, (_, i) => {
                                      const h = i % 12 || 12;
                                      const ampm = i < 12 ? "AM" : "PM";
                                      return <option key={i} value={i}>{`${h}:00 ${ampm}`}</option>;
                                    })}
                                  </select>
                                </div>
                              )}

                              {/* Custom cron expression input */}
                              {schedulePreset === "custom" && (
                                <div className="space-y-2">
                                  <Label className="text-xs">Cron expression</Label>
                                  <Input
                                    className="font-mono text-sm"
                                    placeholder="0 */8 * * *"
                                    value={cronExpression}
                                    onChange={(e) => setCronExpression(e.target.value)}
                                  />
                                  <div className="rounded-md border bg-background p-2 space-y-1">
                                    <p className="text-[10px] font-medium text-muted-foreground">Format: <code>minute  hour  day-of-month  month  day-of-week</code></p>
                                    <div className="text-[10px] text-muted-foreground space-y-0.5">
                                      <p><code className="text-foreground">*/5 * * * *</code> — every 5 minutes</p>
                                      <p><code className="text-foreground">0 */8 * * *</code> — every 8 hours</p>
                                      <p><code className="text-foreground">0 9 * * *</code> — every day at 9:00 AM</p>
                                      <p><code className="text-foreground">0 9 * * 1-5</code> — weekdays at 9:00 AM</p>
                                      <p><code className="text-foreground">0 9 * * 1,3,5</code> — Mon, Wed, Fri at 9:00 AM</p>
                                      <p><code className="text-foreground">0 9 1 * *</code> — 1st of each month at 9:00 AM</p>
                                    </div>
                                  </div>
                                  {cronExpression && (
                                    <div className="flex items-center gap-1.5 rounded-md bg-primary/10 px-3 py-2">
                                      <span className="text-[11px] font-medium text-primary">
                                        ✓ {describeCron(cronExpression)}
                                      </span>
                                    </div>
                                  )}
                                </div>
                              )}

                              {/* Human-readable summary for non-custom presets */}
                              {schedulePreset !== "custom" && (
                                <div className="rounded-md bg-primary/10 px-3 py-2 space-y-0.5">
                                  <span className="text-[11px] font-medium text-primary block">
                                    ✓ {scheduleLabel(schedulePreset, scheduleHour, scheduleInterval, scheduleSelectedDays, cronExpression)}
                                  </span>
                                  <span className="text-[10px] text-primary/70 block">
                                    Timezone: {Intl.DateTimeFormat().resolvedOptions().timeZone}
                                  </span>
                                </div>
                              )}
                              {schedulePreset === "custom" && cronExpression && (
                                <p className="text-[10px] text-muted-foreground">
                                  Timezone: {Intl.DateTimeFormat().resolvedOptions().timeZone}
                                </p>
                              )}
                            </div>
                          )}

                          <div className="space-y-1.5">
                            <Label className="text-xs">Input Variables</Label>
                            <p className="text-[10px] text-muted-foreground">
                              Define variables that can be referenced as <code>{"{{variableName}}"}</code> in prompts and tool args.
                            </p>
                            <KeyValueEditor
                              value={normalizeVariables((nodeData?.variables as Record<string, unknown>) ?? {})}
                              onChange={(kv) => updateNodeData("variables", kv)}
                            />
                          </div>
                        </div>
                      )}

                      {selectedNode.type === "end" && (
                        <p className="text-xs text-muted-foreground">No configurable properties.</p>
                      )}

                      {selectedNode.type === "agent_call" && (
                        <>
                          <div className="space-y-1.5">
                            <Label className="text-xs">Agent</Label>
                            <select
                              className="w-full rounded-md border bg-background px-3 py-2 text-sm"
                              value={(nodeData?.agentId as string) ?? ""}
                              onChange={(e) => {
                                updateNodeData("agentId", e.target.value);
                                const agent = agents.find((a) => a.id === e.target.value);
                                if (agent) updateNodeData("label", agent.name);
                              }}
                            >
                              <option value="">Select agent...</option>
                              {agents.map((a) => (
                                <option key={a.id} value={a.id}>{a.name} ({a.kind})</option>
                              ))}
                            </select>
                          </div>
                          <div className="space-y-1.5">
                            <div className="flex items-center gap-1">
                              <Label className="text-xs">Prompt</Label>
                              {upstreamNodes.length > 0 && (
                                <select
                                  className="ml-1 h-5 rounded border bg-background px-1 text-[10px] text-muted-foreground"
                                  defaultValue=""
                                  onChange={(e) => {
                                    if (e.target.value) {
                                      const cur = (nodeData?.prompt as string) ?? "";
                                      updateNodeData("prompt", cur + `{{${e.target.value}}}`);
                                      e.target.value = "";
                                    }
                                  }}
                                >
                                  <option value="">+ ref</option>
                                  {upstreamNodes.map((n) => (
                                    <optgroup key={n.id} label={n.label}>
                                      {n.refs.map((r) => (
                                        <option key={r.path} value={r.path}>{r.label}</option>
                                      ))}
                                    </optgroup>
                                  ))}
                                </select>
                              )}
                            </div>
                            <Textarea
                              className="text-sm"
                              rows={5}
                              placeholder="Instruction for the agent. Use {{nodeId.output}} to reference previous outputs."
                              value={(nodeData?.prompt as string) ?? ""}
                              onChange={(e) => updateNodeData("prompt", e.target.value)}
                            />
                            <p className="text-[10px] text-muted-foreground">
                              Use <code>{"{{nodeId.output}}"}</code> or <code>{"{{variableName}}"}</code> for dynamic values.
                            </p>
                          </div>
                        </>
                      )}

                      {selectedNode.type === "tool_call" && (
                        <>
                          <div className="space-y-1.5">
                            <Label className="text-xs">Tool</Label>
                            <select
                              className="w-full rounded-md border bg-background px-3 py-2 text-sm"
                              value={(nodeData?.toolName as string) ?? ""}
                              onChange={(e) => {
                                updateNodeData("toolName", e.target.value);
                                const tool = tools.find((t) => t.name === e.target.value);
                                updateNodeData("label", tool?.name || e.target.value || "Tool Call");
                                // Reset args when tool changes
                                updateNodeData("args", {});
                                setToolArgsRaw(false);
                              }}
                            >
                              <option value="">Select tool...</option>
                              {tools.map((t) => (
                                <option key={t.name} value={t.name}>{t.name}</option>
                              ))}
                            </select>
                            {selectedTool && (
                              <p className="text-[10px] text-muted-foreground">{selectedTool.description}</p>
                            )}
                          </div>

                          {selectedTool && (
                            <div className="space-y-2">
                              <div className="flex items-center justify-between">
                                <Label className="text-xs">Arguments</Label>
                                <button
                                  className="text-[10px] text-muted-foreground hover:text-foreground underline"
                                  onClick={() => setToolArgsRaw((r) => !r)}
                                >
                                  {toolArgsRaw ? "Structured form" : "Raw JSON"}
                                </button>
                              </div>

                              {toolArgsRaw ? (
                                <Textarea
                                  className="font-mono text-xs"
                                  rows={6}
                                  value={JSON.stringify((nodeData?.args as Record<string, unknown>) ?? {}, null, 2)}
                                  onChange={(e) => {
                                    try {
                                      updateNodeData("args", JSON.parse(e.target.value));
                                    } catch {
                                      // allow invalid while typing
                                    }
                                  }}
                                  placeholder="{}"
                                />
                              ) : (
                                <SchemaForm
                                  schema={selectedTool.parameters_schema}
                                  value={(nodeData?.args as Record<string, unknown>) ?? {}}
                                  onChange={(val) => updateNodeData("args", val)}
                                  upstreamNodes={upstreamNodes}
                                />
                              )}
                            </div>
                          )}

                          {!selectedTool && (
                            <div className="space-y-1.5">
                              <Label className="text-xs">Arguments (JSON)</Label>
                              <Textarea
                                className="font-mono text-xs"
                                rows={4}
                                placeholder='{"key": "value"}'
                                value={JSON.stringify((nodeData?.args as Record<string, unknown>) ?? {}, null, 2)}
                                onChange={(e) => {
                                  try { updateNodeData("args", JSON.parse(e.target.value)); } catch {}
                                }}
                              />
                            </div>
                          )}
                        </>
                      )}

                      {selectedNode.type === "condition" && (
                        <>
                          <div className="space-y-1.5">
                            <div className="flex items-center gap-1">
                              <Label className="text-xs">Condition Expression</Label>
                              {upstreamNodes.length > 0 && (
                                <select
                                  className="ml-1 h-5 rounded border bg-background px-1 text-[10px] text-muted-foreground"
                                  defaultValue=""
                                  onChange={(e) => {
                                    if (e.target.value) {
                                      const cur = (nodeData?.condition as string) ?? "";
                                      updateNodeData("condition", cur + `{{${e.target.value}}}`);
                                      e.target.value = "";
                                    }
                                  }}
                                >
                                  <option value="">+ ref</option>
                                  {upstreamNodes.map((n) => (
                                    <optgroup key={n.id} label={n.label}>
                                      {n.refs.map((r) => (
                                        <option key={r.path} value={r.path}>{r.label}</option>
                                      ))}
                                    </optgroup>
                                  ))}
                                </select>
                              )}
                            </div>
                            <Textarea
                              className="text-sm font-mono"
                              rows={3}
                              placeholder={`e.g. {{api1.status_code}} == 200`}
                              value={(nodeData?.condition as string) ?? ""}
                              onChange={(e) => {
                                updateNodeData("condition", e.target.value);
                                updateNodeData("label", e.target.value || "Condition");
                              }}
                            />
                            <p className="text-[10px] text-muted-foreground">
                              Supports: <code>==</code>, <code>!=</code>, <code>contains</code>, <code>&gt;</code>, <code>&lt;</code>.
                              References are rendered before evaluation.
                              <br />Green handle (left) = True, Red handle (right) = False.
                            </p>
                          </div>
                        </>
                      )}

                      {selectedNode.type === "api_call" && (
                        <ApiCallPanel
                          nodeData={nodeData}
                          updateNodeData={updateNodeData}
                          upstreamNodes={upstreamNodes}
                          nodeId={selectedNode.id}
                        />
                      )}

                      {selectedNode.type !== "start" && selectedNode.type !== "end" && (
                        <Button
                          size="sm"
                          variant="destructive"
                          onClick={() => {
                            setNodes((nds) => nds.filter((n) => n.id !== selectedNodeId));
                            setEdges((eds) =>
                              eds.filter((e) => e.source !== selectedNodeId && e.target !== selectedNodeId),
                            );
                            setSelectedNodeId(null);
                          }}
                        >
                          Delete Node
                        </Button>
                      )}
                    </div>
                  )}
                </>
              )}

                </div>
              </ScrollArea>
              </div>
            </div>
            ) : (
            /* ═══════════════════════════════════════════════════════════════ */
            /*  RUNS VIEW                                                     */
            /* ═══════════════════════════════════════════════════════════════ */
            <div className="flex overflow-hidden h-full">
          {/* Run list sidebar */}
          <div className="w-[260px] shrink-0 border-r flex flex-col">
            <div className="p-3 border-b flex items-center justify-between">
              <span className="text-sm font-semibold">Runs</span>
              <span className="text-xs text-muted-foreground">{runHistory.length}</span>
            </div>
            <ScrollArea className="min-h-0 flex-1">
              <div className="p-2 space-y-1">
                {/* Live run entry */}
                {running && lastRun && (
                  <button
                    className={`w-full text-left rounded-md px-3 py-2.5 text-sm transition-colors ${
                      selectedRunId === lastRun.id ? "bg-accent text-accent-foreground" : "hover:bg-muted"
                    }`}
                    onClick={() => setSelectedRunId(lastRun.id)}
                  >
                    <div className="flex items-center gap-2">
                      <span className="inline-block h-2 w-2 rounded-full bg-blue-400 animate-pulse" />
                      <span className="font-medium text-blue-400 text-xs">Running</span>
                    </div>
                    <div className="text-[10px] text-muted-foreground mt-0.5">
                      {new Date(lastRun.startedAt).toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit" })}
                    </div>
                  </button>
                )}
                {runHistory.map((run) => {
                  const totalCost =
                    typeof run.totalCostDollars === "number" && Number.isFinite(run.totalCostDollars)
                      ? run.totalCostDollars
                      : null;
                  const statusColor =
                    run.status === "completed"
                      ? "bg-green-500"
                      : run.status === "failed"
                        ? "bg-red-500"
                        : run.status === "running"
                          ? "bg-blue-400 animate-pulse"
                          : "bg-yellow-500";
                  const statusText =
                    run.status === "completed"
                      ? "Complete"
                      : run.status === "failed"
                        ? "Failed"
                        : run.status === "running"
                          ? "Running"
                          : "Partial";
                  return (
                    <button
                      key={run.id}
                      className={`w-full text-left rounded-md px-3 py-2.5 text-sm transition-colors ${
                        selectedRunId === run.id ? "bg-accent text-accent-foreground" : "hover:bg-muted"
                      }`}
                      onClick={() => setSelectedRunId(run.id)}
                    >
                      <div className="flex items-center gap-2">
                        <span className={`inline-block h-2 w-2 shrink-0 rounded-full ${statusColor}`} />
                        <span className="font-medium truncate">{statusText}</span>
                        {run.isTrial && (
                          <Badge variant="outline" className="text-[9px] px-1 py-0 border-blue-500/40 text-blue-400">
                            Trial
                          </Badge>
                        )}
                        {totalCost !== null && (
                          <span className="ml-2 text-[10px] bg-orange-500/20 text-orange-400 px-1.5 py-0.5 rounded">
                            ${totalCost.toFixed(4)}
                          </span>
                        )}
                        <span className="ml-auto text-[10px] text-muted-foreground shrink-0">
                          {formatDuration(run.startedAt, run.finishedAt)}
                        </span>
                      </div>
                      <div className="text-[10px] text-muted-foreground mt-0.5">
                        {new Date(run.startedAt).toLocaleDateString("en-US", { month: "short", day: "numeric" })},{" "}
                        {new Date(run.startedAt).toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit" })}
                      </div>
                    </button>
                  );
                })}
                {runHistory.length === 0 && !running && (
                  <p className="text-xs text-muted-foreground px-3 py-8 text-center">
                    No runs yet. Click Run to execute.
                  </p>
                )}
              </div>
            </ScrollArea>
          </div>

          {/* Run timeline main area */}
          <div className="flex-1 overflow-hidden flex flex-col">
            {/* Self-improvement status banner */}
            {selfImprovingState && (() => {
              const { phase } = selfImprovingState;
              const isSpinning = phase === "detecting" || phase === "classifying" || phase === "fixing";
              const spinnerLabel =
                phase === "fixing"
                  ? "We caught the issue and are fixing it..."
                  : "Self-improving agent is running...";
              return (
                <div className={`shrink-0 mx-4 mt-3 rounded-lg border px-4 py-3 text-sm flex gap-3 items-start ${
                  phase === "fixed"
                    ? "border-green-500/40 bg-green-500/5 text-green-300"
                    : phase === "user_action_required"
                      ? "border-yellow-500/40 bg-yellow-500/5 text-yellow-300"
                      : phase === "error"
                        ? "border-red-500/40 bg-red-500/5 text-red-300"
                        : "border-blue-500/40 bg-blue-500/5 text-blue-300"
                }`}>
                  {isSpinning && (
                    <svg className="size-4 mt-0.5 animate-spin shrink-0" viewBox="0 0 24 24" fill="none">
                      <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                      <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v8H4z" />
                    </svg>
                  )}
                  {phase === "fixed" && (
                    <svg className="size-4 mt-0.5 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                      <circle cx="12" cy="12" r="10" /><path d="m9 12 2 2 4-4" />
                    </svg>
                  )}
                  {phase === "user_action_required" && (
                    <svg className="size-4 mt-0.5 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                      <path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z" />
                      <line x1="12" y1="9" x2="12" y2="13" /><line x1="12" y1="17" x2="12.01" y2="17" />
                    </svg>
                  )}
                  {phase === "error" && (
                    <svg className="size-4 mt-0.5 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                      <circle cx="12" cy="12" r="10" /><line x1="15" y1="9" x2="9" y2="15" /><line x1="9" y1="9" x2="15" y2="15" />
                    </svg>
                  )}
                  <div className="flex-1 min-w-0">
                    {isSpinning && <p className="font-medium">{spinnerLabel}</p>}
                    {phase === "fixed" && (
                      <>
                        <p className="font-medium">Fixed! Workflow has been updated.</p>
                        <p className="mt-1 text-xs text-green-400/80">{selfImprovingState.explanation}</p>
                      </>
                    )}
                    {phase === "user_action_required" && (
                      <>
                        <p className="font-medium">Action required</p>
                        <p className="mt-1 text-xs text-yellow-400/80">{selfImprovingState.explanation}</p>
                        {selfImprovingState.requiredAction && (
                          <div className="mt-2 rounded border border-yellow-500/30 bg-yellow-500/5 px-3 py-2 text-xs text-yellow-200/90 whitespace-pre-wrap">
                            {selfImprovingState.requiredAction}
                          </div>
                        )}
                      </>
                    )}
                    {phase === "error" && (
                      <p className="font-medium">Self-improvement failed: {selfImprovingState.message}</p>
                    )}
                  </div>
                  {(phase === "fixed" || phase === "user_action_required" || phase === "error") && (
                    <button
                      className="shrink-0 text-xs opacity-60 hover:opacity-100 transition-opacity"
                      onClick={() => setSelfImprovingState(null)}
                      aria-label="Dismiss"
                    >
                      ✕
                    </button>
                  )}
                </div>
              );
            })()}

            {selectedRun || (running && lastRun) ? (() => {
              const fallbackFromHistory =
                !selectedRun && lastRun
                  ? (runHistory.find((r) => r.id === lastRun.id) ?? null)
                  : null;

               const displayRun = selectedRun ?? fallbackFromHistory ?? lastRun!;
               const isLive = running && displayRun.id === lastRun?.id;
               const outputEntries = Object.entries(displayRun.output ?? {});
               const totalSteps = outputEntries.length;
               const completedSteps = outputEntries.filter(([, o]) => o.status === "completed").length;

               const totalCost =
                 typeof displayRun.totalCostDollars === "number" && Number.isFinite(displayRun.totalCostDollars)
                   ? displayRun.totalCostDollars
                   : null;
               const llmCost =
                 typeof displayRun.llmCostDollars === "number" && Number.isFinite(displayRun.llmCostDollars)
                   ? displayRun.llmCostDollars
                   : null;
               const xApiCost =
                 typeof displayRun.xApiCostDollars === "number" && Number.isFinite(displayRun.xApiCostDollars)
                   ? displayRun.xApiCostDollars
                   : null;
               const hasAnyCost = totalCost !== null || llmCost !== null || xApiCost !== null;
              const statusColor =
                displayRun.status === "completed"
                  ? "border-green-500/40 bg-green-500/5"
                  : displayRun.status === "failed"
                    ? "border-red-500/40 bg-red-500/5"
                    : isLive
                      ? "border-blue-500/40 bg-blue-500/5"
                      : "border-yellow-500/40 bg-yellow-500/5";
              const statusBadgeColor =
                displayRun.status === "completed"
                  ? "bg-green-500/15 text-green-400 border-green-500/30"
                  : displayRun.status === "failed"
                    ? "bg-red-500/15 text-red-400 border-red-500/30"
                    : isLive
                      ? "bg-blue-500/15 text-blue-400 border-blue-500/30"
                      : "bg-yellow-500/15 text-yellow-400 border-yellow-500/30";
              const statusLabel =
                displayRun.status === "completed"
                  ? "Complete"
                  : displayRun.status === "failed"
                    ? "Failed"
                    : isLive
                      ? "Running"
                      : "Partial";

              return (
                <>
                  {/* Run header */}
                  <div className={`mx-6 mt-4 rounded-lg border p-4 ${statusColor}`}>
                    <div className="flex items-center justify-between">
                      <div>
                        <h2 className="text-sm font-semibold">
                          Run for {formatRunTimestamp(displayRun.startedAt)}
                        </h2>
                      </div>
                      <div className="flex items-center gap-2">
                        {displayRun.isTrial && (
                          <Badge variant="outline" className="text-xs border-blue-500/40 text-blue-400">
                            Trial Run
                          </Badge>
                        )}
                        <Badge variant="outline" className={`text-xs ${statusBadgeColor}`}>
                          {statusLabel}
                        </Badge>
                      </div>
                    </div>
                    <div className="mt-3 flex items-center gap-4 text-xs text-muted-foreground">
                      <span className="flex items-center gap-1">
                        <svg className="size-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/></svg>
                        {totalSteps} steps
                      </span>
                      <span className="flex items-center gap-1">
                        <svg className="size-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/></svg>
                        {formatDuration(displayRun.startedAt, displayRun.finishedAt)}
                      </span>
                      <span className="flex items-center gap-1">
                        <svg className="size-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><circle cx="12" cy="12" r="10"/><path d="M12 8v4M12 16h.01"/></svg>
                        {hasAnyCost ? (
                          <span className="flex items-center gap-2">
                            {totalCost !== null && (
                              <span>
                                <span className="text-muted-foreground">Total </span>
                                <span className="text-foreground">${totalCost.toFixed(4)}</span>
                              </span>
                            )}
                            {llmCost !== null && llmCost > 0 && (
                              <span>
                                <span className="text-muted-foreground">LLM </span>
                                <span className="text-foreground">${llmCost.toFixed(4)}</span>
                              </span>
                            )}
                            {xApiCost !== null && xApiCost > 0 && (
                              <span>
                                <span className="text-muted-foreground">X API </span>
                                <span className="text-foreground">${xApiCost.toFixed(4)}</span>
                              </span>
                            )}
                          </span>
                        ) : null}
                      </span>
                      <div className="ml-auto flex items-center gap-2">
                        <Button
                          size="sm"
                          variant="outline"
                          className="h-7 text-xs gap-1"
                          onClick={() => {
                            setViewMode("editor");
                            void handleRun();
                          }}
                        >
                          <svg className="size-3" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M21.5 2v6h-6M2.5 22v-6h6M2 11.5a10 10 0 0 1 18.8-4.3M22 12.5a10 10 0 0 1-18.8 4.2"/></svg>
                          Replay run
                        </Button>
                      </div>
                    </div>
                    {hasAnyCost && (
                      <div className="border-t border-border/50 pt-3 mt-3">
                        <div className="text-xs font-medium text-muted-foreground mb-2">Costs</div>
                        <div className="flex gap-4 text-sm">
                          {llmCost !== null && llmCost > 0 && (
                            <div>
                              <span className="text-muted-foreground">LLM: </span>
                              <span className="text-foreground">${llmCost.toFixed(4)}</span>
                            </div>
                          )}
                          {xApiCost !== null && xApiCost > 0 && (
                            <div>
                              <span className="text-orange-400">X API: </span>
                              <span className="text-orange-400">${xApiCost.toFixed(4)}</span>
                            </div>
                          )}
                          {totalCost !== null && (
                            <div className="font-medium">
                              <span className="text-foreground">Total: </span>
                              <span className="text-foreground">${totalCost.toFixed(4)}</span>
                            </div>
                          )}
                        </div>
                      </div>
                    )}
                  </div>

                  {/* Marked output nodes — prominent, formatted result */}
                  <RunOutputSummary outputs={displayRun.output} nodes={nodes} />

                  {/* Cost estimate banner — shown after trial run */}
                  {showCostEstimate && displayRun.isTrial && (
                    <div className="mx-6 mt-3 rounded-lg border border-blue-500/30 bg-blue-500/10 px-4 py-3 text-sm">
                      <p className="text-blue-300">
                        Trial run complete — future runs will cost approximately{" "}
                        <strong>{estimatedCreditsPerRun} credit{estimatedCreditsPerRun !== 1 ? "s" : ""}</strong> each
                        ({estimatedCreditsPerRun} AI agent call{estimatedCreditsPerRun !== 1 ? "s" : ""}).
                      </p>
                      <button
                        onClick={() => setShowCostEstimate(false)}
                        className="mt-1 text-xs text-blue-400 underline hover:text-blue-300"
                      >
                        Got it
                      </button>
                    </div>
                  )}

                  {/* Timeline */}
                  <ScrollArea className="flex-1 min-h-0">
                    <div className="px-6 py-4">
                      {/* Start marker */}
                      <div className="flex items-center gap-3 mb-4">
                        <div className="flex items-center gap-2 rounded-full border border-border bg-muted/40 px-3 py-1.5 text-xs text-muted-foreground">
                          <svg className="size-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M13 2L3 14h9l-1 8 10-12h-9l1-8z"/></svg>
                          Run started on {formatRunTimestamp(displayRun.startedAt)}
                        </div>
                      </div>

                      {/* Steps */}
                      <div className="ml-4 border-l-2 border-border pl-6 space-y-0">
                        {outputEntries.map(([nodeId, nodeOut], index) => {
                          const n = nodes.find((nd) => nd.id === nodeId);
                          const label = n ? (n.data as Record<string, string>).label || nodeId : nodeId;
                          const nodeType = n?.type ?? "unknown";
                          const isRunningNode = isLive && currentRunningNodeId === nodeId;

                          const stepStatusIcon =
                            isRunningNode ? (
                              <div className="flex size-7 items-center justify-center rounded-full bg-blue-500/20 text-blue-400 ring-2 ring-blue-500/30 animate-pulse">
                                <svg className="size-3.5 animate-spin" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M21 12a9 9 0 1 1-6.219-8.56"/></svg>
                              </div>
                            ) : nodeOut.status === "completed" ? (
                              <div className="flex size-7 items-center justify-center rounded-full bg-green-500/20 text-green-400">
                                <svg className="size-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5"><path d="M20 6L9 17l-5-5"/></svg>
                              </div>
                            ) : nodeOut.status === "failed" ? (
                              <div className="flex size-7 items-center justify-center rounded-full bg-red-500/20 text-red-400">
                                <svg className="size-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5"><path d="M18 6L6 18M6 6l12 12"/></svg>
                              </div>
                            ) : (
                              <div className="flex size-7 items-center justify-center rounded-full bg-yellow-500/20 text-yellow-400">
                                <svg className="size-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M12 9v4M12 17h.01"/></svg>
                              </div>
                            );

                          const typeColor =
                            nodeType === "agent_call"
                              ? "text-blue-400"
                              : nodeType === "tool_call"
                                ? "text-purple-400"
                                : nodeType === "api_call"
                                  ? "text-orange-400"
                                  : nodeType === "condition"
                                    ? "text-yellow-400"
                                    : "text-muted-foreground";

                          const typeLabel =
                            nodeType === "agent_call"
                              ? "Agent"
                              : nodeType === "tool_call"
                                ? "Tool"
                                : nodeType === "api_call"
                                  ? "API Call"
                                  : nodeType === "condition"
                                    ? "Condition"
                                    : nodeType;

                          return (
                            <div key={nodeId} className="relative pb-4">
                              {/* Connector dot on the border-left */}
                              <div className="absolute -left-[31px] top-2.5 h-3 w-3 rounded-full border-2 border-border bg-background" />

                              <div className="rounded-lg border border-border bg-card p-3 hover:border-primary/30 transition-colors">
                                <div className="flex items-center gap-3">
                                  {stepStatusIcon}
                                  <div className="flex items-center gap-2 flex-1 min-w-0">
                                    <span className="text-xs font-mono text-muted-foreground w-5 shrink-0">{index + 1}</span>
                                    <span className={`text-xs font-medium ${typeColor}`}>{typeLabel}</span>
                                    <span className="text-sm font-medium truncate">{label}</span>
                                  </div>
                                  <button
                                    className="shrink-0 rounded-md border border-border px-2.5 py-1 text-[10px] font-medium text-muted-foreground hover:text-foreground hover:bg-accent transition-colors"
                                    onClick={() => setRunsModalNode({ nodeId, label, output: nodeOut, runId: displayRun.id })}
                                  >
                                    View output
                                  </button>
                                </div>
                                {nodeOut.status === "failed" && nodeOut.error && (
                                  <div className="mt-2 rounded bg-red-500/10 px-2 py-1 text-[10px] text-red-400 font-mono truncate">
                                    {nodeOut.error}
                                  </div>
                                )}
                              </div>

                            </div>
                          );
                        })}

                        {/* Pending steps during live run */}
                        {isLive && (() => {
                          const executedIds = new Set(outputEntries.map(([id]) => id));
                          const pendingNodes = nodes.filter(
                            (n) => !executedIds.has(n.id) && n.type !== "start" && n.type !== "end" && n.id !== currentRunningNodeId,
                          );
                          return pendingNodes.map((n) => (
                            <div key={n.id} className="relative pb-4 opacity-40">
                              <div className="absolute -left-[31px] top-2.5 h-3 w-3 rounded-full border-2 border-border bg-background" />
                              <div className="rounded-lg border border-dashed border-border bg-muted/20 p-3">
                                <div className="flex items-center gap-3">
                                  <div className="flex size-7 items-center justify-center rounded-full bg-muted text-muted-foreground">
                                    <svg className="size-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><circle cx="12" cy="12" r="10"/></svg>
                                  </div>
                                  <span className="text-sm text-muted-foreground">
                                    {(n.data as Record<string, string>).label || n.id}
                                  </span>
                                </div>
                              </div>
                            </div>
                          ));
                        })()}
                      </div>

                      {/* End marker */}
                      {!isLive && displayRun.finishedAt && (
                        <div className="flex items-center gap-3 mt-4">
                          <div className={`flex items-center gap-2 rounded-full border px-3 py-1.5 text-xs ${
                            displayRun.status === "completed"
                              ? "border-green-500/30 text-green-400"
                              : displayRun.status === "failed"
                                ? "border-red-500/30 text-red-400"
                                : "border-yellow-500/30 text-yellow-400"
                          }`}>
                            <svg className="size-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M20 6L9 17l-5-5"/></svg>
                            Run {displayRun.status === "completed" ? "completed" : displayRun.status === "failed" ? "failed" : "finished"} on {formatRunTimestamp(displayRun.finishedAt)}
                          </div>
                        </div>
                      )}

                      {isLive && (
                        <div className="flex items-center gap-3 mt-4">
                          <div className="flex items-center gap-2 rounded-full border border-blue-500/30 bg-blue-500/5 px-3 py-1.5 text-xs text-blue-400">
                            <span className="inline-block h-2 w-2 rounded-full bg-blue-400 animate-ping" />
                            Running...
                          </div>
                        </div>
                      )}
                    </div>
                  </ScrollArea>
                </>
              );
            })() : (
              <div className="flex-1 flex items-center justify-center">
                <div className="text-center space-y-3">
                  <svg className="size-12 text-muted-foreground/30 mx-auto" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5"><rect x="2" y="3" width="20" height="14" rx="2"/><path d="M8 21h8"/><path d="M12 17v4"/></svg>
                  <p className="text-sm text-muted-foreground">
                    {selectedWorkflowId ? "Select a run from the sidebar or click Run to execute." : "Select a workflow first."}
                  </p>
                  {selectedWorkflowId && (
                    <Button
                      size="sm"
                      onClick={() => {
                        const vars = workflowVariables;
                        if (vars && Object.keys(vars).length) {
                          setRunVariables(vars);
                          setShowRunVariables(true);
                          setViewMode("editor");
                        } else {
                          void handleRun();
                        }
                      }}
                      disabled={running}
                    >
                      {running ? "Running..." : "Start run"}
                    </Button>
                  )}
                </div>
              </div>
            )}
          </div>
            </div>
            )}
          </div>
        </SheetContent>
      </Sheet>

      {/* Unsaved changes confirmation modal */}
      <Dialog open={showUnsavedModal} onOpenChange={(open) => { if (!open) setShowUnsavedModal(false); }}>
        <DialogContent className="max-w-sm">
          <DialogHeader>
            <DialogTitle>Unsaved changes</DialogTitle>
          </DialogHeader>
          <p className="text-sm text-muted-foreground">
            You have unsaved changes that will be lost if you close without saving.
          </p>
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="outline" size="sm" onClick={() => setShowUnsavedModal(false)}>
              Keep editing
            </Button>
            <Button
              variant="destructive"
              size="sm"
              onClick={() => { setShowUnsavedModal(false); setHasUnsavedChanges(false); setDrawerOpen(false); }}
            >
              Discard changes
            </Button>
          </div>
        </DialogContent>
      </Dialog>

      {/* Publish dialog */}
      <Dialog open={showPublishDialog} onOpenChange={(v) => { if (!v) setShowPublishDialog(false); }}>
        <DialogContent className="max-w-md w-full">
          <DialogHeader>
            <DialogTitle>{publishSuccess ? "Published!" : "Publish to Library"}</DialogTitle>
          </DialogHeader>
          {publishSuccess ? (
            <div className="space-y-4 pt-1">
              <p className="text-sm text-muted-foreground">
                Your workflow is now available in the Workflow Library. Other users can add it to their workspace — agents will be automatically mapped to their own agents.
              </p>
              <div className="flex justify-end">
                <Button size="sm" onClick={() => setShowPublishDialog(false)}>Close</Button>
              </div>
            </div>
          ) : (
            <div className="space-y-4 pt-1">
              <div className="space-y-1.5">
                <Label className="text-xs">Name</Label>
                <Input
                  className="text-sm"
                  value={publishForm.name}
                  onChange={(e) => setPublishForm((f) => ({ ...f, name: e.target.value }))}
                  placeholder="My Workflow"
                />
              </div>
              <div className="space-y-1.5">
                <Label className="text-xs">Description <span className="text-muted-foreground">(optional)</span></Label>
                <Textarea
                  className="text-sm resize-none"
                  rows={3}
                  value={publishForm.description}
                  onChange={(e) => setPublishForm((f) => ({ ...f, description: e.target.value }))}
                  placeholder="What does this workflow do?"
                />
              </div>
              <div className="space-y-1.5">
                <Label className="text-xs">Category</Label>
                <select
                  className="w-full rounded-md border bg-background px-3 py-2 text-sm"
                  value={publishForm.category}
                  onChange={(e) => setPublishForm((f) => ({ ...f, category: e.target.value }))}
                >
                  {["Automation", "Research", "Content", "Development", "Data", "Communication", "Custom"].map((c) => (
                    <option key={c} value={c}>{c}</option>
                  ))}
                </select>
              </div>
              <p className="text-[11px] text-muted-foreground">
                Variable values and agent IDs will be stripped. Each user who adds this workflow will have agents resolved to their own.
              </p>
              <div className="flex justify-end gap-2">
                <Button size="sm" variant="outline" onClick={() => setShowPublishDialog(false)}>Cancel</Button>
                <Button
                  size="sm"
                  disabled={publishing || !publishForm.name.trim()}
                  onClick={async () => {
                    if (!selectedWorkflowId) return;
                    setPublishing(true);
                    try {
                      await publishWorkflowAsTemplate(selectedWorkflowId, publishForm);
                      setPublishSuccess(true);
                    } catch (e) {
                      setError(e instanceof Error ? e.message : "Failed to publish");
                      setShowPublishDialog(false);
                    } finally {
                      setPublishing(false);
                    }
                  }}
                >
                  {publishing ? "Publishing..." : "Publish"}
                </Button>
              </div>
            </div>
          )}
        </DialogContent>
      </Dialog>

      {/* Runs view node detail modal */}
      {runsModalNode && (
        <NodeDetailModal
          nodeId={runsModalNode.nodeId}
          nodeLabel={runsModalNode.label}
          output={runsModalNode.output}
          open={true}
          onClose={() => setRunsModalNode(null)}
        />
      )}

      {/* Smart Build Panel */}
      <SmartBuildPanel
        open={showSmartBuilder}
        onClose={() => setShowSmartBuilder(false)}
        onWorkflowReady={(workflowId) => {
          void listWorkflows().then((wfs) => {
            setWorkflows(wfs);
            const wf = wfs.find((w) => w.id === workflowId);
            if (wf) {
              selectWorkflow(wf);
              setViewMode("editor");
              setDrawerOpen(true);
            }
          });
        }}
      />
    </div>
  );
}
