"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import {
  Search,
  Plus,
  Bot,
  GitBranch,
  Wrench,
  Sparkles,
  Globe,
  Lock,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { useAuth } from "@/features/auth/hooks/auth-context";
import { createConversation } from "@/features/chat/api/chat-api";
import { addTemplateToWorkspace, addWorkflowTemplateToWorkspace, listAgentLibrary, listWorkflowLibrary, publishTemplate } from "@/features/library/api/library-api";
import type { AgentTemplatePublic, WorkflowTemplatePublic } from "@/features/library/types/library-types";

const categoryColors: Record<string, string> = {
  public: "bg-emerald-500/15 text-emerald-500",
  private: "bg-orange-500/15 text-orange-400",
};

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

export default function LibraryPage(): React.JSX.Element {
  const router = useRouter();
  const { state } = useAuth();

  const [items, setItems] = React.useState<AgentTemplatePublic[]>([]);
  const [workflows, setWorkflows] = React.useState<WorkflowTemplatePublic[]>([]);
  const [error, setError] = React.useState<string | null>(null);
  const [isBusy, setIsBusy] = React.useState(false);
  const [searchQuery, setSearchQuery] = React.useState("");

  // Publish dialog state
  const [name, setName] = React.useState("");
  const [description, setDescription] = React.useState("");
  const [systemPrompt, setSystemPrompt] = React.useState("");

  async function reload() {
    const [templates, wf] = await Promise.all([
      listAgentLibrary(),
      listWorkflowLibrary().catch(() => [] as WorkflowTemplatePublic[]),
    ]);
    setItems(templates);
    setWorkflows(wf);
  }

  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    reload().catch((e) => setError(e instanceof Error ? e.message : "Failed to load"));
  }, [router, state.status]);

  const filteredAgents = React.useMemo(() => {
    if (!searchQuery) return items;
    const q = searchQuery.toLowerCase();
    return items.filter(
      (t) => t.name.toLowerCase().includes(q) || t.description.toLowerCase().includes(q),
    );
  }, [items, searchQuery]);

  const filteredWorkflows = React.useMemo(() => {
    if (!searchQuery) return workflows;
    const q = searchQuery.toLowerCase();
    return workflows.filter((w) => w.name.toLowerCase().includes(q) || w.description.toLowerCase().includes(q) || w.category.toLowerCase().includes(q));
  }, [workflows, searchQuery]);

  async function onAddWorkflow(templateId: string) {
    setIsBusy(true);
    setError(null);
    try {
      const { workflowId } = await addWorkflowTemplateToWorkspace(templateId);
      router.push(`/workflows?id=${workflowId}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to add workflow");
    } finally {
      setIsBusy(false);
    }
  }

  async function onAdd(templateId: string) {
    setIsBusy(true);
    setError(null);
    try {
      const { agentId } = await addTemplateToWorkspace(templateId);
      const convo = await createConversation({ agentId, title: null });
      router.push(`/chat?agent=${agentId}&conversation=${convo.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to add");
    } finally {
      setIsBusy(false);
    }
  }

  async function onPublish() {
    const n = name.trim();
    const d = description.trim();
    if (!n || !d) return;
    setIsBusy(true);
    setError(null);
    try {
      await publishTemplate({
        name: n,
        description: d,
        systemPrompt: systemPrompt.trim() ? systemPrompt : null,
        defaultEnabledToolNames: [],
        defaultEnabledSkillNames: [],
        visibility: "public",
      });
      setName("");
      setDescription("");
      setSystemPrompt("");
      await reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to publish");
    } finally {
      setIsBusy(false);
    }
  }

  return (
    <div className="flex h-full flex-col">
      {/* Header */}
      <header className="border-b border-border px-6 py-4">
        <div className="flex items-center justify-between">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-primary">Library</p>
            <h1 className="mt-1 text-2xl font-bold">Template Library</h1>
            <p className="mt-1 text-sm text-muted-foreground">
              Browse agent templates and workflow blueprints. Add them to your workspace with one click.
            </p>
          </div>
          <Dialog>
            <DialogTrigger asChild>
              <Button className="gap-2" disabled={isBusy}>
                <Plus className="size-4" />
                Publish Template
              </Button>
            </DialogTrigger>
            <DialogContent>
              <DialogHeader>
                <DialogTitle>Publish Agent Template</DialogTitle>
              </DialogHeader>
              <div className="grid gap-3">
                <div className="grid gap-2">
                  <Label htmlFor="tpl-name">Name</Label>
                  <Input id="tpl-name" placeholder="e.g. Customer Support Bot" value={name} onChange={(e) => setName(e.target.value)} />
                </div>
                <div className="grid gap-2">
                  <Label htmlFor="tpl-desc">Description</Label>
                  <Input id="tpl-desc" placeholder="What does this agent do?" value={description} onChange={(e) => setDescription(e.target.value)} />
                </div>
                <div className="grid gap-2">
                  <Label htmlFor="tpl-prompt">System Prompt (optional)</Label>
                  <Textarea
                    id="tpl-prompt"
                    placeholder="You are a helpful assistant that..."
                    value={systemPrompt}
                    onChange={(e) => setSystemPrompt(e.target.value)}
                    rows={5}
                  />
                </div>
                <Button onClick={() => void onPublish()} disabled={isBusy || !name.trim() || !description.trim()}>
                  Publish
                </Button>
              </div>
            </DialogContent>
          </Dialog>
        </div>

        {/* Search bar */}
        <div className="mt-4 flex items-center gap-3">
          <div className="relative flex-1 max-w-md">
            <Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              placeholder="Search templates and workflows..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="h-9 pl-9"
            />
          </div>
          <span className="text-sm text-muted-foreground">
            {items.length} agents &middot; {workflows.length} workflows
          </span>
        </div>
      </header>

      {/* Tabs */}
      <div className="flex-1 overflow-hidden">
        <Tabs defaultValue="agents" className="flex h-full flex-col">
          <div className="border-b border-border px-6">
            <TabsList className="h-auto bg-transparent p-0">
              <TabsTrigger
                value="agents"
                className="rounded-none border-b-2 border-transparent px-4 py-3 data-[state=active]:border-primary data-[state=active]:bg-transparent data-[state=active]:shadow-none"
              >
                <Bot className="mr-2 size-4" />
                Agent Templates ({filteredAgents.length})
              </TabsTrigger>
              <TabsTrigger
                value="workflows"
                className="rounded-none border-b-2 border-transparent px-4 py-3 data-[state=active]:border-primary data-[state=active]:bg-transparent data-[state=active]:shadow-none"
              >
                <GitBranch className="mr-2 size-4" />
                Workflow Templates ({filteredWorkflows.length})
              </TabsTrigger>
            </TabsList>
          </div>

          {/* Agent Templates Tab */}
          <TabsContent value="agents" className="mt-0 flex-1 overflow-hidden">
            <ScrollArea className="h-full">
              <div className="grid grid-cols-1 gap-4 p-6 md:grid-cols-2 lg:grid-cols-3">
                {filteredAgents.map((template) => (
                  <Card
                    key={template.id}
                    className="group flex flex-col transition-colors hover:border-primary/40"
                  >
                    <CardHeader className="pb-3">
                      <div className="flex items-start justify-between">
                        <div className="flex size-10 items-center justify-center rounded-lg bg-primary/15 text-primary">
                          <Bot className="size-5" />
                        </div>
                        <span
                          className={`rounded-full px-2.5 py-0.5 text-[10px] font-medium uppercase ${
                            categoryColors[template.visibility] ?? categoryColors.public
                          }`}
                        >
                          {template.visibility === "public" ? (
                            <span className="flex items-center gap-1"><Globe className="size-3" /> Public</span>
                          ) : (
                            <span className="flex items-center gap-1"><Lock className="size-3" /> Private</span>
                          )}
                        </span>
                      </div>
                      <CardTitle className="mt-3 text-base">{template.name}</CardTitle>
                      <CardDescription className="line-clamp-2 text-sm">
                        {template.description}
                      </CardDescription>
                    </CardHeader>
                    <CardContent className="mt-auto pt-0">
                      <div className="mb-3 flex items-center gap-3">
                        <span className="flex items-center gap-1 text-xs text-muted-foreground">
                          <Wrench className="size-3" />
                          {template.defaultEnabledToolNames.length} tools
                        </span>
                        <span className="flex items-center gap-1 text-xs text-muted-foreground">
                          <Sparkles className="size-3" />
                          {template.defaultEnabledSkillNames.length} skills
                        </span>
                      </div>
                      <Button
                        size="sm"
                        className="w-full gap-2"
                        disabled={isBusy}
                        onClick={() => void onAdd(template.id)}
                      >
                        <Plus className="size-4" />
                        Add to Workspace
                      </Button>
                    </CardContent>
                  </Card>
                ))}

                {filteredAgents.length === 0 && (
                  <div className="col-span-full py-12 text-center text-sm text-muted-foreground">
                    {searchQuery ? "No agent templates match your search." : "No agent templates available yet."}
                  </div>
                )}
              </div>
            </ScrollArea>
          </TabsContent>

          {/* Workflow Templates Tab */}
          <TabsContent value="workflows" className="mt-0 flex-1 overflow-hidden">
            <ScrollArea className="h-full">
              <div className="grid grid-cols-1 gap-4 p-6 md:grid-cols-2 lg:grid-cols-3">
                {filteredWorkflows.map((wt) => (
                  <Card
                    key={wt.id}
                    className="group flex flex-col transition-colors hover:border-primary/40"
                  >
                    <CardHeader className="pb-3">
                      <div className="flex items-start justify-between">
                        <div className="flex size-10 items-center justify-center rounded-lg bg-chart-4/15 text-chart-4">
                          <GitBranch className="size-5" />
                        </div>
                        <span
                          className={`rounded-full px-2.5 py-0.5 text-[10px] font-medium uppercase ${
                            workflowCategoryColors[wt.category] ?? "bg-muted text-muted-foreground"
                          }`}
                        >
                          {wt.category}
                        </span>
                      </div>
                      <CardTitle className="mt-3 text-base">{wt.name}</CardTitle>
                      <CardDescription className="line-clamp-2 text-sm">
                        {wt.description}
                      </CardDescription>
                    </CardHeader>
                    <CardContent className="mt-auto pt-0">
                      <div className="mb-3 flex items-center gap-3 text-xs text-muted-foreground">
                        <span>{wt.graph.nodes.length} nodes</span>
                        <span>&middot;</span>
                        <span>{wt.graph.edges.length} edges</span>
                      </div>
                      <Button
                        size="sm"
                        className="w-full gap-2"
                        disabled={isBusy}
                        onClick={() => void onAddWorkflow(wt.id)}
                      >
                        <Plus className="size-4" />
                        Add to Workspace
                      </Button>
                    </CardContent>
                  </Card>
                ))}

                {filteredWorkflows.length === 0 && (
                  <div className="col-span-full py-12 text-center text-sm text-muted-foreground">
                    {searchQuery
                      ? "No workflow templates match your search."
                      : "No workflow templates available yet."}
                  </div>
                )}
              </div>
            </ScrollArea>
          </TabsContent>
        </Tabs>
      </div>

      {error ? (
        <div className="border-t border-border px-6 py-3">
          <p className="text-sm text-destructive">{error}</p>
        </div>
      ) : null}
    </div>
  );
}
