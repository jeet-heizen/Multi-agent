"use client";

import Link from "next/link";
import * as React from "react";
import { useRouter } from "next/navigation";
import { MobileHeader } from "@/components/mobile-header";
import {
  AlertTriangle,
  BarChart3,
  Bot,
  Check,
  CheckCircle,
  Loader2,
  MessageSquare,
  Pencil,
  Search,
  ShieldAlert,
  Sparkles,
  Trash2,
  Upload,
  Wrench,
  X,
  Zap,
  Save,
  ExternalLink,
  Calendar,
  Heart,
  Users,
  Mail,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
  SheetDescription,
} from "@/components/ui/sheet";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { useAuth } from "@/features/auth/hooks/auth-context";
import {
  listAgents,
  listProviders,
  updateAgent,
  deleteAgent,
  getFavoriteAgentIds,
  setFavoriteAgentIds,
} from "@/features/agents/api/agents-api";
import type { ProviderModelsMap } from "@/features/agents/api/agents-api";
import { listBuiltinTools } from "@/features/agents/api/tools-api";
import type { AgentPublic } from "@/features/agents/types/agents-types";
import type { BuiltinTool } from "@/features/agents/types/tools-types";
import { listUserTools } from "@/features/user-tools/api/user-tools-api";
import type { UserToolPublic } from "@/features/user-tools/types/user-tool-types";
import {
  listSkills,
  installSkillZip,
  scanSkillZip,
  enableSkill,
  disableSkill,
} from "@/features/skills/api/skills-api";
import type { ScanResult, SkillPublic } from "@/features/skills/types/skills-types";
import { listConversations, listMessages } from "@/features/chat/api/chat-api";
import type { ConversationPublic, MessagePublic } from "@/features/chat/types/chat-types";
import { getUsageRankings } from "@/features/usage/api/usage-api";
import type { UsageRankingsResponse } from "@/features/usage/api/usage-api";
import DashboardCard from "@/components/ui/dashboard-card";
import { listContextFiles, saveContextFile } from "@/features/me/api/me-context-api";
import type { ContextFile } from "@/features/me/api/me-context-api";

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
      className={`flex size-10 shrink-0 items-center justify-center rounded-lg text-sm font-bold ${color}`}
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
          ? "bg-emerald-500/15 text-emerald-400"
          : "bg-amber-500/15 text-amber-400",
      ].join(" ")}
    >
      {hasModel ? "active" : "idle"}
    </span>
  );
}

// ── Page ──────────────────────────────────────────────────────────────

export default function TeamPage(): React.JSX.Element {
  const router = useRouter();
  const { state } = useAuth();

  const [agents, setAgents] = React.useState<AgentPublic[]>([]);
  const [builtinTools, setBuiltinTools] = React.useState<BuiltinTool[]>([]);
  const [customTools, setCustomTools] = React.useState<UserToolPublic[]>([]);
  const [skills, setSkills] = React.useState<SkillPublic[]>([]);
  const [providers, setProviders] = React.useState<ProviderModelsMap>({});
  const [error, setError] = React.useState<string | null>(null);
  const [isBusy, setIsBusy] = React.useState(false);
  const [isLoading, setIsLoading] = React.useState(true);
  const [activeTab, setActiveTab] = React.useState("agents");

  // Edit sheet state
  const [editAgent, setEditAgent] = React.useState<AgentPublic | null>(null);
  const [sheetOpen, setSheetOpen] = React.useState(false);
  const [modelSaving, setModelSaving] = React.useState(false);
  const [modelError, setModelError] = React.useState<string | null>(null);
  const [promptDraft, setPromptDraft] = React.useState("");
  const [promptSaving, setPromptSaving] = React.useState(false);
  const [promptDirty, setPromptDirty] = React.useState(false);
  const [exitDialogOpen, setExitDialogOpen] = React.useState(false);
  const [favoriteIds, setFavoriteIds] = React.useState<Set<string>>(new Set());
  const [togglingSkillName, setTogglingSkillName] = React.useState<string | null>(null);

  // Skill scan/install state
  type SkillScanPhase = "idle" | "scanning" | "clean" | "installing" | "warning" | "installed";
  const [skillScanPhase, setSkillScanPhase] = React.useState<SkillScanPhase>("idle");
  const [skillScanResult, setSkillScanResult] = React.useState<ScanResult | null>(null);
  const [skillPendingFile, setSkillPendingFile] = React.useState<File | null>(null);
  const skillFileInputRef = React.useRef<HTMLInputElement>(null);

  // Name editing state
  const [nameEditing, setNameEditing] = React.useState(false);
  const [nameDraft, setNameDraft] = React.useState("");
  const [nameSaving, setNameSaving] = React.useState(false);

  const [searchQuery, setSearchQuery] = React.useState("");
  const [skillsSearchQuery, setSkillsSearchQuery] = React.useState("");

  // Tool usage rankings
  const [toolRankings, setToolRankings] = React.useState<Map<string, number>>(
    new Map(),
  );

  // Usage tab state
  const [usageRuns, setUsageRuns] = React.useState<
    (ConversationPublic & { messageCount: number })[]
  >([]);
  const [usageLoading, setUsageLoading] = React.useState(false);
  const [usageLoaded, setUsageLoaded] = React.useState<string | null>(null);

  // Context files (Me tab)
  const [contextFiles, setContextFiles] = React.useState<ContextFile[]>([]);
  const [contextFileDrafts, setContextFileDrafts] = React.useState<Record<string, string>>({});
  const [contextFileDirty, setContextFileDirty] = React.useState<Record<string, boolean>>({});
  const [contextFileSaving, setContextFileSaving] = React.useState<Record<string, boolean>>({});

  // Keep editAgent in sync with agents array
  const selected = React.useMemo(
    () => (editAgent ? agents.find((a) => a.id === editAgent.id) ?? null : null),
    [agents, editAgent],
  );

  const filteredAgents = React.useMemo(() => {
    if (!searchQuery) return agents;
    const q = searchQuery.toLowerCase();
    return agents.filter((a) => a.name.toLowerCase().includes(q));
  }, [agents, searchQuery]);

  const filteredSkillsList = React.useMemo(() => {
    if (!skillsSearchQuery) return skills;
    const q = skillsSearchQuery.toLowerCase();
    return skills.filter((s) => {
      return (
        s.name.toLowerCase().includes(q) ||
        (s.description ?? "").toLowerCase().includes(q)
      );
    });
  }, [skills, skillsSearchQuery]);

  const sortedFilteredAgents = React.useMemo(() => {
    return [...filteredAgents].sort((a, b) => {
      const aFav = favoriteIds.has(a.id);
      const bFav = favoriteIds.has(b.id);
      if (aFav && !bFav) return -1;
      if (!aFav && bFav) return 1;
      return 0;
    });
  }, [filteredAgents, favoriteIds]);

  async function reloadSkills() {
    try {
      const s = await listSkills();
      setSkills(s);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load skills");
    }
  }

  // Load data
  React.useEffect(() => {
    if (state.status !== "authenticated") return;

    async function load() {
      setIsLoading(true);
      try {
        const [a, t, u, s, p, r, favIds, ctxFiles] = await Promise.all([
          listAgents(),
          listBuiltinTools(),
          listUserTools(),
          listSkills(),
          listProviders(),
          getUsageRankings({ days: 30 }).catch(() => null),
          getFavoriteAgentIds().catch(() => [] as string[]),
          listContextFiles().catch(() => [] as ContextFile[]),
        ]);
        setAgents(a);
        setBuiltinTools(t);
        setCustomTools(u);
        setSkills(s);
        setProviders(p);
        setFavoriteIds(new Set(favIds));
        setContextFiles(ctxFiles);
        setContextFileDrafts(Object.fromEntries(ctxFiles.map((f) => [f.filename, f.content])));
        if (r) {
          const toolMap = new Map<string, number>();
          for (const item of r.tools) {
            toolMap.set(item.name, item.count);
          }
          setToolRankings(toolMap);
        }
      } catch (e) {
        setError(e instanceof Error ? e.message : "Failed to load");
      } finally {
        setIsLoading(false);
      }
    }

    load();
  }, [state.status]);

  // Sync prompt draft when selected agent data changes
  React.useEffect(() => {
    if (!promptDirty && selected) {
      setPromptDraft(selected.systemPrompt ?? "");
    }
  }, [selected?.id, selected?.systemPrompt]);

  // ── Handlers ────────────────────────────────────────────────────────

  function openEditSheet(agent: AgentPublic) {
    setEditAgent(agent);
    setPromptDraft(agent.systemPrompt ?? "");
    setPromptDirty(false);
    setModelError(null);
    setError(null);
    setNameEditing(false);
    setNameDraft("");
    if (usageLoaded !== agent.id) {
      setUsageLoaded(null);
      setUsageRuns([]);
    }
    setSheetOpen(true);
  }

  function handleChat(agent: AgentPublic) {
    window.open(`/chat?agent=${agent.id}`, "_blank");
  }

  async function handleDeleteAgent(agentId: string) {
    if (!confirm("Delete this agent? This cannot be undone.")) return;
    try {
      await deleteAgent(agentId);
      setAgents((prev) => prev.filter((a) => a.id !== agentId));
      if (editAgent?.id === agentId) {
        setSheetOpen(false);
        setEditAgent(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete");
    }
  }

  async function handleSavePrompt(): Promise<boolean> {
    if (!selected || promptSaving) return false;
    setPromptSaving(true);
    try {
      const updated = await updateAgent(selected.id, { systemPrompt: promptDraft });
      setAgents((prev) => prev.map((a) => (a.id === updated.id ? updated : a)));
      setPromptDirty(false);
      return true;
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to save prompt");
      return false;
    } finally {
      setPromptSaving(false);
    }
  }

  function startNameEdit() {
    if (!selected) return;
    setNameDraft(selected.name);
    setNameEditing(true);
  }

  function cancelNameEdit() {
    setNameEditing(false);
    setNameDraft("");
  }

  async function handleSaveName() {
    if (!selected || nameSaving) return;
    const trimmed = nameDraft.trim();
    if (!trimmed || trimmed === selected.name) {
      cancelNameEdit();
      return;
    }
    setNameSaving(true);
    try {
      const updated = await updateAgent(selected.id, { name: trimmed });
      setAgents((prev) => prev.map((a) => (a.id === updated.id ? updated : a)));
      setNameEditing(false);
      setNameDraft("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to save name");
    } finally {
      setNameSaving(false);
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
      const updated = await updateAgent(selected.id, { enabledToolNames: next });
      setAgents((prev) => prev.map((a) => (a.id === updated.id ? updated : a)));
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
      const updated = await updateAgent(selected.id, { enabledSkillNames: next });
      setAgents((prev) => prev.map((a) => (a.id === updated.id ? updated : a)));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to update skills");
    } finally {
      setIsBusy(false);
    }
  }

  async function toggleGlobalSkill(skill: SkillPublic) {
    if (!skill.eligible || togglingSkillName) return;
    setTogglingSkillName(skill.name);
    setError(null);
    try {
      if (skill.enabled) {
        await disableSkill(skill.name);
      } else {
        await enableSkill(skill.name);
      }
      await reloadSkills();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to update skill");
    } finally {
      setTogglingSkillName(null);
    }
  }

  function resetSkillDialog() {
    setSkillScanPhase("idle");
    setSkillScanResult(null);
    setSkillPendingFile(null);
    if (skillFileInputRef.current) skillFileInputRef.current.value = "";
  }

  async function doSkillInstall(file: File) {
    setSkillScanPhase("installing");
    setError(null);
    try {
      await installSkillZip(file);
      await reloadSkills();
      setSkillScanPhase("installed");
      setTimeout(resetSkillDialog, 1500);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to install skill");
      resetSkillDialog();
    }
  }

  async function handleSkillUpload(file: File | null) {
    if (!file) return;
    setSkillPendingFile(file);
    setSkillScanResult(null);
    setSkillScanPhase("scanning");

    let result: ScanResult;
    try {
      result = await scanSkillZip(file);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Scan failed");
      resetSkillDialog();
      return;
    }

    setSkillScanResult(result);

    if (result.status === "clean") {
      setSkillScanPhase("clean");
      await new Promise((r) => setTimeout(r, 1200));
      await doSkillInstall(file);
    } else {
      setSkillScanPhase("warning");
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
      setAgents((prev) => prev.map((a) => (a.id === updated.id ? updated : a)));
    } catch (e) {
      setModelError(e instanceof Error ? e.message : "Failed to save model");
    } finally {
      setModelSaving(false);
    }
  }

  function toggleFavorite(agentId: string) {
    setFavoriteIds((prev) => {
      const next = new Set(prev);
      if (next.has(agentId)) {
        next.delete(agentId);
      } else {
        next.add(agentId);
      }
      setFavoriteAgentIds([...next]).catch(() => null);
      return next;
    });
  }

  function handleSheetOpenChange(nextOpen: boolean) {
    if (!nextOpen && promptDirty) {
      // Block immediate close and show a custom confirm dialog instead.
      setExitDialogOpen(true);
      return;
    }
    setSheetOpen(nextOpen);
  }

  async function handleSaveAndExit() {
    const saved = await handleSavePrompt();
    if (saved) {
      setExitDialogOpen(false);
      setSheetOpen(false);
    }
  }

  function handleDiscardAndExit() {
    setExitDialogOpen(false);
    setPromptDirty(false);
    setSheetOpen(false);
  }

  async function handleSaveContextFile(filename: string) {
    if (contextFileSaving[filename]) return;
    const content = contextFileDrafts[filename] ?? "";
    setContextFileSaving((prev) => ({ ...prev, [filename]: true }));
    setError(null);
    try {
      await saveContextFile(filename, content);
      setContextFiles((prev) =>
        prev.map((f) => (f.filename === filename ? { ...f, content } : f)),
      );
      setContextFileDirty((prev) => ({ ...prev, [filename]: false }));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to save");
    } finally {
      setContextFileSaving((prev) => ({ ...prev, [filename]: false }));
    }
  }

  function handleDiscardContextFile(filename: string) {
    const original = contextFiles.find((f) => f.filename === filename)?.content ?? "";
    setContextFileDrafts((prev) => ({ ...prev, [filename]: original }));
    setContextFileDirty((prev) => ({ ...prev, [filename]: false }));
  }

  async function loadUsage(agentId: string) {
    if (usageLoaded === agentId) return;
    setUsageLoading(true);
    try {
      const allConversations = await listConversations();
      const agentConvos = allConversations.filter((c) => c.agentId === agentId);

      const withCounts = await Promise.all(
        agentConvos.slice(0, 50).map(async (c) => {
          try {
            const msgs = await listMessages(c.id);
            return { ...c, messageCount: msgs.length };
          } catch {
            return { ...c, messageCount: 0 };
          }
        }),
      );

      withCounts.sort(
        (a, b) => new Date(b.updatedAt).getTime() - new Date(a.updatedAt).getTime(),
      );
      setUsageRuns(withCounts);
      setUsageLoaded(agentId);
    } catch {
      setUsageRuns([]);
    } finally {
      setUsageLoading(false);
    }
  }

  // ── Render ──────────────────────────────────────────────────────────

  return (
    <div className="flex h-full flex-col">
      <MobileHeader title="Team" />
      {/* Header */}
      <div className="border-b border-border px-6 py-4">
        <h1 className="text-xl font-semibold tracking-tight">Team</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Manage your agents, skills, and tools.
        </p>
      </div>

      {error && (
        <div className="px-6 pt-4">
          <p className="text-sm text-destructive">{error}</p>
        </div>
      )}

      {/* Top-level tabs */}
      <Tabs defaultValue="agents" onValueChange={setActiveTab} className="flex flex-1 flex-col min-h-0">
        <div className="border-b border-border px-6">
          <TabsList className="h-11">
            <TabsTrigger value="agents" className="gap-2">
              <Bot className="size-4" />
              Agents
              <span className="ml-1 rounded-full bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
                {agents.length}
              </span>
            </TabsTrigger>
            <TabsTrigger value="skills" className="gap-2">
              <Sparkles className="size-4" />
              Skills
              <span className="ml-1 rounded-full bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
                {skills.length}
              </span>
            </TabsTrigger>
            <TabsTrigger value="tools" className="gap-2">
              <Wrench className="size-4" />
              Tools
              <span className="ml-1 rounded-full bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
                {builtinTools.length + customTools.length}
              </span>
            </TabsTrigger>
            <TabsTrigger value="me" className="gap-2">
              <Users className="size-4" />
              Me
            </TabsTrigger>
          </TabsList>
        </div>

        {/* ═══ Agents Tab ═══ */}
        <TabsContent value="agents" className="flex-1 min-h-0 mt-0">
          <ScrollArea className="h-full">
            <div className="p-6">
              {/* Search */}
              <div className="relative mb-6 max-w-sm">
                <Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
                <Input
                  placeholder="Search agents..."
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  className="h-9 pl-9"
                />
              </div>

              {/* Loading state */}
              {isLoading ? (
                <div className="flex flex-col items-center justify-center py-12">
                  <Loader2 className="size-8 animate-spin text-muted-foreground" />
                  <p className="mt-2 text-sm text-muted-foreground">Loading agents...</p>
                </div>
              ) : (
                <>
                  {/* Agent cards grid */}
                  <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                    {sortedFilteredAgents.flatMap((agent) => {
                      const isFav = favoriteIds.has(agent.id);
                      const card = (
                        <div
                          key={agent.id}
                          className="group relative cursor-pointer rounded-xl border border-border p-4 transition-all duration-200 ease-out hover:shadow-md hover:border-primary/20 hover:bg-accent/20"
                          onClick={() => openEditSheet(agent)}
                        >
                          <button
                            type="button"
                            className="absolute right-3 top-3 rounded-md p-1.5 text-muted-foreground transition-colors hover:bg-accent/50 hover:text-foreground"
                            onClick={(e) => {
                              e.stopPropagation();
                              toggleFavorite(agent.id);
                            }}
                            aria-label={isFav ? "Unfavorite" : "Favorite"}
                          >
                            <Heart
                              className={
                                isFav
                                  ? "size-4 fill-pink-500 text-pink-500"
                                  : "size-4"
                              }
                            />
                          </button>
                          <div className="flex items-start gap-3">
                            <AgentAvatar agent={agent} />
                            <div className="min-w-0 flex-1 pr-6">
                              <div className="flex items-center gap-2">
                                <span className="truncate text-sm font-semibold">
                                  {agent.name}
                                </span>
                                <StatusBadge agent={agent} />
                              </div>
                              <p className="mt-0.5 text-xs text-muted-foreground">
                                {agent.description ?? `${agent.kind} agent`}
                              </p>
                              <div className="mt-1 flex items-center gap-3 text-[11px] text-muted-foreground">
                                <span>{agent.enabledToolNames.length} tools</span>
                                <span>{agent.enabledSkillNames.length} skills</span>
                                {agent.provider && agent.model && (
                                  <span className="truncate font-mono">{agent.model}</span>
                                )}
                              </div>
                            </div>
                          </div>
                        </div>
                      );

                      // Insert Calendar Agent and Meeting Agent cards right after the main agent
                      if (agent.kind === "main") {
                        return [
                          card,
                          <div
                            key="calendar-agent"
                            className="group rounded-xl border border-border p-4 cursor-pointer transition-all duration-200 ease-out hover:shadow-md hover:border-primary/20 hover:bg-accent/20"
                            onClick={() => router.push("/calendar")}
                          >
                            <div className="flex items-start gap-3">
                              <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-orange-600 text-white text-sm font-bold">
                                <Calendar className="size-5" />
                              </div>
                              <div className="min-w-0 flex-1">
                                <div className="flex items-center gap-2">
                                  <span className="truncate text-sm font-semibold">
                                    Calendar Agent
                                  </span>
                                  <span className="rounded-full px-2 py-0.5 text-[10px] font-medium bg-emerald-500/15 text-emerald-400">
                                    active
                                  </span>
                                </div>
                                <p className="mt-0.5 text-xs text-muted-foreground">
                                  Manage your calendar, availability, and event types.
                                </p>
                              </div>
                            </div>
                            <div className="mt-4">
                              <Button
                                size="sm"
                                variant="outline"
                                className="gap-1.5 w-full"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  router.push("/calendar");
                                }}
                              >
                                <Calendar className="size-3.5" />
                                Open Calendar
                                <ExternalLink className="size-3" />
                              </Button>
                            </div>
                          </div>,
                          <div
                            key="meeting-agent"
                            className="group rounded-xl border border-border p-4 cursor-pointer transition-all duration-200 ease-out hover:shadow-md hover:border-primary/20 hover:bg-accent/20"
                            onClick={() => router.push("/meeting")}
                          >
                            <div className="flex items-start gap-3">
                              <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-sky-600 text-white text-sm font-bold">
                                <Users className="size-5" />
                              </div>
                              <div className="min-w-0 flex-1">
                                <div className="flex items-center gap-2">
                                  <span className="truncate text-sm font-semibold">
                                    Meeting Agent
                                  </span>
                                  <span className="rounded-full px-2 py-0.5 text-[10px] font-medium bg-emerald-500/15 text-emerald-400">
                                    active
                                  </span>
                                </div>
                                <p className="mt-0.5 text-xs text-muted-foreground">
                                  Deploy the meeting bot, track recordings, and review transcripts and summaries.
                                </p>
                              </div>
                            </div>
                            <div className="mt-4">
                              <Button
                                size="sm"
                                variant="outline"
                                className="gap-1.5 w-full"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  router.push("/meeting");
                                }}
                              >
                                <Users className="size-3.5" />
                                Open Meeting Agent
                                <ExternalLink className="size-3" />
                              </Button>
                            </div>
                          </div>,
                          <div
                            key="gmail-agent"
                            className="group rounded-xl border border-border p-4 cursor-pointer transition-all duration-200 ease-out hover:shadow-md hover:border-primary/20 hover:bg-accent/20"
                            onClick={() => router.push("/agents/gmail")}
                          >
                            <div className="flex items-start gap-3">
                              <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-red-500 text-white text-sm font-bold">
                                <Mail className="size-5" />
                              </div>
                              <div className="min-w-0 flex-1">
                                <div className="flex items-center gap-2">
                                  <span className="truncate text-sm font-semibold">
                                    Gmail Agent
                                  </span>
                                  <span className="rounded-full px-2 py-0.5 text-[10px] font-medium bg-emerald-500/15 text-emerald-400">
                                    active
                                  </span>
                                </div>
                                <p className="mt-0.5 text-xs text-muted-foreground">
                                  Auto-label emails, draft replies, and send follow-ups using AI.
                                </p>
                              </div>
                            </div>
                            <div className="mt-4">
                              <Button
                                size="sm"
                                variant="outline"
                                className="gap-1.5 w-full"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  router.push("/agents/gmail");
                                }}
                              >
                                <Mail className="size-3.5" />
                                Open Gmail Agent
                                <ExternalLink className="size-3" />
                              </Button>
                            </div>
                          </div>,
                        ];
                      }

                      return [card];
                    })}

                    {sortedFilteredAgents.length === 0 && (
                      <p className="col-span-full py-12 text-center text-sm text-muted-foreground">
                        No agents found.
                      </p>
                    )}
                  </div>
                </>
              )}
            </div>
          </ScrollArea>
        </TabsContent>

        {/* ═══ Skills Tab ═══ */}
        <TabsContent value="skills" className="flex-1 min-h-0 mt-0">
          <ScrollArea className="h-full">
            <div className="p-6">
              {/* Shared header */}
              <div className="mb-6 flex items-center justify-between gap-4">
                <div className="relative w-full max-w-sm">
                  <Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
                  <Input
                    placeholder={`Search ${activeTab}...`}
                    value={skillsSearchQuery}
                    onChange={(e) => setSkillsSearchQuery(e.target.value)}
                    className="h-9 pl-9"
                  />
                </div>

                {/* Optional tab specific action */}
                {activeTab === "skills" && (
                  <Input
                    ref={skillFileInputRef}
                    type="file"
                    accept=".zip,application/zip"
                    disabled={skillScanPhase !== "idle"}
                    onChange={(e) =>
                      void handleSkillUpload(e.target.files?.[0] ?? null)
                    }
                    className="max-w-sm"
                  />
                )}

                {activeTab === "tools" && (
                  <Button asChild variant="outline">
                    <Link href="/tools/builder">Tool Builder</Link>
                  </Button>
                )}
              </div>
              {/* Loading state */}
              {isLoading ? (
                <div className="flex flex-col items-center justify-center py-12">
                  <Loader2 className="size-8 animate-spin text-muted-foreground" />
                  <p className="mt-2 text-sm text-muted-foreground">
                    Loading skills...
                  </p>
                </div>
              ) : (
                <>
                  <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                    {filteredSkillsList.map((s) => (
                      <div
                        key={s.name}
                        className="flex items-start justify-between gap-4 rounded-xl border border-border p-4 transition-all duration-200 ease-out hover:shadow-md hover:border-primary/20 hover:bg-accent/20"
                      >
                        <div className="flex items-start gap-3">
                          <div className="mt-0.5 flex size-9 items-center justify-center rounded-lg bg-primary/15 text-primary">
                            <Zap className="size-4" />
                          </div>
                          <div className="min-w-0">
                            <div className="text-sm font-medium">{s.name}</div>
                            <div className="mt-0.5 text-sm text-muted-foreground">
                              {s.description}
                            </div>
                            <div className="mt-1.5 flex items-center gap-2 text-xs text-muted-foreground">
                              <span className="rounded-full bg-muted px-2 py-0.5">
                                {s.location}
                              </span>
                              <span
                                className={`rounded-full px-2 py-0.5 ${
                                  s.eligible
                                    ? "bg-green-500/15 text-green-500"
                                    : "bg-destructive/15 text-destructive"
                                }`}
                              >
                                {s.eligible ? "Eligible" : "Ineligible"}
                              </span>
                              {!s.eligible && s.ineligibilityReasons.length > 0 && (
                                <span className="text-destructive/70">
                                  {s.ineligibilityReasons.join(", ")}
                                </span>
                              )}
                            </div>
                          </div>
                        </div>
                        <button
                          type="button"
                          disabled={togglingSkillName === s.name || !s.eligible}
                          onClick={() => void toggleGlobalSkill(s)}
                          className={`shrink-0 inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
                            s.enabled
                              ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-400 hover:bg-emerald-500/20"
                              : "border-muted-foreground/20 bg-muted/10 text-muted-foreground hover:bg-muted/20"
                          } ${!s.eligible ? "opacity-50 cursor-not-allowed" : ""}`}
                        >
                          <span
                            className={`relative inline-flex h-4 w-7 items-center rounded-full transition-colors ${
                              s.enabled ? "bg-emerald-500/80" : "bg-muted-foreground/40"
                            }`}
                          >
                            <span
                              className={`absolute left-0.5 h-3 w-3 rounded-full bg-background shadow-sm transition-transform ${
                                s.enabled ? "translate-x-3" : "translate-x-0"
                              }`}
                            />
                          </span>
                          <span>{s.enabled ? "Enabled" : "Disabled"}</span>
                        </button>
                      </div>
                    ))}
                    {filteredSkillsList.length === 0 && (
                      <p className="py-12 text-center text-sm text-muted-foreground">
                        No skills installed.
                      </p>
                    )}
                  </div>

                  <p className="text-xs text-muted-foreground pt-4">
                    Manage skill installations in{" "}
                    <Link href="/skills" className="text-primary hover:underline">
                      Skills page
                    </Link>
                    .
                  </p>
                </>
              )}
            </div>
        i  </ScrollArea>
        </TabsContent>

        {/* ═══ Tools Tab ═══ */}
        <TabsContent value="tools" className="flex-1 min-h-0 mt-0">
          <ScrollArea className="h-full">
            <div className="p-6">
              {/* Shared header */}
              <div className="mb-6 flex items-center justify-between gap-4">
                <div className="relative w-full max-w-sm">
                  <Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
                  <Input
                    placeholder={`Search ${activeTab}...`}
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    className="h-9 pl-9"
                  />
                </div>

                {/* Optional tab specific action */}
                {activeTab === "skills" && (
                  <Input
                    ref={skillFileInputRef}
                    type="file"
                    accept=".zip,application/zip"
                    disabled={skillScanPhase !== "idle"}
                    className="w-60"
                    onChange={(e) =>
                      void handleSkillUpload(e.target.files?.[0] ?? null)
                    }
                  />
                )}

                {activeTab === "tools" && (
                  <Button asChild variant="outline">
                    <Link href="/tools/builder">Tool Builder</Link>
                  </Button>
                )}
              </div>
              {/* Loading state */}
              {isLoading ? (
                <div className="flex flex-col items-center justify-center py-12">
                  <Loader2 className="size-8 animate-spin text-muted-foreground" />
                  <p className="mt-2 text-sm text-muted-foreground">Loading tools...</p>
                </div>
              ) : (
                <>
                  {/* Builtin tools */}
                  {builtinTools.length > 0 && (
                    <div className="mb-6">
                      <h3 className="mb-3 text-sm font-semibold">
                        Built-in Tools
                        <span className="ml-2 text-xs font-normal text-muted-foreground">
                          {builtinTools.length}
                        </span>
                      </h3>
                      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                        {builtinTools.map((t) => {
                          const usageCount = toolRankings.get(t.name) ?? 0;
                          return (
                            <DashboardCard
                              key={t.name}
                              icon={<Wrench className="size-5 text-muted-foreground" />}
                              title={t.name}
                              description={t.description}
                              meta={
                                <>
                                  {usageCount > 0 && (
                                    <span className="rounded-full bg-muted px-2 py-0.5">
                                      {usageCount.toLocaleString()} uses
                                    </span>
                                  )}
                                  <span className="rounded-full bg-muted px-2 py-0.5">
                                    Built-in
                                  </span>
                                </>
                              }
                            />
                          );
                        })}
                      </div>
                    </div>
                  )}

                  {/* Custom tools */}
                  <div>
                    <div className="mb-3 flex items-center justify-between">
                      <h3 className="text-sm font-semibold">
                        Custom Tools
                        <span className="ml-2 text-xs font-normal text-muted-foreground">
                          {customTools.length}
                        </span>
                      </h3>
                      <Button variant="outline" size="sm" asChild>
                        <Link href="/tools/builder">Tool Builder</Link>
                      </Button>
                    </div>
                    <div className="space-y-2">
                      {customTools.map((t) => {
                        const usageCount = toolRankings.get(t.name) ?? 0;
                        return (
                          <DashboardCard
                            key={t.id}
                            icon={<Wrench className="size-5 text-primary" />}
                            title={t.name}
                            description={t.description}
                            meta={
                              <>
                                <span className="rounded-full bg-primary/20 px-2 py-0.5 text-primary">
                                  {t.implementationType}
                                </span>

                                {usageCount > 0 && (
                                  <span className="rounded-full bg-muted px-2 py-0.5">
                                    {usageCount.toLocaleString()} uses
                                  </span>
                                )}
                              </>
                            }
                          >
                            <Button
                              size="sm"
                              variant="outline"
                              className="w-full"
                            >
                              View Tool
                            </Button>
                          </DashboardCard>
                        );
                      })}
                      {customTools.length === 0 && (
                        <p className="py-8 text-center text-sm text-muted-foreground">
                          No custom tools yet.{" "}
                          <Link
                            href="/tools/builder"
                            className="text-primary hover:underline"
                          >
                            Create one
                          </Link>
                          .
                        </p>
                      )}
                    </div>
                  </div>
                </>
              )}
            </div>
          </ScrollArea>
        </TabsContent>

        {/* ═══ Me Tab ═══ */}
        <TabsContent value="me" className="flex-1 min-h-0 mt-0">
          <ScrollArea className="h-full">
            <div className="p-6">
              <div className="mb-6">
                <h2 className="text-sm font-semibold">Your Context Files</h2>
                <p className="mt-1 text-xs text-muted-foreground">
                  These files are injected into every AI conversation so responses are personalized to you.{" "}
                  <code className="rounded bg-muted px-1 py-0.5 font-mono text-[10px]">user.md</code>
                  {" "}describes who you are.{" "}
                  <code className="rounded bg-muted px-1 py-0.5 font-mono text-[10px]">soul.md</code>
                  {" "}controls how the AI communicates with you.
                </p>
              </div>

              {isLoading ? (
                <div className="flex flex-col items-center justify-center py-12">
                  <Loader2 className="size-8 animate-spin text-muted-foreground" />
                  <p className="mt-2 text-sm text-muted-foreground">Loading context files…</p>
                </div>
              ) : (
                <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
                  {contextFiles.map((file) => {
                    const isDirty = contextFileDirty[file.filename] ?? false;
                    const isSaving = contextFileSaving[file.filename] ?? false;
                    const draft = contextFileDrafts[file.filename] ?? file.content;

                    return (
                      <div key={file.filename} className="flex flex-col rounded-lg border border-border p-4">
                        <div className="mb-3 flex items-center justify-between">
                          <div>
                            <div className="flex items-center gap-2">
                              <code className="text-sm font-mono font-semibold">{file.filename}</code>
                              {isDirty && (
                                <span className="rounded-full bg-amber-500/15 px-2 py-0.5 text-[10px] text-amber-400">
                                  unsaved
                                </span>
                              )}
                            </div>
                            <p className="mt-0.5 text-xs text-muted-foreground">
                              {file.filename === "user.md"
                                ? "Your identity, role, projects, and background"
                                : "Your communication style and preferences"}
                            </p>
                          </div>
                          <div className="flex items-center gap-2">
                            {isDirty && (
                              <Button
                                size="sm"
                                variant="ghost"
                                onClick={() => handleDiscardContextFile(file.filename)}
                                disabled={isSaving}
                                className="gap-1.5 text-muted-foreground"
                              >
                                <X className="size-3.5" />
                                Discard
                              </Button>
                            )}
                            <Button
                              size="sm"
                              variant={isDirty ? "default" : "ghost"}
                              disabled={!isDirty || isSaving}
                              onClick={() => void handleSaveContextFile(file.filename)}
                              className="gap-1.5"
                            >
                              {isSaving ? (
                                <Loader2 className="size-3.5 animate-spin" />
                              ) : (
                                <Save className="size-3.5" />
                              )}
                              {isSaving ? "Saving…" : "Save"}
                            </Button>
                          </div>
                        </div>
                        <Textarea
                          value={draft}
                          onChange={(e) => {
                            setContextFileDrafts((prev) => ({
                              ...prev,
                              [file.filename]: e.target.value,
                            }));
                            setContextFileDirty((prev) => ({
                              ...prev,
                              [file.filename]: e.target.value !== file.content,
                            }));
                          }}
                          className="min-h-[420px] flex-1 font-mono text-xs leading-relaxed resize-y"
                          placeholder={`Fill in your ${file.filename}…`}
                        />
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </ScrollArea>
        </TabsContent>
      </Tabs>

      {/* ═══ Edit Agent Sheet (Side Panel) ═══ */}
      <Sheet open={sheetOpen} onOpenChange={handleSheetOpenChange}>
        <SheetContent side="right" className="w-full sm:max-w-lg overflow-y-auto">
          {selected && (
            <>
              {/** Header profile card */}
              <SheetHeader className="pt-6">
                <div className="flex flex-col items-center gap-3">
                  <AgentAvatar agent={selected} />
                  <div className="w-full space-y-1 text-center">
                    <SheetTitle className="flex items-center justify-center gap-2">
                      {nameEditing && !selected.templateId && selected.kind === "sub" ? (
                        <form
                          className="flex items-center gap-1.5"
                          onSubmit={(e) => { e.preventDefault(); void handleSaveName(); }}
                        >
                          <Input
                            autoFocus
                            value={nameDraft}
                            onChange={(e) => setNameDraft(e.target.value)}
                            onKeyDown={(e) => { if (e.key === "Escape") cancelNameEdit(); }}
                            className="h-7 w-44 text-center text-sm font-semibold"
                            maxLength={120}
                            disabled={nameSaving}
                          />
                          <Button
                            type="submit"
                            size="icon"
                            variant="ghost"
                            className="size-6 shrink-0"
                            disabled={nameSaving || !nameDraft.trim()}
                          >
                            {nameSaving ? (
                              <Loader2 className="size-3.5 animate-spin" />
                            ) : (
                              <Check className="size-3.5" />
                            )}
                          </Button>
                          <Button
                            type="button"
                            size="icon"
                            variant="ghost"
                            className="size-6 shrink-0"
                            onClick={cancelNameEdit}
                            disabled={nameSaving}
                          >
                            <X className="size-3.5" />
                          </Button>
                        </form>
                      ) : (
                        <>
                          {selected.name}
                          {!selected.templateId && selected.kind === "sub" && (
                            <button
                              onClick={startNameEdit}
                              className="text-muted-foreground hover:text-foreground transition-colors"
                              aria-label="Edit agent name"
                            >
                              <Pencil className="size-3.5" />
                            </button>
                          )}
                          <StatusBadge agent={selected} />
                        </>
                      )}
                    </SheetTitle>
                    <SheetDescription className="block text-center">
                      {selected.description ?? `${selected.kind} agent`}
                    </SheetDescription>
                  </div>

                  <div className="mt-3 flex w-full justify-center">
                    <div className="w-full max-w-xs space-y-2">
                      <Button
                        size="lg"
                        className="w-full"
                        onClick={() => handleChat(selected)}
                      >
                        Chat
                      </Button>
                      {!selected.templateId && selected.kind === "sub" && (
                        <div className="grid w-full grid-cols-2 gap-2">
                          <Button
                            size="sm"
                            variant="outline"
                            className="gap-1.5 w-full"
                            onClick={() => toggleFavorite(selected.id)}
                          >
                            <Heart
                              className={
                                favoriteIds.has(selected.id)
                                  ? "size-3.5 fill-pink-500 text-pink-500"
                                  : "size-3.5"
                              }
                            />
                            Favorite
                          </Button>
                          <Button
                            size="sm"
                            variant="outline"
                            className="gap-1.5 w-full text-destructive hover:bg-destructive/10 hover:text-destructive"
                            onClick={() => void handleDeleteAgent(selected.id)}
                          >
                            <Trash2 className="size-3.5" />
                            Delete agent
                          </Button>
                        </div>
                      )}
                    </div>
                  </div>

                  <div className="mt-4 flex w-full justify-center">
                    <div className="grid w-full max-w-xs grid-cols-3 gap-4 text-xs text-muted-foreground text-center">
                      <div>
                        <p className="uppercase tracking-wide">Tools</p>
                        <p className="mt-1 text-sm font-semibold text-foreground">
                          {selected.enabledToolNames.length}
                        </p>
                      </div>
                      <div>
                        <p className="uppercase tracking-wide">Skills</p>
                        <p className="mt-1 text-sm font-semibold text-foreground">
                          {selected.enabledSkillNames.length}
                        </p>
                      </div>
                      <div>
                        <p className="uppercase tracking-wide">Model</p>
                        <p className="mt-1 text-xs font-mono text-foreground">
                          {selected.provider && selected.model ? selected.model : "Default"}
                        </p>
                      </div>
                    </div>
                  </div>
                </div>
              </SheetHeader>

              <div className="px-4 pb-6">
                <Tabs defaultValue="settings">
                  <TabsList className="w-full">
                    <TabsTrigger value="settings" className="flex-1">
                      Settings
                    </TabsTrigger>
                    <TabsTrigger value="agent-tools" className="flex-1">
                      Tools
                    </TabsTrigger>
                    <TabsTrigger value="agent-skills" className="flex-1">
                      Skills
                    </TabsTrigger>
                    <TabsTrigger
                      value="agent-usage"
                      className="flex-1"
                      onClick={() => {
                        if (selected) void loadUsage(selected.id);
                      }}
                    >
                      Usage
                    </TabsTrigger>
                  </TabsList>

                  {/* ── Settings Tab ── */}
                  <TabsContent value="settings" className="mt-4 space-y-5">
                    {/* Model Selection */}
                    <div className="rounded-lg border border-border p-4">
                      <div className="mb-3">
                        <div className="text-sm font-semibold">Model</div>
                        <div className="mt-0.5 text-xs text-muted-foreground">
                          Choose provider & model.{" "}
                          <Link
                            href="/settings"
                            className="text-primary hover:underline"
                          >
                            API keys in Settings
                          </Link>
                          .
                        </div>
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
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
                            Reset
                          </button>
                        ) : null}
                      </div>
                      {modelError && (
                        <p className="mt-2 text-xs text-destructive">{modelError}</p>
                      )}
                      {modelSaving && (
                        <p className="mt-2 text-xs text-muted-foreground">Saving...</p>
                      )}
                    </div>

                    {/* Current Configuration */}
                    <div className="rounded-lg border border-border p-4">
                      <div className="text-sm font-semibold mb-3">Configuration</div>
                      <div className="grid grid-cols-3 gap-4 text-sm">
                        <div>
                          <p className="text-xs text-muted-foreground">Model</p>
                          <p className="mt-0.5 font-mono text-xs">
                            {selected.provider && selected.model
                              ? selected.model
                              : "System Default"}
                          </p>
                        </div>
                        <div>
                          <p className="text-xs text-muted-foreground">Tools</p>
                          <p className="mt-0.5 font-medium">
                            {selected.enabledToolNames.length}
                          </p>
                        </div>
                        <div>
                          <p className="text-xs text-muted-foreground">Skills</p>
                          <p className="mt-0.5 font-medium">
                            {selected.enabledSkillNames.length}
                          </p>
                        </div>
                      </div>
                    </div>

                    {/* System Prompt */}
                    <div className="rounded-lg border border-border p-4">
                      <div className="mb-3 flex items-center justify-between">
                        <div className="text-sm font-semibold">System Prompt</div>
                        <Button
                          size="sm"
                          variant={promptDirty ? "default" : "ghost"}
                          disabled={!promptDirty || promptSaving}
                          onClick={() => void handleSavePrompt()}
                          className="gap-1.5"
                        >
                          <Save className="size-3.5" />
                          {promptSaving ? "Saving..." : "Save"}
                        </Button>
                      </div>
                      <Textarea
                        value={promptDraft}
                        onChange={(e) => {
                          setPromptDraft(e.target.value);
                          setPromptDirty(true);
                        }}
                        placeholder="Enter a system prompt for this agent..."
                        className="min-h-[180px] font-mono text-xs leading-relaxed resize-y"
                      />
                    </div>
                  </TabsContent>

                  {/* ── Tools Tab ── */}
                  <TabsContent value="agent-tools" className="mt-4">
                    <div className="grid gap-2">
                      {builtinTools.map((t) => {
                        const checked = selected.enabledToolNames.includes(t.name);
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
                              <div className="text-sm font-medium">{t.name}</div>
                              <div className="text-xs text-muted-foreground">
                                {t.description}
                              </div>
                            </div>
                          </label>
                        );
                      })}
                      {customTools.map((t) => {
                        const checked = selected.enabledToolNames.includes(t.name);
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
                              <div className="text-xs text-muted-foreground">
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
                  </TabsContent>

                  {/* ── Usage Tab ── */}
                  <TabsContent value="agent-usage" className="mt-4">
                    {usageLoading ? (
                      <div className="flex flex-col items-center justify-center py-12">
                        <Loader2 className="size-6 animate-spin text-muted-foreground" />
                        <p className="mt-2 text-sm text-muted-foreground">
                          Loading usage data...
                        </p>
                      </div>
                    ) : (
                      <>
                        {/* Summary cards */}
                        <div className="grid grid-cols-3 gap-3 mb-5">
                          <div className="rounded-lg border border-border p-3 text-center">
                            <p className="text-xs text-muted-foreground">Total Runs</p>
                            <p className="mt-1 text-lg font-semibold">
                              {usageRuns.length}
                            </p>
                          </div>
                          <div className="rounded-lg border border-border p-3 text-center">
                            <p className="text-xs text-muted-foreground">Messages</p>
                            <p className="mt-1 text-lg font-semibold">
                              {usageRuns.reduce((sum, r) => sum + r.messageCount, 0)}
                            </p>
                          </div>
                          <div className="rounded-lg border border-border p-3 text-center">
                            <p className="text-xs text-muted-foreground">Est. Cost</p>
                            <p className="mt-1 text-lg font-semibold text-muted-foreground">
                              --
                            </p>
                          </div>
                        </div>

                        {/* Cost notice */}
                        <div className="mb-5 rounded-lg border border-dashed border-border bg-muted/30 p-3">
                          <div className="flex items-start gap-2">
                            <BarChart3 className="mt-0.5 size-4 text-muted-foreground shrink-0" />
                            <div>
                              <p className="text-xs font-medium text-muted-foreground">
                                Per-run cost & token tracking coming soon
                              </p>
                              <p className="mt-0.5 text-xs text-muted-foreground/70">
                                Detailed token usage, latency, and cost breakdowns will
                                appear here once enabled.
                              </p>
                            </div>
                          </div>
                        </div>

                        {/* Run history list */}
                        <div className="mb-2 text-sm font-semibold">Run History</div>
                        {usageRuns.length === 0 ? (
                          <div className="py-10 text-center">
                            <MessageSquare className="mx-auto size-8 text-muted-foreground/40" />
                            <p className="mt-2 text-sm text-muted-foreground">
                              No runs yet for this agent.
                            </p>
                          </div>
                        ) : (
                          <div className="space-y-2">
                            {usageRuns.map((run) => (
                              <div
                                key={run.id}
                                className="flex items-center justify-between gap-3 rounded-lg border border-border p-3 transition-colors hover:bg-accent/30 cursor-pointer"
                                onClick={() =>
                                  window.open(`/chat?id=${run.id}`, "_blank")
                                }
                              >
                                <div className="min-w-0 flex-1">
                                  <div className="truncate text-sm font-medium">
                                    {run.title ?? "Untitled conversation"}
                                  </div>
                                  <div className="mt-0.5 flex items-center gap-2 text-xs text-muted-foreground">
                                    <span>
                                      {run.messageCount} message
                                      {run.messageCount !== 1 ? "s" : ""}
                                    </span>
                                    <span className="rounded-full bg-muted px-1.5 py-0.5 text-[10px]">
                                      {run.channel}
                                    </span>
                                  </div>
                                </div>
                                <div className="shrink-0 text-xs text-muted-foreground">
                                  {new Date(run.updatedAt).toLocaleDateString(undefined, {
                                    month: "short",
                                    day: "numeric",
                                    hour: "2-digit",
                                    minute: "2-digit",
                                  })}
                                </div>
                              </div>
                            ))}
                          </div>
                        )}
                      </>
                    )}
                  </TabsContent>

                  {/* ── Skills Tab ── */}
                  <TabsContent value="agent-skills" className="mt-4">
                    <div className="grid gap-2">
                      {skills.map((s) => {
                        const checked = selected.enabledSkillNames.includes(s.name);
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
                              <div className="text-sm font-medium">{s.name}</div>
                              <div className="text-xs text-muted-foreground">
                                {s.description}
                                {selected.templateId
                                  ? " (managed by admin template)"
                                  : ""}
                              </div>
                              {!s.eligible && (
                                <div className="mt-1 text-xs text-destructive/80">
                                  Ineligible: {s.ineligibilityReasons.join(", ")}
                                </div>
                              )}
                            </div>
                          </label>
                        );
                      })}
                    </div>
                  </TabsContent>
                </Tabs>
              </div>
            </>
          )}
        </SheetContent>
      </Sheet>

      <Dialog open={exitDialogOpen} onOpenChange={setExitDialogOpen}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Unsaved changes</DialogTitle>
          </DialogHeader>
          <p className="text-sm text-muted-foreground">
            You have unsaved changes to this agent. What would you like to do?
          </p>
          <DialogFooter className="mt-4 flex flex-row items-center justify-between gap-2">
            <div className="flex-1">
              <Button
                variant="outline"
                className="border-destructive/40 text-destructive hover:bg-destructive/10 hover:text-destructive"
                onClick={handleDiscardAndExit}
              >
                Discard
              </Button>
            </div>
            <div className="flex items-center gap-2">
              <Button variant="ghost" onClick={() => setExitDialogOpen(false)}>
                Cancel
              </Button>
              <Button onClick={() => void handleSaveAndExit()}>Save</Button>
            </div>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* ── Skill Security Scan Modal ── */}
      <Dialog
        open={skillScanPhase !== "idle"}
        onOpenChange={(open) => {
          if (!open && skillScanPhase !== "scanning" && skillScanPhase !== "installing") {
            resetSkillDialog();
          }
        }}
      >
        <DialogContent
          className="max-w-md"
          onInteractOutside={(e) => {
            if (skillScanPhase === "scanning" || skillScanPhase === "installing") e.preventDefault();
          }}
          onEscapeKeyDown={(e) => {
            if (skillScanPhase === "scanning" || skillScanPhase === "installing") e.preventDefault();
          }}
        >
          {/* Scanning */}
          {skillScanPhase === "scanning" && (
            <>
              <DialogHeader>
                <DialogTitle className="flex items-center gap-2">
                  <Loader2 className="size-5 animate-spin text-primary" />
                  Scanning Skill
                </DialogTitle>
                <DialogDescription>
                  Checking <span className="font-medium">{skillPendingFile?.name}</span> for security issues…
                </DialogDescription>
              </DialogHeader>
              <div className="flex flex-col items-center gap-3 py-6">
                <div className="flex gap-1.5">
                  {["Checking file structure", "Scanning for threats", "Validating content"].map((label, i) => (
                    <span key={label} className="rounded-full bg-muted px-2.5 py-1 text-xs animate-pulse" style={{ animationDelay: `${i * 200}ms` }}>
                      {label}
                    </span>
                  ))}
                </div>
              </div>
            </>
          )}

          {/* Clean / Installing / Installed */}
          {(skillScanPhase === "clean" || skillScanPhase === "installing" || skillScanPhase === "installed") && (
            <>
              <DialogHeader>
                <DialogTitle className="flex items-center gap-2">
                  <CheckCircle className="size-5 text-green-500" />
                  {skillScanPhase === "installed" ? "Skill Installed" : "Scan Passed"}
                </DialogTitle>
                <DialogDescription>
                  {skillScanPhase === "installed"
                    ? "The skill was installed successfully."
                    : skillScanPhase === "installing"
                    ? "No threats found. Installing skill…"
                    : "No threats found. Proceeding to install…"}
                </DialogDescription>
              </DialogHeader>
              <div className="flex items-center justify-center py-6">
                {skillScanPhase === "installed" ? (
                  <div className="flex size-16 items-center justify-center rounded-full bg-green-500/15">
                    <CheckCircle className="size-8 text-green-500" />
                  </div>
                ) : (
                  <div className="flex flex-col items-center gap-3">
                    <div className="flex size-16 items-center justify-center rounded-full bg-green-500/15">
                      <Loader2 className="size-8 animate-spin text-green-500" />
                    </div>
                    <p className="text-sm text-muted-foreground">
                      {skillScanPhase === "installing" ? "Installing…" : "Starting installation…"}
                    </p>
                  </div>
                )}
              </div>
              {skillScanResult && (
                <p className="text-center text-xs text-muted-foreground">
                  Scanned by <span className="font-medium">{skillScanResult.scanner}</span>
                </p>
              )}
            </>
          )}

          {/* Warning / Malicious */}
          {skillScanPhase === "warning" && skillScanResult && (
            <>
              <DialogHeader>
                <DialogTitle className="flex items-center gap-2">
                  {skillScanResult.status === "malicious" ? (
                    <ShieldAlert className="size-5 text-destructive" />
                  ) : (
                    <AlertTriangle className="size-5 text-yellow-500" />
                  )}
                  {skillScanResult.status === "malicious" ? "Malicious Skill Detected" : "Suspicious Content Detected"}
                </DialogTitle>
                <DialogDescription>
                  {skillScanResult.status === "malicious"
                    ? "This skill has been flagged as potentially malicious. Installing it may harm your system."
                    : "This skill contains patterns that may be suspicious. Review the findings below."}
                </DialogDescription>
              </DialogHeader>

              {skillScanResult.findings.length > 0 && (
                <div className="rounded-lg border border-destructive/20 bg-destructive/5 p-3">
                  <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-destructive/70">Findings</p>
                  <ul className="space-y-1">
                    {skillScanResult.findings.map((f, i) => (
                      <li key={i} className="flex items-start gap-1.5 text-sm text-destructive/80">
                        <span className="mt-0.5 shrink-0">•</span>
                        <span>{f}</span>
                      </li>
                    ))}
                  </ul>
                  <p className="mt-2 text-right text-xs text-muted-foreground">
                    Scanned by <span className="font-medium">{skillScanResult.scanner}</span>
                  </p>
                </div>
              )}

              <DialogFooter className="gap-2 sm:gap-0">
                <Button variant="outline" onClick={resetSkillDialog}>Cancel</Button>
                <Button variant="destructive" onClick={() => void doSkillInstall(skillPendingFile!)}>
                  Install Anyway
                </Button>
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}
