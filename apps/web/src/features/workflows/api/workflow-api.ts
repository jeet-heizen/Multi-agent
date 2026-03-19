import { apiFetch, ApiError } from "@/lib/api";
import { getAccessToken } from "@/features/auth/utils/token-storage";

export type ApiHeader = { key: string; value: string };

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
    // api_call node fields
    url?: string;
    method?: string;
    apiHeaders?: ApiHeader[];
    bodyType?: "none" | "json" | "text";
    bodyContent?: string;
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
  description: string | null;
  graph: WorkflowGraph;
  enabled: boolean;
  triggerType: string;
  cronExpression: string | null;
  timezone: string | null;
  createdAt: string;
  updatedAt: string;
};

export type WorkflowRunPublic = {
  id: string;
  workflowId: string;
  status: string;
  output: Record<string, NodeOutput> | null;
  isTrial: boolean;
  startedAt: string;
  finishedAt: string | null;
};

export type WorkflowRunResponse = {
  run: WorkflowRunPublic;
  missingSecrets: string[];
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
  timezone?: string;
}): Promise<WorkflowPublic> {
  return apiFetch<WorkflowPublic>("/workflows", { method: "POST", body: values });
}

export async function updateWorkflow(
  id: string,
  values: {
    name?: string;
    description?: string | null;
    graph?: WorkflowGraph;
    enabled?: boolean;
    triggerType?: string;
    cronExpression?: string | null;
    timezone?: string;
  },
): Promise<WorkflowPublic> {
  return apiFetch<WorkflowPublic>(`/workflows/${id}`, { method: "PUT", body: values });
}

export async function generateWorkflowDescription(id: string): Promise<WorkflowPublic> {
  return apiFetch<WorkflowPublic>(`/workflows/${id}/generate-description`, { method: "POST" });
}

export async function deleteWorkflow(id: string): Promise<void> {
  return apiFetch<void>(`/workflows/${id}`, { method: "DELETE" });
}

export async function runWorkflow(
  id: string,
  variables?: Record<string, string>,
): Promise<WorkflowRunResponse> {
  return apiFetch<WorkflowRunResponse>(`/workflows/${id}/run`, {
    method: "POST",
    body: variables ? { variables } : {},
  });
}

export async function listWorkflowRuns(id: string): Promise<WorkflowRunPublic[]> {
  return apiFetch<WorkflowRunPublic[]>(`/workflows/${id}/runs`, { method: "GET" });
}

export async function rerunWorkflowNode(
  workflowId: string,
  runId: string,
  nodeId: string,
): Promise<NodeOutput> {
  return apiFetch<NodeOutput>(`/workflows/${workflowId}/runs/${runId}/rerun-node`, {
    method: "POST",
    body: { nodeId },
  });
}

export async function aiEditWorkflow(id: string, instruction: string): Promise<WorkflowPublic> {
  return apiFetch<WorkflowPublic>(`/workflows/${id}/ai-edit`, {
    method: "POST",
    body: { instruction },
  });
}

export type WizardQuestion = { text: string; options: string[] };

export async function generateWorkflowClarifications(description: string): Promise<WizardQuestion[]> {
  const res = await apiFetch<{ questions: WizardQuestion[] }>("/workflows/clarify", {
    method: "POST",
    body: { description },
  });
  return res.questions;
}

export async function listTools(): Promise<ToolPublic[]> {
  return apiFetch<ToolPublic[]>("/tools", { method: "GET" });
}

// ─── Workflow streaming types ────────────────────────────────────────────────

export type WorkflowStreamEvent =
  | { type: "node_start"; nodeId: string; nodeType: string }
  | { type: "node_done"; nodeId: string; status: "completed" | "failed" | "evaluated"; output: Record<string, unknown> }
  | { type: "run_done"; runId: string; status: string }
  | { type: "missing_secrets"; keys: string[] }
  | { type: "error"; message: string }
  | { type: "done" }
  | { type: "self_improve_start" }
  | { type: "self_improve_classifying" }
  | { type: "self_improve_fixing" }
  | { type: "self_improve_done"; outcome: "fixed" | "user_action_required" | "no_issues"; explanation: string; required_action?: string; patch_applied?: boolean }
  | { type: "self_improve_error"; message: string };

export async function* runWorkflowStream(
  id: string,
  variables?: Record<string, string>,
  dryRun = false,
): AsyncGenerator<WorkflowStreamEvent> {
  const baseUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
  const token = getAccessToken();
  if (!token) throw new ApiError("Not authenticated", 401);

  const res = await fetch(`${baseUrl}/workflows/${id}/run-stream`, {
    method: "POST",
    headers: {
      "content-type": "application/json",
      authorization: `Bearer ${token}`,
    },
    body: JSON.stringify({ ...(variables ? { variables } : {}), dry_run: dryRun }),
  });

  if (!res.ok || !res.body) {
    const text = await res.text().catch(() => "");
    throw new ApiError(text || res.statusText, res.status);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let idx: number;
    while ((idx = buffer.indexOf("\n\n")) >= 0) {
      const rawEvent = buffer.slice(0, idx);
      buffer = buffer.slice(idx + 2);

      const dataLine = rawEvent
        .split("\n")
        .map((l) => l.trim())
        .find((l) => l.startsWith("data:"));

      const data = dataLine ? dataLine.replace(/^data:\s?/, "") : "";
      if (data === "[DONE]") {
        yield { type: "done" };
        return;
      }
      if (data.startsWith("[EVENT]")) {
        try {
          const parsed = JSON.parse(data.slice("[EVENT]".length));
          yield parsed as WorkflowStreamEvent;
        } catch {
          // ignore malformed events
        }
      }
    }
  }
}
