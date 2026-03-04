import { apiFetch } from "@/lib/api";

import type { AgentTemplatePublic } from "@/features/library/types/library-types";

export type AdminUserPublic = {
  id: string;
  email: string;
  plan: string;
  credits: number;
  creditsResetAt: string;
  createdAt: string;
};

export async function adminListUsers(skip = 0, limit = 50): Promise<AdminUserPublic[]> {
  return apiFetch<AdminUserPublic[]>(`/admin/users?skip=${skip}&limit=${limit}`, { method: "GET" });
}

export async function adminUpdateUser(
  userId: string,
  data: { plan?: string; credits?: number },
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
