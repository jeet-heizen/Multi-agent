"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  ReactFlow,
  Background,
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

import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Badge } from "@/components/ui/badge";
import { useAuth } from "@/features/auth/hooks/auth-context";
import { listAgents } from "@/features/agents/api/agents-api";
import type { AgentPublic } from "@/features/agents/types/agents-types";
import {
  listWorkflows,
  createWorkflow,
  updateWorkflow,
  deleteWorkflow,
  runWorkflow,
  listWorkflowRuns,
  listTools,
  type WorkflowNode,
  type WorkflowPublic,
  type WorkflowRunPublic,
  type NodeOutput,
  type ToolPublic,
  type JsonSchema,
  type JsonSchemaProperty,
} from "@/features/workflows/api/workflow-api";

/* -------------------------------------------------------------------------- */
/*  Auto-layout helper                                                         */
/* -------------------------------------------------------------------------- */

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

  // Assign positions
  const NODE_WIDTH = 180;
  const NODE_HEIGHT = 80;
  const H_GAP = 60;
  const V_GAP = 80;
  const posMap: Record<string, { x: number; y: number }> = {};

  layers.forEach((layer, yi) => {
    const totalWidth = layer.length * NODE_WIDTH + (layer.length - 1) * H_GAP;
    const startX = -totalWidth / 2 + 400;
    layer.forEach((id, xi) => {
      posMap[id] = {
        x: startX + xi * (NODE_WIDTH + H_GAP),
        y: 80 + yi * (NODE_HEIGHT + V_GAP),
      };
    });
  });

  return nodes.map((n) => ({
    ...n,
    position: posMap[n.id] ?? n.position,
  }));
}

/* -------------------------------------------------------------------------- */
/*  Custom Node Components                                                     */
/* -------------------------------------------------------------------------- */

type NodeData = { label: string; executionStatus?: string };

function StatusRing({ status }: { status?: string }) {
  if (!status) return null;
  const cls =
    status === "completed"
      ? "bg-green-500"
      : status === "failed"
        ? "bg-red-500"
        : status === "evaluated"
          ? "bg-yellow-500"
          : "bg-blue-400 animate-pulse";
  return (
    <span className={`absolute -top-1.5 -right-1.5 h-3 w-3 rounded-full border border-background ${cls}`} />
  );
}

function StartNode({ data }: { data: NodeData }) {
  const executing = data.executionStatus === "running";
  return (
    <div
      className={`relative rounded-lg border-2 px-6 py-3 text-sm font-semibold ${
        data.executionStatus === "completed"
          ? "border-green-400 bg-green-500/20 shadow-green-500/30 shadow-md"
          : executing
            ? "border-green-300 bg-green-500/10 animate-pulse"
            : "border-green-500 bg-green-500/10"
      } text-green-400`}
    >
      <StatusRing status={data.executionStatus} />
      Start
      <Handle type="source" position={Position.Bottom} className="!bg-green-500!" />
    </div>
  );
}

function EndNode({ data }: { data: NodeData }) {
  return (
    <div
      className={`relative rounded-lg border-2 px-6 py-3 text-sm font-semibold ${
        data.executionStatus === "completed"
          ? "border-red-400 bg-red-500/20 shadow-red-500/30 shadow-md"
          : "border-red-500 bg-red-500/10"
      } text-red-400`}
    >
      <StatusRing status={data.executionStatus} />
      <Handle type="target" position={Position.Top} className="!bg-red-500!" />
      End
    </div>
  );
}

function AgentCallNode({ data }: { data: NodeData }) {
  const status = data.executionStatus;
  const borderCls =
    status === "completed"
      ? "border-green-400 shadow-green-500/20 shadow-md"
      : status === "failed"
        ? "border-red-400 shadow-red-500/20 shadow-md"
        : "border-blue-500";
  return (
    <div className={`relative min-w-[150px] rounded-lg border-2 bg-blue-500/10 px-4 py-3 text-sm ${borderCls}`}>
      <StatusRing status={status} />
      <Handle type="target" position={Position.Top} className="!bg-blue-500!" />
      <div className="font-semibold text-blue-400">Agent Call</div>
      <div className="mt-1 text-xs text-muted-foreground truncate max-w-[160px]">{data.label || "Select agent..."}</div>
      <Handle type="source" position={Position.Bottom} className="!bg-blue-500!" />
    </div>
  );
}

function ToolCallNode({ data }: { data: NodeData }) {
  const status = data.executionStatus;
  const borderCls =
    status === "completed"
      ? "border-green-400 shadow-green-500/20 shadow-md"
      : status === "failed"
        ? "border-red-400 shadow-red-500/20 shadow-md"
        : "border-purple-500";
  return (
    <div className={`relative min-w-[150px] rounded-lg border-2 bg-purple-500/10 px-4 py-3 text-sm ${borderCls}`}>
      <StatusRing status={status} />
      <Handle type="target" position={Position.Top} className="!bg-purple-500!" />
      <div className="font-semibold text-purple-400">Tool Call</div>
      <div className="mt-1 text-xs text-muted-foreground truncate max-w-[160px]">{data.label || "Select tool..."}</div>
      <Handle type="source" position={Position.Bottom} className="!bg-purple-500!" />
    </div>
  );
}

function ConditionNode({ data }: { data: NodeData }) {
  const status = data.executionStatus;
  const borderCls =
    status === "evaluated"
      ? "border-yellow-400 shadow-yellow-500/20 shadow-md"
      : status === "failed"
        ? "border-red-400"
        : "border-yellow-500";
  return (
    <div className={`relative min-w-[150px] rounded-lg border-2 bg-yellow-500/10 px-4 py-3 text-sm ${borderCls}`}>
      <StatusRing status={status} />
      <Handle type="target" position={Position.Top} className="!bg-yellow-500!" />
      <div className="font-semibold text-yellow-400">Condition</div>
      <div className="mt-1 text-xs text-muted-foreground truncate max-w-[160px]">{data.label || "Set condition..."}</div>
      <div className="mt-2 flex justify-between text-[10px]">
        <span className="text-green-400">True</span>
        <span className="text-red-400">False</span>
      </div>
      <Handle type="source" position={Position.Bottom} id="true" className="!bg-green-500! !left-[30%]!" />
      <Handle type="source" position={Position.Bottom} id="false" className="!bg-red-500! !left-[70%]!" />
    </div>
  );
}

const nodeTypes: NodeTypes = {
  start: StartNode,
  end: EndNode,
  agent_call: AgentCallNode,
  tool_call: ToolCallNode,
  condition: ConditionNode,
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

interface FieldProps {
  fieldKey: string;
  prop: JsonSchemaProperty;
  value: unknown;
  onChange: (val: unknown) => void;
  upstreamNodes: Array<{ id: string; label: string }>;
  isRequired: boolean;
}

function SchemaField({ fieldKey, prop, value, onChange, upstreamNodes, isRequired }: FieldProps) {
  const fieldType = inferFieldType(fieldKey, prop);
  const displayName = fieldKey.replace(/_/g, " ").replace(/([A-Z])/g, " $1").trim();

  const insertTemplate = (curVal: string, nodeId: string) => {
    return curVal + `{{${nodeId}.output}}`;
  };

  const UpstreamHelper = ({ currentVal, onInsert }: { currentVal: string; onInsert: (v: string) => void }) => {
    if (!upstreamNodes.length) return null;
    return (
      <select
        className="ml-1 h-5 rounded border bg-background px-1 text-[10px] text-muted-foreground"
        defaultValue=""
        onChange={(e) => {
          if (e.target.value) {
            onInsert(insertTemplate(currentVal, e.target.value));
            e.target.value = "";
          }
        }}
      >
        <option value="">+ ref</option>
        {upstreamNodes.map((n) => (
          <option key={n.id} value={n.id}>{n.label}</option>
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
  upstreamNodes: Array<{ id: string; label: string }>;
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
            upstreamNodes={upstreamNodes}
            isRequired={required.has(key)}
          />
        );
      })}
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/*  Run Output Panel                                                           */
/* -------------------------------------------------------------------------- */

function NodeOutputCard({
  nodeId,
  nodeLabel,
  output,
  onHighlight,
}: {
  nodeId: string;
  nodeLabel: string;
  output: NodeOutput;
  onHighlight: (id: string) => void;
}) {
  const [expanded, setExpanded] = React.useState(false);

  // Build a short one-line preview of the tool/agent output so users can
  // see the actual result without expanding every node.
  const raw = output.output ?? output;
  let previewText = "";
  if (typeof raw === "string") {
    previewText = raw;
  } else {
    try {
      previewText = JSON.stringify(raw);
    } catch {
      previewText = String(raw);
    }
  }
  if (previewText.length > 160) {
    previewText = `${previewText.slice(0, 157)}...`;
  }

  const statusColor =
    output.status === "completed"
      ? "bg-green-500/20 text-green-400 border-green-500/30"
      : output.status === "failed"
        ? "bg-red-500/20 text-red-400 border-red-500/30"
        : "bg-yellow-500/20 text-yellow-400 border-yellow-500/30";

  return (
    <div
      className={`rounded-lg border p-3 cursor-pointer ${statusColor} hover:opacity-80 transition-opacity`}
      onClick={() => { onHighlight(nodeId); setExpanded((e) => !e); }}
    >
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <span className="text-xs font-mono text-muted-foreground">{nodeId}</span>
          <span className="text-sm font-medium">{nodeLabel}</span>
        </div>
        <div className="flex items-center gap-2">
          <Badge variant="outline" className={`text-[10px] border ${statusColor}`}>
            {output.status}
          </Badge>
          <span className="text-[10px] text-muted-foreground">{expanded ? "▲" : "▼"}</span>
        </div>
      </div>

      {!expanded && previewText && output.status !== "failed" && (
        <div className="mt-1 text-[10px] font-mono text-muted-foreground whitespace-nowrap overflow-hidden text-ellipsis">
          {previewText}
        </div>
      )}

      {output.status === "failed" && output.error && (
        <div className="mt-2 text-xs text-red-400 font-mono bg-red-500/10 rounded px-2 py-1">
          {output.error}
        </div>
      )}

      {expanded && output.status !== "failed" && (
        <div className="mt-2 text-xs font-mono bg-black/20 rounded p-2 overflow-auto max-h-48">
          <pre className="whitespace-pre-wrap break-words">
            {JSON.stringify(output.output ?? { status: output.status, result: output.result }, null, 2)}
          </pre>
        </div>
      )}
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/*  Run History Item                                                           */
/* -------------------------------------------------------------------------- */

function RunHistoryItem({
  run,
  nodes,
  onHighlight,
}: {
  run: WorkflowRunPublic;
  nodes: Node[];
  onHighlight: (id: string) => void;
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
                onHighlight={onHighlight}
              />
            );
          })}
        </div>
      )}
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
  const { state, logout } = useAuth();

  const [agents, setAgents] = React.useState<AgentPublic[]>([]);
  const [tools, setTools] = React.useState<ToolPublic[]>([]);
  const [workflows, setWorkflows] = React.useState<WorkflowPublic[]>([]);
  const [selectedWorkflowId, setSelectedWorkflowId] = React.useState<string | null>(null);
  const [workflowName, setWorkflowName] = React.useState("New Workflow");
  const [triggerType, setTriggerType] = React.useState<"manual" | "cron">("manual");
  const [cronExpression, setCronExpression] = React.useState<string>("");
  const [nodes, setNodes, onNodesChange] = useNodesState(DEFAULT_NODES);
  const [edges, setEdges, onEdgesChange] = useEdgesState(DEFAULT_EDGES);
  const [selectedNodeId, setSelectedNodeId] = React.useState<string | null>(null);
  const [saving, setSaving] = React.useState(false);
  const [running, setRunning] = React.useState(false);
  const [lastRun, setLastRun] = React.useState<WorkflowRunPublic | null>(null);
  const [runHistory, setRunHistory] = React.useState<WorkflowRunPublic[]>([]);
  const [error, setError] = React.useState<string | null>(null);
  const [rightTab, setRightTab] = React.useState<"properties" | "output" | "history">("properties");
  const [showRunVariables, setShowRunVariables] = React.useState(false);
  const [runVariables, setRunVariables] = React.useState<Record<string, string>>({});
  const [toolArgsRaw, setToolArgsRaw] = React.useState(false);

  const selectedNode = React.useMemo(
    () => nodes.find((n) => n.id === selectedNodeId) ?? null,
    [nodes, selectedNodeId],
  );

  const selectedTool = React.useMemo(
    () => tools.find((t) => t.name === (selectedNode?.data as Record<string, unknown>)?.toolName) ?? null,
    [tools, selectedNode],
  );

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

  // Select workflow from URL param
  React.useEffect(() => {
    const id = searchParams.get("id");
    if (id && workflows.length > 0) {
      const wf = workflows.find((w) => w.id === id);
      if (wf) selectWorkflow(wf);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams, workflows]);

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
        setNodes(DEFAULT_NODES);
        setEdges(DEFAULT_EDGES);
        setSelectedNodeId(null);
        setLastRun(null);
        setRightTab("properties");
        return;
      }
      setSelectedWorkflowId(wf.id);
      setWorkflowName(wf.name);
      setTriggerType((wf.triggerType as "manual" | "cron") ?? "manual");
      setCronExpression(wf.cronExpression ?? "");
      const g = wf.graph;
      const rawNodes = g.nodes.map((n) => ({
        id: n.id,
        type: n.type,
        position: n.position,
        data: n.data,
      }));
      const rawEdges = g.edges.map((e) => ({
        id: e.id,
        source: e.source,
        target: e.target,
        sourceHandle: e.sourceHandle ?? undefined,
        label: e.label ?? undefined,
        markerEnd: { type: MarkerType.ArrowClosed },
      }));

      // Auto-layout if all nodes are at (0,0) (e.g. from template)
      const allZero = rawNodes.every((n) => n.position.x === 0 && n.position.y === 0);
      const laidOut = allZero ? autoLayoutNodes(rawNodes, rawEdges) : rawNodes;
      setNodes(laidOut);
      setEdges(rawEdges);
      setSelectedNodeId(null);
      setLastRun(null);
      setRightTab("properties");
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
        type === "agent_call" ? "Agent Call" : type === "tool_call" ? "Tool Call" : type === "condition" ? "Condition" : type;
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

  // Get upstream nodes (nodes connected before the selected node)
  const upstreamNodes = React.useMemo(() => {
    if (!selectedNodeId) return [];
    const visited = new Set<string>();
    const queue = [selectedNodeId];
    const result: Array<{ id: string; label: string }> = [];
    while (queue.length) {
      const cur = queue.shift()!;
      for (const e of edges) {
        if (e.target === cur && !visited.has(e.source)) {
          visited.add(e.source);
          const n = nodes.find((nd) => nd.id === e.source);
          if (n && n.type !== "start") {
            result.push({ id: n.id, label: (n.data as Record<string, string>).label || n.id });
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
    return (startNode?.data as Record<string, unknown>)?.variables as Record<string, string> | undefined;
  }, [nodes]);

  const handleSave = React.useCallback(async () => {
    setSaving(true);
    setError(null);
    try {
      // Strip execution status from nodes before saving
      const cleanNodes = nodes.map((n) => {
        const { executionStatus: _, executionOutput: __, ...cleanData } = n.data as Record<string, unknown>;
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

      if (selectedWorkflowId) {
        const updated = await updateWorkflow(selectedWorkflowId, {
          name: workflowName,
          graph,
          triggerType,
          cronExpression: triggerType === "cron" ? cronExpression || null : null,
        });
        setWorkflows((prev) => prev.map((w) => (w.id === updated.id ? updated : w)));
      } else {
        const created = await createWorkflow({
          name: workflowName,
          graph,
          triggerType,
          cronExpression: triggerType === "cron" ? cronExpression || null : null,
        });
        setWorkflows((prev) => [created, ...prev]);
        setSelectedWorkflowId(created.id);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to save workflow");
    } finally {
      setSaving(false);
    }
  }, [nodes, edges, workflowName, selectedWorkflowId, triggerType, cronExpression]);

  const handleRun = React.useCallback(async (vars?: Record<string, string>) => {
    if (!selectedWorkflowId) return;
    setRunning(true);
    setError(null);
    setRightTab("output");
    // Clear previous execution status from nodes
    setNodes((nds) =>
      nds.map((n) => ({
        ...n,
        data: { ...n.data, executionStatus: "running" as const },
      })),
    );
    try {
      const result = await runWorkflow(selectedWorkflowId, vars && Object.keys(vars).length ? vars : undefined);
      setLastRun(result);

      // Apply execution status to nodes
      const outputs = result.output;
      if (outputs) {
        setNodes((nds) =>
          nds.map((n) => {
            const nodeOut = outputs[n.id];
            if (!nodeOut) return { ...n, data: { ...n.data, executionStatus: undefined } };
            return {
              ...n,
              data: {
                ...n.data,
                executionStatus: nodeOut.status,
                executionOutput: nodeOut.output ?? nodeOut,
              },
            };
          }),
        );
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to run workflow");
      setNodes((nds) =>
        nds.map((n) => ({ ...n, data: { ...n.data, executionStatus: undefined } })),
      );
    } finally {
      setRunning(false);
    }
  }, [selectedWorkflowId, setNodes]);

  const handleDelete = React.useCallback(async () => {
    if (!selectedWorkflowId) return;
    if (!confirm("Delete this workflow?")) return;
    try {
      await deleteWorkflow(selectedWorkflowId);
      setWorkflows((prev) => prev.filter((w) => w.id !== selectedWorkflowId));
      selectWorkflow(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to delete workflow");
    }
  }, [selectedWorkflowId, selectWorkflow]);

  if (state.status !== "authenticated") return null;

  const nodeData = selectedNode?.data as Record<string, unknown> | undefined;

  return (
    <div className="flex h-screen flex-col bg-background text-foreground">
      {/* Header */}
      <header className="flex items-center justify-between border-b px-4 py-2">
        <div className="flex items-center gap-3">
          <Link href="/chat" className="text-lg font-bold">← Chat</Link>
          <span className="text-muted-foreground">|</span>
          <span className="text-lg font-semibold">Workflows</span>
        </div>
        <Button variant="outline" size="sm" onClick={() => void logout().then(() => router.replace("/login"))}>
          Logout
        </Button>
      </header>

      <div className="grid flex-1 grid-cols-[240px_1fr_300px] overflow-hidden">
        {/* Left sidebar */}
        <div className="border-r flex flex-col">
          <div className="p-3 border-b">
            <Button className="w-full" size="sm" onClick={() => selectWorkflow(null)}>
              + New Workflow
            </Button>
          </div>
          <ScrollArea className="flex-1">
            <div className="p-2 space-y-1">
              {workflows.map((wf) => (
                <button
                  key={wf.id}
                  className={`w-full text-left rounded-md px-3 py-2 text-sm transition-colors ${
                    selectedWorkflowId === wf.id ? "bg-accent text-accent-foreground" : "hover:bg-muted"
                  }`}
                  onClick={() => selectWorkflow(wf)}
                >
                  <div className="font-medium truncate">{wf.name}</div>
                  <div className="flex items-center justify-between text-xs text-muted-foreground">
                    <span>{new Date(wf.updatedAt).toLocaleDateString()}</span>
                    <span className={wf.triggerType === "cron"
                      ? "rounded bg-amber-500/10 px-1.5 py-0.5 text-[10px] font-medium text-amber-500"
                      : "rounded bg-slate-500/10 px-1.5 py-0.5 text-[10px] font-medium text-slate-400"}>
                      {wf.triggerType === "cron" ? "Cron" : "Manual"}
                    </span>
                  </div>
                </button>
              ))}
              {workflows.length === 0 && (
                <p className="text-xs text-muted-foreground px-3 py-4 text-center">No workflows yet</p>
              )}
            </div>
          </ScrollArea>
        </div>

        {/* Center canvas */}
        <div className="flex flex-col overflow-hidden">
          {/* Toolbar */}
          <div className="flex items-center gap-2 border-b px-4 py-2 flex-wrap">
            <Input
              className="w-44"
              value={workflowName}
              onChange={(e) => setWorkflowName(e.target.value)}
              placeholder="Workflow name"
            />
            <div className="flex gap-1">
              <Button size="sm" variant="outline" onClick={() => addNode("agent_call")}>+ Agent</Button>
              <Button size="sm" variant="outline" onClick={() => addNode("tool_call")}>+ Tool</Button>
              <Button size="sm" variant="outline" onClick={() => addNode("condition")}>+ Condition</Button>
            </div>
            <div className="ml-auto flex items-center gap-2">
              <div className="flex items-center gap-1.5 text-xs">
                <span className="text-muted-foreground">Trigger</span>
                <select
                  className="rounded-md border bg-background px-2 py-1 text-xs"
                  value={triggerType}
                  onChange={(e) => {
                    const next = e.target.value === "cron" ? "cron" : "manual";
                    setTriggerType(next);
                    if (next === "manual") setCronExpression("");
                  }}
                >
                  <option value="manual">Manual</option>
                  <option value="cron">Cron</option>
                </select>
                {triggerType === "cron" && (
                  <Input
                    className="w-36 text-xs"
                    placeholder="*/5 * * * *"
                    value={cronExpression}
                    onChange={(e) => setCronExpression(e.target.value)}
                  />
                )}
              </div>
              <div className="flex gap-1.5">
                {selectedWorkflowId && (
                  <Button size="sm" variant="destructive" onClick={() => void handleDelete()}>Delete</Button>
                )}
                <Button size="sm" variant="outline" onClick={() => void handleSave()} disabled={saving}>
                  {saving ? "Saving..." : "Save"}
                </Button>
                <Button
                  size="sm"
                  onClick={() => {
                    const vars = workflowVariables;
                    if (vars && Object.keys(vars).length) {
                      setRunVariables(Object.fromEntries(Object.keys(vars).map((k) => [k, ""])));
                      setShowRunVariables(true);
                    } else {
                      void handleRun();
                    }
                  }}
                  disabled={running || !selectedWorkflowId}
                >
                  {running ? "Running..." : "Run"}
                </Button>
              </div>
            </div>
          </div>

          {error && (
            <div className="mx-4 mt-2 rounded-md bg-destructive/10 px-3 py-2 text-sm text-destructive">{error}</div>
          )}

          {/* Run variables dialog */}
          {showRunVariables && (
            <div className="mx-4 mt-2 rounded-md border bg-muted/50 p-3 space-y-3">
              <div className="text-sm font-semibold">Workflow Variables</div>
              {Object.keys(runVariables).map((k) => (
                <div key={k} className="space-y-1">
                  <Label className="text-xs capitalize">{k}</Label>
                  <Input
                    className="text-sm"
                    value={runVariables[k]}
                    onChange={(e) => setRunVariables((v) => ({ ...v, [k]: e.target.value }))}
                    placeholder={`Enter ${k}...`}
                  />
                </div>
              ))}
              <div className="flex gap-2">
                <Button size="sm" onClick={() => { setShowRunVariables(false); void handleRun(runVariables); }}>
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
              onClick={() => setRightTab("output")}
            >
              <span className="font-semibold">Last run:</span>
              <span>{lastRun.status}</span>
              {lastRun.finishedAt && (
                <span className="text-muted-foreground">at {new Date(lastRun.finishedAt).toLocaleTimeString()}</span>
              )}
              <span className="ml-auto underline">View output →</span>
            </div>
          )}

          {/* Canvas */}
          <div className="flex-1">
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
              className="bg-background"
            >
              <Background />
              <Controls />
              <MiniMap nodeStrokeWidth={3} className="!bg-muted!" />
            </ReactFlow>
          </div>
        </div>

        {/* Right panel */}
        <div className="border-l flex flex-col overflow-hidden">
          {/* Tabs */}
          <div className="flex border-b">
            {(["properties", "output", "history"] as const).map((tab) => (
              <button
                key={tab}
                className={`flex-1 py-2 text-xs font-medium capitalize transition-colors ${
                  rightTab === tab ? "border-b-2 border-primary text-foreground" : "text-muted-foreground hover:text-foreground"
                }`}
                onClick={() => setRightTab(tab)}
              >
                {tab}
                {tab === "output" && lastRun && (
                  <span className={`ml-1 inline-block h-1.5 w-1.5 rounded-full ${
                    lastRun.status === "completed" ? "bg-green-500" : lastRun.status === "failed" ? "bg-red-500" : "bg-yellow-500"
                  }`} />
                )}
              </button>
            ))}
          </div>

          <ScrollArea className="flex-1">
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

                      {selectedNode.type === "start" && (
                        <div className="space-y-3">
                          <div className="space-y-1.5">
                            <Label className="text-xs">Trigger Type</Label>
                            <select
                              className="w-full rounded-md border bg-background px-3 py-2 text-sm"
                              value={triggerType}
                              onChange={(e) => {
                                const next = e.target.value === "cron" ? "cron" : "manual";
                                setTriggerType(next);
                                if (next === "manual") setCronExpression("");
                              }}
                            >
                              <option value="manual">Manual (Run button)</option>
                              <option value="cron">Cron Schedule</option>
                            </select>
                          </div>
                          {triggerType === "cron" && (
                            <div className="space-y-1.5">
                              <Label className="text-xs">Cron Expression</Label>
                              <Input
                                className="text-sm"
                                placeholder="*/5 * * * *"
                                value={cronExpression}
                                onChange={(e) => setCronExpression(e.target.value)}
                              />
                            </div>
                          )}
                          <div className="space-y-1.5">
                            <Label className="text-xs">Input Variables</Label>
                            <p className="text-[10px] text-muted-foreground">
                              Define variables that can be referenced as <code>{"{{variableName}}"}</code> in prompts and tool args.
                            </p>
                            <KeyValueEditor
                              value={(nodeData?.variables as Record<string, string>) ?? {}}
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
                                      updateNodeData("prompt", cur + `{{${e.target.value}.output}}`);
                                      e.target.value = "";
                                    }
                                  }}
                                >
                                  <option value="">+ ref</option>
                                  {upstreamNodes.map((n) => (
                                    <option key={n.id} value={n.id}>{n.label}</option>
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
                            <Label className="text-xs">Condition Expression</Label>
                            <Textarea
                              className="text-sm"
                              rows={3}
                              placeholder="e.g. critical"
                              value={(nodeData?.condition as string) ?? ""}
                              onChange={(e) => {
                                updateNodeData("condition", e.target.value);
                                updateNodeData("label", e.target.value || "Condition");
                              }}
                            />
                            <p className="text-[10px] text-muted-foreground">
                              Checks if this string appears anywhere in the previous node outputs (case-sensitive).
                              <br />Green handle (left) = True, Red handle (right) = False.
                            </p>
                          </div>
                        </>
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

              {/* Output Tab */}
              {rightTab === "output" && (
                <div className="space-y-3">
                  {!lastRun && !running && (
                    <p className="text-xs text-muted-foreground">No run yet. Click Run to execute the workflow.</p>
                  )}
                  {running && (
                    <div className="flex items-center gap-2 text-sm text-yellow-400">
                      <span className="inline-block h-2 w-2 rounded-full bg-yellow-400 animate-pulse" />
                      Workflow is running...
                    </div>
                  )}
                  {lastRun && (
                    <>
                      <div className="flex items-center justify-between">
                        <Badge
                          variant="outline"
                          className={
                            lastRun.status === "completed"
                              ? "border-green-500 text-green-400"
                              : lastRun.status === "failed"
                                ? "border-red-500 text-red-400"
                                : "border-yellow-500 text-yellow-400"
                          }
                        >
                          {lastRun.status}
                        </Badge>
                        {lastRun.finishedAt && (
                          <span className="text-[10px] text-muted-foreground">
                            {new Date(lastRun.finishedAt).toLocaleTimeString()}
                          </span>
                        )}
                      </div>
                      {lastRun.output && Object.keys(lastRun.output).length > 0 ? (
                        <div className="space-y-2">
                          {Object.entries(lastRun.output).map(([nodeId, nodeOut]) => {
                            const n = nodes.find((nd) => nd.id === nodeId);
                            const label = n ? (n.data as Record<string, string>).label || nodeId : nodeId;
                            return (
                              <NodeOutputCard
                                key={nodeId}
                                nodeId={nodeId}
                                nodeLabel={label}
                                output={nodeOut}
                                onHighlight={(id) => {
                                  setSelectedNodeId(id);
                                  setRightTab("properties");
                                }}
                              />
                            );
                          })}
                        </div>
                      ) : (
                        <p className="text-xs text-muted-foreground">No node output captured.</p>
                      )}
                    </>
                  )}
                </div>
              )}

              {/* History Tab */}
              {rightTab === "history" && (
                <div className="space-y-2">
                  {!selectedWorkflowId && (
                    <p className="text-xs text-muted-foreground">Select a workflow to see run history.</p>
                  )}
                  {selectedWorkflowId && runHistory.length === 0 && (
                    <p className="text-xs text-muted-foreground">No runs yet.</p>
                  )}
                  {runHistory.map((r) => (
                    <RunHistoryItem
                      key={r.id}
                      run={r}
                      nodes={nodes}
                      onHighlight={(id) => {
                        setSelectedNodeId(id);
                        setRightTab("properties");
                      }}
                    />
                  ))}
                </div>
              )}
            </div>
          </ScrollArea>
        </div>
      </div>
    </div>
  );
}
