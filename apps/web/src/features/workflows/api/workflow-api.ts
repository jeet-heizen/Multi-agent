import { runtimeEnv } from "@/lib/runtime-env";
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
    // Marks this node's result as a workflow output, surfaced prominently in the run view
    isOutput?: boolean;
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
  totalCostDollars?: number | null;
  llmCostDollars?: number | null;
  xApiCostDollars?: number | null;
};

type WorkflowRunWire = WorkflowRunPublic & {
  // Back-compat with alternate server field naming
  total_cost_dollars?: number | string | null;
  llm_cost_dollars?: number | string | null;
  x_api_cost_dollars?: number | string | null;
};

function coerceNumber(v: unknown): number | null | undefined {
  if (v === undefined) return undefined;
  if (v === null) return null;
  if (typeof v === "number") return Number.isFinite(v) ? v : null;
  if (typeof v === "string") {
    const n = Number.parseFloat(v);
    return Number.isFinite(n) ? n : null;
  }
  return null;
}

function normalizeWorkflowRunCosts(run: WorkflowRunWire): WorkflowRunPublic {
  return {
    ...run,
    totalCostDollars: coerceNumber(run.totalCostDollars ?? run.total_cost_dollars),
    llmCostDollars: coerceNumber(run.llmCostDollars ?? run.llm_cost_dollars),
    xApiCostDollars: coerceNumber(run.xApiCostDollars ?? run.x_api_cost_dollars),
  };
}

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
  _input?: Record<string, unknown>;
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
  const res = await apiFetch<{ run: WorkflowRunWire; missingSecrets: string[] }>(`/workflows/${id}/run`, {
    method: "POST",
    body: variables ? { variables } : {},
  });

  return {
    ...res,
    run: normalizeWorkflowRunCosts(res.run),
  };
}

export async function listWorkflowRuns(id: string): Promise<WorkflowRunPublic[]> {
  const runs = await apiFetch<WorkflowRunWire[]>(`/workflows/${id}/runs`, { method: "GET" });
  return runs.map(normalizeWorkflowRunCosts);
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
  | { type: "node_progress"; nodeId: string; phase: string }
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

// ─── Smart Builder types ─────────────────────────────────────────────────────

export type BuilderQuestion = {
  id: string;
  text: string;
  options: string[];
};

export type BuilderEvent =
  | { type: "builder_start"; message: string }
  | { type: "thinking"; text: string }
  | { type: "clarification_needed"; questions: BuilderQuestion[] }
  | { type: "plan_ready"; plan: { nodes: BuilderPlanNode[]; trigger: string; cron_expression: string | null; name: string; description: string } }
  | { type: "node_building"; nodeId: string; label: string; nodeType: string }
  | { type: "node_ready"; nodeId: string; testResult: Record<string, unknown> }
  | { type: "node_failed"; nodeId: string; error: string }
  | { type: "workflow_ready"; workflowId: string; workflowUrl: string; name: string }
  | { type: "builder_done" }
  | { type: "error"; message: string }
  | { type: "done" };

export type BuilderPlanNode = {
  id: string;
  type: string;
  label: string;
  purpose?: string;
  toolName?: string;
  agentId?: string;
};

export async function startSmartBuilder(prompt: string): Promise<{ session_id: string }> {
  return apiFetch<{ session_id: string }>("/workflow-builder", {
    method: "POST",
    body: { prompt },
  });
}

export async function submitBuilderClarification(
  sessionId: string,
  answers: Record<string, string>,
): Promise<void> {
  await apiFetch<{ status: string }>(`/workflow-builder/${sessionId}/clarify`, {
    method: "POST",
    body: { answers },
  });
}

export async function* streamBuilderEvents(
  sessionId: string,
): AsyncGenerator<BuilderEvent> {
  const baseUrl = runtimeEnv("NEXT_PUBLIC_API_URL", "http://localhost:8000");
  const token = getAccessToken();
  if (!token) throw new ApiError("Not authenticated", 401);

  const res = await fetch(`${baseUrl}/workflow-builder/${sessionId}/stream`, {
    method: "GET",
    headers: { authorization: `Bearer ${token}` },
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
          yield parsed as BuilderEvent;
        } catch {
          // ignore malformed events
        }
      }
    }
  }
}

export async function* runWorkflowStream(
  id: string,
  variables?: Record<string, string>,
  dryRun = false,
): AsyncGenerator<WorkflowStreamEvent> {
  const baseUrl = runtimeEnv("NEXT_PUBLIC_API_URL", "http://localhost:8000");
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

  function parseEvent(rawEvent: string): WorkflowStreamEvent | null {
    try {
      const data = rawEvent
        .split("\n")
        .map((l) => l.trim())
        .filter((l) => l.startsWith("data:"))
        .map((l) => l.replace(/^data:\s?/, ""))
        .join("\n");

      if (!data) return null;

      if (data === "[DONE]") {
        return { type: "done" };
      }

      if (data.startsWith("[EVENT]")) {
        const parsed = JSON.parse(data.slice("[EVENT]".length));
        return parsed as WorkflowStreamEvent;
      }

      return null;
    } catch (e) {
      console.error("❌ Stream parse error:", {
        rawEvent,
        error: e,
      });
      return null;
    }
  }

  while (true) {
    const { done, value } = await reader.read();

    if (done) {
      break;
    }

    // Append decoded chunk
    buffer += decoder.decode(value, { stream: true });

    // Process all complete events
    let boundaryIndex: number;

    while ((boundaryIndex = buffer.indexOf("\n\n")) !== -1) {
      const rawEvent = buffer.slice(0, boundaryIndex);
      buffer = buffer.slice(boundaryIndex + 2);

      const parsed = parseEvent(rawEvent);

      if (parsed) {
        yield parsed;
        if (parsed.type === "done") return;
      }
    }
  }

  // 🔥 Flush any remaining buffer (VERY important)
  if (buffer.trim().length > 0) {
    const parsed = parseEvent(buffer);
    if (parsed) {
      yield parsed;
    } else {
      console.warn("⚠️ Unparsed leftover buffer:", buffer);
    }
  }
}
