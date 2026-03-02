"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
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
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";

import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { ScrollArea } from "@/components/ui/scroll-area";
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
  type ToolPublic,
} from "@/features/workflows/api/workflow-api";

/* -------------------------------------------------------------------------- */
/*  Custom Node Components                                                     */
/* -------------------------------------------------------------------------- */
type NodeStatus = "completed" | "failed" | "evaluated" | "unknown";

function statusRing(status?: NodeStatus) {
  if (status === "completed") return "ring-2 ring-emerald-500";
  if (status === "failed") return "ring-2 ring-red-500";
  if (status === "evaluated") return "ring-2 ring-yellow-500";
  return "";
}

function StartNode({ data }: { data: { label?: string; status?: NodeStatus } }) {
  const ring = statusRing(data.status);
  return (
    <div className={`rounded-lg border-2 border-green-500 bg-green-500/10 px-6 py-3 text-sm font-semibold text-green-400 ${ring}`}>
      Start
      <Handle type="source" position={Position.Bottom} className="!bg-green-500!" />
    </div>
  );
}

function EndNode({ data }: { data: { label?: string; status?: NodeStatus } }) {
  const ring = statusRing(data.status);
  return (
    <div className={`rounded-lg border-2 border-red-500 bg-red-500/10 px-6 py-3 text-sm font-semibold text-red-400 ${ring}`}>
      <Handle type="target" position={Position.Top} className="!bg-red-500!" />
      End
    </div>
  );
}

function AgentCallNode({ data }: { data: { label: string; status?: NodeStatus } }) {
  const ring = statusRing(data.status);
  return (
    <div className={`min-w-[140px] rounded-lg border-2 border-blue-500 bg-blue-500/10 px-4 py-3 text-sm ${ring}`}>
      <Handle type="target" position={Position.Top} className="!bg-blue-500!" />
      <div className="font-semibold text-blue-400">Agent Call</div>
      <div className="mt-1 text-xs text-muted-foreground truncate max-w-[160px]">{data.label || "Select agent..."}</div>
      <Handle type="source" position={Position.Bottom} className="!bg-blue-500!" />
    </div>
  );
}

function ToolCallNode({ data }: { data: { label: string; status?: NodeStatus } }) {
  const ring = statusRing(data.status);
  return (
    <div className={`min-w-[140px] rounded-lg border-2 border-purple-500 bg-purple-500/10 px-4 py-3 text-sm ${ring}`}>
      <Handle type="target" position={Position.Top} className="!bg-purple-500!" />
      <div className="font-semibold text-purple-400">Tool Call</div>
      <div className="mt-1 text-xs text-muted-foreground truncate max-w-[160px]">{data.label || "Select tool..."}</div>
      <Handle type="source" position={Position.Bottom} className="!bg-purple-500!" />
    </div>
  );
}

function ConditionNode({ data }: { data: { label: string; status?: NodeStatus } }) {
  const ring = statusRing(data.status);
  return (
    <div className={`min-w-[140px] rounded-lg border-2 border-yellow-500 bg-yellow-500/10 px-4 py-3 text-sm rotate-0 ${ring}`}>
      <Handle type="target" position={Position.Top} className="!bg-yellow-500!" />
      <div className="font-semibold text-yellow-400">Condition</div>
      <div className="mt-1 text-xs text-muted-foreground truncate max-w-[160px]">{data.label || "Set condition..."}</div>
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
/*  Default graph for new workflows                                            */
/* -------------------------------------------------------------------------- */

const DEFAULT_NODES: Node[] = [
  { id: "start-1", type: "start", position: { x: 250, y: 50 }, data: { label: "Start" } },
  { id: "end-1", type: "end", position: { x: 250, y: 400 }, data: { label: "End" } },
];

const DEFAULT_EDGES: Edge[] = [];

/* -------------------------------------------------------------------------- */
/*  Main Page                                                                  */
/* -------------------------------------------------------------------------- */

export default function WorkflowsPage() {
  const router = useRouter();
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
  const [error, setError] = React.useState<string | null>(null);
  const [validationErrors, setValidationErrors] = React.useState<string[]>([]);
  const [runs, setRuns] = React.useState<WorkflowRunPublic[]>([]);

  const selectedNode = React.useMemo(
    () => nodes.find((n) => n.id === selectedNodeId) ?? null,
    [nodes, selectedNodeId],
  );

  const selectedTool = React.useMemo(() => {
    if (!selectedNode || selectedNode.type !== "tool_call") return null;
    const toolName = (selectedNode.data as Record<string, unknown>).toolName as string | undefined;
    if (!toolName) return null;
    return tools.find((t) => t.name === toolName) ?? null;
  }, [selectedNode, tools]);

  // Auth redirect
  React.useEffect(() => {
    if (state.status === "unauthenticated") router.replace("/login");
  }, [router, state.status]);

  // Load data
  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    void listAgents().then(setAgents).catch(() => {});
    void listTools().then(setTools).catch(() => {});
    void listWorkflows()
      .then(setWorkflows)
      .catch(() => {});
  }, [state.status]);

  // When selecting a workflow, load its graph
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
        setRuns([]);
        return;
      }
      setSelectedWorkflowId(wf.id);
      setWorkflowName(wf.name);
      setTriggerType((wf.triggerType as "manual" | "cron") ?? "manual");
      setCronExpression(wf.cronExpression ?? "");
      const g = wf.graph;

      // If all nodes are at (0,0), apply a simple vertical auto-layout so
      // starter templates don't stack on top of each other.
      const rawNodes = g.nodes;
      const needsLayout =
        rawNodes.length > 0 &&
        rawNodes.every(
          (n) =>
            n.position &&
            typeof n.position.x === "number" &&
            typeof n.position.y === "number" &&
            n.position.x === 0 &&
            n.position.y === 0,
        );
      const laidOutNodes = needsLayout
        ? rawNodes.map((n, idx) => ({
            ...n,
            position: { x: 250, y: 80 + idx * 120 },
          }))
        : rawNodes;

      setNodes(
        laidOutNodes.map((n) => ({
          id: n.id,
          type: n.type,
          position: n.position,
          data: n.data,
        })),
      );
      setEdges(
        g.edges.map((e) => ({
          id: e.id,
          source: e.source,
          target: e.target,
          sourceHandle: e.sourceHandle ?? undefined,
          label:
            e.label ??
            (e.sourceHandle === "true"
              ? "True"
              : e.sourceHandle === "false"
                ? "False"
                : undefined),
        })),
      );
      setSelectedNodeId(null);
      setLastRun(null);
      setValidationErrors([]);
      void (async () => {
        try {
          const history = await listWorkflowRuns(wf.id);
          setRuns(history);
        } catch {
          setRuns([]);
        }
      })();
    },
    [setNodes, setEdges],
  );

  const onConnect = React.useCallback(
    (conn: Connection) => {
      const label =
        conn.sourceHandle === "true"
          ? "True"
          : conn.sourceHandle === "false"
            ? "False"
            : undefined;
      setEdges((eds) => addEdge({ ...conn, label }, eds));
    },
    [setEdges],
  );

  // Add node helper
  let nodeCounter = React.useRef(0);
  const addNode = React.useCallback(
    (type: string) => {
      nodeCounter.current += 1;
      const id = `${type}-${Date.now()}-${nodeCounter.current}`;
      const label =
        type === "agent_call"
          ? "Agent Call"
          : type === "tool_call"
            ? "Tool Call"
            : type === "condition"
              ? "Condition"
              : type;
      const newNode: Node = {
        id,
        type,
        position: { x: 200 + Math.random() * 100, y: 150 + Math.random() * 100 },
        data: { label },
      };
      setNodes((nds) => [...nds, newNode]);
    },
    [setNodes],
  );

  // Update selected node data (string-valued fields)
  const updateNodeData = React.useCallback(
    (key: string, value: string) => {
      if (!selectedNodeId) return;
      setNodes((nds) =>
        nds.map((n) =>
          n.id === selectedNodeId ? { ...n, data: { ...n.data, [key]: value } } : n,
        ),
      );
    },
    [selectedNodeId, setNodes],
  );

  // Update selected node args object for tool_call nodes
  const updateNodeArgs = React.useCallback(
    (nextArgs: Record<string, unknown>) => {
      if (!selectedNodeId) return;
      setNodes((nds) =>
        nds.map((n) =>
          n.id === selectedNodeId ? { ...n, data: { ...n.data, args: nextArgs } } : n,
        ),
      );
    },
    [selectedNodeId, setNodes],
  );

  // Update workflow-level input variables on the start node
  const updateNodeVariables = React.useCallback(
    (nextVars: Record<string, string>) => {
      if (!selectedNodeId) return;
      setNodes((nds) =>
        nds.map((n) =>
          n.id === selectedNodeId ? { ...n, data: { ...n.data, variables: nextVars } } : n,
        ),
      );
    },
    [selectedNodeId, setNodes],
  );

  // Save workflow
  const handleSave = React.useCallback(async () => {
    setSaving(true);
    setError(null);
    try {
      const graph = {
        nodes: nodes.map((n) => ({
          id: n.id,
          type: n.type ?? "start",
          position: n.position,
          data: n.data as WorkflowNode["data"],
        })),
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
        } as any);
        setWorkflows((prev) => [created, ...prev]);
        setSelectedWorkflowId(created.id);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to save workflow");
    } finally {
      setSaving(false);
    }
  }, [nodes, edges, workflowName, selectedWorkflowId]);

  // Validate workflow before running
  const validateWorkflow = React.useCallback(() => {
    const issues: string[] = [];

    for (const node of nodes) {
      const data = node.data as Record<string, unknown>;
      const label = (data.label as string) || node.id;

      if (node.type === "agent_call") {
        const agentId = data.agentId as string | undefined;
        if (!agentId) {
          issues.push(`Node "${label}": select an agent.`);
        }
      }

      if (node.type === "tool_call") {
        const toolName = data.toolName as string | undefined;
        if (!toolName) {
          issues.push(`Node "${label}": select a tool.`);
          continue;
        }
        const tool = tools.find((t) => t.name === toolName);
        const args = (data.args ?? {}) as Record<string, unknown>;

        if (!tool) {
          // Tools metadata not loaded or tool no longer available
          issues.push(`Node "${label}": tool "${toolName}" is not available yet. Try again in a moment.`);
        } else if (tool.parameters_schema && typeof tool.parameters_schema === "object") {
          const schema = tool.parameters_schema as any;
          const required: string[] = (schema.required as string[]) ?? [];
          const props: Record<string, any> = (schema.properties as Record<string, any>) ?? {};

          for (const fieldName of required) {
            const fieldSchema = props[fieldName] ?? {};
            const value = args[fieldName];

            const isEmptyString = typeof value === "string" && value.trim().length === 0;
            const isEmptyArray = Array.isArray(value) && value.length === 0;
            const isMissing = value === undefined || value === null || isEmptyString || isEmptyArray;

            if (isMissing) {
              issues.push(`Node "${label}": "${fieldName}" is required for tool "${toolName}".`);
            }
          }
        }
      }
    }

    setValidationErrors(issues);
    return issues.length === 0;
  }, [nodes, tools]);

  // Apply node status ring styling from a workflow run output
  const applyRunStatuses = React.useCallback(
    (run: WorkflowRunPublic) => {
      const root = (run.output as any) ?? {};
      const nodeOutputs: Record<string, any> =
        (root.node_outputs as Record<string, any> | undefined) ??
        (root as Record<string, any>);
      if (!nodeOutputs || typeof nodeOutputs !== "object") return;

      const statusById: Record<string, NodeStatus> = {};
      for (const [nid, value] of Object.entries(nodeOutputs)) {
        const v = value as Record<string, unknown>;
        const status = (v.status as string | undefined) ?? "unknown";
        statusById[nid] = status as NodeStatus;
      }

      setNodes((nds) =>
        nds.map((n) => {
          const status = statusById[n.id];
          if (!status) return n;
          return {
            ...n,
            data: {
              ...(n.data as Record<string, unknown>),
              status,
            },
          };
        }),
      );
    },
    [setNodes],
  );

  // Run workflow
  const handleRun = React.useCallback(async () => {
    if (!selectedWorkflowId) return;
    // Basic validation before running to avoid backend validation failures
    const ok = validateWorkflow();
    if (!ok) {
      return;
    }

    setRunning(true);
    setError(null);
    try {
      const result = await runWorkflow(selectedWorkflowId);
      setLastRun(result);
      applyRunStatuses(result);
      try {
        const history = await listWorkflowRuns(selectedWorkflowId);
        setRuns(history);
      } catch {
        // ignore history load errors
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to run workflow");
    } finally {
      setRunning(false);
    }
  }, [selectedWorkflowId, validateWorkflow]);

  // Delete workflow
  const handleDelete = React.useCallback(async () => {
    if (!selectedWorkflowId) return;
    try {
      await deleteWorkflow(selectedWorkflowId);
      setWorkflows((prev) => prev.filter((w) => w.id !== selectedWorkflowId));
      selectWorkflow(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to delete workflow");
    }
  }, [selectedWorkflowId, selectWorkflow]);

  if (state.status !== "authenticated") return null;

  return (
    <div className="flex h-screen flex-col bg-background text-foreground">
      {/* Header */}
      <header className="flex items-center justify-between border-b px-4 py-2">
        <div className="flex items-center gap-3">
          <Link href="/chat" className="text-lg font-bold">
            ← Chat
          </Link>
          <span className="text-muted-foreground">|</span>
          <span className="text-lg font-semibold">Workflows</span>
        </div>
        <div className="flex items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => void logout().then(() => router.replace("/login"))}
          >
            Logout
          </Button>
        </div>
      </header>

      <div className="grid flex-1 grid-cols-[240px_1fr_280px] overflow-hidden">
        {/* Left sidebar - workflow list */}
        <div className="border-r flex flex-col">
          <div className="p-3 border-b">
            <Button
              className="w-full"
              size="sm"
              onClick={() => selectWorkflow(null)}
            >
              + New Workflow
            </Button>
          </div>
          <ScrollArea className="flex-1">
            <div className="p-2 space-y-1">
              {workflows.map((wf) => (
                <button
                  key={wf.id}
                  className={`w-full text-left rounded-md px-3 py-2 text-sm transition-colors ${
                    selectedWorkflowId === wf.id
                      ? "bg-accent text-accent-foreground"
                      : "hover:bg-muted"
                  }`}
                  onClick={() => selectWorkflow(wf)}
                >
                  <div className="font-medium truncate">{wf.name}</div>
                  <div className="flex items-center justify-between text-xs text-muted-foreground">
                    <span>{new Date(wf.updatedAt).toLocaleDateString()}</span>
                    <span
                      className={
                        wf.triggerType === "cron"
                          ? "rounded bg-amber-500/10 px-1.5 py-0.5 text-[10px] font-medium text-amber-500"
                          : "rounded bg-slate-500/10 px-1.5 py-0.5 text-[10px] font-medium text-slate-400"
                      }
                    >
                      {wf.triggerType === "cron" ? "Cron" : "Manual"}
                    </span>
                  </div>
                </button>
              ))}
              {workflows.length === 0 && (
                <p className="text-xs text-muted-foreground px-3 py-4 text-center">
                  No workflows yet
                </p>
              )}
            </div>
          </ScrollArea>
        </div>

        {/* Center - canvas */}
        <div className="flex flex-col overflow-hidden">
          {/* Toolbar */}
          <div className="flex items-center gap-2 border-b px-4 py-2">
              <Input
                className="w-48"
                value={workflowName}
                onChange={(e) => setWorkflowName(e.target.value)}
                placeholder="Workflow name"
              />
            <div className="flex gap-1 ml-2">
              <Button size="sm" variant="outline" onClick={() => addNode("agent_call")}>
                + Agent
              </Button>
              <Button size="sm" variant="outline" onClick={() => addNode("tool_call")}>
                + Tool
              </Button>
              <Button size="sm" variant="outline" onClick={() => addNode("condition")}>
                + Condition
              </Button>
            </div>
            <div className="ml-auto flex items-center gap-3">
              <div className="flex items-center gap-2 text-xs">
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
                  <option value="cron">Cron schedule</option>
                </select>
                {triggerType === "cron" && (
                  <Input
                    className="w-40 text-xs"
                    placeholder="*/5 * * * *"
                    value={cronExpression}
                    onChange={(e) => setCronExpression(e.target.value)}
                  />
                )}
              </div>
              <div className="flex gap-2">
              {selectedWorkflowId && (
                <Button size="sm" variant="destructive" onClick={() => void handleDelete()}>
                  Delete
                </Button>
              )}
              <Button size="sm" variant="outline" onClick={() => void handleSave()} disabled={saving}>
                {saving ? "Saving..." : "Save"}
              </Button>
                <Button
                  size="sm"
                  onClick={() => void handleRun()}
                  disabled={running || !selectedWorkflowId}
                >
                  {running ? "Running..." : "Run"}
                </Button>
              </div>
            </div>
          </div>

          {error && (
            <div className="mx-4 mt-2 rounded-md bg-destructive/10 px-3 py-2 text-sm text-destructive">
              {error}
            </div>
          )}

          {validationErrors.length > 0 && (
            <div className="mx-4 mt-2 rounded-md bg-amber-500/10 px-3 py-2 text-xs text-amber-500">
              <div className="font-semibold mb-1">Fix these issues before running:</div>
              <ul className="list-disc pl-4 space-y-0.5">
                {validationErrors.map((msg, idx) => (
                  <li key={idx}>{msg}</li>
                ))}
              </ul>
            </div>
          )}

          {lastRun && (
            <div className="mx-4 mt-2 rounded-md bg-muted px-3 py-2 text-sm">
              <span className="font-semibold">Last run:</span>{" "}
              <span
                className={
                  lastRun.status === "completed"
                    ? "text-green-500"
                    : lastRun.status === "failed"
                      ? "text-red-500"
                      : "text-yellow-500"
                }
              >
                {lastRun.status}
              </span>
              {lastRun.finishedAt && (
                <span className="text-muted-foreground ml-2">
                  at {new Date(lastRun.finishedAt).toLocaleTimeString()}
                </span>
              )}
            </div>
          )}

          {lastRun && typeof lastRun.output === "object" && lastRun.output !== null ? (
            <div className="mx-4 mt-2 rounded-md border bg-background px-3 py-2 text-xs">
              <div className="flex items-center justify-between mb-1">
                <span className="font-semibold text-sm">Run results</span>
                <span className="text-[11px] text-muted-foreground">
                  Click a row to focus the node.
                </span>
              </div>
              <div className="max-h-56 overflow-auto space-y-1">
                {Object.entries(
                  ((lastRun.output as any).node_outputs ??
                    (lastRun.output as any)) as Record<string, unknown>,
                ).map(([nodeId, value]) => {
                  const v = value as Record<string, unknown>;
                  const status = (v.status as string | undefined) ?? "unknown";
                  const nodeMeta = nodes.find((n) => n.id === nodeId);
                  const rawLabel =
                    (nodeMeta?.data as Record<string, unknown> | undefined)?.label ??
                    nodeId;
                  const label = String(rawLabel);
                  const statusClass =
                    status === "completed"
                      ? "text-green-500"
                      : status === "failed"
                        ? "text-red-500"
                        : status === "evaluated"
                          ? "text-yellow-500"
                          : "text-muted-foreground";

                  let preview = "";
                  if (typeof v.output === "string") {
                    preview = v.output as string;
                  } else if (v.output !== undefined) {
                    try {
                      preview = JSON.stringify(v.output, null, 2);
                    } catch {
                      preview = String(v.output);
                    }
                  } else if (v.error) {
                    preview = String(v.error);
                  }

                  return (
                    <button
                      key={nodeId}
                      type="button"
                      className="w-full text-left rounded border border-transparent hover:border-accent px-2 py-1 transition-colors"
                      onClick={() => {
                        setSelectedNodeId(nodeId);
                      }}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-medium text-xs truncate">{label}</span>
                        <span className={`text-[11px] font-medium ${statusClass}`}>
                          {status}
                        </span>
                      </div>
                      {preview && (
                        <pre className="mt-1 max-h-20 overflow-auto whitespace-pre-wrap text-[11px] text-muted-foreground">
                          {preview}
                        </pre>
                      )}
                    </button>
                  );
                })}
              </div>
            </div>
          ) : null}

          {/* ReactFlow canvas */}
          <div className="flex-1">
            <ReactFlow
              nodes={nodes}
              edges={edges}
              onNodesChange={onNodesChange}
              onEdgesChange={onEdgesChange}
              onConnect={onConnect}
              onNodeClick={(_, node) => setSelectedNodeId(node.id)}
              onPaneClick={() => setSelectedNodeId(null)}
              nodeTypes={nodeTypes}
              fitView
              className="bg-background"
            >
              <Background />
              <Controls />
              <MiniMap
                nodeStrokeWidth={3}
                className="!bg-muted!"
              />
            </ReactFlow>
          </div>
        </div>

        {/* Right panel - node properties & run history */}
        <div className="border-l overflow-auto">
          <div className="p-4">
            <h3 className="text-sm font-semibold mb-3">Node Properties</h3>
            {!selectedNode && (
              <p className="text-xs text-muted-foreground">
                Click a node to edit its properties
              </p>
            )}

            {selectedNode && (
              <div className="space-y-4">
                <div className="text-xs text-muted-foreground">
                  Type: <span className="font-mono text-foreground">{selectedNode.type}</span>
                </div>

                {selectedNode.type === "start" && (
                  <div className="space-y-3">
                    <p className="text-xs text-muted-foreground">
                      Configure how this workflow starts: manually from the UI or on a cron
                      schedule.
                    </p>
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
                        <p className="text-[11px] text-muted-foreground">
                          Uses standard crontab format. Example: <code>0 * * * *</code> (hourly).
                        </p>
                      </div>
                    )}
                    {(() => {
                      const vars =
                        ((selectedNode.data as Record<string, unknown>).variables ??
                          {}) as Record<string, string>;
                      const entries = Object.entries(vars);
                      if (entries.length === 0) return null;
                      return (
                        <div className="space-y-1.5">
                          <Label className="text-xs">Workflow Inputs</Label>
                          <p className="text-[11px] text-muted-foreground">
                            These values are substituted into templates like{" "}
                            <code>{`{{monitor_url}}`}</code> before tools run.
                          </p>
                          <div className="space-y-1">
                            {entries.map(([key, value]) => (
                              <div key={key} className="space-y-1">
                                <Label className="text-[11px] font-mono">{key}</Label>
                                <Input
                                  className="text-sm"
                                  value={value}
                                  onChange={(e) =>
                                    updateNodeVariables({
                                      ...vars,
                                      [key]: e.target.value,
                                    })
                                  }
                                />
                              </div>
                            ))}
                          </div>
                        </div>
                      );
                    })()}
                  </div>
                )}

                {selectedNode.type === "end" && (
                  <p className="text-xs text-muted-foreground">No configurable properties</p>
                )}

                {selectedNode.type === "agent_call" && (
                  <>
                    <div className="space-y-1.5">
                      <Label className="text-xs">Agent</Label>
                      <select
                        className="w-full rounded-md border bg-background px-3 py-2 text-sm"
                        value={(selectedNode.data as Record<string, string>).agentId ?? ""}
                        onChange={(e) => {
                          updateNodeData("agentId", e.target.value);
                          const agent = agents.find((a) => a.id === e.target.value);
                          if (agent) updateNodeData("label", agent.name);
                        }}
                      >
                        <option value="">Select agent...</option>
                        {agents.map((a) => (
                          <option key={a.id} value={a.id}>
                            {a.name} ({a.kind})
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="space-y-1.5">
                      <Label className="text-xs">Prompt</Label>
                      <Textarea
                        className="text-sm"
                        rows={4}
                        placeholder="Instruction for the agent..."
                        value={(selectedNode.data as Record<string, string>).prompt ?? ""}
                        onChange={(e) => updateNodeData("prompt", e.target.value)}
                      />
                    </div>
                  </>
                )}

                {selectedNode.type === "tool_call" && (
                  <>
                    <div className="space-y-1.5">
                      <Label className="text-xs">Tool</Label>
                      <select
                        className="w-full rounded-md border bg-background px-3 py-2 text-sm"
                        value={(selectedNode.data as Record<string, string>).toolName ?? ""}
                        onChange={(e) => {
                          updateNodeData("toolName", e.target.value);
                          const tool = tools.find((t) => t.name === e.target.value);
                          updateNodeData("label", tool?.name || e.target.value || "Tool Call");
                          // Reset args when switching tools
                          updateNodeArgs({});
                        }}
                      >
                        <option value="">Select tool...</option>
                        {tools.map((t) => (
                          <option key={t.name} value={t.name}>
                            {t.name}
                          </option>
                        ))}
                      </select>
                      <p className="text-[11px] text-muted-foreground">
                        {selectedTool?.description ??
                          "Tools are defined in the workspace and exposed via the API."}
                      </p>
                    </div>
                    {selectedTool && selectedTool.parameters_schema ? (
                      <div className="space-y-2 mt-2">
                        <p className="text-[11px] text-muted-foreground">
                          Configure tool arguments. Required fields are marked with *.
                        </p>
                        {Object.entries(
                          ((selectedTool.parameters_schema as any)?.properties ?? {}) as Record<
                            string,
                            any
                          >,
                        ).map(([fieldName, schema]: [string, any]) => {
                          const requiredFields: string[] =
                            ((selectedTool.parameters_schema as any)?.required as string[]) ?? [];
                          const isRequired = requiredFields.includes(fieldName);
                          const data = selectedNode.data as Record<string, unknown>;
                          const args = (data.args ?? {}) as Record<string, unknown>;
                          const value = args[fieldName];
                          const label = `${fieldName}${isRequired ? " *" : ""}`;
                          const description: string | undefined = schema.description;
                          const type: string | undefined = schema.type;

                          const handleChange = (next: unknown) => {
                            updateNodeArgs({ ...args, [fieldName]: next });
                          };

                          // Numbers
                          if (type === "integer" || type === "number") {
                            return (
                              <div key={fieldName} className="space-y-1.5">
                                <Label className="text-xs">{label}</Label>
                                <Input
                                  className="text-sm"
                                  type="number"
                                  value={value === undefined || value === null ? "" : String(value)}
                                  onChange={(e) => {
                                    const v = e.target.value;
                                    if (!v) {
                                      handleChange(undefined);
                                      return;
                                    }
                                    const num = type === "integer" ? parseInt(v, 10) : parseFloat(v);
                                    if (!Number.isNaN(num)) handleChange(num);
                                  }}
                                />
                                {description && (
                                  <p className="text-[11px] text-muted-foreground">
                                    {description}
                                  </p>
                                )}
                              </div>
                            );
                          }

                          // Boolean
                          if (type === "boolean") {
                            return (
                              <div key={fieldName} className="flex items-center gap-2">
                                <input
                                  type="checkbox"
                                  className="h-3 w-3"
                                  checked={Boolean(value)}
                                  onChange={(e) => handleChange(e.target.checked)}
                                />
                                <div className="flex flex-col">
                                  <span className="text-xs">{label}</span>
                                  {description && (
                                    <span className="text-[11px] text-muted-foreground">
                                      {description}
                                    </span>
                                  )}
                                </div>
                              </div>
                            );
                          }

                          // Array of strings -> comma-separated
                          if (type === "array" && schema.items?.type === "string") {
                            const arr = Array.isArray(value) ? (value as unknown[]) : [];
                            return (
                              <div key={fieldName} className="space-y-1.5">
                                <Label className="text-xs">{label}</Label>
                                <Input
                                  className="text-sm"
                                  placeholder="comma,separated,values"
                                  value={arr.join(", ")}
                                  onChange={(e) => {
                                    const raw = e.target.value;
                                    if (!raw.trim()) {
                                      handleChange([]);
                                      return;
                                    }
                                    const parts = raw
                                      .split(",")
                                      .map((p) => p.trim())
                                      .filter(Boolean);
                                    handleChange(parts);
                                  }}
                                />
                                {description && (
                                  <p className="text-[11px] text-muted-foreground">
                                    {description}
                                  </p>
                                )}
                              </div>
                            );
                          }

                          // Fallback: string / JSON text
                          const isLongText =
                            typeof schema.maxLength === "number" && schema.maxLength > 500;
                          const commonProps = {
                            key: fieldName,
                          };

                          if (isLongText) {
                            return (
                              <div {...commonProps} className="space-y-1.5">
                                <Label className="text-xs">{label}</Label>
                                <Textarea
                                  className="text-sm"
                                  rows={3}
                                  value={value === undefined || value === null ? "" : String(value)}
                                  onChange={(e) => handleChange(e.target.value)}
                                />
                                {description && (
                                  <p className="text-[11px] text-muted-foreground">
                                    {description}
                                  </p>
                                )}
                              </div>
                            );
                          }

                          return (
                            <div {...commonProps} className="space-y-1.5">
                              <Label className="text-xs">{label}</Label>
                              <Input
                                className="text-sm"
                                value={value === undefined || value === null ? "" : String(value)}
                                onChange={(e) => handleChange(e.target.value)}
                              />
                              {description && (
                                <p className="text-[11px] text-muted-foreground">
                                  {description}
                                </p>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    ) : null}
                    <div className="space-y-1.5">
                      <Label className="text-xs">Arguments (JSON, optional)</Label>
                      <Textarea
                        className="text-sm"
                        rows={4}
                        placeholder='Tool arguments as JSON, e.g. {"query": "hello"}'
                        value={(() => {
                          const data = selectedNode.data as Record<string, unknown>;
                          const args = (data.args ?? {}) as Record<string, unknown>;
                          try {
                            const keys = Object.keys(args);
                            if (keys.length === 0) return "";
                            return JSON.stringify(args, null, 2);
                          } catch {
                            return "";
                          }
                        })()}
                        onChange={(e) => {
                          const raw = e.target.value;
                          if (!raw.trim()) {
                            updateNodeArgs({});
                            return;
                          }
                          try {
                            const parsed = JSON.parse(raw) as Record<string, unknown>;
                            updateNodeArgs(parsed);
                          } catch {
                            // Keep args unchanged on invalid JSON; user can correct and try again
                          }
                        }}
                      />
                      <p className="text-[11px] text-muted-foreground">
                        Use <code>{`{{nodeId.output}}`}</code> to reference previous node outputs.
                      </p>
                      {nodes.length > 1 && (
                        <p className="text-[11px] text-muted-foreground mt-1">
                          Available outputs:{" "}
                          {nodes
                            .filter((n) => n.id !== selectedNode.id)
                            .map((n) => (
                              <code key={n.id} className="mr-1">
                                {`{{${n.id}.output}}`}
                              </code>
                            ))}
                        </p>
                      )}
                    </div>
                  </>
                )}

                {selectedNode.type === "condition" && (
                  <>
                    <div className="space-y-1.5">
                      <Label className="text-xs">Condition Expression</Label>
                      <Textarea
                        className="text-sm"
                        rows={3}
                        placeholder="e.g. output contains 'success'"
                        value={(selectedNode.data as Record<string, string>).condition ?? ""}
                        onChange={(e) => {
                          updateNodeData("condition", e.target.value);
                          updateNodeData("label", e.target.value || "Condition");
                        }}
                      />
                    </div>
                    <p className="text-xs text-muted-foreground">
                      Green handle = true, Red handle = false
                    </p>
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
          </div>

          {runs.length > 0 && (
            <div className="px-4 pb-4">
              <div className="mt-2 border-t pt-3">
                <h4 className="text-xs font-semibold mb-2">Run History</h4>
                <div className="space-y-1 max-h-48 overflow-auto">
                  {runs.map((r) => (
                    <button
                      key={r.id}
                      type="button"
                      className="w-full text-left rounded px-2 py-1 text-xs hover:bg-muted"
                      onClick={() => {
                        setLastRun(r);
                        applyRunStatuses(r);
                      }}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate">
                          {new Date(r.startedAt).toLocaleTimeString()}
                        </span>
                        <span
                          className={
                            r.status === "completed"
                              ? "text-green-500"
                              : r.status === "failed"
                                ? "text-red-500"
                                : "text-yellow-500"
                          }
                        >
                          {r.status}
                        </span>
                      </div>
                    </button>
                  ))}
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
