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
    variables?: Record<string, string>;
    // Execution status overlay (populated after a run)
    executionStatus?: "completed" | "failed" | "evaluated" | "running";
    executionOutput?: unknown;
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
  output: Record<string, NodeOutput> | null;
  startedAt: string;
  finishedAt: string | null;
};

export type NodeOutput = {
  status: "completed" | "failed" | "evaluated";
  output?: unknown;
  error?: string;
  error_type?: string;
  condition?: string;
  result?: boolean;
};

// JSON Schema types for tool parameters
export type JsonSchemaProperty = {
  type?: string | string[];
  description?: string;
  default?: unknown;
  enum?: unknown[];
  pattern?: string;
  minLength?: number;
  maxLength?: number;
  minimum?: number;
  maximum?: number;
  items?: JsonSchemaProperty;
  properties?: Record<string, JsonSchemaProperty>;
  anyOf?: JsonSchemaProperty[];
  $ref?: string;
};

export type JsonSchema = {
  type?: string;
  properties?: Record<string, JsonSchemaProperty>;
  required?: string[];
  description?: string;
  $defs?: Record<string, JsonSchemaProperty>;
};

export type ToolPublic = {
  name: string;
  description: string;
  parameters_schema: JsonSchema;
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
  triggerType?: string;
  cronExpression?: string | null;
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

export async function runWorkflow(
  id: string,
  variables?: Record<string, string>,
): Promise<WorkflowRunPublic> {
  return apiFetch<WorkflowRunPublic>(`/workflows/${id}/run`, {
    method: "POST",
    body: variables ? { variables } : {},
  });
}

export async function listWorkflowRuns(id: string): Promise<WorkflowRunPublic[]> {
  return apiFetch<WorkflowRunPublic[]>(`/workflows/${id}/runs`, { method: "GET" });
}

export async function listTools(): Promise<ToolPublic[]> {
  return apiFetch<ToolPublic[]>("/tools", { method: "GET" });
}
