import { apiFetch } from "@/lib/api";

import type { NotionNangoStatus } from "../types/notion-nango-types";

export async function getNotionStatus(): Promise<NotionNangoStatus> {
  return apiFetch<NotionNangoStatus>("/integrations/notion/status", { method: "GET" });
}

export async function createNotionConnectSession(): Promise<{ sessionToken: string }> {
  return apiFetch<{ sessionToken: string }>("/integrations/notion/connect-session", { method: "POST" });
}

export async function createNotionReconnectSession(): Promise<{ sessionToken: string }> {
  return apiFetch<{ sessionToken: string }>("/integrations/notion/reconnect-session", { method: "POST" });
}

export async function disconnectNotion(): Promise<void> {
  return apiFetch<void>("/integrations/notion/disconnect", { method: "DELETE" });
}

export async function saveNotionConnection(connectionId: string): Promise<void> {
  return apiFetch<void>("/integrations/notion/connection", {
    method: "POST",
    body: {connectionId},
  });
}
