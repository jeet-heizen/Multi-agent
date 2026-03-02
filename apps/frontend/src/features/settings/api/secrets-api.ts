import { apiFetch } from "@/lib/api";

import type { SecretKeyItem } from "../types/secrets-types";

export async function listSecretKeys(): Promise<SecretKeyItem[]> {
  return apiFetch<SecretKeyItem[]>("/me/secrets", { method: "GET" });
}

export async function upsertSecret(values: { key: string; value: string }): Promise<void> {
  return apiFetch<void>("/me/secrets", { method: "POST", body: values });
}

export async function deleteSecret(key: string): Promise<void> {
  return apiFetch<void>(`/me/secrets/${encodeURIComponent(key)}`, { method: "DELETE" });
}

