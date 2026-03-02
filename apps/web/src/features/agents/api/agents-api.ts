import { apiFetch } from "@/lib/api";

import type { AgentPublic } from "../types/agents-types";

export async function listAgents(): Promise<AgentPublic[]> {
  return apiFetch<AgentPublic[]>("/agents", { method: "GET" });
}

export async function createAgent(values: {
  name: string;
  kind?: "sub" | "main";
  systemPrompt?: string | null;
}): Promise<AgentPublic> {
  return apiFetch<AgentPublic>("/agents", { method: "POST", body: values });
}

export async function updateAgent(
  agentId: string,
  values: Partial<Pick<AgentPublic, "name" | "systemPrompt" | "enabledToolNames" | "enabledSkillNames">>,
): Promise<AgentPublic> {
  return apiFetch<AgentPublic>(`/agents/${encodeURIComponent(agentId)}`, {
    method: "PATCH",
    body: values,
  });
}

