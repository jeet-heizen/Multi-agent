import { apiFetch } from "@/lib/api";

// ── Types ─────────────────────────────────────────────────────────────

export type TodoPublic = {
  id: string;
  title: string;
  description: string | null;
  completed: boolean;
  priority: string;
  dueDate: string | null;
  createdAt: string;
  updatedAt: string;
};

export type NotePublic = {
  id: string;
  title: string;
  content: string;
  createdAt: string;
  updatedAt: string;
};

// ── Todos ─────────────────────────────────────────────────────────────

export async function listTodos(opts?: {
  completed?: boolean;
}): Promise<TodoPublic[]> {
  const params = new URLSearchParams();
  if (opts?.completed !== undefined) params.set("completed", String(opts.completed));
  const qs = params.toString();
  return apiFetch<TodoPublic[]>(`/todos${qs ? `?${qs}` : ""}`, { method: "GET" });
}

export async function createTodo(data: {
  title: string;
  description?: string;
  priority?: string;
  dueDate?: string;
}): Promise<TodoPublic> {
  return apiFetch<TodoPublic>("/todos", { method: "POST", body: data });
}

export async function updateTodo(
  id: string,
  data: {
    title?: string;
    description?: string;
    completed?: boolean;
    priority?: string;
    dueDate?: string;
  },
): Promise<TodoPublic> {
  return apiFetch<TodoPublic>(`/todos/${id}`, { method: "PATCH", body: data });
}

export async function deleteTodo(id: string): Promise<void> {
  return apiFetch<void>(`/todos/${id}`, { method: "DELETE" });
}

// ── Notes ─────────────────────────────────────────────────────────────

export async function listNotes(): Promise<NotePublic[]> {
  return apiFetch<NotePublic[]>("/notes", { method: "GET" });
}

export async function createNote(data: {
  title: string;
  content: string;
}): Promise<NotePublic> {
  return apiFetch<NotePublic>("/notes", { method: "POST", body: data });
}

export async function updateNote(
  id: string,
  data: { title?: string; content?: string },
): Promise<NotePublic> {
  return apiFetch<NotePublic>(`/notes/${id}`, { method: "PATCH", body: data });
}

export async function deleteNote(id: string): Promise<void> {
  return apiFetch<void>(`/notes/${id}`, { method: "DELETE" });
}
