import { runtimeEnv } from "@/lib/runtime-env";
import { apiFetch } from "@/lib/api";
import { getAccessToken } from "@/features/auth/utils/token-storage";

import type { ScanResult, SkillPublic } from "../types/skills-types";

export async function listSkills(): Promise<SkillPublic[]> {
  return apiFetch<SkillPublic[]>("/skills", { method: "GET" });
}

export async function enableSkill(skillName: string): Promise<void> {
  return apiFetch<void>(`/skills/${encodeURIComponent(skillName)}/enable`, { method: "POST" });
}

export async function disableSkill(skillName: string): Promise<void> {
  return apiFetch<void>(`/skills/${encodeURIComponent(skillName)}/disable`, { method: "POST" });
}

export async function scanSkillZip(file: File): Promise<ScanResult> {
  const baseUrl = runtimeEnv("NEXT_PUBLIC_API_URL", "http://localhost:8000");
  const token = getAccessToken();
  if (!token) throw new Error("Not authenticated");

  const form = new FormData();
  form.append("file", file);

  const res = await fetch(`${baseUrl}/skills/scan`, {
    method: "POST",
    headers: { authorization: `Bearer ${token}` },
    body: form,
  });

  if (!res.ok) throw new Error(await res.text());
  return (await res.json()) as ScanResult;
}

export async function installSkillZip(file: File): Promise<SkillPublic> {
  const baseUrl = runtimeEnv("NEXT_PUBLIC_API_URL", "http://localhost:8000");
  const token = getAccessToken();
  if (!token) throw new Error("Not authenticated");

  const form = new FormData();
  form.append("file", file);

  const res = await fetch(`${baseUrl}/skills/install`, {
    method: "POST",
    headers: { authorization: `Bearer ${token}` },
    body: form,
  });

  if (!res.ok) throw new Error(await res.text());
  return (await res.json()) as SkillPublic;
}

