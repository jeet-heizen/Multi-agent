"use client";

import Link from "next/link";
import * as React from "react";

import { useRouter } from "next/navigation";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Separator } from "@/components/ui/separator";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { useAuth } from "@/features/auth/hooks/auth-context";
import {
  adminCreateTemplate,
  adminDeleteTemplate,
  adminListTemplates,
  adminListUsage,
  adminGetUserUsage,
  adminListUsers,
  adminUpdateTemplate,
  adminUpdateUser,
} from "@/features/admin/api/admin-api";
import type { AdminUserPublic, AdminUsageUserSummary, AdminUsageUserDetail } from "@/features/admin/api/admin-api";
import { listBuiltinTools } from "@/features/agents/api/tools-api";
import { listSkills } from "@/features/skills/api/skills-api";
import type { AgentTemplatePublic } from "@/features/library/types/library-types";
import type { BuiltinTool } from "@/features/agents/types/tools-types";
import type { SkillPublic } from "@/features/skills/types/skills-types";
import { Accordion, AccordionItem, AccordionTrigger, AccordionContent } from "@/components/ui/accordion"
import { SocialBuildPanel } from "@/features/admin/components/SocialBuildPanel"
import { WorkflowBuilderIssuesPanel } from "@/features/admin/components/WorkflowBuilderIssuesPanel"
import { BuilderAgentPanel } from "@/features/admin/components/BuilderAgentPanel"
import { EvaluatorAgentPanel } from "@/features/admin/components/EvaluatorAgentPanel"

const PLANS = ["free", "plus", "pro"] as const;
const PLAN_CREDITS: Record<string, number> = { free: 10.0, plus: 50.0, pro: 100.0 };

// ─── Users panel ────────────────────────────────────────────────────────────

function UsersPanel(): React.JSX.Element {
  const [users, setUsers] = React.useState<AdminUserPublic[]>([]);
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  const [editingId, setEditingId] = React.useState<string | null>(null);
  const [editPlan, setEditPlan] = React.useState("");
  const [editCredits, setEditCredits] = React.useState("");

  async function reload() {
    const u = await adminListUsers(0, 100);
    setUsers(u);
  }

  React.useEffect(() => {
    reload().catch((e) => setError(e instanceof Error ? e.message : "Failed to load users"));
  }, []);

  function startEdit(u: AdminUserPublic) {
    setEditingId(u.id);
    setEditPlan(u.plan);
    setEditCredits(String(u.balance));
  }

  async function saveEdit(userId: string) {
    setBusy(true);
    setError(null);
    try {
      const data: { plan?: string; balance?: number } = {};
      const originalUser = users.find((u) => u.id === userId);
      if (editPlan && editPlan !== originalUser?.plan) data.plan = editPlan;
      const parsedCredits = parseFloat(editCredits);
      if (!isNaN(parsedCredits) && parsedCredits !== originalUser?.balance) data.balance = parsedCredits;
      if (Object.keys(data).length > 0) {
        const updated = await adminUpdateUser(userId, data);
        setUsers((prev) => prev.map((u) => (u.id === userId ? updated : u)));
      }
      setEditingId(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to update user");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="p-6">
      {error ? <p className="mb-4 text-sm text-destructive">{error}</p> : null}
      <div className="rounded-xl border border-border overflow-hidden">
        <div className="grid grid-cols-[1fr_120px_120px_160px_140px] gap-4 border-b border-border bg-muted/40 px-4 py-3 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
          <div>Email</div>
          <div>Plan</div>
          <div>USD Balance</div>
          <div>Joined</div>
          <div>Actions</div>
        </div>
        <ScrollArea className="max-h-[calc(100vh-220px)]">
          {users.map((u) => {
            const isEditing = editingId === u.id;
            const maxCredits = PLAN_CREDITS[u.plan] ?? 10.0;
            return (
              <div
                key={u.id}
                className="grid grid-cols-[1fr_120px_120px_160px_140px] items-center gap-4 border-b border-border px-4 py-3 last:border-0"
              >
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium">{u.email}</p>
                </div>

                {/* Plan */}
                <div>
                  {isEditing ? (
                    <select
                      className="w-full rounded border border-border bg-background px-2 py-1 text-xs"
                      value={editPlan}
                      onChange={(e) => setEditPlan(e.target.value)}
                    >
                      {PLANS.map((p) => (
                        <option key={p} value={p}>
                          {p}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <span className="rounded-full border border-border px-2 py-0.5 text-xs capitalize">
                      {u.plan}
                    </span>
                  )}
                </div>

                {/* USD Balance */}
                <div>
                  {isEditing ? (
                    <Input
                      type="number"
                      className="h-7 w-full text-xs"
                      value={editCredits}
                      onChange={(e) => setEditCredits(e.target.value)}
                      min={0}
                      max={maxCredits * 10}
                      step={0.01}
                    />
                  ) : (
                    <span className="text-sm">
                      ${u.balance.toFixed(2)}
                      <span className="text-muted-foreground text-xs"> / ${maxCredits.toFixed(2)}</span>
                    </span>
                  )}
                </div>

                {/* Joined */}
                <div className="text-xs text-muted-foreground">
                  {new Date(u.createdAt).toLocaleDateString(undefined, {
                    year: "numeric",
                    month: "short",
                    day: "numeric",
                  })}
                </div>

                {/* Actions */}
                <div className="flex items-center gap-2">
                  {isEditing ? (
                    <>
                      <Button
                        size="sm"
                        className="h-7 px-2 text-xs"
                        disabled={busy}
                        onClick={() => void saveEdit(u.id)}
                      >
                        Save
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        className="h-7 px-2 text-xs"
                        disabled={busy}
                        onClick={() => setEditingId(null)}
                      >
                        Cancel
                      </Button>
                    </>
                  ) : (
                    <Button
                      size="sm"
                      variant="outline"
                      className="h-7 px-2 text-xs"
                      onClick={() => startEdit(u)}
                    >
                      Edit
                    </Button>
                  )}
                </div>
              </div>
            );
          })}
          {users.length === 0 && (
            <div className="px-4 py-8 text-center text-sm text-muted-foreground">No users found.</div>
          )}
        </ScrollArea>
      </div>
    </div>
  );
}

// ─── Usage panel ────────────────────────────────────────────────────────────

function UsagePanel(): React.JSX.Element {
  const [days, setDays] = React.useState(30);
  const [rows, setRows] = React.useState<AdminUsageUserSummary[]>([]);
  const [details, setDetails] = React.useState<Record<string, AdminUsageUserDetail>>({});
  const [loadingUser, setLoadingUser] = React.useState<string | null>(null);
  const [error, setError] = React.useState<string | null>(null);

  async function reload() {
    const data = await adminListUsage(days);
    setRows(data);
  }

  React.useEffect(() => {
    reload().catch((e) => setError(e instanceof Error ? e.message : "Failed to load usage"));
  }, [days]);

  async function loadUser(userId: string) {
    if (details[userId]) return;

    setLoadingUser(userId);
    try {
      const detail = await adminGetUserUsage(userId, days, 500);
      setDetails((d) => ({ ...d, [userId]: detail }));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load user usage");
    } finally {
      setLoadingUser(null);
    }
  }

  const fmtDollars = (cents: number) => `$${(cents / 100).toFixed(4)}`;

  return (
    <div className="p-6">
      <div className="mb-4 flex items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Label className="text-xs text-muted-foreground">Window</Label>

          <select
            className="h-8 rounded border border-border bg-background px-2 text-xs"
            value={String(days)}
            onChange={(e) => setDays(parseInt(e.target.value, 10))}
          >
            <option value="7">Last 7 days</option>
            <option value="30">Last 30 days</option>
            <option value="90">Last 90 days</option>
          </select>
        </div>

        <Button size="sm" variant="outline" onClick={() => void reload()}>
          Refresh
        </Button>
      </div>

      {error ? <p className="mb-4 text-sm text-destructive">{error}</p> : null}

      <div className="rounded-xl border border-border overflow-hidden">
        <div className="grid grid-cols-[1fr_160px_140px_120px_160px] gap-4 border-b border-border bg-muted/40 px-4 py-3 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
          <div>User</div>
          <div>Tokens</div>
          <div>Cost</div>
          <div>Logs</div>
          <div>Last Seen</div>
        </div>

        <ScrollArea className="max-h-[calc(100vh-260px)]">
          <Accordion type="single" collapsible className="w-full">
            {rows.map((r) => {
              const detail = details[r.userId];

              return (
                <AccordionItem key={r.userId} value={r.userId} className="border-b border-border">
                  <AccordionTrigger
                    className="grid w-full grid-cols-[1fr_160px_140px_120px_160px] items-center gap-4 px-4 py-3 text-left hover:bg-accent/30"
                    onClick={() => void loadUser(r.userId)}
                  >
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium">{r.email}</p>
                      <p className="truncate text-xs text-muted-foreground">{r.userId}</p>
                    </div>

                    <div className="text-sm tabular-nums">{r.totalTokens.toLocaleString()}</div>
                    <div className="text-sm tabular-nums">{fmtDollars(r.totalCostCents)}</div>
                    <div className="text-sm tabular-nums">{r.logCount.toLocaleString()}</div>

                    <div className="text-xs text-muted-foreground">
                      {r.lastAt ? new Date(r.lastAt).toLocaleString() : "-"}
                    </div>
                  </AccordionTrigger>

                  <AccordionContent className="px-4 pb-4">
                    {!detail && loadingUser === r.userId ? (
                      <p className="text-sm text-muted-foreground">Loading usage…</p>
                    ) : !detail ? (
                      <p className="text-sm text-muted-foreground">No data.</p>
                    ) : (
                      <div className="grid gap-4">
                        <Tabs defaultValue="logs">
                          <TabsList>
                            <TabsTrigger value="logs">Logs</TabsTrigger>
                                <TabsTrigger value="conversations">Conversations</TabsTrigger>
                          </TabsList>

                          <TabsContent value="logs" className="m-0">
                            <div className="rounded-xl border border-border overflow-hidden">

                              <div className="grid grid-cols-[160px_120px_1fr_120px_120px_120px] gap-4 border-b border-border bg-muted/40 px-4 py-3 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                                <div>When</div>
                                <div>Reason</div>
                                <div>Model</div>
                                <div>In</div>
                                <div>Out</div>
                                <div>Cost</div>
                              </div>

                              {detail.logs.map((l) => (
                                <div
                                  key={l.id}
                                  className="grid grid-cols-[160px_120px_1fr_120px_120px_120px] items-center gap-4 border-b border-border px-4 py-3 text-xs"
                                >
                                  <div className="text-muted-foreground">
                                    {new Date(l.createdAt).toLocaleString()}
                                  </div>

                                  <div className="capitalize">{l.reason}</div>

                                  <div className="truncate">
                                    {l.provider}:{l.model}
                                  </div>

                                  <div className="tabular-nums">{l.inputTokens.toLocaleString()}</div>
                                  <div className="tabular-nums">{l.outputTokens.toLocaleString()}</div>
                                  <div className="tabular-nums">{fmtDollars(l.costCents)}</div>
                                </div>
                              ))}

                            </div>
                          </TabsContent>

                          <TabsContent value="conversations" className="m-0">
                            <div className="rounded-xl border border-border overflow-hidden">
                              <div className="grid grid-cols-[1fr_140px_140px_120px_180px] gap-4 border-b border-border bg-muted/40 px-4 py-3 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                                <div>Conversation</div>
                                <div>Tokens</div>
                                <div>Cost</div>
                                <div>Logs</div>
                                <div>Last Seen</div>
                              </div>

                              {detail.conversations.map((c) => (
                                <div
                                  key={c.conversationId}
                                  className="grid grid-cols-[1fr_140px_140px_120px_180px] items-center gap-4 border-b border-border px-4 py-3 text-sm"
                                >
                                  <div className="min-w-0">
                                    <p className="truncate font-medium">{c.title ?? "(untitled)"}</p>
                                    <p className="truncate text-xs text-muted-foreground">
                                      {c.channel ?? "web"} · {c.conversationId}
                                    </p>
                                  </div>

                                  <div className="tabular-nums">{c.totalTokens.toLocaleString()}</div>
                                  <div className="tabular-nums">{fmtDollars(c.totalCostCents)}</div>
                                  <div className="tabular-nums">{c.logCount.toLocaleString()}</div>

                                  <div className="text-xs text-muted-foreground">
                                    {c.lastAt ? new Date(c.lastAt).toLocaleString() : "-"}
                                  </div>
                                </div>
                              ))}

                            </div>
                          </TabsContent>
                        </Tabs>
                      </div>
                    )}
                  </AccordionContent>

                </AccordionItem>
              );
            })}
          </Accordion>

          {rows.length === 0 && (
            <div className="px-4 py-8 text-center text-sm text-muted-foreground">
              No usage logs found.
            </div>
          )}
        </ScrollArea>
      </div>
    </div>
  );
}
// ─── Main admin page ────────────────────────────────────────────────────────

export default function AdminPage(): React.JSX.Element {
  const router = useRouter();
  const { state } = useAuth();

  const [templates, setTemplates] = React.useState<AgentTemplatePublic[]>([]);
  const [tools, setTools] = React.useState<BuiltinTool[]>([]);
  const [skills, setSkills] = React.useState<SkillPublic[]>([]);
  const [selectedId, setSelectedId] = React.useState<string | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [isBusy, setIsBusy] = React.useState(false);

  // Create dialog state
  const [createOpen, setCreateOpen] = React.useState(false);
  const [newName, setNewName] = React.useState("");
  const [newDesc, setNewDesc] = React.useState("");
  const [newPrompt, setNewPrompt] = React.useState("");

  // Edit prompt state
  const [editingPrompt, setEditingPrompt] = React.useState(false);
  const [promptDraft, setPromptDraft] = React.useState("");

  const selected = React.useMemo(
    () => templates.find((t) => t.id === selectedId) ?? null,
    [templates, selectedId],
  );

  async function reload() {
    const [t, tl, sk] = await Promise.all([adminListTemplates(), listBuiltinTools(), listSkills()]);
    setTemplates(t);
    setTools(tl);
    setSkills(sk);
  }

  React.useEffect(() => {
    if (state.status === "unauthenticated") router.replace("/login");
    if (state.status !== "authenticated") return;

    reload().catch((e) => {
      if (e instanceof Error && "status" in e && (e as { status: number }).status === 403) {
        setError("Admin access required. Your account is not an admin.");
      } else {
        setError(e instanceof Error ? e.message : "Failed to load");
      }
    });
  }, [router, state.status]);

  // Sync prompt draft when selection changes
  React.useEffect(() => {
    if (selected) {
      setPromptDraft(selected.systemPrompt ?? "");
      setEditingPrompt(false);
    }
  }, [selected]);

  async function onCreate() {
    const n = newName.trim();
    const d = newDesc.trim();
    if (!n || !d) return;
    setIsBusy(true);
    setError(null);
    try {
      const created = await adminCreateTemplate({
        name: n,
        description: d,
        systemPrompt: newPrompt.trim() || null,
        defaultEnabledToolNames: [],
        defaultEnabledSkillNames: [],
        visibility: "public",
      });
      setNewName("");
      setNewDesc("");
      setNewPrompt("");
      setCreateOpen(false);
      await reload();
      setSelectedId(created.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to create");
    } finally {
      setIsBusy(false);
    }
  }

  async function onDelete(templateId: string) {
    setIsBusy(true);
    setError(null);
    try {
      await adminDeleteTemplate(templateId);
      if (selectedId === templateId) setSelectedId(null);
      await reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to delete");
    } finally {
      setIsBusy(false);
    }
  }

  async function onSavePrompt() {
    if (!selected) return;
    setIsBusy(true);
    setError(null);
    try {
      const updated = await adminUpdateTemplate(selected.id, {
        systemPrompt: promptDraft.trim() || null,
      });
      setTemplates((prev) => prev.map((t) => (t.id === updated.id ? updated : t)));
      setEditingPrompt(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to update prompt");
    } finally {
      setIsBusy(false);
    }
  }

  async function toggleTool(toolName: string) {
    if (!selected) return;
    const has = selected.defaultEnabledToolNames.includes(toolName);
    const next = has
      ? selected.defaultEnabledToolNames.filter((x) => x !== toolName)
      : [...selected.defaultEnabledToolNames, toolName];

    setIsBusy(true);
    setError(null);
    try {
      const updated = await adminUpdateTemplate(selected.id, { defaultEnabledToolNames: next });
      setTemplates((prev) => prev.map((t) => (t.id === updated.id ? updated : t)));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to update tools");
    } finally {
      setIsBusy(false);
    }
  }

  async function toggleSkill(skillName: string) {
    if (!selected) return;
    const has = selected.defaultEnabledSkillNames.includes(skillName);
    const next = has
      ? selected.defaultEnabledSkillNames.filter((x) => x !== skillName)
      : [...selected.defaultEnabledSkillNames, skillName];

    setIsBusy(true);
    setError(null);
    try {
      const updated = await adminUpdateTemplate(selected.id, { defaultEnabledSkillNames: next });
      setTemplates((prev) => prev.map((t) => (t.id === updated.id ? updated : t)));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to update skills");
    } finally {
      setIsBusy(false);
    }
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
      {/* Top nav */}
      <div className="flex items-center justify-between border-b px-4 py-3">
        <span className="text-sm font-semibold">Admin</span>
        <Button variant="ghost" size="sm" asChild>
          <Link href="/chat">Back to Chat</Link>
        </Button>
      </div>

      <Tabs defaultValue="templates" className="flex flex-1 flex-col min-h-0">
        <div className="border-b px-4">
          <TabsList className="h-10 bg-transparent p-0 gap-0">
            <TabsTrigger
              value="templates"
              className="rounded-none border-b-2 border-transparent px-4 data-[state=active]:border-primary data-[state=active]:bg-transparent data-[state=active]:shadow-none"
            >
              Agent Library
            </TabsTrigger>
            <TabsTrigger
              value="users"
              className="rounded-none border-b-2 border-transparent px-4 data-[state=active]:border-primary data-[state=active]:bg-transparent data-[state=active]:shadow-none"
            >
              Users
            </TabsTrigger>
            <TabsTrigger
              value="usage"
              className="rounded-none border-b-2 border-transparent px-4 data-[state=active]:border-primary data-[state=active]:bg-transparent data-[state=active]:shadow-none"
            >
              Usage
            </TabsTrigger>
            <TabsTrigger
              value="social-build"
              className="rounded-none border-b-2 border-transparent px-4 data-[state=active]:border-primary data-[state=active]:bg-transparent data-[state=active]:shadow-none"
            >
              Build from Post
            </TabsTrigger>
            <TabsTrigger
              value="workflow-builder-issues"
              className="rounded-none border-b-2 border-transparent px-4 data-[state=active]:border-primary data-[state=active]:bg-transparent data-[state=active]:shadow-none"
            >
              Workflow Builder Issues
            </TabsTrigger>
            <TabsTrigger
              value="builder-agent"
              className="rounded-none border-b-2 border-transparent px-4 data-[state=active]:border-primary data-[state=active]:bg-transparent data-[state=active]:shadow-none"
            >
              Builder Agent
            </TabsTrigger>
            <TabsTrigger
              value="evaluator-agent"
              className="rounded-none border-b-2 border-transparent px-4 data-[state=active]:border-primary data-[state=active]:bg-transparent data-[state=active]:shadow-none"
            >
              Evaluator Agent
            </TabsTrigger>
          </TabsList>
        </div>

        {/* ── Agent Library tab ── */}
        <TabsContent value="templates" className="m-0 flex-1">
          <div className="grid h-full grid-cols-[300px_1fr]">
            {/* Sidebar: template list */}
            <aside className="border-r bg-card">
              <div className="p-2">
                <Dialog open={createOpen} onOpenChange={setCreateOpen}>
                  <DialogTrigger asChild>
                    <Button variant="secondary" size="sm" className="w-full">
                      New template
                    </Button>
                  </DialogTrigger>
                  <DialogContent>
                    <DialogHeader>
                      <DialogTitle>Create agent template</DialogTitle>
                    </DialogHeader>
                    <div className="grid gap-3">
                      <div className="grid gap-2">
                        <Label htmlFor="admin-name">Name</Label>
                        <Input id="admin-name" value={newName} onChange={(e) => setNewName(e.target.value)} />
                      </div>
                      <div className="grid gap-2">
                        <Label htmlFor="admin-desc">Description</Label>
                        <Input id="admin-desc" value={newDesc} onChange={(e) => setNewDesc(e.target.value)} />
                      </div>
                      <div className="grid gap-2">
                        <Label htmlFor="admin-prompt">System prompt (optional)</Label>
                        <Textarea
                          id="admin-prompt"
                          value={newPrompt}
                          onChange={(e) => setNewPrompt(e.target.value)}
                          rows={6}
                        />
                      </div>
                      <Button
                        onClick={() => void onCreate()}
                        disabled={isBusy || !newName.trim() || !newDesc.trim()}
                      >
                        Create
                      </Button>
                    </div>
                  </DialogContent>
                </Dialog>
              </div>
              <Separator />
              <ScrollArea className="h-[calc(100vh-160px)]">
                <div className="p-2">
                  {templates.map((t) => (
                    <button
                      key={t.id}
                      className={[
                        "flex w-full items-center justify-between rounded-md px-3 py-2 text-left text-sm",
                        selectedId === t.id ? "bg-accent text-accent-foreground" : "hover:bg-accent/50",
                      ].join(" ")}
                      onClick={() => setSelectedId(t.id)}
                    >
                      <span className="truncate">{t.name}</span>
                      <span className="text-xs text-muted-foreground">{t.visibility}</span>
                    </button>
                  ))}
                </div>
              </ScrollArea>
            </aside>

            {/* Main content: edit selected template */}
            <main className="p-4">
              {error ? <p className="mb-4 text-sm text-destructive">{error}</p> : null}

              {selected ? (
                <div className="grid gap-4">
                  <Card>
                    <CardHeader>
                      <div className="flex items-start justify-between">
                        <div>
                          <CardTitle>{selected.name}</CardTitle>
                          <CardDescription>{selected.description}</CardDescription>
                        </div>
                        <Button
                          variant="destructive"
                          size="sm"
                          disabled={isBusy}
                          onClick={() => void onDelete(selected.id)}
                        >
                          Delete
                        </Button>
                      </div>
                      <div className="mt-1 text-xs text-muted-foreground">
                        Visibility: {selected.visibility} &middot; Owner: {selected.ownerUserId ?? "system"}
                      </div>
                    </CardHeader>
                  </Card>

                  {/* System Prompt */}
                  <Card>
                    <CardHeader>
                      <div className="flex items-center justify-between">
                        <CardTitle className="text-base">System Prompt</CardTitle>
                        {!editingPrompt ? (
                          <Button variant="outline" size="sm" onClick={() => setEditingPrompt(true)}>
                            Edit
                          </Button>
                        ) : (
                          <div className="flex gap-2">
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => {
                                setPromptDraft(selected.systemPrompt ?? "");
                                setEditingPrompt(false);
                              }}
                            >
                              Cancel
                            </Button>
                            <Button size="sm" disabled={isBusy} onClick={() => void onSavePrompt()}>
                              Save
                            </Button>
                          </div>
                        )}
                      </div>
                    </CardHeader>
                    <CardContent>
                      {editingPrompt ? (
                        <Textarea
                          value={promptDraft}
                          onChange={(e) => setPromptDraft(e.target.value)}
                          rows={10}
                          className="font-mono text-sm"
                        />
                      ) : (
                        <pre className="whitespace-pre-wrap rounded-md bg-muted p-3 text-sm">
                          {selected.systemPrompt || "(no system prompt)"}
                        </pre>
                      )}
                    </CardContent>
                  </Card>

                  {/* Tools & Skills */}
                  <Card>
                    <CardHeader>
                      <CardTitle className="text-base">Default Tools &amp; Skills</CardTitle>
                      <CardDescription>
                        These are assigned to agents created from this template.
                      </CardDescription>
                    </CardHeader>
                    <CardContent>
                      <Tabs defaultValue="tools">
                        <TabsList>
                          <TabsTrigger value="tools">Tools ({selected.defaultEnabledToolNames.length})</TabsTrigger>
                          <TabsTrigger value="skills">Skills ({selected.defaultEnabledSkillNames.length})</TabsTrigger>
                        </TabsList>

                        <TabsContent value="tools" className="mt-4">
                          <div className="grid gap-2">
                            {tools.map((t) => {
                              const checked = selected.defaultEnabledToolNames.includes(t.name);
                              return (
                                <label key={t.name} className="flex items-start gap-3 rounded-md border p-3">
                                  <Checkbox
                                    checked={checked}
                                    disabled={isBusy}
                                    onCheckedChange={() => void toggleTool(t.name)}
                                  />
                                  <div className="min-w-0">
                                    <div className="text-sm font-medium">{t.name}</div>
                                    <div className="text-sm text-muted-foreground">{t.description}</div>
                                  </div>
                                </label>
                              );
                            })}
                          </div>
                        </TabsContent>

                        <TabsContent value="skills" className="mt-4">
                          <div className="grid gap-2">
                            {skills.map((s) => {
                              const checked = selected.defaultEnabledSkillNames.includes(s.name);
                              return (
                                <label key={s.name} className="flex items-start gap-3 rounded-md border p-3">
                                  <Checkbox
                                    checked={checked}
                                    disabled={isBusy}
                                    onCheckedChange={() => void toggleSkill(s.name)}
                                  />
                                  <div className="min-w-0">
                                    <div className="text-sm font-medium">{s.name}</div>
                                    <div className="text-sm text-muted-foreground">{s.description}</div>
                                  </div>
                                </label>
                              );
                            })}
                          </div>
                        </TabsContent>
                      </Tabs>
                    </CardContent>
                  </Card>
                </div>
              ) : (
                <Card className="p-6">
                  <p className="text-sm text-muted-foreground">Select a template to edit.</p>
                </Card>
              )}
            </main>
          </div>
        </TabsContent>

        {/* ── Usage tab ── */}
        <TabsContent value="usage" className="m-0 flex-1">
          <UsagePanel />
        </TabsContent>

        {/* ── Users tab ── */}
        <TabsContent value="users" className="m-0 flex-1">
          <UsersPanel />
        </TabsContent>

        {/* ── Build from Post tab ── */}
        <TabsContent value="social-build" className="m-0 flex-1 min-h-0 overflow-y-auto">
          <SocialBuildPanel />
        </TabsContent>

        {/* ── Workflow Builder Issues tab ── */}
        <TabsContent value="workflow-builder-issues" className="m-0 flex-1 min-h-0 overflow-y-auto">
          <WorkflowBuilderIssuesPanel />
        </TabsContent>

        {/* ── Builder Agent tab ── */}
        <TabsContent value="builder-agent" className="m-0 flex min-h-0 flex-1 flex-col overflow-hidden p-4">
          <BuilderAgentPanel />
        </TabsContent>
        {/* ── Evaluator Agent tab ── */}
        <TabsContent value="evaluator-agent" className="m-0 flex-1 min-h-0 overflow-y-auto">
          <EvaluatorAgentPanel />
        </TabsContent>
      </Tabs>
    </div>
  );
}
