import { apiFetch } from "@/lib/api";

import type { AgentTemplatePublic, WorkflowTemplatePublic } from "../types/library-types";

export async function listAgentLibrary(): Promise<AgentTemplatePublic[]> {
  return apiFetch<AgentTemplatePublic[]>("/agent-library", { method: "GET" });
}

export async function publishTemplate(values: {
  name: string;
  description: string;
  systemPrompt?: string | null;
  defaultEnabledToolNames: string[];
  defaultEnabledSkillNames: string[];
  visibility: "public" | "private";
}): Promise<AgentTemplatePublic> {
  return apiFetch<AgentTemplatePublic>("/agent-library", { method: "POST", body: values });
}

export async function addTemplateToWorkspace(templateId: string): Promise<{ agentId: string }> {
  return apiFetch<{ agentId: string }>(`/agent-library/${encodeURIComponent(templateId)}/add`, {
    method: "POST",
  });
}

export async function listWorkflowLibrary(): Promise<WorkflowTemplatePublic[]> {
  return apiFetch<WorkflowTemplatePublic[]>("/workflow-library", { method: "GET" });
}

export async function addWorkflowTemplateToWorkspace(templateId: string): Promise<{ workflowId: string }> {
  return apiFetch<{ workflowId: string }>(`/workflow-library/${encodeURIComponent(templateId)}/add`, {
    method: "POST",
  });
}

export async function publishWorkflowAsTemplate(
  workflowId: string,
  values: { name: string; description: string; category: string },
): Promise<WorkflowTemplatePublic> {
  return apiFetch<WorkflowTemplatePublic>(
    `/workflow-library?workflow_id=${encodeURIComponent(workflowId)}`,
    { method: "POST", body: values },
  );
}

// ── Library metrics ───────────────────────────────────────────────────

export type LibraryAddMetricItem = {
  templateId: string;
  addCount: number;
};

export type LibraryAddMetricsResponse = {
  items: LibraryAddMetricItem[];
};

export async function getAgentLibraryMetrics(): Promise<LibraryAddMetricsResponse> {
  return apiFetch<LibraryAddMetricsResponse>("/agent-library/metrics/adds", { method: "GET" });
}

export async function getWorkflowLibraryMetrics(): Promise<LibraryAddMetricsResponse> {
  return apiFetch<LibraryAddMetricsResponse>("/workflow-library/metrics/adds", { method: "GET" });
}

