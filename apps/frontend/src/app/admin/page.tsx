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
  adminUpdateTemplate,
} from "@/features/admin/api/admin-api";
import { listBuiltinTools } from "@/features/agents/api/tools-api";
import { listSkills } from "@/features/skills/api/skills-api";
import type { AgentTemplatePublic } from "@/features/library/types/library-types";
import type { BuiltinTool } from "@/features/agents/types/tools-types";
import type { SkillPublic } from "@/features/skills/types/skills-types";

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
    <div className="grid min-h-screen grid-cols-[300px_1fr]">
      {/* Sidebar: template list */}
      <aside className="border-r bg-card">
        <div className="flex items-center justify-between p-4">
          <div className="text-sm font-medium">Admin - Templates</div>
          <Button variant="ghost" size="sm" asChild>
            <Link href="/chat">Back</Link>
          </Button>
        </div>
        <Separator />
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
        <ScrollArea className="h-[calc(100vh-130px)]">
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
  );
}
