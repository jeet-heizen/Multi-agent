import { apiFetch } from "@/lib/api";

import type { AuthResponse, TokenPair, UserPublic } from "../types/auth-types";

export async function register(values: { email: string; password: string }): Promise<AuthResponse> {
  return apiFetch<AuthResponse>("/auth/register", { method: "POST", body: values, auth: false });
}

export async function login(values: { email: string; password: string }): Promise<AuthResponse> {
  return apiFetch<AuthResponse>("/auth/login", { method: "POST", body: values, auth: false });
}

export async function refresh(values: { refreshToken: string }): Promise<TokenPair> {
  return apiFetch<TokenPair>("/auth/refresh", { method: "POST", body: values, auth: false });
}

export async function logout(values: { refreshToken: string }): Promise<void> {
  return apiFetch<void>("/auth/logout", { method: "POST", body: values, auth: false });
}

export async function me(): Promise<UserPublic> {
  return apiFetch<UserPublic>("/me", { method: "GET" });
}

export async function updateProfile(values: {
  username?: string;
  displayName?: string;
  timezone?: string;
}): Promise<UserPublic> {
  return apiFetch<UserPublic>("/me", { method: "PATCH", body: values });
}

