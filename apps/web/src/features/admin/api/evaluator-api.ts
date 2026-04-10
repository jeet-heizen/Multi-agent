import { apiFetch } from "@/lib/api";

export interface EvaluationRecord {
  id: string;
  runId: string;
  conversationId: string;
  userId: string;
  score: number | null;
  reason: string | null;
  intent: string | null;
  desiredBehavior: string | null;
  observedBehavior: string | null;
  diagnosisCategory: string | null;
  diagnosisSeverity: string | null;
  diagnosisIssue: string | null;
  diagnosisRootCause: string | null;
  diagnosisFix: string | null;
  diagnosisConfidence: number | null;
  flagsHasErrors: boolean | null;
  flagsAnomalyDetected: boolean | null;
  flagsPrematureExit: boolean | null;
  errorLogs: unknown | null;
  executionLogs: unknown | null;
  createdAt: string | null;
  updatedAt: string | null;
}

export interface EvaluatorFetchParams {
  run_id?: string;
  conversation_id?: string;
  user_id?: string;
  category?: string;
  severity?: string;
  start_time?: string;
  end_time?: string;
  limit?: number;
  page?: number;
  cursor?: string;
}

export interface EvaluatorFetchResponse {
  count: number;
  data: EvaluationRecord[];
  nextCursor: string | null;
}

export interface EvaluatorRunResponse {
  processed: number;
  results: Array<{
    runId: string;
    score?: number;
    category?: string;
    error?: string;
  }>;
}

export interface EvaluationChatMessage {
  role: "user" | "assistant";
  content: string;
}

export interface EvaluationChatResponse {
  answer: string;
}

const BASE = "/evaluator-agent";

export async function fetchEvaluations(
  params: EvaluatorFetchParams,
): Promise<EvaluatorFetchResponse> {
  const search = new URLSearchParams();
  if (params.run_id) search.set("run_id", params.run_id);
  if (params.conversation_id)
    search.set("conversation_id", params.conversation_id);
  if (params.user_id) search.set("user_id", params.user_id);
  if (params.category) search.set("category", params.category);
  if (params.severity) search.set("severity", params.severity);
  if (params.start_time) search.set("start_time", params.start_time);
  if (params.end_time) search.set("end_time", params.end_time);
  if (params.limit) search.set("limit", String(params.limit));
  if (params.page) search.set("page", String(params.page));
  if (params.cursor) search.set("cursor", params.cursor);

  return await apiFetch(`${BASE}/fetch?${search.toString()}`, {
    method: "GET",
  });
}

export async function runEvaluator(
  runId?: string,
): Promise<EvaluatorRunResponse> {
  const search = runId ? `?run_id=${encodeURIComponent(runId)}` : "";
  return await apiFetch(`${BASE}/run${search}`, {
    method: "POST",
  });
}

export async function chatWithEvaluation(
  runId: string,
  messages: EvaluationChatMessage[],
): Promise<EvaluationChatResponse> {
  return await apiFetch(`${BASE}/chat`, {
    method: "POST",
    body: {
      run_id: runId,
      messages,
    },
  });
}
