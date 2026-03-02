import { apiFetch } from "@/lib/api";

import type { AgentTemplatePublic } from "../types/library-types";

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

