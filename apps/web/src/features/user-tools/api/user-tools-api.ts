import { apiFetch } from "@/lib/api";
import type { UserToolPublic, UserToolCreatePayload, UserToolUpdatePayload } from "../types/user-tool-types";

export async function listUserTools(): Promise<UserToolPublic[]> {
  return apiFetch<UserToolPublic[]>("/user-tools", { method: "GET" });
}

export async function getUserTool(toolId: string): Promise<UserToolPublic> {
  return apiFetch<UserToolPublic>(`/user-tools/${encodeURIComponent(toolId)}`, { method: "GET" });
}

export async function createUserTool(payload: UserToolCreatePayload): Promise<UserToolPublic> {
  return apiFetch<UserToolPublic>("/user-tools", {
    method: "POST",
    body: payload,
  });
}

export async function updateUserTool(
  toolId: string,
  payload: UserToolUpdatePayload,
): Promise<UserToolPublic> {
  return apiFetch<UserToolPublic>(`/user-tools/${encodeURIComponent(toolId)}`, {
    method: "PATCH",
    body: payload,
  });
}

export async function deleteUserTool(toolId: string): Promise<void> {
  return apiFetch<void>(`/user-tools/${encodeURIComponent(toolId)}`, {
    method: "DELETE",
  });
}
