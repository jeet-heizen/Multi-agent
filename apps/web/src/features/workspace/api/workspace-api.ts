import { runtimeEnv } from "@/lib/runtime-env";
import { apiFetch } from "@/lib/api";
import { getAccessToken } from "@/features/auth/utils/token-storage";

export interface WorkspaceFile {
  path: string;
  size: number;
  modified: string;
  isDir: boolean;
}

function apiBase(): string {
  return runtimeEnv("NEXT_PUBLIC_API_URL", "http://localhost:8000");
}

export async function listWorkspaceFiles(): Promise<WorkspaceFile[]> {
  const res = await apiFetch<{ files: WorkspaceFile[] }>("/workspace/files");
  return res?.files ?? [];
}

export async function getFileContent(path: string): Promise<string> {
  const token = getAccessToken();
  const res = await fetch(
    `${apiBase()}/workspace/files/content?path=${encodeURIComponent(path)}`,
    {
      headers: {
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      cache: "no-store",
    },
  );
  if (!res.ok) throw new Error(`Failed to load file: ${res.statusText}`);
  return res.text();
}

export async function deleteWorkspaceFile(path: string): Promise<void> {
  await apiFetch(`/workspace/files?path=${encodeURIComponent(path)}`, { method: "DELETE" });
}

export function getDownloadUrl(path: string): string {
  const token = getAccessToken();
  return `${apiBase()}/workspace/files/download?path=${encodeURIComponent(path)}${token ? `&token=${encodeURIComponent(token)}` : ""}`;
}

export async function uploadToWorkspace(
  file: File,
  targetPath?: string,
): Promise<{ path: string; size: number }> {
  const token = getAccessToken();
  const form = new FormData();
  form.append("file", file);
  const qs = targetPath ? `?target_path=${encodeURIComponent(targetPath)}` : "";
  const res = await fetch(`${apiBase()}/workspace/files/upload${qs}`, {
    method: "POST",
    headers: {
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: form,
    cache: "no-store",
  });
  if (!res.ok) throw new Error(`Upload failed: ${res.statusText}`);
  return res.json();
}
