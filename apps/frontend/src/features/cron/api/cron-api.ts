import { apiFetch } from "@/lib/api";

export type CronJobPublic = {
  id: string;
  agentId: string;
  name: string;
  cronExpression: string;
  prompt: string;
  enabled: boolean;
  lastRunAt: string | null;
  createdAt: string;
  updatedAt: string;
};

export type CronJobCreateValues = {
  agentId: string;
  name: string;
  cronExpression: string;
  prompt: string;
};

export async function listCronJobs(): Promise<CronJobPublic[]> {
  return apiFetch<CronJobPublic[]>("/cron", { method: "GET" });
}

export async function createCronJob(values: CronJobCreateValues): Promise<CronJobPublic> {
  return apiFetch<CronJobPublic>("/cron", { method: "POST", body: values });
}

export async function toggleCronJob(id: string, enabled: boolean): Promise<CronJobPublic> {
  return apiFetch<CronJobPublic>(`/cron/${id}`, {
    method: "PATCH",
    body: { enabled },
  });
}

export async function deleteCronJob(id: string): Promise<void> {
  return apiFetch<void>(`/cron/${id}`, { method: "DELETE" });
}

