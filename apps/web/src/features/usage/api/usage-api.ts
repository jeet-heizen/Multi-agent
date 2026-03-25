import { apiFetch } from "@/lib/api";

export type UsageCategoryBreakdown = {
  category: string;
  inputTokens: number;
  outputTokens: number;
  totalTokens: number;
  costCents: number;
  count: number;
};

export type UsageTimeSeriesPoint = {
  date: string; // YYYY-MM-DD
  inputTokens: number;
  outputTokens: number;
  totalTokens: number;
  costCents: number;
};

export type UserUsageSummary = {
  days: number;
  category: string | null;
  conversationId: string | null;
  agentId: string | null;
  totalInputTokens: number;
  totalOutputTokens: number;
  totalTokens: number;
  totalCostCents: number;
  byCategory: UsageCategoryBreakdown[];
  timeSeries: UsageTimeSeriesPoint[];
};

export type TokenUsageLogPublicUser = {
  id: string;
  category: string;
  provider: string;
  model: string;
  inputTokens: number;
  outputTokens: number;
  totalTokens: number;
  costCents: number;
  createdAt: string;
  conversationId: string | null;
  agentId: string | null;
};

export type UserUsageDetails = {
  totalCount: number;
  logs: TokenUsageLogPublicUser[];
};

export type ProviderModelUsage = {
  provider: string;
  model: string;
  inputTokens: number;
  outputTokens: number;
  totalTokens: number;
  inputCostCents: number;
  outputCostCents: number;
  totalCostCents: number;
  requestCount: number;
  requestShare: number;
};

export type ProvidersUsageResponse = {
  days: number;
  category: string | null;
  rows: ProviderModelUsage[];
};

export type UsageTimeSeriesExtendedPoint = {
  date: string;
  inputTokens: number;
  outputTokens: number;
  totalTokens: number;
  inputCostCents: number;
  outputCostCents: number;
  totalCostCents: number;
  chatCount: number;
  workflowCount: number;
  cronCount: number;
  cronCostCents: number;
  onDemandCostCents: number;
};

export type UsageTimeSeriesResponse = {
  days: number;
  category: string | null;
  points: UsageTimeSeriesExtendedPoint[];
};

export type ChatConversationUsage = {
  conversationId: string;
  title: string | null;
  channel: string | null;
  totalTokens: number;
  totalCostCents: number;
  requestCount: number;
  firstAt: string | null;
  lastAt: string | null;
};

export type WorkflowRunUsage = {
  workflowId: string;
  name: string;
  runCount: number;
  totalTokens: number | null;
  totalCostCents: number | null;
};

export type CapabilityUsageResponse = {
  days: number;
  chats: { totalChats: number; conversations: ChatConversationUsage[] };
  workflows: { totalWorkflowRuns: number; workflows: WorkflowRunUsage[] };
  skills: { rows: { skill: string; invocationCount: number; totalTokens: number | null; totalCostCents: number | null }[] };
};

export async function getUsageSummary(params: {
  days?: number;
  category?: string;
  conversationId?: string;
  agentId?: string;
}): Promise<UserUsageSummary> {
  const q = new URLSearchParams();
  if (params.days) q.set("days", String(params.days));
  if (params.category) q.set("category", params.category);
  if (params.conversationId) q.set("conversation_id", params.conversationId);
  if (params.agentId) q.set("agent_id", params.agentId);
  const qs = q.toString();
  return apiFetch<UserUsageSummary>(`/me/usage${qs ? `?${qs}` : ""}`, { method: "GET" });
}

export async function getUsageDetails(params: {
  days?: number;
  category?: string;
  conversationId?: string;
  agentId?: string;
  limit?: number;
  offset?: number;
}): Promise<UserUsageDetails> {
  const q = new URLSearchParams();
  if (params.days) q.set("days", String(params.days));
  if (params.category) q.set("category", params.category);
  if (params.conversationId) q.set("conversation_id", params.conversationId);
  if (params.agentId) q.set("agent_id", params.agentId);
  if (params.limit) q.set("limit", String(params.limit));
  if (params.offset) q.set("offset", String(params.offset));
  const qs = q.toString();
  return apiFetch<UserUsageDetails>(`/me/usage/details${qs ? `?${qs}` : ""}`, { method: "GET" });
}

export async function getUsageProviders(params: { days?: number; category?: string }): Promise<ProvidersUsageResponse> {
  const q = new URLSearchParams();
  if (params.days) q.set("days", String(params.days));
  if (params.category) q.set("category", params.category);
  const qs = q.toString();
  return apiFetch<ProvidersUsageResponse>(`/me/usage/providers${qs ? `?${qs}` : ""}`, { method: "GET" });
}

export async function getUsageTimeSeries(params: {
  days?: number;
  category?: string;
  tzOffset?: number;
}): Promise<UsageTimeSeriesResponse> {
  const q = new URLSearchParams();
  if (params.days) q.set("days", String(params.days));
  if (params.category) q.set("category", params.category);
  if (params.tzOffset !== undefined) q.set("tz_offset", String(params.tzOffset));
  const qs = q.toString();
  return apiFetch<UsageTimeSeriesResponse>(`/me/usage/time-series${qs ? `?${qs}` : ""}`, { method: "GET" });
}

export async function getUsageCapabilities(params: { days?: number }): Promise<CapabilityUsageResponse> {
  const q = new URLSearchParams();
  if (params.days) q.set("days", String(params.days));
  const qs = q.toString();
  return apiFetch<CapabilityUsageResponse>(`/me/usage/capabilities${qs ? `?${qs}` : ""}`, { method: "GET" });
}

// --- Invocation rankings (UsageEvent-based) ---

export type RankedItem = {
  name: string;
  count: number;
};

export type RankedIdItem = {
  id: string;
  name: string | null;
  count: number;
};

export type UsageRankingsResponse = {
  days: number;
  tools: RankedItem[];
  skills: RankedItem[];
  workflows: RankedIdItem[];
  cronJobs: RankedIdItem[];
  subagents: RankedIdItem[];
};

export async function getUsageRankings(params: { days?: number }): Promise<UsageRankingsResponse> {
  const q = new URLSearchParams();
  if (params.days) q.set("days", String(params.days));
  const qs = q.toString();
  return apiFetch<UsageRankingsResponse>(`/me/usage/rankings${qs ? `?${qs}` : ""}`, { method: "GET" });
}

// --- X API Usage ---

export type XApiUsagePoint = {
  date: string;
  costDollars: number;
  marginDollars: number;
  count: number;
};

export type XApiUsageTimeSeriesResponse = {
  days: number;
  points: XApiUsagePoint[];
};

export type XApiUsageSummary = {
  days: number;
  totalCostDollars: number;
  totalMarginDollars: number;
  totalCalls: number;
};

export type XApiTokenUsageLogPublicUser = {
  id: string;
  operation: string;
  costDollars: number;
  marginDollars: number;
  createdAt: string;
  conversationId: string | null;
  agentId: string | null;
  meta: Record<string, unknown> | null;
};

export type XApiUsageDetails = {
  totalCount: number;
  logs: XApiTokenUsageLogPublicUser[];
};

export async function getXApiUsageTimeSeries(params: {
  days?: number;
}): Promise<XApiUsageTimeSeriesResponse> {
  const q = new URLSearchParams();
  if (params.days) q.set("days", String(params.days));
  const qs = q.toString();
  return apiFetch<XApiUsageTimeSeriesResponse>(`/me/usage/x-api-time-series${qs ? `?${qs}` : ""}`, { method: "GET" });
}

export async function getXApiUsageSummary(params: {
  days?: number;
}): Promise<XApiUsageSummary> {
  const q = new URLSearchParams();
  if (params.days) q.set("days", String(params.days));
  const qs = q.toString();
  return apiFetch<XApiUsageSummary>(`/me/usage/x-api-summary${qs ? `?${qs}` : ""}`, { method: "GET" });
}

export async function getXApiUsageDetails(params: {
  days?: number;
  limit?: number;
  offset?: number;
}): Promise<XApiUsageDetails> {
  const q = new URLSearchParams();
  if (params.days) q.set("days", String(params.days));
  if (params.limit) q.set("limit", String(params.limit));
  if (params.offset) q.set("offset", String(params.offset));
  const qs = q.toString();
  return apiFetch<XApiUsageDetails>(`/me/usage/x-api/details${qs ? `?${qs}` : ""}`, { method: "GET" });
}
