import { runtimeEnv } from "@/lib/runtime-env";
import { apiFetch } from "@/lib/api";
import { getAccessToken } from "@/features/auth/utils/token-storage";
import { ApiError } from "@/lib/api";

import type {
  PageCreatePayload,
  PageDetailPublic,
  PageEditStreamEvent,
  PagePublic,
  PageUpdatePayload,
} from "../types/pages-types";

export type PageWizardQuestion = { text: string; options: string[] };

export async function generatePageClarifications(description: string): Promise<PageWizardQuestion[]> {
  const res = await apiFetch<{ questions: PageWizardQuestion[] }>("/pages/clarify", {
    method: "POST",
    body: { description },
  });
  return res.questions;
}

export async function listPages(): Promise<PagePublic[]> {
  return apiFetch<PagePublic[]>("/pages", { method: "GET" });
}

export async function createPage(payload: PageCreatePayload): Promise<PageDetailPublic> {
  return apiFetch<PageDetailPublic>("/pages", { method: "POST", body: payload });
}

export async function getPage(pageId: string): Promise<PageDetailPublic> {
  return apiFetch<PageDetailPublic>(`/pages/${pageId}`, { method: "GET" });
}

export async function updatePage(pageId: string, payload: PageUpdatePayload): Promise<PageDetailPublic> {
  return apiFetch<PageDetailPublic>(`/pages/${pageId}`, { method: "PATCH", body: payload });
}

export async function deletePage(pageId: string): Promise<void> {
  await apiFetch<void>(`/pages/${pageId}`, { method: "DELETE" });
}

export async function* streamPageEdit(
  pageId: string,
  instruction: string,
): AsyncGenerator<PageEditStreamEvent> {
  const baseUrl = runtimeEnv("NEXT_PUBLIC_API_URL", "http://localhost:8000");
  const token = getAccessToken();
  if (!token) throw new ApiError("Not authenticated", 401);

  const res = await fetch(`${baseUrl}/pages/${pageId}/edit`, {
    method: "POST",
    headers: {
      "content-type": "application/json",
      authorization: `Bearer ${token}`,
    },
    body: JSON.stringify({ instruction }),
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
      if (data.startsWith("[ERROR]")) {
        yield { type: "error", message: data.slice("[ERROR]".length) };
        return;
      }
      if (data) {
        yield { type: "token", value: data };
      }
    }
  }
}
