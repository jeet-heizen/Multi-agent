import { apiFetch } from "@/lib/api";

import type { AgentPublic } from "../types/agents-types";

export type ProviderModelsMap = Record<string, string[]>;

export async function listAgents(): Promise<AgentPublic[]> {
  return apiFetch<AgentPublic[]>("/agents", { method: "GET" });
}

export async function createAgent(values: {
  name: string;
  kind?: "sub" | "main";
  systemPrompt?: string | null;
  provider?: string | null;
  model?: string | null;
}): Promise<AgentPublic> {
  return apiFetch<AgentPublic>("/agents", { method: "POST", body: values });
}

export async function updateAgent(
  agentId: string,
  values: Partial<
    Pick<AgentPublic, "name" | "systemPrompt" | "enabledToolNames" | "enabledSkillNames" | "provider" | "model">
  > & { clearModel?: boolean },
): Promise<AgentPublic> {
  return apiFetch<AgentPublic>(`/agents/${encodeURIComponent(agentId)}`, {
    method: "PATCH",
    body: values,
  });
}

export async function deleteAgent(agentId: string): Promise<void> {
  return apiFetch<void>(`/agents/${encodeURIComponent(agentId)}`, { method: "DELETE" });
}

export async function listProviders(): Promise<ProviderModelsMap> {
  return apiFetch<ProviderModelsMap>("/agents/providers", { method: "GET" });
}

export async function getFavoriteAgentIds(): Promise<string[]> {
  return apiFetch<string[]>("/agents/favorites", { method: "GET" });
}

export async function setFavoriteAgentIds(agentIds: string[]): Promise<string[]> {
  return apiFetch<string[]>("/agents/favorites", { method: "PUT", body: { agentIds } });
}
