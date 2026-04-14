"use client";

import * as React from "react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Separator } from "@/components/ui/separator";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import {
  listBuilderPersonas,
  createBuilderPersona,
  updateBuilderPersona,
  deleteBuilderPersona,
  runBuilderPersona,
} from "@/features/admin/api/builder-agent-api";
import type {
  BuilderPersonaPublic,
  BuilderAgentRunEvent,
} from "@/features/admin/api/builder-agent-api";

// ── Types ─────────────────────────────────────────────────────────────────────

type RunMessage =
  | { kind: "message"; role: "user" | "assistant"; content: string }
  | { kind: "status"; label: string; content?: string }
  | { kind: "done"; content: string }
  | { kind: "error"; content: string };

type RunState = {
  running: boolean;
  generatedPrompt: string | null;
  expectedOutput: string | null;
  messages: RunMessage[];
};

// ── Helpers ───────────────────────────────────────────────────────────────────

const STATUS_LABELS: Record<string, string> = {
  starting: "Starting…",
  logged_in: "Logged in",
  prompt_generated: "Prompt generated",
  expected_output: "Expected output set",
  conversation_created: "Conversation created",
};

function statusLabel(s: string): string {
  return STATUS_LABELS[s] ?? s;
}

// ── Main component ────────────────────────────────────────────────────────────

export function BuilderAgentPanel(): React.JSX.Element {
  const [personas, setPersonas] = React.useState<BuilderPersonaPublic[]>([]);
  const [selectedId, setSelectedId] = React.useState<string | null>(null);
  const [error, setError] = React.useState<string | null>(null);

  // Form state
  const [formName, setFormName] = React.useState("");
  const [formSystemPrompt, setFormSystemPrompt] = React.useState("");
  const [formEmail, setFormEmail] = React.useState("");
  const [formPassword, setFormPassword] = React.useState("");
  const [formBusy, setFormBusy] = React.useState(false);

  // Run state
  const [run, setRun] = React.useState<RunState>({
    running: false,
    generatedPrompt: null,
    expectedOutput: null,
    messages: [],
  });

  const messagesEndRef = React.useRef<HTMLDivElement>(null);

  // ── Load personas ──────────────────────────────────────────────────────────

  async function reload() {
    try {
      const data = await listBuilderPersonas();
      setPersonas(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load personas");
    }
  }

  React.useEffect(() => {
    reload();
  }, []);

  // Scroll messages to bottom on update
  React.useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [run.messages]);

  // ── Select persona ─────────────────────────────────────────────────────────

  function selectPersona(p: BuilderPersonaPublic) {
    setSelectedId(p.id);
    setFormName(p.name);
    setFormSystemPrompt(p.systemPrompt);
    setFormEmail(p.email);
    setFormPassword(""); // never pre-fill password
    setRun({ running: false, generatedPrompt: null, expectedOutput: null, messages: [] });
    setError(null);
  }

  function newPersona() {
    setSelectedId(null);
    setFormName("");
    setFormSystemPrompt("");
    setFormEmail("");
    setFormPassword("");
    setRun({ running: false, generatedPrompt: null, expectedOutput: null, messages: [] });
    setError(null);
  }

  // ── Save ───────────────────────────────────────────────────────────────────

  async function handleSave() {
    if (!formName.trim() || !formSystemPrompt.trim() || !formEmail.trim()) {
      setError("Name, system prompt, and email are required.");
      return;
    }
    if (!selectedId && !formPassword.trim()) {
      setError("Password is required when creating a new persona.");
      return;
    }
    setFormBusy(true);
    setError(null);
    try {
      if (selectedId) {
        const updated = await updateBuilderPersona(selectedId, {
          name: formName,
          systemPrompt: formSystemPrompt,
          email: formEmail,
          ...(formPassword ? { password: formPassword } : {}),
        });
        setPersonas((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
        setFormPassword("");
      } else {
        const created = await createBuilderPersona({
          name: formName,
          systemPrompt: formSystemPrompt,
          email: formEmail,
          password: formPassword,
        });
        setPersonas((prev) => [created, ...prev]);
        setSelectedId(created.id);
        setFormPassword("");
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Save failed");
    } finally {
      setFormBusy(false);
    }
  }

  // ── Delete ─────────────────────────────────────────────────────────────────

  async function handleDelete() {
    if (!selectedId) return;
    if (!confirm("Delete this persona?")) return;
    setFormBusy(true);
    try {
      await deleteBuilderPersona(selectedId);
      setPersonas((prev) => prev.filter((p) => p.id !== selectedId));
      newPersona();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Delete failed");
    } finally {
      setFormBusy(false);
    }
  }

  // ── Run ────────────────────────────────────────────────────────────────────

  async function handleRun() {
    if (!selectedId || run.running) return;
    setRun({ running: true, generatedPrompt: null, expectedOutput: null, messages: [] });
    setError(null);

    try {
      for await (const event of runBuilderPersona(selectedId)) {
        handleRunEvent(event);
      }
    } catch (e) {
      setRun((prev) => ({
        ...prev,
        running: false,
        messages: [
          ...prev.messages,
          { kind: "error", content: e instanceof Error ? e.message : "Unknown error" },
        ],
      }));
    } finally {
      setRun((prev) => ({ ...prev, running: false }));
    }
  }

  function handleRunEvent(event: BuilderAgentRunEvent) {
    setRun((prev) => {
      switch (event.type) {
        case "status": {
          if (event.status === "prompt_generated" && event.content) {
            return {
              ...prev,
              generatedPrompt: event.content,
              messages: [...prev.messages, { kind: "status", label: statusLabel(event.status) }],
            };
          }
          if (event.status === "expected_output" && event.content) {
            return {
              ...prev,
              expectedOutput: event.content,
              messages: [...prev.messages, { kind: "status", label: statusLabel(event.status) }],
            };
          }
          return {
            ...prev,
            messages: [
              ...prev.messages,
              {
                kind: "status",
                label: statusLabel(event.status),
                content: event.content,
              },
            ],
          };
        }
        case "message":
          return {
            ...prev,
            messages: [
              ...prev.messages,
              { kind: "message", role: event.role, content: event.content },
            ],
          };
        case "done":
          return {
            ...prev,
            running: false,
            messages: [...prev.messages, { kind: "done", content: event.content }],
          };
        case "error":
          return {
            ...prev,
            running: false,
            messages: [...prev.messages, { kind: "error", content: event.content }],
          };
        default:
          return prev;
      }
    });
  }

  // ── Render ─────────────────────────────────────────────────────────────────

  return (
    <div className="flex min-h-0 flex-1 gap-4 overflow-hidden">
      {/* ── Left: persona list ─────────────────────────────────────────────── */}
      <div className="flex min-h-0 w-52 shrink-0 flex-col gap-2">
        <Button size="sm" variant="outline" onClick={newPersona} className="w-full">
          + New Persona
        </Button>
        <ScrollArea className="min-h-0 flex-1 rounded-md border">
          <div className="flex flex-col gap-1 p-2">
            {personas.length === 0 && (
              <p className="px-2 py-4 text-center text-xs text-muted-foreground">
                No personas yet
              </p>
            )}
            {personas.map((p) => (
              <button
                key={p.id}
                onClick={() => selectPersona(p)}
                className={`w-full rounded px-3 py-2 text-left text-sm transition-colors hover:bg-muted ${
                  selectedId === p.id ? "bg-muted font-medium" : ""
                }`}
              >
                {p.name}
              </button>
            ))}
          </div>
        </ScrollArea>
      </div>

      {/* ── Center: editor ────────────────────────────────────────────────── */}
      <Card className="flex w-80 shrink-0 flex-col">
        <CardHeader className="pb-3">
          <CardTitle className="text-sm">
            {selectedId ? "Edit Persona" : "New Persona"}
          </CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-4 overflow-y-auto">
          {error && (
            <p className="rounded bg-destructive/10 px-3 py-2 text-xs text-destructive">
              {error}
            </p>
          )}

          <div className="flex flex-col gap-1.5">
            <Label htmlFor="bp-name" className="text-xs">Name</Label>
            <Input
              id="bp-name"
              placeholder="Twitter Workflow Builder"
              value={formName}
              onChange={(e) => setFormName(e.target.value)}
              disabled={formBusy || run.running}
            />
          </div>

          <div className="flex flex-col gap-1.5">
            <Label htmlFor="bp-prompt" className="text-xs">System Prompt</Label>
            <Textarea
              id="bp-prompt"
              placeholder="Describe what kind of workflows this persona should build…"
              value={formSystemPrompt}
              onChange={(e) => setFormSystemPrompt(e.target.value)}
              rows={6}
              disabled={formBusy || run.running}
              className="resize-none text-xs"
            />
          </div>

          <Separator />
          <p className="text-xs font-medium text-muted-foreground">Test Account Settings</p>

          <div className="flex flex-col gap-1.5">
            <Label htmlFor="bp-email" className="text-xs">Email</Label>
            <Input
              id="bp-email"
              type="email"
              placeholder="testuser@example.com"
              value={formEmail}
              onChange={(e) => setFormEmail(e.target.value)}
              disabled={formBusy || run.running}
            />
          </div>

          <div className="flex flex-col gap-1.5">
            <Label htmlFor="bp-password" className="text-xs">
              Password{selectedId ? " (leave blank to keep current)" : ""}
            </Label>
            <Input
              id="bp-password"
              type="password"
              placeholder={selectedId ? "••••••••" : "Enter password"}
              value={formPassword}
              onChange={(e) => setFormPassword(e.target.value)}
              disabled={formBusy || run.running}
            />
          </div>

          <div className="flex gap-2 pt-2">
            <Button
              size="sm"
              onClick={handleSave}
              disabled={formBusy || run.running}
              className="flex-1"
            >
              {formBusy ? "Saving…" : "Save"}
            </Button>
            {selectedId && (
              <Button
                size="sm"
                variant="destructive"
                onClick={handleDelete}
                disabled={formBusy || run.running}
              >
                Delete
              </Button>
            )}
          </div>

          {selectedId && (
            <Button
              size="sm"
              variant="default"
              onClick={handleRun}
              disabled={run.running || formBusy}
              className="w-full"
            >
              {run.running ? "Running…" : "▶ Run Builder Agent"}
            </Button>
          )}
        </CardContent>
      </Card>

      {/* ── Right: results ────────────────────────────────────────────────── */}
      <Card className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">
        <CardHeader className="shrink-0 pb-3">
          <CardTitle className="text-sm">Run Results</CardTitle>
        </CardHeader>
        <CardContent className="flex min-h-0 flex-1 flex-col gap-3 overflow-hidden">
          {/* Generated prompt + expected output banners */}
          {run.generatedPrompt && (
            <div className="shrink-0 rounded border border-blue-200 bg-blue-50 p-3 dark:border-blue-900 dark:bg-blue-950">
              <p className="mb-1 text-xs font-semibold text-blue-700 dark:text-blue-300">
                Generated Prompt
              </p>
              <p className="text-xs text-blue-800 dark:text-blue-200">{run.generatedPrompt}</p>
            </div>
          )}
          {run.expectedOutput && (
            <div className="shrink-0 rounded border border-green-200 bg-green-50 p-3 dark:border-green-900 dark:bg-green-950">
              <p className="mb-1 text-xs font-semibold text-green-700 dark:text-green-300">
                Expected Output
              </p>
              <p className="text-xs text-green-800 dark:text-green-200">{run.expectedOutput}</p>
            </div>
          )}

          {/* Conversation transcript: native overflow so flex height always yields a scroll region */}
          <div className="relative min-h-0 min-w-0 flex-1">
            <div className="absolute inset-0 overflow-y-auto overflow-x-hidden">
              <div className="flex flex-col gap-2 pr-2">
                {run.messages.length === 0 && !run.running && (
                  <p className="py-8 text-center text-xs text-muted-foreground">
                    Select a persona and click &quot;Run Builder Agent&quot; to start.
                  </p>
                )}
                {run.messages.map((msg, i) => {
                  if (msg.kind === "status") {
                    return (
                      <div key={i} className="flex items-center gap-2">
                        <Badge variant="outline" className="text-xs">
                          {msg.label}
                        </Badge>
                        {msg.content && (
                          <span className="truncate text-xs text-muted-foreground">
                            {msg.content}
                          </span>
                        )}
                      </div>
                    );
                  }
                  if (msg.kind === "message") {
                    const isUser = msg.role === "user";
                    return (
                      <div
                        key={i}
                        className={`flex ${isUser ? "justify-end" : "justify-start"}`}
                      >
                        <div
                          className={`max-w-[85%] rounded-lg px-3 py-2 text-xs ${
                            isUser
                              ? "bg-primary text-primary-foreground"
                              : "bg-muted text-foreground"
                          }`}
                        >
                          <p className="mb-0.5 text-[10px] font-semibold opacity-60">
                            {isUser ? "Builder Agent" : "AI"}
                          </p>
                          <p className="whitespace-pre-wrap">{msg.content}</p>
                        </div>
                      </div>
                    );
                  }
                  if (msg.kind === "done") {
                    return (
                      <div
                        key={i}
                        className="rounded border border-green-300 bg-green-50 px-3 py-2 text-xs text-green-800 dark:border-green-700 dark:bg-green-950 dark:text-green-200"
                      >
                        ✓ Done — {msg.content}
                      </div>
                    );
                  }
                  if (msg.kind === "error") {
                    return (
                      <div
                        key={i}
                        className="rounded border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700 dark:border-red-800 dark:bg-red-950 dark:text-red-300"
                      >
                        ✗ Error — {msg.content}
                      </div>
                    );
                  }
                  return null;
                })}
                {run.running && (
                  <div className="flex items-center gap-2 py-1">
                    <span className="animate-pulse text-xs text-muted-foreground">
                      Builder agent is working…
                    </span>
                  </div>
                )}
                <div ref={messagesEndRef} />
              </div>
            </div>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
