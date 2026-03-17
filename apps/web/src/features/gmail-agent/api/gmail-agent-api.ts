import { apiFetch } from "@/lib/api";
import type { GmailAgentSettings, RunResult } from "../types/gmail-agent-types";

export function getGmailAgentSettings(): Promise<GmailAgentSettings> {
  return apiFetch<GmailAgentSettings>("/gmail-agent/settings");
}

export function updateGmailAgentSettings(
  data: Partial<GmailAgentSettings>,
): Promise<GmailAgentSettings> {
  return apiFetch<GmailAgentSettings>("/gmail-agent/settings", {
    method: "PUT",
    body: data,
  });
}

export function runGmailLabeling(): Promise<RunResult> {
  return apiFetch<RunResult>("/gmail-agent/run-labeling", { method: "POST" });
}

export function runGmailDraftingAction(): Promise<RunResult> {
  return apiFetch<RunResult>("/gmail-agent/run-drafting/action", { method: "POST" });
}

export function runGmailDraftingFollowup(): Promise<RunResult> {
  return apiFetch<RunResult>("/gmail-agent/run-drafting/followup", { method: "POST" });
}
