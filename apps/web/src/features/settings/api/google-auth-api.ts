import { apiFetch } from "@/lib/api";

import type { GoogleStatus } from "../types/google-auth-types";

export async function getGoogleStatus(): Promise<GoogleStatus> {
  return apiFetch<GoogleStatus>("/auth/google/status", { method: "GET" });
}

export async function getGoogleConnectUrl(): Promise<{ connect_url: string }> {
  return apiFetch<{ connect_url: string }>("/auth/google/connect", { method: "GET" });
}

export async function disconnectGoogle(): Promise<void> {
  return apiFetch<void>("/auth/google/disconnect", { method: "DELETE" });
}
