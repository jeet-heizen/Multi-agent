import { apiFetch } from "@/lib/api";

export type WorkflowNode = {
  id: string;
  type: string;
  position: { x: number; y: number };
  data: {
    label: string;
    agentId?: string;
    toolName?: string;
    prompt?: string;
    condition?: string;
    args?: Record<string, unknown>;
  };
};

export type WorkflowEdge = {
  id: string;
  source: string;
  target: string;
  sourceHandle?: string | null;
  label?: string | null;
};

export type WorkflowGraph = {
  nodes: WorkflowNode[];
  edges: WorkflowEdge[];
};

export type WorkflowPublic = {
  id: string;
  name: string;
  graph: WorkflowGraph;
  enabled: boolean;
  triggerType: string;
  cronExpression: string | null;
  createdAt: string;
  updatedAt: string;
};

export type WorkflowRunPublic = {
  id: string;
  workflowId: string;
  status: string;
  output: unknown;
  startedAt: string;
  finishedAt: string | null;
};

export async function listWorkflows(): Promise<WorkflowPublic[]> {
  return apiFetch<WorkflowPublic[]>("/workflows", { method: "GET" });
}

export async function getWorkflow(id: string): Promise<WorkflowPublic> {
  return apiFetch<WorkflowPublic>(`/workflows/${id}`, { method: "GET" });
}

export async function createWorkflow(values: {
  name: string;
  graph: WorkflowGraph;
}): Promise<WorkflowPublic> {
  return apiFetch<WorkflowPublic>("/workflows", { method: "POST", body: values });
}

export async function updateWorkflow(
  id: string,
  values: {
    name?: string;
    graph?: WorkflowGraph;
    enabled?: boolean;
    triggerType?: string;
    cronExpression?: string | null;
  },
): Promise<WorkflowPublic> {
  return apiFetch<WorkflowPublic>(`/workflows/${id}`, { method: "PUT", body: values });
}

export async function deleteWorkflow(id: string): Promise<void> {
  return apiFetch<void>(`/workflows/${id}`, { method: "DELETE" });
}

export async function runWorkflow(id: string): Promise<WorkflowRunPublic> {
  return apiFetch<WorkflowRunPublic>(`/workflows/${id}/run`, { method: "POST" });
}

export async function listWorkflowRuns(id: string): Promise<WorkflowRunPublic[]> {
  return apiFetch<WorkflowRunPublic[]>(`/workflows/${id}/runs`, { method: "GET" });
}

export type ToolPublic = {
  name: string;
  description: string;
  // JSON Schema for this tool's input model
  parameters_schema?: unknown;
};

export async function listTools(): Promise<ToolPublic[]> {
  return apiFetch<ToolPublic[]>("/tools", { method: "GET" });
}
