"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import {
  Search,
  Bot,
  GitBranch,
  Wrench,
  Sparkles,
  Star,
  Download,
  Users,
  ChevronRight,
  TrendingUp,
} from "lucide-react";

import { Input } from "@/components/ui/input";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useAuth } from "@/features/auth/hooks/auth-context";
import {
  listAgentLibrary,
  listWorkflowLibrary,
  getAgentLibraryMetrics,
  getWorkflowLibraryMetrics,
} from "@/features/library/api/library-api";
import type {
  AgentTemplatePublic,
  WorkflowTemplatePublic,
} from "@/features/library/types/library-types";

// ── Hardcoded store metadata ─────────────────────────────────────────

const PUBLISHER = "Pags";

function getRating(id: string): number {
  let hash = 0;
  for (let i = 0; i < id.length; i++) {
    hash = (hash << 3) + hash + id.charCodeAt(i);
    hash |= 0;
  }
  return 3.5 + (Math.abs(hash % 15) / 10);
}

function formatCount(n: number): string {
  if (n >= 1000) return `${(n / 1000).toFixed(1)}k`;
  return String(n);
}

const workflowCategoryColors: Record<string, string> = {
  Automation: "bg-blue-500/15 text-blue-400",
  Research: "bg-cyan-500/15 text-cyan-400",
  Content: "bg-purple-500/15 text-purple-400",
  Development: "bg-green-500/15 text-green-400",
  Data: "bg-orange-500/15 text-orange-400",
  Support: "bg-pink-500/15 text-pink-400",
  Documents: "bg-yellow-500/15 text-yellow-400",
  Monitoring: "bg-red-500/15 text-red-400",
  Setup: "bg-indigo-500/15 text-indigo-400",
  Reporting: "bg-emerald-500/15 text-emerald-400",
  Sales: "bg-violet-500/15 text-violet-400",
  Productivity: "bg-teal-500/15 text-teal-400",
};

// ── Featured banner ──────────────────────────────────────────────────

function FeaturedBanner({
  item,
  type,
  addCount,
  onClick,
}: {
  item: AgentTemplatePublic | WorkflowTemplatePublic;
  type: "agent" | "workflow";
  addCount: number;
  onClick: () => void;
}) {
  return (
    <button
      onClick={onClick}
      className="w-full rounded-xl border border-primary/20 bg-linear-to-r from-primary/10 via-primary/5 to-transparent p-5 text-left transition-all duration-200 ease-out hover:shadow-md hover:border-primary/40"
    >
      <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-primary">
        <TrendingUp className="size-3" />
        Featured {type}
      </div>
      <h3 className="mt-2 text-lg font-bold">{item.name}</h3>
      <p className="mt-1 text-sm text-muted-foreground line-clamp-2">
        {item.description}
      </p>
      <div className="mt-3 flex items-center gap-4 text-xs text-muted-foreground">
        <span className="font-medium text-foreground">{PUBLISHER}</span>
        <span className="flex items-center gap-1">
          <Users className="size-3" />
          {formatCount(addCount)} adds
        </span>
        <span className="flex items-center gap-1">
          <Star className="size-3 text-yellow-500" />
          {getRating(item.id).toFixed(1)}
        </span>
      </div>
    </button>
  );
}

// ── Card components ──────────────────────────────────────────────────

function AgentCard({
  template,
  addCount,
  onClick,
}: {
  template: AgentTemplatePublic;
  addCount: number;
  onClick: () => void;
}) {
  const rating = getRating(template.id);

  return (
    <button
      onClick={onClick}
      className="group flex w-full items-start gap-4 rounded-xl border border-border p-4 text-left transition-all duration-200 ease-out hover:shadow-md hover:border-primary/30 hover:bg-accent/20"
    >
      <div className="flex size-12 shrink-0 items-center justify-center rounded-xl bg-primary/15 text-primary">
        <Bot className="size-6" />
      </div>
      <div className="min-w-0 flex-1">
        <h3 className="text-sm font-semibold truncate">{template.name}</h3>
        <p className="mt-0.5 text-xs text-muted-foreground line-clamp-2">
          {template.description}
        </p>
        <div className="mt-2 flex items-center gap-3 text-[11px] text-muted-foreground">
          <span className="font-medium text-foreground/70">{PUBLISHER}</span>
          <span className="flex items-center gap-1">
            <Star className="size-3 text-yellow-500 fill-yellow-500" />
            {rating.toFixed(1)}
          </span>
          <span className="flex items-center gap-1">
            <Download className="size-3" />
            {formatCount(addCount)} adds
          </span>
          <span className="flex items-center gap-0.5">
            <Wrench className="size-3" />
            {template.defaultEnabledToolNames.length}
          </span>
          <span className="flex items-center gap-0.5">
            <Sparkles className="size-3" />
            {template.defaultEnabledSkillNames.length}
          </span>
        </div>
      </div>
      <ChevronRight className="size-4 shrink-0 text-muted-foreground opacity-0 group-hover:opacity-100 transition-opacity mt-1" />
    </button>
  );
}

function WorkflowCard({
  template,
  addCount,
  onClick,
}: {
  template: WorkflowTemplatePublic;
  addCount: number;
  onClick: () => void;
}) {
  const rating = getRating(template.id);
  const catColor =
    workflowCategoryColors[template.category] ?? "bg-muted text-muted-foreground";

  return (
    <button
      onClick={onClick}
      className="group flex w-full items-start gap-4 rounded-xl border border-border p-4 text-left transition-all duration-200 ease-out hover:shadow-md hover:border-primary/30 hover:bg-accent/20"
    >
      <div className="flex size-12 shrink-0 items-center justify-center rounded-xl bg-chart-4/15 text-chart-4">
        <GitBranch className="size-6" />
      </div>
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <h3 className="text-sm font-semibold truncate">{template.name}</h3>
          <span
            className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${catColor}`}
          >
            {template.category}
          </span>
        </div>
        <p className="mt-0.5 text-xs text-muted-foreground line-clamp-2">
          {template.description}
        </p>
        <div className="mt-2 flex items-center gap-3 text-[11px] text-muted-foreground">
          <span className="font-medium text-foreground/70">{PUBLISHER}</span>
          <span className="flex items-center gap-1">
            <Star className="size-3 text-yellow-500 fill-yellow-500" />
            {rating.toFixed(1)}
          </span>
          <span className="flex items-center gap-1">
            <Download className="size-3" />
            {formatCount(addCount)} adds
          </span>
          <span>{template.graph.nodes.length} nodes</span>
        </div>
      </div>
      <ChevronRight className="size-4 shrink-0 text-muted-foreground opacity-0 group-hover:opacity-100 transition-opacity mt-1" />
    </button>
  );
}

// ── Page ─────────────────────────────────────────────────────────────

export default function LibraryPage(): React.JSX.Element {
  const router = useRouter();
  const { state } = useAuth();

  const [agents, setAgents] = React.useState<AgentTemplatePublic[]>([]);
  const [workflows, setWorkflows] = React.useState<WorkflowTemplatePublic[]>([]);
  const [agentAddCounts, setAgentAddCounts] = React.useState<Map<string, number>>(
    new Map(),
  );
  const [workflowAddCounts, setWorkflowAddCounts] = React.useState<
    Map<string, number>
  >(new Map());
  const [error, setError] = React.useState<string | null>(null);
  const [searchQuery, setSearchQuery] = React.useState("");

  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    Promise.all([
      listAgentLibrary(),
      listWorkflowLibrary().catch(() => [] as WorkflowTemplatePublic[]),
      getAgentLibraryMetrics().catch(() => ({ items: [] })),
      getWorkflowLibraryMetrics().catch(() => ({ items: [] })),
    ])
      .then(([a, w, aMetrics, wMetrics]) => {
        setAgents(a);
        setWorkflows(w);
        const agentMap = new Map<string, number>();
        for (const item of aMetrics.items) {
          agentMap.set(item.templateId, item.addCount);
        }
        setAgentAddCounts(agentMap);
        const workflowMap = new Map<string, number>();
        for (const item of wMetrics.items) {
          workflowMap.set(item.templateId, item.addCount);
        }
        setWorkflowAddCounts(workflowMap);
      })
      .catch((e) =>
        setError(e instanceof Error ? e.message : "Failed to load"),
      );
  }, [state.status]);

  const filteredAgents = React.useMemo(() => {
    if (!searchQuery) return agents;
    const q = searchQuery.toLowerCase();
    return agents.filter(
      (t) =>
        t.name.toLowerCase().includes(q) ||
        t.description.toLowerCase().includes(q),
    );
  }, [agents, searchQuery]);

  const filteredWorkflows = React.useMemo(() => {
    if (!searchQuery) return workflows;
    const q = searchQuery.toLowerCase();
    return workflows.filter(
      (w) =>
        w.name.toLowerCase().includes(q) ||
        w.description.toLowerCase().includes(q) ||
        w.category.toLowerCase().includes(q),
    );
  }, [workflows, searchQuery]);

  function openDetail(type: "agent" | "workflow", id: string) {
    router.push(`/library/${id}?type=${type}`);
  }

  return (
    <div className="flex h-full flex-col">
      {/* Header */}
      <div className="border-b border-border px-6 py-4">
        <h1 className="text-xl font-semibold">Library</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Discover agents and workflows published by {PUBLISHER}. Add them to
          your workspace with one click.
        </p>
        <div className="mt-4 relative max-w-md">
          <Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            placeholder="Search the library..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="h-9 pl-9"
          />
        </div>
      </div>

      {error && (
        <div className="px-6 pt-4">
          <p className="text-sm text-destructive">{error}</p>
        </div>
      )}

      <Tabs defaultValue="agents" className="flex flex-1 flex-col min-h-0">
        <div className="border-b border-border px-6">
          <TabsList className="h-11">
            <TabsTrigger value="agents" className="gap-2">
              <Bot className="size-4" />
              Agents
              <span className="ml-1 rounded-full bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
                {agents.length}
              </span>
            </TabsTrigger>
            <TabsTrigger value="workflows" className="gap-2">
              <GitBranch className="size-4" />
              Workflows
              <span className="ml-1 rounded-full bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
                {workflows.length}
              </span>
            </TabsTrigger>
          </TabsList>
        </div>

        {/* ═══ Agents Tab ═══ */}
        <TabsContent value="agents" className="flex-1 min-h-0 mt-0">
          <ScrollArea className="h-full">
            <div className="mx-auto max-w-3xl p-6 space-y-4">
              {!searchQuery && filteredAgents.length > 0 && (
                <FeaturedBanner
                  item={filteredAgents[0]}
                  type="agent"
                  addCount={agentAddCounts.get(filteredAgents[0].id) ?? 0}
                  onClick={() => openDetail("agent", filteredAgents[0].id)}
                />
              )}
              <div className="space-y-2">
                {filteredAgents.map((t) => (
                  <AgentCard
                    key={t.id}
                    template={t}
                    addCount={agentAddCounts.get(t.id) ?? 0}
                    onClick={() => openDetail("agent", t.id)}
                  />
                ))}
              </div>
              {filteredAgents.length === 0 && (
                <div className="py-16 text-center text-sm text-muted-foreground">
                  {searchQuery
                    ? "No agents match your search."
                    : "No agent templates available yet."}
                </div>
              )}
            </div>
          </ScrollArea>
        </TabsContent>

        {/* ═══ Workflows Tab ═══ */}
        <TabsContent value="workflows" className="flex-1 min-h-0 mt-0">
          <ScrollArea className="h-full">
            <div className="mx-auto max-w-3xl p-6 space-y-4">
              {!searchQuery && filteredWorkflows.length > 0 && (
                <FeaturedBanner
                  item={filteredWorkflows[0]}
                  type="workflow"
                  addCount={workflowAddCounts.get(filteredWorkflows[0].id) ?? 0}
                  onClick={() =>
                    openDetail("workflow", filteredWorkflows[0].id)
                  }
                />
              )}
              <div className="space-y-2">
                {filteredWorkflows.map((w) => (
                  <WorkflowCard
                    key={w.id}
                    template={w}
                    addCount={workflowAddCounts.get(w.id) ?? 0}
                    onClick={() => openDetail("workflow", w.id)}
                  />
                ))}
              </div>
              {filteredWorkflows.length === 0 && (
                <div className="py-16 text-center text-sm text-muted-foreground">
                  {searchQuery
                    ? "No workflows match your search."
                    : "No workflow templates available yet."}
                </div>
              )}
            </div>
          </ScrollArea>
        </TabsContent>
      </Tabs>
    </div>
  );
}
