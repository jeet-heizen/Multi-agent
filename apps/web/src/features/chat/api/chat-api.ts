import { runtimeEnv } from "@/lib/runtime-env";
import { ApiError } from "@/lib/api";
import { apiFetch } from "@/lib/api";
import { getAccessToken } from "@/features/auth/utils/token-storage";

import type { AttachmentItem, Artifact, BrowserPanelCloseEvent, BrowserPanelEvent, ConversationPublic, MessagePublic } from "../types/chat-types";

export async function listConversations(): Promise<ConversationPublic[]> {
  return apiFetch<ConversationPublic[]>("/conversations", { method: "GET" });
}

export async function createConversation(values: {
  agentId: string;
  title?: string | null;
}): Promise<ConversationPublic> {
  return apiFetch<ConversationPublic>("/conversations", { method: "POST", body: values });
}

export async function renameConversation(conversationId: string, title: string): Promise<ConversationPublic> {
  return apiFetch<ConversationPublic>(`/conversations/${conversationId}`, { method: "PATCH", body: { title } });
}

export async function deleteConversation(conversationId: string): Promise<void> {
  await apiFetch<void>(`/conversations/${conversationId}`, { method: "DELETE" });
}

export async function listMessages(conversationId: string): Promise<MessagePublic[]> {
  return apiFetch<MessagePublic[]>(`/conversations/${conversationId}/messages`, { method: "GET" });
}

export type MentionItem = { type: "page" | "workflow" | "agent"; id: string; name: string };
export type MentionSuggestion = MentionItem & { pinned: boolean; recent: boolean };
export type RunTurnParams = { conversationId: string; content: string; mentions?: MentionItem[]; attachments?: AttachmentItem[] };

export async function getMentionSuggestions(): Promise<MentionSuggestion[]> {
  return apiFetch<MentionSuggestion[]>("/mentions/suggestions", { method: "GET" });
}

export async function putMentionFavorites(type: "page" | "workflow" | "agent", ids: string[]): Promise<string[]> {
  const segment = type === "page" ? "pages" : type === "workflow" ? "workflows" : "agents";
  return apiFetch<string[]>(`/mentions/${segment}/favorites`, { method: "PUT", body: { ids } });
}

export async function getMentionFavorites(type: "page" | "workflow" | "agent"): Promise<string[]> {
  const segment = type === "page" ? "pages" : type === "workflow" ? "workflows" : "agents";
  return apiFetch<string[]>(`/mentions/${segment}/favorites`, { method: "GET" });
}

export async function uploadFile(file: File): Promise<AttachmentItem> {
  const baseUrl = runtimeEnv("NEXT_PUBLIC_API_URL", "http://localhost:8000");
  const token = getAccessToken();
  if (!token) throw new ApiError("Not authenticated", 401);

  const form = new FormData();
  form.append("file", file);

  const res = await fetch(`${baseUrl}/uploads`, {
    method: "POST",
    headers: { authorization: `Bearer ${token}` },
    body: form,
  });

  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw new ApiError(text || res.statusText, res.status);
  }

  return res.json() as Promise<AttachmentItem>;
}

export function getUploadUrl(uploadId: string): string {
  const baseUrl = runtimeEnv("NEXT_PUBLIC_API_URL", "http://localhost:8000");
  const token = getAccessToken();
  return `${baseUrl}/uploads/${uploadId}${token ? `?token=${encodeURIComponent(token)}` : ""}`;
}
export type StreamEvent =
  | { type: "token"; value: string }
  | { type: "replace"; value: string }
  | { type: "title"; value: string }
  | { type: "tool_start"; tool: string; args?: Record<string, unknown> }
  | { type: "tool_end"; tool: string }
  | { type: "delegate_start"; agent: string; task: string }
  | { type: "delegate_end"; agent: string }
  | { type: "artifact"; artifact: Artifact }
  | BrowserPanelEvent
  | BrowserPanelCloseEvent
  | { type: "done" };

export async function* runTurnStream(params: RunTurnParams): AsyncGenerator<StreamEvent> {
  const baseUrl = runtimeEnv("NEXT_PUBLIC_API_URL", "http://localhost:8000");
  const token = getAccessToken();
  if (!token) throw new ApiError("Not authenticated", 401);

  const res = await fetch(`${baseUrl}/conversations/${params.conversationId}/run`, {
    method: "POST",
    headers: {
      "content-type": "application/json",
      authorization: `Bearer ${token}`,
    },
    body: JSON.stringify({ content: params.content, mentions: params.mentions ?? [], attachments: params.attachments ?? [] }),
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
      if (data.startsWith("[REPLACE]")) {
        yield { type: "replace", value: data.slice("[REPLACE]".length) };
        continue;
      }
      if (data.startsWith("[TITLE]")) {
        yield { type: "title", value: data.slice("[TITLE]".length) };
        continue;
      }
      if (data.startsWith("[ARTIFACT]")) {
        try {
          const artifact = JSON.parse(data.slice("[ARTIFACT]".length)) as Artifact;
          yield { type: "artifact" as const, artifact };
        } catch { /* ignore malformed artifact */ }
        continue;
      }
      if (data.startsWith("[EVENT]")) {
        try {
          const parsed = JSON.parse(data.slice("[EVENT]".length));
          yield parsed as StreamEvent;
        } catch {
          // ignore malformed events
        }
        continue;
      }
      if (data.startsWith("[BROWSER_PANEL_CLOSE]")) {
        yield { type: "browser_panel_close" } satisfies BrowserPanelCloseEvent;
        continue;
      }
      if (data.startsWith("[BROWSER_PANEL]")) {
        try {
          const parsed = JSON.parse(data.slice("[BROWSER_PANEL]".length));
          yield { type: "browser_panel", viewer_url: parsed.viewer_url } satisfies BrowserPanelEvent;
        } catch { /* ignore malformed */ }
        continue;
      }
      if (data) yield { type: "token", value: data };
    }
  }
}

