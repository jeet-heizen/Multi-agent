"use client";

import Link from "next/link";
import * as React from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  Bot,
  Code,
  Search,
  Wrench,
  Sparkles,
  Trash2,
  Users,
  Save,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useAuth } from "@/features/auth/hooks/auth-context";
import {
  listAgents,
  listProviders,
  updateAgent,
  deleteAgent,
} from "@/features/agents/api/agents-api";
import type { ProviderModelsMap } from "@/features/agents/api/agents-api";
import { listBuiltinTools } from "@/features/agents/api/tools-api";
import type { AgentPublic } from "@/features/agents/types/agents-types";
import type { BuiltinTool } from "@/features/agents/types/tools-types";
import { listUserTools } from "@/features/user-tools/api/user-tools-api";
import { listSkills } from "@/features/skills/api/skills-api";
import type { SkillPublic } from "@/features/skills/types/skills-types";

// ── Helpers ───────────────────────────────────────────────────────────

const kindColors: Record<string, string> = {
  main: "bg-primary text-primary-foreground",
  sub: "bg-cyan-600 text-white",
};

function AgentAvatar({ agent }: { agent: AgentPublic }) {
  const initial = agent.name.charAt(0).toUpperCase();
  const color = kindColors[agent.kind] ?? "bg-muted text-muted-foreground";
  return (
    <div
      className={`flex size-9 shrink-0 items-center justify-center rounded-lg text-sm font-bold ${color}`}
    >
      {initial}
    </div>
  );
}

function StatusBadge({ agent }: { agent: AgentPublic }) {
  const hasModel = !!(agent.provider && agent.model);
  return (
    <span
      className={[
        "rounded-full px-2 py-0.5 text-[10px] font-medium",
        hasModel
          ? "bg-emerald-500/15 text-emerald-500"
          : "bg-muted text-muted-foreground",
      ].join(" ")}
    >
      {hasModel ? "active" : "idle"}
    </span>
  );
}

// ── Page ──────────────────────────────────────────────────────────────

export default function TeamPage(): React.JSX.Element {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { state } = useAuth();

  const [agents, setAgents] = React.useState<AgentPublic[]>([]);
  const [tools, setTools] = React.useState<BuiltinTool[]>([]);
  const [customTools, setCustomTools] = React.useState<
    { name: string; description: string }[]
  >([]);
  const [skills, setSkills] = React.useState<SkillPublic[]>([]);
  const [providers, setProviders] = React.useState<ProviderModelsMap>({});
  const [selectedAgentId, setSelectedAgentId] = React.useState<string | null>(
    null,
  );
  const [error, setError] = React.useState<string | null>(null);
  const [isBusy, setIsBusy] = React.useState(false);
  const [modelSaving, setModelSaving] = React.useState(false);
  const [modelError, setModelError] = React.useState<string | null>(null);
  const [searchQuery, setSearchQuery] = React.useState("");
  const [promptDraft, setPromptDraft] = React.useState("");
  const [promptSaving, setPromptSaving] = React.useState(false);
  const [promptDirty, setPromptDirty] = React.useState(false);

  const selected = React.useMemo(
    () => agents.find((a) => a.id === selectedAgentId) ?? null,
    [agents, selectedAgentId],
  );

  const filteredAgents = React.useMemo(() => {
    if (!searchQuery) return agents;
    const q = searchQuery.toLowerCase();
    return agents.filter((a) => a.name.toLowerCase().includes(q));
  }, [agents, searchQuery]);

  // Load data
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
      setCustomTools(
        u.map((x) => ({ name: x.name, description: x.description })),
      );
      setSkills(s);
      setProviders(p);

      // Select agent from URL query param
      const idParam = new URLSearchParams(window.location.search).get("id");
      if (idParam && a.some((ag) => ag.id === idParam)) {
        setSelectedAgentId(idParam);
      } else if (a.length > 0) {
        setSelectedAgentId(a[0].id);
      }
    }

    load().catch((e) =>
      setError(e instanceof Error ? e.message : "Failed to load"),
    );
  }, [state.status]);

  // ── Handlers ────────────────────────────────────────────────────────

  function selectAgent(id: string) {
    setSelectedAgentId(id);
    setError(null);
    setModelError(null);
    const agent = agents.find((a) => a.id === id);
    setPromptDraft(agent?.systemPrompt ?? "");
    setPromptDirty(false);
  }

  // Sync prompt draft when selected agent data changes (e.g. after save)
  React.useEffect(() => {
    if (!promptDirty && selected) {
      setPromptDraft(selected.systemPrompt ?? "");
    }
  }, [selected?.id, selected?.systemPrompt]);

  async function handleSavePrompt() {
    if (!selected || promptSaving) return;
    setPromptSaving(true);
    try {
      const updated = await updateAgent(selected.id, { systemPrompt: promptDraft });
      setAgents((prev) => prev.map((a) => (a.id === updated.id ? updated : a)));
      setPromptDirty(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to save prompt");
    } finally {
      setPromptSaving(false);
    }
  }

  async function toggleTool(toolName: string) {
    if (!selected || selected.templateId) return;
    const has = selected.enabledToolNames.includes(toolName);
    const next = has
      ? selected.enabledToolNames.filter((x) => x !== toolName)
      : [...selected.enabledToolNames, toolName];

    setIsBusy(true);
    setError(null);
    try {
      const updated = await updateAgent(selected.id, {
        enabledToolNames: next,
      });
      setAgents((prev) =>
        prev.map((a) => (a.id === updated.id ? updated : a)),
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to update tools");
    } finally {
      setIsBusy(false);
    }
  }

  async function toggleSkill(skillName: string) {
    if (!selected || selected.templateId) return;
    const has = selected.enabledSkillNames.includes(skillName);
    const next = has
      ? selected.enabledSkillNames.filter((x) => x !== skillName)
      : [...selected.enabledSkillNames, skillName];

    setIsBusy(true);
    setError(null);
    try {
      const updated = await updateAgent(selected.id, {
        enabledSkillNames: next,
      });
      setAgents((prev) =>
        prev.map((a) => (a.id === updated.id ? updated : a)),
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to update skills");
    } finally {
      setIsBusy(false);
    }
  }

  async function handleDeleteAgent(agentId: string, e: React.MouseEvent) {
    e.stopPropagation();
    if (!confirm("Delete this team member? This cannot be undone.")) return;
    try {
      await deleteAgent(agentId);
      setAgents((prev) => prev.filter((a) => a.id !== agentId));
      if (selectedAgentId === agentId) {
        setSelectedAgentId(agents[0]?.id ?? null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete");
    }
  }

  async function updateModel(provider: string | null, model: string | null) {
    if (!selected) return;
    setModelSaving(true);
    setModelError(null);
    try {
      const payload =
        provider && model ? { provider, model } : { clearModel: true };
      const updated = await updateAgent(selected.id, payload);
      setAgents((prev) =>
        prev.map((a) => (a.id === updated.id ? updated : a)),
      );
    } catch (e) {
      setModelError(e instanceof Error ? e.message : "Failed to save model");
    } finally {
      setModelSaving(false);
    }
  }

  // ── Render ──────────────────────────────────────────────────────────

  return (
    <div className="flex h-full">
      {/* ═══════ Left Sidebar ═══════ */}
      <div className="flex w-72 shrink-0 flex-col border-r border-border">
        {/* Header */}
        <div className="border-b border-border px-4 py-4">
          <div className="flex items-center justify-between">
            <h1 className="text-lg font-semibold">Team</h1>
            <span className="rounded-full bg-muted px-2 py-0.5 text-xs text-muted-foreground">
              {agents.length}
            </span>
          </div>
          <div className="relative mt-3">
            <Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              placeholder="Search team..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="h-9 pl-9"
            />
          </div>
        </div>

        {/* Agent list */}
        <ScrollArea className="flex-1 min-h-0">
          <div className="flex flex-col gap-0.5 p-2">
            {filteredAgents.map((agent) => {
              const isSelected = agent.id === selectedAgentId;
              return (
                <div
                  key={agent.id}
                  role="button"
                  tabIndex={0}
                  onClick={() => selectAgent(agent.id)}
                  onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") selectAgent(agent.id); }}
                  className={[
                    "group flex w-full cursor-pointer items-start gap-3 rounded-lg px-3 py-2.5 text-left transition-colors",
                    isSelected
                      ? "bg-accent"
                      : "hover:bg-accent/50",
                  ].join(" ")}
                >
                  <AgentAvatar agent={agent} />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span className="truncate text-sm font-semibold">
                        {agent.name}
                      </span>
                      <StatusBadge agent={agent} />
                    </div>
                    {agent.description && (
                      <p className="mt-0.5 truncate text-xs text-muted-foreground">
                        {agent.description}
                      </p>
                    )}
                  </div>
                  {/* Delete button for custom sub-agents */}
                  {!agent.templateId && agent.kind === "sub" && (
                    <button
                      onClick={(e) => void handleDeleteAgent(agent.id, e)}
                      className="mt-1 shrink-0 rounded p-0.5 text-muted-foreground opacity-0 transition-opacity hover:text-destructive group-hover:opacity-100"
                      title="Delete"
                    >
                      <Trash2 className="size-3.5" />
                    </button>
                  )}
                </div>
              );
            })}
            {filteredAgents.length === 0 && (
              <p className="py-8 text-center text-xs text-muted-foreground">
                No team members found.
              </p>
            )}
          </div>
        </ScrollArea>
      </div>

      {/* ═══════ Right Detail Panel ═══════ */}
      <div className="flex flex-1 flex-col min-w-0">
        {selected ? (
          <>
            {/* Agent header */}
            <header className="flex items-center gap-4 border-b border-border px-6 py-4">
              <AgentAvatar agent={selected} />
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2">
                  <h2 className="text-lg font-semibold">{selected.name}</h2>
                  <StatusBadge agent={selected} />
                </div>
                <p className="text-sm text-muted-foreground">
                  {selected.description ?? `${selected.kind} agent`}
                </p>
              </div>
            </header>

            {/* Detail content */}
            <ScrollArea className="flex-1 min-h-0">
              <div className="mx-auto max-w-3xl p-6">
                <Tabs defaultValue="settings">
                  <TabsList>
                    <TabsTrigger value="settings">Settings</TabsTrigger>
                    <TabsTrigger value="skills">Skills</TabsTrigger>
                  </TabsList>

                  {/* ── Settings Tab ── */}
                  <TabsContent value="settings" className="mt-4 space-y-6">
                    {/* Model Selection */}
                    <div className="rounded-lg border border-border p-4">
                      <div className="mb-3">
                        <div className="text-sm font-semibold">
                          Model Selection
                        </div>
                        <div className="mt-0.5 text-xs text-muted-foreground">
                          Choose the LLM provider and model. Store your API key
                          in{" "}
                          <Link
                            href="/settings"
                            className="text-primary hover:underline"
                          >
                            Settings → Secrets
                          </Link>
                          . Leave unset for system default.
                        </div>
                      </div>
                      <div className="flex flex-wrap items-center gap-3">
                        <select
                          className="h-9 rounded-md border border-input bg-background px-3 text-sm"
                          value={selected.provider ?? ""}
                          disabled={modelSaving}
                          onChange={(e) => {
                            const newProvider = e.target.value || null;
                            const firstModel = newProvider
                              ? (providers[newProvider]?.[0] ?? null)
                              : null;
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
                        {selected.provider &&
                        providers[selected.provider] ? (
                          <select
                            className="h-9 rounded-md border border-input bg-background px-3 text-sm"
                            value={selected.model ?? ""}
                            disabled={modelSaving}
                            onChange={(e) => {
                              void updateModel(
                                selected.provider,
                                e.target.value || null,
                              );
                            }}
                          >
                            {providers[selected.provider].map((m) => (
                              <option key={m} value={m}>
                                {m}
                              </option>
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
                      {modelError && (
                        <p className="mt-2 text-xs text-destructive">
                          {modelError}
                        </p>
                      )}
                      {modelSaving && (
                        <p className="mt-2 text-xs text-muted-foreground">
                          Saving…
                        </p>
                      )}
                    </div>

                    {/* Current Configuration */}
                    <div className="rounded-lg border border-border p-4">
                      <div className="text-sm font-semibold mb-3">
                        Current Configuration
                      </div>
                      <div className="grid grid-cols-3 gap-4 text-sm">
                        <div>
                          <p className="text-xs text-muted-foreground">
                            Active Model
                          </p>
                          <p className="mt-0.5 font-mono text-xs">
                            {selected.provider && selected.model
                              ? `${selected.model}`
                              : "System Default"}
                          </p>
                        </div>
                        <div>
                          <p className="text-xs text-muted-foreground">
                            Tools
                          </p>
                          <p className="mt-0.5 font-medium">
                            {selected.enabledToolNames.length}
                          </p>
                        </div>
                        <div>
                          <p className="text-xs text-muted-foreground">
                            Skills
                          </p>
                          <p className="mt-0.5 font-medium">
                            {selected.enabledSkillNames.length}
                          </p>
                        </div>
                      </div>
                    </div>

                    {/* System Prompt */}
                    <div className="rounded-lg border border-border p-4">
                      <div className="mb-3 flex items-center justify-between">
                        <div className="text-sm font-semibold">
                          System Prompt
                        </div>
                        <Button
                          size="sm"
                          variant={promptDirty ? "default" : "ghost"}
                          disabled={!promptDirty || promptSaving}
                          onClick={() => void handleSavePrompt()}
                          className="gap-1.5"
                        >
                          <Save className="size-3.5" />
                          {promptSaving ? "Saving…" : "Save"}
                        </Button>
                      </div>
                      <Textarea
                        value={promptDraft}
                        onChange={(e) => {
                          setPromptDraft(e.target.value);
                          setPromptDirty(true);
                        }}
                        placeholder="Enter a system prompt for this agent..."
                        className="min-h-[200px] font-mono text-xs leading-relaxed resize-y"
                      />
                    </div>

                    {/* Tools */}
                    <div>
                      <div className="mb-3 flex items-center gap-2 text-sm font-semibold">
                        <Wrench className="size-4" />
                        Tools
                      </div>
                      <div className="grid gap-2">
                        {tools.map((t) => {
                          const checked =
                            selected.enabledToolNames.includes(t.name);
                          return (
                            <label
                              key={`builtin-${t.name}`}
                              className="flex items-start gap-3 rounded-lg border border-border p-3 transition-colors hover:bg-accent/30"
                            >
                              <Checkbox
                                checked={checked}
                                disabled={isBusy || !!selected.templateId}
                                onCheckedChange={() => void toggleTool(t.name)}
                              />
                              <div className="min-w-0">
                                <div className="text-sm font-medium">
                                  {t.name}
                                </div>
                                <div className="text-sm text-muted-foreground">
                                  {t.description}
                                </div>
                              </div>
                            </label>
                          );
                        })}
                        {customTools.map((t) => {
                          const checked =
                            selected.enabledToolNames.includes(t.name);
                          return (
                            <label
                              key={`custom-${t.name}`}
                              className="flex items-start gap-3 rounded-lg border border-primary/30 bg-primary/5 p-3"
                            >
                              <Checkbox
                                checked={checked}
                                disabled={isBusy || !!selected.templateId}
                                onCheckedChange={() => void toggleTool(t.name)}
                              />
                              <div className="min-w-0">
                                <div className="flex items-center gap-2 text-sm font-medium">
                                  {t.name}
                                  <span className="rounded-full bg-primary/20 px-2 py-0.5 text-xs text-primary">
                                    custom
                                  </span>
                                </div>
                                <div className="text-sm text-muted-foreground">
                                  {t.description}
                                </div>
                              </div>
                            </label>
                          );
                        })}
                      </div>
                      <p className="mt-3 text-xs text-muted-foreground">
                        Build custom tools in{" "}
                        <Link
                          href="/tools/builder"
                          className="text-primary hover:underline"
                        >
                          Tools Builder
                        </Link>
                        .
                      </p>
                    </div>

                    {error && (
                      <p className="text-sm text-destructive">{error}</p>
                    )}
                  </TabsContent>

                  {/* ── Skills Tab ── */}
                  <TabsContent value="skills" className="mt-4">
                    <div className="grid gap-2">
                      {skills.map((s) => {
                        const checked =
                          selected.enabledSkillNames.includes(s.name);
                        return (
                          <label
                            key={s.name}
                            className="flex items-start gap-3 rounded-lg border border-border p-3 transition-colors hover:bg-accent/30"
                          >
                            <Checkbox
                              checked={checked}
                              disabled={isBusy || !!selected.templateId}
                              onCheckedChange={() => void toggleSkill(s.name)}
                            />
                            <div className="min-w-0">
                              <div className="text-sm font-medium">
                                {s.name}
                              </div>
                              <div className="text-sm text-muted-foreground">
                                {s.description}
                                {selected.templateId
                                  ? " (managed by admin template)"
                                  : ""}
                              </div>
                              {!s.eligible && (
                                <div className="mt-1 text-xs text-destructive/80">
                                  Ineligible:{" "}
                                  {s.ineligibilityReasons.join(", ")}
                                </div>
                              )}
                            </div>
                          </label>
                        );
                      })}
                    </div>
                    {error && (
                      <p className="mt-4 text-sm text-destructive">{error}</p>
                    )}
                  </TabsContent>
                </Tabs>
              </div>
            </ScrollArea>
          </>
        ) : (
          /* Empty state */
          <div className="flex flex-1 flex-col items-center justify-center text-center">
            <Users className="size-12 text-muted-foreground/30" />
            <p className="mt-4 text-sm text-muted-foreground">
              Select a team member to configure
            </p>
          </div>
        )}
      </div>
    </div>
  );
}
