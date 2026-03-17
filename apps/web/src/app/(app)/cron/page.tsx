"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import {
  Plus,
  Trash2,
  Pencil,
  X,
  Check,
  ListTodo,
  StickyNote,
  Calendar,
  Clock,
  Brain,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Checkbox } from "@/components/ui/checkbox";
import { Badge } from "@/components/ui/badge";
import { Label } from "@/components/ui/label";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs";
import { useAuth } from "@/features/auth/hooks/auth-context";
import { listAgents } from "@/features/agents/api/agents-api";
import type { AgentPublic } from "@/features/agents/types/agents-types";
import {
  createCronJob,
  deleteCronJob,
  listCronJobs,
  toggleCronJob,
  type CronJobPublic,
} from "@/features/cron/api/cron-api";
import {
  listTodos,
  createTodo,
  updateTodo,
  deleteTodo,
  listNotes,
  createNote,
  updateNote,
  deleteNote,
  type TodoPublic,
  type NotePublic,
} from "@/features/bucket/api/bucket-api";
import {
  listMemories,
  updateMemory,
  deleteMemory,
  type MemoryItem,
} from "@/features/memory/api/memory-api";

// ── Helpers ──────────────────────────────────────────────────────────

const priorityColors: Record<string, string> = {
  high: "bg-red-500/15 text-red-500 border-red-500/30",
  medium: "bg-yellow-500/15 text-yellow-500 border-yellow-500/30",
  low: "bg-green-500/15 text-green-500 border-green-500/30",
};

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

// ── Page ─────────────────────────────────────────────────────────────

export default function TasksPage(): React.JSX.Element | null {
  const router = useRouter();
  const { state } = useAuth();

  // ── Cron state ──────────────────────────────────────────────────
  const [agents, setAgents] = React.useState<AgentPublic[]>([]);
  const [jobs, setJobs] = React.useState<CronJobPublic[]>([]);
  const [selectedJobId, setSelectedJobId] = React.useState<string | null>(null);
  const [cronName, setCronName] = React.useState("");
  const [cronAgentId, setCronAgentId] = React.useState("");
  const [cronExpression, setCronExpression] = React.useState("");
  const [cronPrompt, setCronPrompt] = React.useState("");
  const [cronBusy, setCronBusy] = React.useState(false);
  const [cronError, setCronError] = React.useState<string | null>(null);

  // ── Todos state ─────────────────────────────────────────────────
  const [todos, setTodos] = React.useState<TodoPublic[]>([]);
  const [todosLoading, setTodosLoading] = React.useState(true);
  const [newTodoTitle, setNewTodoTitle] = React.useState("");
  const [newTodoPriority, setNewTodoPriority] = React.useState("medium");
  const [newTodoDueDate, setNewTodoDueDate] = React.useState("");
  const [todosBusy, setTodosBusy] = React.useState(false);

  // ── Notes state ─────────────────────────────────────────────────
  const [notes, setNotes] = React.useState<NotePublic[]>([]);
  const [notesLoading, setNotesLoading] = React.useState(true);
  const [newNoteTitle, setNewNoteTitle] = React.useState("");
  const [newNoteContent, setNewNoteContent] = React.useState("");
  const [notesBusy, setNotesBusy] = React.useState(false);
  const [editingNoteId, setEditingNoteId] = React.useState<string | null>(null);
  const [editNoteTitle, setEditNoteTitle] = React.useState("");
  const [editNoteContent, setEditNoteContent] = React.useState("");

  // ── Memory state ─────────────────────────────────────────────────
  const [memories, setMemories] = React.useState<MemoryItem[]>([]);
  const [memoriesLoading, setMemoriesLoading] = React.useState(true);
  const [editingMemoryId, setEditingMemoryId] = React.useState<string | null>(null);
  const [editMemoryText, setEditMemoryText] = React.useState("");
  const [memoriesBusy, setMemoriesBusy] = React.useState(false);

  // ── Fetch data ──────────────────────────────────────────────────

  const fetchTodos = React.useCallback(() => {
    setTodosLoading(true);
    listTodos()
      .then(setTodos)
      .catch(() => {})
      .finally(() => setTodosLoading(false));
  }, []);

  const fetchNotes = React.useCallback(() => {
    setNotesLoading(true);
    listNotes()
      .then(setNotes)
      .catch(() => {})
      .finally(() => setNotesLoading(false));
  }, []);

  const fetchMemories = React.useCallback(() => {
    setMemoriesLoading(true);
    listMemories()
      .then(setMemories)
      .catch(() => {})
      .finally(() => setMemoriesLoading(false));
  }, []);

  React.useEffect(() => {
    if (state.status === "unauthenticated") router.replace("/login");
  }, [router, state.status]);

  React.useEffect(() => {
    if (state.status !== "authenticated") return;

    async function load() {
      const [a, j] = await Promise.all([listAgents(), listCronJobs()]);
      setAgents(a);
      setJobs(j);
      if (a.length > 0) {
        setCronAgentId((prev) => prev || a[0]!.id);
      }
    }

    load().catch((e) =>
      setCronError(e instanceof Error ? e.message : "Failed to load"),
    );
    fetchTodos();
    fetchNotes();
    fetchMemories();
  }, [state.status, fetchTodos, fetchNotes, fetchMemories]);

  const agentById = React.useMemo(
    () => Object.fromEntries(agents.map((a) => [a.id, a] as const)),
    [agents],
  );

  // ── Cron handlers ───────────────────────────────────────────────

  async function handleCreateCron(e: React.FormEvent) {
    e.preventDefault();
    if (!cronAgentId || !cronName || !cronExpression || !cronPrompt) {
      setCronError("Please fill in all fields.");
      return;
    }
    setCronBusy(true);
    setCronError(null);
    try {
      const created = await createCronJob({
        agentId: cronAgentId,
        name: cronName,
        cronExpression,
        prompt: cronPrompt,
      });
      setJobs((prev) => [created, ...prev]);
      setCronName("");
      setCronExpression("");
      setCronPrompt("");
    } catch (err) {
      setCronError(err instanceof Error ? err.message : "Failed to create");
    } finally {
      setCronBusy(false);
    }
  }

  async function handleToggleCron(job: CronJobPublic) {
    setCronBusy(true);
    try {
      const updated = await toggleCronJob(job.id, !job.enabled);
      setJobs((prev) => prev.map((j) => (j.id === updated.id ? updated : j)));
    } catch (err) {
      setCronError(err instanceof Error ? err.message : "Failed to update");
    } finally {
      setCronBusy(false);
    }
  }

  async function handleDeleteCron(job: CronJobPublic) {
    setCronBusy(true);
    try {
      await deleteCronJob(job.id);
      setJobs((prev) => prev.filter((j) => j.id !== job.id));
      if (selectedJobId === job.id) setSelectedJobId(null);
    } catch (err) {
      setCronError(err instanceof Error ? err.message : "Failed to delete");
    } finally {
      setCronBusy(false);
    }
  }

  // ── Todo handlers ───────────────────────────────────────────────

  async function handleCreateTodo(e: React.FormEvent) {
    e.preventDefault();
    if (!newTodoTitle.trim() || todosBusy) return;
    setTodosBusy(true);
    try {
      const todo = await createTodo({
        title: newTodoTitle.trim(),
        priority: newTodoPriority,
        dueDate: newTodoDueDate || undefined,
      });
      setTodos((prev) => [todo, ...prev]);
      setNewTodoTitle("");
      setNewTodoDueDate("");
    } catch {}
    setTodosBusy(false);
  }

  async function handleToggleTodo(todo: TodoPublic) {
    try {
      const updated = await updateTodo(todo.id, { completed: !todo.completed });
      setTodos((prev) => prev.map((t) => (t.id === updated.id ? updated : t)));
    } catch {}
  }

  async function handleDeleteTodo(id: string) {
    setTodos((prev) => prev.filter((t) => t.id !== id));
    try {
      await deleteTodo(id);
    } catch {
      fetchTodos();
    }
  }

  // ── Note handlers ───────────────────────────────────────────────

  async function handleCreateNote(e: React.FormEvent) {
    e.preventDefault();
    if (!newNoteTitle.trim() || !newNoteContent.trim() || notesBusy) return;
    setNotesBusy(true);
    try {
      const note = await createNote({
        title: newNoteTitle.trim(),
        content: newNoteContent.trim(),
      });
      setNotes((prev) => [note, ...prev]);
      setNewNoteTitle("");
      setNewNoteContent("");
    } catch {}
    setNotesBusy(false);
  }

  function startEditNote(note: NotePublic) {
    setEditingNoteId(note.id);
    setEditNoteTitle(note.title);
    setEditNoteContent(note.content);
  }

  async function handleSaveNote() {
    if (!editingNoteId || notesBusy) return;
    setNotesBusy(true);
    try {
      const updated = await updateNote(editingNoteId, {
        title: editNoteTitle.trim(),
        content: editNoteContent.trim(),
      });
      setNotes((prev) => prev.map((n) => (n.id === updated.id ? updated : n)));
      setEditingNoteId(null);
    } catch {}
    setNotesBusy(false);
  }

  async function handleDeleteNote(id: string) {
    setNotes((prev) => prev.filter((n) => n.id !== id));
    try {
      await deleteNote(id);
    } catch {
      fetchNotes();
    }
  }

  // ── Memory handlers ─────────────────────────────────────────────

  function startEditMemory(item: MemoryItem) {
    setEditingMemoryId(item.id);
    setEditMemoryText(item.memory);
  }

  async function handleSaveMemory() {
    if (!editingMemoryId || !editMemoryText.trim() || memoriesBusy) return;
    setMemoriesBusy(true);
    try {
      const updated = await updateMemory(editingMemoryId, editMemoryText.trim());
      setMemories((prev) =>
        prev.map((m) => (m.id === updated.id ? { ...m, memory: updated.memory } : m)),
      );
      setEditingMemoryId(null);
    } catch {}
    setMemoriesBusy(false);
  }

  async function handleDeleteMemory(id: string) {
    setMemories((prev) => prev.filter((m) => m.id !== id));
    try {
      await deleteMemory(id);
    } catch {
      fetchMemories();
    }
  }

  // ── Derived ─────────────────────────────────────────────────────
  const completedCount = todos.filter((t) => t.completed).length;

  if (state.status !== "authenticated") return null;

  // ── Render ──────────────────────────────────────────────────────

  return (
    <div className="flex h-full flex-col">
      {/* Header */}
      <div className="border-b border-border px-6 py-4">
        <h1 className="text-xl font-semibold">Tasks</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Cron jobs, todos, and notes — all in one place.
        </p>
      </div>

      {/* Top-level tabs */}
      <Tabs defaultValue="cron" className="flex flex-1 flex-col min-h-0">
        <div className="border-b border-border px-6">
          <TabsList className="h-11">
            <TabsTrigger value="cron" className="gap-2">
              <Clock className="size-4" />
              Cron Tasks
              <span className="ml-1 rounded-full bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
                {jobs.length}
              </span>
            </TabsTrigger>
            <TabsTrigger value="todos" className="gap-2">
              <ListTodo className="size-4" />
              Todos
              {todos.length > 0 && (
                <span className="ml-1 rounded-full bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
                  {completedCount}/{todos.length}
                </span>
              )}
            </TabsTrigger>
            <TabsTrigger value="notes" className="gap-2">
              <StickyNote className="size-4" />
              Notes
              {notes.length > 0 && (
                <span className="ml-1 rounded-full bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
                  {notes.length}
                </span>
              )}
            </TabsTrigger>
            <TabsTrigger value="memory" className="gap-2">
              <Brain className="size-4" />
              Memory
              {memories.length > 0 && (
                <span className="ml-1 rounded-full bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
                  {memories.length}
                </span>
              )}
            </TabsTrigger>
          </TabsList>
        </div>

        {/* ═══ Cron Tasks Tab ═══ */}
        <TabsContent value="cron" className="flex-1 min-h-0 mt-0">
          <ScrollArea className="h-full">
            <div className="mx-auto max-w-3xl p-6">
              {/* Create form */}
              <div className="rounded-lg border border-border p-4 mb-6">
                <h3 className="text-sm font-semibold mb-3">Create Cron Job</h3>
                <p className="text-xs text-muted-foreground mb-4">
                  Run an agent automatically on a schedule with a fixed prompt.
                </p>
                <form className="space-y-3" onSubmit={(e) => void handleCreateCron(e)}>
                  <div className="grid grid-cols-2 gap-3">
                    <div className="space-y-1.5">
                      <Label className="text-xs">Name</Label>
                      <Input
                        className="text-sm"
                        value={cronName}
                        onChange={(e) => setCronName(e.target.value)}
                        placeholder="Morning summary"
                        disabled={cronBusy}
                      />
                    </div>
                    <div className="space-y-1.5">
                      <Label className="text-xs">Agent</Label>
                      <select
                        className="w-full h-9 rounded-md border border-input bg-background px-3 text-sm"
                        value={cronAgentId}
                        onChange={(e) => setCronAgentId(e.target.value)}
                        disabled={cronBusy}
                      >
                        {agents.length === 0 && (
                          <option value="">No agents available</option>
                        )}
                        {agents.map((a) => (
                          <option key={a.id} value={a.id}>
                            {a.name} ({a.kind})
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>
                  <div className="space-y-1.5">
                    <Label className="text-xs">Cron Expression</Label>
                    <Input
                      className="text-sm"
                      value={cronExpression}
                      onChange={(e) => setCronExpression(e.target.value)}
                      placeholder="0 9 * * 1-5"
                      disabled={cronBusy}
                    />
                    <p className="text-[11px] text-muted-foreground">
                      Standard crontab format. Example: <code>0 9 * * 1-5</code>{" "}
                      (weekdays at 09:00).
                    </p>
                  </div>
                  <div className="space-y-1.5">
                    <Label className="text-xs">Prompt</Label>
                    <Textarea
                      className="text-sm"
                      rows={3}
                      value={cronPrompt}
                      onChange={(e) => setCronPrompt(e.target.value)}
                      placeholder="Summarize my new emails from the last 24 hours."
                      disabled={cronBusy}
                    />
                  </div>
                  <Button type="submit" size="sm" disabled={cronBusy || !cronAgentId}>
                    <Plus className="size-4 mr-1" />
                    {cronBusy ? "Creating..." : "Create Job"}
                  </Button>
                </form>
                {cronError && (
                  <p className="mt-3 text-sm text-destructive">{cronError}</p>
                )}
              </div>

              {/* Jobs list */}
              <div className="space-y-2">
                {jobs.map((job) => {
                  const agent = agentById[job.agentId];
                  return (
                    <div
                      key={job.id}
                      className="flex items-center gap-4 rounded-lg border border-border p-4 transition-colors hover:bg-accent/20"
                    >
                      <Checkbox
                        checked={job.enabled}
                        onCheckedChange={() => void handleToggleCron(job)}
                        disabled={cronBusy}
                      />
                      <div className="flex-1 min-w-0">
                        <div className="flex items-center gap-2">
                          <span className="text-sm font-medium truncate">
                            {job.name}
                          </span>
                          <span
                            className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${
                              job.enabled
                                ? "bg-emerald-500/15 text-emerald-400"
                                : "bg-muted text-muted-foreground"
                            }`}
                          >
                            {job.enabled ? "Enabled" : "Disabled"}
                          </span>
                        </div>
                        <div className="mt-1 text-xs text-muted-foreground">
                          {agent ? agent.name : "Unknown agent"} ·{" "}
                          <code>{job.cronExpression}</code>
                        </div>
                        <p className="mt-1 text-xs text-muted-foreground truncate">
                          {job.prompt}
                        </p>
                        {job.lastRunAt && (
                          <p className="mt-1 text-[11px] text-muted-foreground/60">
                            Last run: {new Date(job.lastRunAt).toLocaleString()}
                          </p>
                        )}
                      </div>
                      <Button
                        size="sm"
                        variant="outline"
                        className="text-destructive hover:bg-destructive/10 hover:text-destructive shrink-0"
                        onClick={() => void handleDeleteCron(job)}
                        disabled={cronBusy}
                      >
                        <Trash2 className="size-3.5" />
                      </Button>
                    </div>
                  );
                })}
                {jobs.length === 0 && (
                  <div className="flex flex-col items-center justify-center py-16 text-center">
                    <Clock className="size-10 text-muted-foreground/40" />
                    <p className="mt-3 text-sm text-muted-foreground">
                      No cron jobs yet. Create one above.
                    </p>
                  </div>
                )}
              </div>
            </div>
          </ScrollArea>
        </TabsContent>

        {/* ═══ Todos Tab ═══ */}
        <TabsContent value="todos" className="flex-1 min-h-0 mt-0">
          <ScrollArea className="h-full">
            <div className="mx-auto max-w-3xl p-6">
              {/* Add todo form */}
              <form
                onSubmit={(e) => void handleCreateTodo(e)}
                className="flex flex-wrap items-end gap-2 mb-6"
              >
                <div className="flex-1 min-w-[200px]">
                  <Input
                    placeholder="What needs to be done?"
                    value={newTodoTitle}
                    onChange={(e) => setNewTodoTitle(e.target.value)}
                  />
                </div>
                <select
                  value={newTodoPriority}
                  onChange={(e) => setNewTodoPriority(e.target.value)}
                  className="h-9 rounded-md border border-input bg-background px-3 text-sm"
                >
                  <option value="low">Low</option>
                  <option value="medium">Medium</option>
                  <option value="high">High</option>
                </select>
                <div className="flex items-center gap-1.5">
                  <Calendar className="size-4 text-muted-foreground" />
                  <input
                    type="date"
                    value={newTodoDueDate}
                    onChange={(e) => setNewTodoDueDate(e.target.value)}
                    className="h-9 rounded-md border border-input bg-background px-3 text-sm"
                  />
                </div>
                <Button
                  type="submit"
                  size="sm"
                  disabled={!newTodoTitle.trim() || todosBusy}
                >
                  <Plus className="size-4 mr-1" />
                  Add
                </Button>
              </form>

              {/* Todo list */}
              {todosLoading ? (
                <p className="py-12 text-center text-sm text-muted-foreground">
                  Loading todos...
                </p>
              ) : todos.length === 0 ? (
                <div className="flex flex-col items-center justify-center py-16 text-center">
                  <ListTodo className="size-10 text-muted-foreground/40" />
                  <p className="mt-3 text-sm text-muted-foreground">
                    No todos yet. Add one above!
                  </p>
                </div>
              ) : (
                <div className="space-y-1">
                  {todos.map((todo) => (
                    <div
                      key={todo.id}
                      className="group flex items-center gap-3 rounded-lg px-3 py-2.5 transition-colors hover:bg-accent/30"
                    >
                      <Checkbox
                        checked={todo.completed}
                        onCheckedChange={() => void handleToggleTodo(todo)}
                      />
                      <div className="flex-1 min-w-0">
                        <p
                          className={[
                            "text-sm font-medium",
                            todo.completed
                              ? "line-through text-muted-foreground"
                              : "",
                          ].join(" ")}
                        >
                          {todo.title}
                        </p>
                        {todo.description && (
                          <p className="mt-0.5 text-xs text-muted-foreground line-clamp-1">
                            {todo.description}
                          </p>
                        )}
                      </div>
                      <div className="flex items-center gap-2">
                        {todo.dueDate && (
                          <span className="text-xs text-muted-foreground">
                            {formatDate(todo.dueDate)}
                          </span>
                        )}
                        <Badge
                          variant="outline"
                          className={`text-[10px] px-1.5 py-0 ${priorityColors[todo.priority] ?? ""}`}
                        >
                          {todo.priority}
                        </Badge>
                        <button
                          onClick={() => void handleDeleteTodo(todo.id)}
                          className="opacity-0 group-hover:opacity-100 text-muted-foreground hover:text-destructive transition-opacity"
                        >
                          <Trash2 className="size-4" />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </ScrollArea>
        </TabsContent>

        {/* ═══ Notes Tab ═══ */}
        <TabsContent value="notes" className="flex-1 min-h-0 mt-0">
          <ScrollArea className="h-full">
            <div className="mx-auto max-w-3xl p-6">
              {/* Add note form */}
              <form
                onSubmit={(e) => void handleCreateNote(e)}
                className="space-y-2 mb-6"
              >
                <Input
                  placeholder="Note title"
                  value={newNoteTitle}
                  onChange={(e) => setNewNoteTitle(e.target.value)}
                />
                <Textarea
                  placeholder="Write your note..."
                  value={newNoteContent}
                  onChange={(e) => setNewNoteContent(e.target.value)}
                  className="min-h-[80px] resize-none"
                />
                <Button
                  type="submit"
                  size="sm"
                  disabled={
                    !newNoteTitle.trim() || !newNoteContent.trim() || notesBusy
                  }
                >
                  <Plus className="size-4 mr-1" />
                  Add Note
                </Button>
              </form>

              {/* Notes list */}
              {notesLoading ? (
                <p className="py-12 text-center text-sm text-muted-foreground">
                  Loading notes...
                </p>
              ) : notes.length === 0 ? (
                <div className="flex flex-col items-center justify-center py-16 text-center">
                  <StickyNote className="size-10 text-muted-foreground/40" />
                  <p className="mt-3 text-sm text-muted-foreground">
                    No notes yet. Create one above!
                  </p>
                </div>
              ) : (
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                  {notes.map((note) => (
                    <div
                      key={note.id}
                      className="group relative rounded-lg border border-border bg-card p-4 transition-all duration-200 ease-out hover:shadow-md hover:border-primary/30"
                    >
                      {editingNoteId === note.id ? (
                        <div className="space-y-2">
                          <Input
                            value={editNoteTitle}
                            onChange={(e) => setEditNoteTitle(e.target.value)}
                            className="text-sm"
                          />
                          <Textarea
                            value={editNoteContent}
                            onChange={(e) => setEditNoteContent(e.target.value)}
                            className="min-h-[60px] resize-none text-sm"
                          />
                          <div className="flex gap-1">
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() => void handleSaveNote()}
                              disabled={notesBusy}
                            >
                              <Check className="size-4" />
                            </Button>
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() => setEditingNoteId(null)}
                            >
                              <X className="size-4" />
                            </Button>
                          </div>
                        </div>
                      ) : (
                        <>
                          <h3 className="text-sm font-semibold leading-tight">
                            {note.title}
                          </h3>
                          <p className="mt-1.5 text-xs text-muted-foreground line-clamp-4 whitespace-pre-wrap">
                            {note.content}
                          </p>
                          <p className="mt-2 text-[10px] text-muted-foreground/60">
                            {formatDate(note.createdAt)}
                          </p>
                          <div className="absolute top-2 right-2 flex gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
                            <button
                              onClick={() => startEditNote(note)}
                              className="rounded p-1 text-muted-foreground hover:text-foreground hover:bg-accent"
                            >
                              <Pencil className="size-3.5" />
                            </button>
                            <button
                              onClick={() => void handleDeleteNote(note.id)}
                              className="rounded p-1 text-muted-foreground hover:text-destructive hover:bg-accent"
                            >
                              <Trash2 className="size-3.5" />
                            </button>
                          </div>
                        </>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </ScrollArea>
        </TabsContent>
        {/* ═══ Memory Tab ═══ */}
        <TabsContent value="memory" className="flex-1 min-h-0 mt-0">
          <ScrollArea className="h-full">
            <div className="mx-auto max-w-3xl p-6">
              <div className="mb-5">
                <h3 className="text-sm font-semibold">Agent Memory</h3>
                <p className="mt-1 text-xs text-muted-foreground">
                  Facts and preferences your agent has remembered about you. You
                  can edit or delete individual memories.
                </p>
              </div>

              {memoriesLoading ? (
                <p className="py-12 text-center text-sm text-muted-foreground">
                  Loading memories...
                </p>
              ) : memories.length === 0 ? (
                <div className="flex flex-col items-center justify-center py-16 text-center">
                  <Brain className="size-10 text-muted-foreground/40" />
                  <p className="mt-3 text-sm text-muted-foreground">
                    No memories yet. Start chatting and your agent will
                    remember things for you.
                  </p>
                </div>
              ) : (
                <div className="space-y-2">
                  {memories.map((item) => (
                    <div
                      key={item.id}
                      className="group relative rounded-lg border border-border bg-card p-4 transition-colors hover:border-primary/30"
                    >
                      {editingMemoryId === item.id ? (
                        <div className="space-y-2">
                          <Textarea
                            value={editMemoryText}
                            onChange={(e) => setEditMemoryText(e.target.value)}
                            className="min-h-[60px] resize-none text-sm"
                            autoFocus
                          />
                          <div className="flex gap-1">
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() => void handleSaveMemory()}
                              disabled={memoriesBusy || !editMemoryText.trim()}
                            >
                              <Check className="size-4" />
                            </Button>
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() => setEditingMemoryId(null)}
                            >
                              <X className="size-4" />
                            </Button>
                          </div>
                        </div>
                      ) : (
                        <>
                          <p className="text-sm pr-14">{item.memory}</p>
                          {item.updated_at && (
                            <p className="mt-1.5 text-[10px] text-muted-foreground/60">
                              Updated {new Date(item.updated_at).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" })}
                            </p>
                          )}
                          <div className="absolute top-3 right-3 flex gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
                            <button
                              onClick={() => startEditMemory(item)}
                              className="rounded p-1 text-muted-foreground hover:text-foreground hover:bg-accent"
                            >
                              <Pencil className="size-3.5" />
                            </button>
                            <button
                              onClick={() => void handleDeleteMemory(item.id)}
                              className="rounded p-1 text-muted-foreground hover:text-destructive hover:bg-accent"
                            >
                              <Trash2 className="size-3.5" />
                            </button>
                          </div>
                        </>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </ScrollArea>
        </TabsContent>
      </Tabs>
    </div>
  );
}
