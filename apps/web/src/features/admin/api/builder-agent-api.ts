import { apiFetch } from "@/lib/api";
import { getAccessToken } from "@/features/auth/utils/token-storage";

const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

// ── Types ────────────────────────────────────────────────────────────────────

export type BuilderPersonaPublic = {
  id: string;
  name: string;
  systemPrompt: string;
  email: string;
  createdAt: string;
  updatedAt: string;
};

export type BuilderPersonaCreateRequest = {
  name: string;
  systemPrompt: string;
  email: string;
  password: string;
};

export type BuilderPersonaUpdateRequest = Partial<BuilderPersonaCreateRequest>;

export type BuilderAgentRunEvent =
  | { type: "status"; status: string; content?: string }
  | { type: "message"; role: "user" | "assistant"; content: string }
  | { type: "done"; content: string }
  | { type: "error"; content: string };

// ── CRUD ─────────────────────────────────────────────────────────────────────

export async function listBuilderPersonas(): Promise<BuilderPersonaPublic[]> {
  return apiFetch<BuilderPersonaPublic[]>("/admin/builder-personas");
}

export async function createBuilderPersona(
  data: BuilderPersonaCreateRequest,
): Promise<BuilderPersonaPublic> {
  return apiFetch<BuilderPersonaPublic>("/admin/builder-personas", {
    method: "POST",
    body: data,
  });
}

export async function updateBuilderPersona(
  id: string,
  data: BuilderPersonaUpdateRequest,
): Promise<BuilderPersonaPublic> {
  return apiFetch<BuilderPersonaPublic>(`/admin/builder-personas/${id}`, {
    method: "PATCH",
    body: data,
  });
}

export async function deleteBuilderPersona(id: string): Promise<void> {
  return apiFetch<void>(`/admin/builder-personas/${id}`, { method: "DELETE" });
}

// ── Run (SSE streaming) ───────────────────────────────────────────────────────

export async function* runBuilderPersona(
  id: string,
): AsyncGenerator<BuilderAgentRunEvent> {
  const token = getAccessToken();
  const res = await fetch(`${BASE}/admin/builder-personas/${id}/run`, {
    method: "POST",
    headers: {
      "content-type": "application/json",
      ...(token ? { authorization: `Bearer ${token}` } : {}),
    },
    cache: "no-store",
  });

  if (!res.ok || !res.body) {
    const text = await res.text().catch(() => "");
    throw new Error(text || res.statusText);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";

    for (const line of lines) {
      if (!line.startsWith("data:")) continue;
      const payload = line.slice("data:".length).trim();
      if (!payload) continue;
      try {
        yield JSON.parse(payload) as BuilderAgentRunEvent;
      } catch {
        // skip malformed
      }
    }
  }
}
