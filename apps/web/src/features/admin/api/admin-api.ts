import { apiFetch } from "@/lib/api";

import type { AgentTemplatePublic } from "@/features/library/types/library-types";

export type AdminUserPublic = {
  id: string;
  email: string;
  plan: string;
  balance: number;  // USD balance
  creditsResetAt: string;
  createdAt: string;
};

export type AdminUsageUserSummary = {
  userId: string;
  email: string;
  totalInputTokens: number;
  totalOutputTokens: number;
  totalTokens: number;
  totalCostCents: number;
  logCount: number;
  firstAt: string | null;
  lastAt: string | null;
};

export type AdminUsageConversationSummary = {
  conversationId: string;
  title: string | null;
  channel: string | null;
  totalInputTokens: number;
  totalOutputTokens: number;
  totalTokens: number;
  totalCostCents: number;
  logCount: number;
  firstAt: string | null;
  lastAt: string | null;
};

export type TokenUsageLogPublic = {
  id: string;
  userId: string;
  conversationId: string | null;
  agentId: string | null;
  provider: string;
  model: string;
  inputTokens: number;
  outputTokens: number;
  totalTokens: number;
  costCents: number;
  serviceCostCents: number;
  reason: string;
  createdAt: string;
};

export type AdminUsageUserDetail = {
  userId: string;
  email: string;
  totalInputTokens: number;
  totalOutputTokens: number;
  totalTokens: number;
  totalCostCents: number;
  logCount: number;
  conversations: AdminUsageConversationSummary[];
  logs: TokenUsageLogPublic[];
};

export async function adminListUsers(skip = 0, limit = 50): Promise<AdminUserPublic[]> {
  return apiFetch<AdminUserPublic[]>(`/admin/users?skip=${skip}&limit=${limit}`, { method: "GET" });
}

export async function adminUpdateUser(
  userId: string,
  data: { plan?: string; balance?: number },
): Promise<AdminUserPublic> {
  return apiFetch<AdminUserPublic>(`/admin/users/${encodeURIComponent(userId)}`, {
    method: "PATCH",
    body: data,
  });
}

export async function adminListTemplates(): Promise<AgentTemplatePublic[]> {
  return apiFetch<AgentTemplatePublic[]>("/admin/agent-library", { method: "GET" });
}

export async function adminGetTemplate(templateId: string): Promise<AgentTemplatePublic> {
  return apiFetch<AgentTemplatePublic>(`/admin/agent-library/${encodeURIComponent(templateId)}`, {
    method: "GET",
  });
}

export async function adminCreateTemplate(values: {
  name: string;
  description: string;
  systemPrompt?: string | null;
  defaultEnabledToolNames: string[];
  defaultEnabledSkillNames: string[];
  visibility: "public" | "private";
}): Promise<AgentTemplatePublic> {
  return apiFetch<AgentTemplatePublic>("/admin/agent-library", { method: "POST", body: values });
}

export async function adminUpdateTemplate(
  templateId: string,
  values: {
    name?: string;
    description?: string;
    systemPrompt?: string | null;
    defaultEnabledToolNames?: string[];
    defaultEnabledSkillNames?: string[];
    visibility?: "public" | "private";
  },
): Promise<AgentTemplatePublic> {
  return apiFetch<AgentTemplatePublic>(
    `/admin/agent-library/${encodeURIComponent(templateId)}`,
    { method: "PATCH", body: values },
  );
}

export async function adminDeleteTemplate(templateId: string): Promise<void> {
  return apiFetch<void>(`/admin/agent-library/${encodeURIComponent(templateId)}`, {
    method: "DELETE",
  });
}

export async function adminListUsage(days = 30): Promise<AdminUsageUserSummary[]> {
  return apiFetch<AdminUsageUserSummary[]>(`/admin/usage?days=${days}`, { method: "GET" });
}

export async function adminGetUserUsage(
  userId: string,
  days = 30,
  logsLimit = 500,
): Promise<AdminUsageUserDetail> {
  return apiFetch<AdminUsageUserDetail>(
    `/admin/usage/${encodeURIComponent(userId)}?days=${days}&logs_limit=${logsLimit}`,
    { method: "GET" },
  );
}

export type WorkflowBuilderIssuePublic = {
  id: string;
  workflowId: string;
  runId: string;
  runStatus: string;
  classification: string;
  patchApplied: boolean;
  issues: Array<{
    issue_type?: string;
    node_type?: string;
    node_label?: string;
    error_type?: string | null;
    error_category?: string | null;
  }>;
  explanation: string | null;
  fixInstruction: string | null;
  requiredAction: string | null;
  workflowName: string | null;
  createdAt: string;
};

export async function adminListWorkflowBuilderIssues(
  limit = 100,
): Promise<WorkflowBuilderIssuePublic[]> {
  return apiFetch<WorkflowBuilderIssuePublic[]>(
    `/admin/workflow-builder-issues?limit=${limit}`,
    { method: "GET" },
  );
}
