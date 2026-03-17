import { apiFetch } from "@/lib/api";

export type MemoryItem = {
  id: string;
  memory: string;
  metadata: Record<string, unknown> | null;
  created_at: string | null;
  updated_at: string | null;
};

export async function listMemories(): Promise<MemoryItem[]> {
  return apiFetch<MemoryItem[]>("/memory", { method: "GET" });
}

export async function updateMemory(
  id: string,
  memory: string,
): Promise<MemoryItem> {
  return apiFetch<MemoryItem>(`/memory/${id}`, {
    method: "PATCH",
    body: { memory },
  });
}

export async function deleteMemory(id: string): Promise<void> {
  return apiFetch<void>(`/memory/${id}`, { method: "DELETE" });
}
