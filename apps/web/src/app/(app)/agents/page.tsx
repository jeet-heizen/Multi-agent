"use client";

import Link from "next/link";
import * as React from "react";
import { useRouter } from "next/navigation";
import { Bot, Code, Search, Wrench, Sparkles, Plus, Trash2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useAuth } from "@/features/auth/hooks/auth-context";
import { listAgents, listProviders, updateAgent, deleteAgent } from "@/features/agents/api/agents-api";
import type { ProviderModelsMap } from "@/features/agents/api/agents-api";
import { listBuiltinTools } from "@/features/agents/api/tools-api";
import type { AgentPublic } from "@/features/agents/types/agents-types";
import type { BuiltinTool } from "@/features/agents/types/tools-types";
import { listUserTools } from "@/features/user-tools/api/user-tools-api";
import { listSkills } from "@/features/skills/api/skills-api";
import type { SkillPublic } from "@/features/skills/types/skills-types";

const agentIcons: Record<string, React.ReactNode> = {
  main: <Bot className="size-5" />,
  sub: <Code className="size-5" />,
};

const templateColors: Record<string, string> = {
  "Service Bot": "bg-emerald-500/20 text-emerald-400",
  Developer: "bg-cyan-500/20 text-cyan-400",
  Creative: "bg-purple-500/20 text-purple-400",
  Analyst: "bg-orange-500/20 text-orange-400",
};

function getTemplateColor(templateId: string | null) {
  if (!templateId) return "bg-muted text-muted-foreground";
  return templateColors[templateId] ?? "bg-primary/20 text-primary";
}

export default function AgentsSettingsPage(): React.JSX.Element {
  const router = useRouter();
  const { state } = useAuth();

  const [agents, setAgents] = React.useState<AgentPublic[]>([]);
  const [tools, setTools] = React.useState<BuiltinTool[]>([]);
  const [customTools, setCustomTools] = React.useState<{ name: string; description: string }[]>([]);
  const [skills, setSkills] = React.useState<SkillPublic[]>([]);
  const [providers, setProviders] = React.useState<ProviderModelsMap>({});
  const [selectedAgentId, setSelectedAgentId] = React.useState<string | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [isBusy, setIsBusy] = React.useState(false);
  const [modelSaving, setModelSaving] = React.useState(false);
  const [modelError, setModelError] = React.useState<string | null>(null);
  const [searchQuery, setSearchQuery] = React.useState("");
  const [viewMode, setViewMode] = React.useState<"list" | "detail">("list");

  const selected = React.useMemo(
    () => agents.find((a) => a.id === selectedAgentId) ?? null,
    [agents, selectedAgentId],
  );

  const filteredAgents = React.useMemo(() => {
    if (!searchQuery) return agents;
    const q = searchQuery.toLowerCase();
    return agents.filter((a) => a.name.toLowerCase().includes(q));
  }, [agents, searchQuery]);

  React.useEffect(() => {
    if (state.status !== "authenticated") return;

    async function load() {
      const [a, t, u, s, p] = await Promise.all([
        listAgents(),
        listBuiltinTools(),
        listUserTools(),
        listSkills(),
        listProviders(),
      ]);
      setAgents(a);
      setTools(t);
      setCustomTools(u.map((x) => ({ name: x.name, description: x.description })));
      setSkills(s);
      setProviders(p);
    }

    load().catch((e) => setError(e instanceof Error ? e.message : "Failed to load"));
  }, [router, state.status]);

  async function toggleTool(toolName: string) {
    if (!selected) return;
    if (selected.templateId) return;
    const has = selected.enabledToolNames.includes(toolName);
    const next = has
      ? selected.enabledToolNames.filter((x) => x !== toolName)
      : [...selected.enabledToolNames, toolName];

    setIsBusy(true);
    setError(null);
    try {
      const updated = await updateAgent(selected.id, { enabledToolNames: next });
      setAgents((prev) => prev.map((a) => (a.id === updated.id ? updated : a)));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to update tools");
    } finally {
      setIsBusy(false);
    }
  }

  async function toggleSkill(skillName: string) {
    if (!selected) return;
    if (selected.templateId) return;
    const has = selected.enabledSkillNames.includes(skillName);
    const next = has
      ? selected.enabledSkillNames.filter((x) => x !== skillName)
      : [...selected.enabledSkillNames, skillName];

    setIsBusy(true);
    setError(null);
    try {
      const updated = await updateAgent(selected.id, { enabledSkillNames: next });
      setAgents((prev) => prev.map((a) => (a.id === updated.id ? updated : a)));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to update skills");
    } finally {
      setIsBusy(false);
    }
  }

  async function handleDeleteAgent(agentId: string, e: React.MouseEvent) {
    e.stopPropagation();
    if (!confirm("Delete this agent? This cannot be undone.")) return;
    try {
      await deleteAgent(agentId);
      setAgents((prev) => prev.filter((a) => a.id !== agentId));
      if (selectedAgentId === agentId) {
        setSelectedAgentId(null);
        setViewMode("list");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete agent");
    }
  }

  async function updateModel(provider: string | null, model: string | null) {
    if (!selected) return;
    setModelSaving(true);
    setModelError(null);
    try {
      const payload = provider && model ? { provider, model } : { clearModel: true };
      const updated = await updateAgent(selected.id, payload);
      setAgents((prev) => prev.map((a) => (a.id === updated.id ? updated : a)));
    } catch (e) {
      setModelError(e instanceof Error ? e.message : "Failed to save model");
    } finally {
      setModelSaving(false);
    }
  }

  // Detail view for configuring a specific agent
  if (viewMode === "detail" && selected) {
    return (
      <div className="flex h-full flex-col">
        <header className="flex items-center gap-4 border-b border-border px-6 py-4">
          <Button variant="ghost" size="sm" onClick={() => setViewMode("list")}>
            &larr; Back
          </Button>
          <div>
            <h1 className="text-lg font-semibold">{selected.name}</h1>
            <p className="text-sm text-muted-foreground">Configure tools and skills for this agent</p>
          </div>
        </header>

        <ScrollArea className="flex-1 min-h-0 p-6">
          <div className="mx-auto max-w-3xl">
            <Card>
              <CardContent className="p-6">
                {/* AI Model selection */}
                <div className="mb-6 rounded-lg border border-border p-4">
                  <div className="mb-3">
                    <div className="text-sm font-semibold">AI Model</div>
                    <div className="mt-0.5 text-xs text-muted-foreground">
                      Choose the LLM provider and model for this agent. Store your API key in{" "}
                      <Link href="/settings" className="text-primary hover:underline">
                        Settings &rarr; Secrets
                      </Link>{" "}
                      using the key name for your provider (e.g. ANTHROPIC_API_KEY, GOOGLE_API_KEY, MOONSHOT_API_KEY).
                      Leave unset to use the system default.
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-3">
                    <select
                      className="h-9 rounded-md border border-input bg-background px-3 text-sm"
                      value={selected.provider ?? ""}
                      disabled={modelSaving}
                      onChange={(e) => {
                        const newProvider = e.target.value || null;
                        const firstModel = newProvider ? (providers[newProvider]?.[0] ?? null) : null;
                        void updateModel(newProvider, firstModel);
                      }}
                    >
                      <option value="">-- System Default --</option>
                      {Object.keys(providers).map((p) => (
                        <option key={p} value={p}>
                          {p.charAt(0).toUpperCase() + p.slice(1)}
                        </option>
                      ))}
                    </select>
                    {selected.provider && providers[selected.provider] ? (
                      <select
                        className="h-9 rounded-md border border-input bg-background px-3 text-sm"
                        value={selected.model ?? ""}
                        disabled={modelSaving}
                        onChange={(e) => {
                          void updateModel(selected.provider, e.target.value || null);
                        }}
                      >
                        {providers[selected.provider].map((m) => (
                          <option key={m} value={m}>{m}</option>
                        ))}
                      </select>
                    ) : null}
                    {selected.provider ? (
                      <button
                        className="text-xs text-muted-foreground hover:text-destructive"
                        disabled={modelSaving}
                        onClick={() => void updateModel(null, null)}
                      >
                        Reset to default
                      </button>
                    ) : null}
                  </div>
                  {modelError ? <p className="mt-2 text-xs text-destructive">{modelError}</p> : null}
                  {modelSaving ? <p className="mt-2 text-xs text-muted-foreground">Saving…</p> : null}
                </div>

                <Tabs defaultValue="tools">
                  <TabsList>
                    <TabsTrigger value="tools">Tools</TabsTrigger>
                    <TabsTrigger value="skills">Skills</TabsTrigger>
                  </TabsList>

                  <TabsContent value="tools" className="mt-4">
                    <div className="grid gap-2">
                      {tools.map((t) => {
                        const checked = selected.enabledToolNames.includes(t.name);
                        return (
                          <label key={`builtin-${t.name}`} className="flex items-start gap-3 rounded-lg border border-border p-3 transition-colors hover:bg-accent/30">
                            <Checkbox
                              checked={checked}
                              disabled={isBusy || !!selected.templateId}
                              onCheckedChange={() => void toggleTool(t.name)}
                            />
                            <div className="min-w-0">
                              <div className="text-sm font-medium">{t.name}</div>
                              <div className="text-sm text-muted-foreground">{t.description}</div>
                            </div>
                          </label>
                        );
                      })}
                      {customTools.map((t) => {
                        const checked = selected.enabledToolNames.includes(t.name);
                        return (
                          <label key={`custom-${t.name}`} className="flex items-start gap-3 rounded-lg border border-primary/30 bg-primary/5 p-3">
                            <Checkbox
                              checked={checked}
                              disabled={isBusy || !!selected.templateId}
                              onCheckedChange={() => void toggleTool(t.name)}
                            />
                            <div className="min-w-0">
                              <div className="flex items-center gap-2 text-sm font-medium">
                                {t.name}
                                <span className="rounded-full bg-primary/20 px-2 py-0.5 text-xs text-primary">custom</span>
                              </div>
                              <div className="text-sm text-muted-foreground">{t.description}</div>
                            </div>
                          </label>
                        );
                      })}
                    </div>
                    <p className="mt-3 text-xs text-muted-foreground">
                      Build custom tools in <Link href="/tools/builder" className="text-primary hover:underline">Tools Builder</Link>.
                    </p>
                  </TabsContent>

                  <TabsContent value="skills" className="mt-4">
                    <div className="grid gap-2">
                      {skills.map((s) => {
                        const checked = selected.enabledSkillNames.includes(s.name);
                        return (
                          <label key={s.name} className="flex items-start gap-3 rounded-lg border border-border p-3 transition-colors hover:bg-accent/30">
                            <Checkbox
                              checked={checked}
                              disabled={isBusy || !!selected.templateId}
                              onCheckedChange={() => void toggleSkill(s.name)}
                            />
                            <div className="min-w-0">
                              <div className="text-sm font-medium">{s.name}</div>
                              <div className="text-sm text-muted-foreground">
                                {s.description}
                                {selected.templateId ? " (managed by admin template)" : ""}
                              </div>
                              {!s.eligible ? (
                                <div className="mt-1 text-xs text-destructive/80">
                                  Ineligible: {s.ineligibilityReasons.join(", ")}
                                </div>
                              ) : null}
                            </div>
                          </label>
                        );
                      })}
                    </div>
                  </TabsContent>
                </Tabs>

                {error ? <p className="mt-4 text-sm text-destructive">{error}</p> : null}
              </CardContent>
            </Card>
          </div>
        </ScrollArea>
      </div>
    );
  }

  // List view
  return (
    <div className="flex h-full flex-col">
      <header className="border-b border-border px-6 py-4">
        <div className="flex items-center justify-between">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-primary">Agent Management</p>
            <h1 className="mt-1 text-2xl font-bold">Your Agents</h1>
            <p className="mt-1 text-sm text-muted-foreground">
              Configure, train, and manage your AI agent fleet. Each agent can be equipped with specific tools and knowledge bases.
            </p>
          </div>
          <Button className="gap-2">
            <Plus className="size-4" />
            New Agent
          </Button>
        </div>

        <div className="mt-4 flex items-center gap-3">
          <div className="flex gap-2">
            <button className="rounded-full bg-primary/10 px-4 py-1.5 text-xs font-medium text-primary">
              Active ({agents.filter((a) => a.kind === "main" || a.kind === "sub").length})
            </button>
            <button className="rounded-full bg-muted px-4 py-1.5 text-xs font-medium text-muted-foreground hover:text-foreground">
              All ({agents.length})
            </button>
          </div>
          <div className="relative ml-auto w-64">
            <Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              placeholder="Search agents..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="h-9 pl-9"
            />
          </div>
        </div>
      </header>

      <ScrollArea className="flex-1 min-h-0">
        <div className="grid grid-cols-1 gap-4 p-6 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {filteredAgents.map((agent) => (
            <button
              key={agent.id}
              className="group flex flex-col rounded-xl border border-border bg-card p-4 text-left transition-colors hover:border-primary/40"
              onClick={() => {
                setSelectedAgentId(agent.id);
                setViewMode("detail");
              }}
            >
              {/* Top: icon + template badge + delete */}
              <div className="flex items-start justify-between">
                <div className="flex size-11 items-center justify-center rounded-lg bg-primary/15 text-primary">
                  {agentIcons[agent.kind] ?? <Bot className="size-5" />}
                </div>
                <div className="flex items-center gap-1.5">
                  {agent.templateId ? (
                    <span className={`rounded-full px-2.5 py-0.5 text-[10px] font-medium ${getTemplateColor(agent.templateId)}`}>
                      {agent.templateId}
                    </span>
                  ) : (
                    <span className="rounded-full bg-muted px-2.5 py-0.5 text-[10px] font-medium text-muted-foreground">
                      Custom
                    </span>
                  )}
                  {!agent.templateId && agent.kind === "sub" && (
                    <button
                      onClick={(e) => handleDeleteAgent(agent.id, e)}
                      className="rounded p-0.5 text-muted-foreground opacity-0 transition-opacity hover:text-destructive group-hover:opacity-100"
                      title="Delete agent"
                    >
                      <Trash2 className="size-3.5" />
                    </button>
                  )}
                </div>
              </div>

              {/* Name + kind */}
              <div className="mt-3">
                <div className="text-sm font-semibold">{agent.name}</div>
                <div className="mt-0.5 text-xs text-muted-foreground">{agent.kind} agent</div>
                {agent.provider && agent.model ? (
                  <div className="mt-0.5 text-xs text-primary/70">
                    {agent.provider} / {agent.model}
                  </div>
                ) : null}
              </div>

              {/* Capabilities */}
              <div className="mt-auto flex items-center gap-3 pt-4">
                <span className="flex items-center gap-1 text-xs text-muted-foreground">
                  <Wrench className="size-3.5" />
                  {agent.enabledToolNames.length} tools
                </span>
                <span className="flex items-center gap-1 text-xs text-muted-foreground">
                  <Sparkles className="size-3.5" />
                  {agent.enabledSkillNames.length} skills
                </span>
              </div>
            </button>
          ))}

          {filteredAgents.length === 0 && (
            <div className="col-span-full py-12 text-center text-sm text-muted-foreground">
              No agents found.
            </div>
          )}
        </div>
      </ScrollArea>

      {error ? (
        <div className="border-t border-border px-6 py-3">
          <p className="text-sm text-destructive">{error}</p>
        </div>
      ) : null}
    </div>
  );
}
