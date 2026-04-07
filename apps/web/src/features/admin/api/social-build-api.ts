import { runtimeEnv } from "@/lib/runtime-env";
import { apiFetch, ApiError } from "@/lib/api";
import { getAccessToken } from "@/features/auth/utils/token-storage";

// ── Types ────────────────────────────────────────────────────────────────────

export type QuestionSchema = { text: string; options: string[] };

export type BuildPlanJSON = {
  summary: string;
  workflow_name: string;
  trigger_type: "manual" | "cron";
  cron_expression: string | null;
  workflow_description: string;
};

export type AnalyzeResponse = {
  analysis: string;
  post_content: string;
  title: string;
  detected_platforms: string[];
  needs_research: boolean;
  research_snippets: string[];
  scrape_warning: boolean;
  scrape_error: string | null;
};

export type PlanResponse = {
  plan_markdown: string;
  plan_json: BuildPlanJSON;
};

export type BuildStreamEvent =
  | { type: "progress"; message: string }
  | { type: "workflow_start"; name: string }
  | { type: "workflow_done"; name: string; workflowId: string; workflowUrl: string }
  | { type: "build_complete"; createdAgentIds: string[]; createdWorkflowId: string | null; workflowUrl: string | null }
  | { type: "error"; message: string }
  | { type: "done" };

// ── API calls ────────────────────────────────────────────────────────────────

export async function socialBuildAnalyze(url: string, manualPostText?: string): Promise<AnalyzeResponse> {
  return apiFetch<AnalyzeResponse>("/admin/social-build/analyze", {
    method: "POST",
    body: { url, manual_post_text: manualPostText || null },
  });
}

export async function socialBuildQuestions(
  analysis: string,
  post_content: string,
  research_snippets: string[],
): Promise<QuestionSchema[]> {
  const res = await apiFetch<{ questions: QuestionSchema[] }>("/admin/social-build/questions", {
    method: "POST",
    body: { analysis, post_content, research_snippets },
  });
  return res.questions;
}

export async function socialBuildPlan(payload: {
  analysis: string;
  post_content: string;
  questions: QuestionSchema[];
  answers: string[];
  research_snippets: string[];
  target_user_id?: string;
}): Promise<PlanResponse> {
  return apiFetch<PlanResponse>("/admin/social-build/plan", {
    method: "POST",
    body: payload,
  });
}

export async function socialBuildRefinePlan(payload: {
  plan_markdown: string;
  plan_json: BuildPlanJSON;
  feedback: string;
  target_user_id?: string;
}): Promise<PlanResponse> {
  return apiFetch<PlanResponse>("/admin/social-build/plan", {
    method: "PUT",
    body: payload,
  });
}

export async function* socialBuildExecuteDirect(payload: {
  analysis: string;
  post_content: string;
  questions: QuestionSchema[];
  answers: string[];
  research_snippets: string[];
  target_user_id: string;
}): AsyncGenerator<BuildStreamEvent> {
  const baseUrl = runtimeEnv("NEXT_PUBLIC_API_URL", "http://localhost:8000");
  const token = getAccessToken();
  if (!token) throw new ApiError("Not authenticated", 401);

  const res = await fetch(`${baseUrl}/admin/social-build/build-direct`, {
    method: "POST",
    headers: {
      "content-type": "application/json",
      authorization: `Bearer ${token}`,
    },
    body: JSON.stringify(payload),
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
      const dataLine = rawEvent.split("\n").map((l) => l.trim()).find((l) => l.startsWith("data:"));
      const data = dataLine ? dataLine.replace(/^data:\s?/, "") : "";
      if (data === "[DONE]") { yield { type: "done" }; return; }
      if (data.startsWith("[EVENT]")) {
        try { yield JSON.parse(data.slice("[EVENT]".length)) as BuildStreamEvent; } catch { /* ignore */ }
      }
    }
  }
}

export async function* socialBuildExecute(
  plan_json: BuildPlanJSON,
  target_user_id: string,
): AsyncGenerator<BuildStreamEvent> {
  const baseUrl = runtimeEnv("NEXT_PUBLIC_API_URL", "http://localhost:8000");
  const token = getAccessToken();
  if (!token) throw new ApiError("Not authenticated", 401);

  const res = await fetch(`${baseUrl}/admin/social-build/build`, {
    method: "POST",
    headers: {
      "content-type": "application/json",
      authorization: `Bearer ${token}`,
    },
    body: JSON.stringify({ plan_json, target_user_id }),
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
      if (data.startsWith("[EVENT]")) {
        try {
          const parsed = JSON.parse(data.slice("[EVENT]".length));
          yield parsed as BuildStreamEvent;
        } catch {
          // ignore malformed events
        }
      }
    }
  }
}
