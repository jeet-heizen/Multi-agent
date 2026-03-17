import { apiFetch } from "@/lib/api";

export interface ContextFile {
  filename: string;
  content: string;
}

export async function listContextFiles(): Promise<ContextFile[]> {
  return apiFetch<ContextFile[]>("/me/context-files", { method: "GET" });
}

export async function saveContextFile(filename: string, content: string): Promise<void> {
  return apiFetch<void>(`/me/context-files/${encodeURIComponent(filename)}`, {
    method: "PUT",
    body: { content },
  });
}
