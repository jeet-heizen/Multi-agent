"use client";

import * as React from "react";
import {
  Plus,
  Trash2,
  Pencil,
  X,
  Check,
  Inbox,
  ListTodo,
  StickyNote,
  Calendar,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Checkbox } from "@/components/ui/checkbox";
import { Badge } from "@/components/ui/badge";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs";
import { useAuth } from "@/features/auth/hooks/auth-context";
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

// ── Priority helpers ──────────────────────────────────────────────────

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

// ── Page component ────────────────────────────────────────────────────

export default function BucketPage(): React.JSX.Element {
  const { state } = useAuth();

  // ── Todos state ───────────────────────────────────────────────────
  const [todos, setTodos] = React.useState<TodoPublic[]>([]);
  const [todosLoading, setTodosLoading] = React.useState(true);
  const [newTodoTitle, setNewTodoTitle] = React.useState("");
  const [newTodoPriority, setNewTodoPriority] = React.useState("medium");
  const [newTodoDueDate, setNewTodoDueDate] = React.useState("");
  const [todosBusy, setTodosBusy] = React.useState(false);

  // ── Notes state ───────────────────────────────────────────────────
  const [notes, setNotes] = React.useState<NotePublic[]>([]);
  const [notesLoading, setNotesLoading] = React.useState(true);
  const [newNoteTitle, setNewNoteTitle] = React.useState("");
  const [newNoteContent, setNewNoteContent] = React.useState("");
  const [notesBusy, setNotesBusy] = React.useState(false);
  const [editingNoteId, setEditingNoteId] = React.useState<string | null>(null);
  const [editNoteTitle, setEditNoteTitle] = React.useState("");
  const [editNoteContent, setEditNoteContent] = React.useState("");

  // ── Fetch data ────────────────────────────────────────────────────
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

  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    fetchTodos();
    fetchNotes();
  }, [state.status, fetchTodos, fetchNotes]);

  // ── Todo handlers ─────────────────────────────────────────────────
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

  // ── Note handlers ─────────────────────────────────────────────────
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

  // ── Derived ───────────────────────────────────────────────────────
  const completedCount = todos.filter((t) => t.completed).length;

  return (
    <div className="flex h-full flex-col">
      {/* Header */}
      <header className="border-b border-border px-6 py-4">
        <div className="flex items-center gap-3">
          <Inbox className="size-5 text-primary" />
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-primary">
              Bucket
            </p>
            <h1 className="mt-0.5 text-2xl font-bold">
              Your personal space for todos &amp; notes
            </h1>
          </div>
        </div>
      </header>

      {/* Tabs */}
      <div className="flex-1 min-h-0 px-6 py-4">
        <Tabs defaultValue="todos" className="h-full">
          <TabsList>
            <TabsTrigger value="todos" className="gap-1.5">
              <ListTodo className="size-4" />
              Todos
              {todos.length > 0 && (
                <span className="ml-1 text-xs text-muted-foreground">
                  {completedCount}/{todos.length}
                </span>
              )}
            </TabsTrigger>
            <TabsTrigger value="notes" className="gap-1.5">
              <StickyNote className="size-4" />
              Notes
              {notes.length > 0 && (
                <span className="ml-1 text-xs text-muted-foreground">
                  {notes.length}
                </span>
              )}
            </TabsTrigger>
          </TabsList>

          {/* ═══════════════ TODOS TAB ═══════════════ */}
          <TabsContent value="todos" className="mt-4 h-[calc(100%-3rem)]">
            {/* Add todo form */}
            <form
              onSubmit={(e) => void handleCreateTodo(e)}
              className="flex flex-wrap items-end gap-2"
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
              <Button type="submit" size="sm" disabled={!newTodoTitle.trim() || todosBusy}>
                <Plus className="size-4 mr-1" />
                Add
              </Button>
            </form>

            {/* Todo list */}
            <ScrollArea className="mt-4 flex-1 min-h-0 h-[calc(100%-4rem)]">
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
            </ScrollArea>
          </TabsContent>

          {/* ═══════════════ NOTES TAB ═══════════════ */}
          <TabsContent value="notes" className="mt-4 h-[calc(100%-3rem)]">
            {/* Add note form */}
            <form
              onSubmit={(e) => void handleCreateNote(e)}
              className="space-y-2"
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
                disabled={!newNoteTitle.trim() || !newNoteContent.trim() || notesBusy}
              >
                <Plus className="size-4 mr-1" />
                Add Note
              </Button>
            </form>

            {/* Notes list */}
            <ScrollArea className="mt-4 flex-1 min-h-0 h-[calc(100%-12rem)]">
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
                      className="group relative rounded-lg border border-border bg-card p-4 transition-all duration-200 ease-out hover:-translate-y-0.5 hover:shadow-md hover:border-primary/30"
                    >
                      {editingNoteId === note.id ? (
                        /* Inline edit mode */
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
                        /* Display mode */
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
                          {/* Actions */}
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
            </ScrollArea>
          </TabsContent>
        </Tabs>
      </div>
    </div>
  );
}
