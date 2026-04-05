import { apiFetch } from "@/lib/api";

import type { SlackNangoStatus } from "../types/slack-nango-types";

export async function getSlackStatus(): Promise<SlackNangoStatus> {
  return apiFetch<SlackNangoStatus>("/integrations/slack/status", { method: "GET" });
}

export async function createSlackConnectSession(): Promise<{ sessionToken: string }> {
  return apiFetch<{ sessionToken: string }>("/integrations/slack/connect-session", { method: "POST" });
}

export async function createSlackReconnectSession(): Promise<{ sessionToken: string }> {
  return apiFetch<{ sessionToken: string }>("/integrations/slack/reconnect-session", { method: "POST" });
}

export async function disconnectSlack(): Promise<void> {
  return apiFetch<void>("/integrations/slack/disconnect", { method: "DELETE" });
}

export async function saveSlackConnection(connectionId: string): Promise<void> {
  return apiFetch<void>("/integrations/slack/connection", {
    method: "POST",
    body: { connectionId },
  });
}
