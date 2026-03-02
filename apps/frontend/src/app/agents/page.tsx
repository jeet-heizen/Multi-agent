"use client";

import Link from "next/link";
import * as React from "react";

import { useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Separator } from "@/components/ui/separator";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useAuth } from "@/features/auth/hooks/auth-context";
import { listAgents, updateAgent } from "@/features/agents/api/agents-api";
import { listBuiltinTools } from "@/features/agents/api/tools-api";
import type { AgentPublic } from "@/features/agents/types/agents-types";
import type { BuiltinTool } from "@/features/agents/types/tools-types";
import { listUserTools } from "@/features/user-tools/api/user-tools-api";
import { listSkills } from "@/features/skills/api/skills-api";
import type { SkillPublic } from "@/features/skills/types/skills-types";

export default function AgentsSettingsPage(): React.JSX.Element {
  const router = useRouter();
  const { state } = useAuth();

  const [agents, setAgents] = React.useState<AgentPublic[]>([]);
  const [tools, setTools] = React.useState<BuiltinTool[]>([]);
  const [customTools, setCustomTools] = React.useState<{ name: string; description: string }[]>([]);
  const [skills, setSkills] = React.useState<SkillPublic[]>([]);
  const [selectedAgentId, setSelectedAgentId] = React.useState<string | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [isBusy, setIsBusy] = React.useState(false);

  const selected = React.useMemo(
    () => agents.find((a) => a.id === selectedAgentId) ?? null,
    [agents, selectedAgentId],
  );

  React.useEffect(() => {
    if (state.status === "unauthenticated") router.replace("/login");
    if (state.status !== "authenticated") return;

    async function load() {
      const [a, t, u, s] = await Promise.all([
        listAgents(),
        listBuiltinTools(),
        listUserTools(),
        listSkills(),
      ]);
      setAgents(a);
      setTools(t);
      setCustomTools(u.map((x) => ({ name: x.name, description: x.description })));
      setSkills(s);
      setSelectedAgentId((prev) => prev ?? a.find((x) => x.kind === "main")?.id ?? a[0]?.id ?? null);
    }

    load().catch((e) => setError(e instanceof Error ? e.message : "Failed to load"));
  }, [router, state.status]);

  async function toggleTool(toolName: string) {
    if (!selected) return;
    // Agents that come from an admin template inherit tools from that template.
    // Prevent per-agent overrides so admin changes stay in sync.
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

  return (
    <div className="grid min-h-screen grid-cols-[280px_1fr]">
      <aside className="border-r bg-card">
        <div className="flex items-center justify-between p-4">
          <div className="text-sm font-medium">Agents</div>
          <Button variant="ghost" size="sm" asChild>
            <Link href="/chat">Back</Link>
          </Button>
        </div>
        <Separator />
        <ScrollArea className="h-[calc(100vh-57px)]">
          <div className="p-2">
            {agents.map((a) => (
              <button
                key={a.id}
                className={[
                  "flex w-full items-center justify-between rounded-md px-3 py-2 text-left text-sm",
                  selectedAgentId === a.id ? "bg-accent text-accent-foreground" : "hover:bg-accent/50",
                ].join(" ")}
                onClick={() => setSelectedAgentId(a.id)}
              >
                <span className="truncate">{a.name}</span>
                <span className="text-xs text-muted-foreground">{a.kind}</span>
              </button>
            ))}
          </div>
        </ScrollArea>
      </aside>

      <main className="p-4">
        {selected ? (
          <Card>
            <CardHeader>
              <CardTitle>{selected.name}</CardTitle>
              <CardDescription>Enable tools and skills for this agent.</CardDescription>
            </CardHeader>
            <CardContent>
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
                        <label key={`builtin-${t.name}`} className="flex items-start gap-3 rounded-md border p-3">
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
                        <label key={`custom-${t.name}`} className="flex items-start gap-3 rounded-md border border-primary/30 bg-muted/30 p-3">
                          <Checkbox
                            checked={checked}
                            disabled={isBusy || !!selected.templateId}
                            onCheckedChange={() => void toggleTool(t.name)}
                          />
                          <div className="min-w-0">
                            <div className="flex items-center gap-2 text-sm font-medium">
                              {t.name}
                              <span className="rounded bg-primary/20 px-1.5 py-0.5 text-xs text-primary">custom</span>
                            </div>
                            <div className="text-sm text-muted-foreground">{t.description}</div>
                          </div>
                        </label>
                      );
                    })}
                  </div>
                  <p className="mt-2 text-xs text-muted-foreground">
                    Build custom tools in <Link href="/tools/builder" className="underline">Tools → Builder</Link>.
                  </p>
                </TabsContent>

                <TabsContent value="skills" className="mt-4">
                  <div className="grid gap-2">
                    {skills.map((s) => {
                      const checked = selected.enabledSkillNames.includes(s.name);
                      return (
                        <label key={s.name} className="flex items-start gap-3 rounded-md border p-3">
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
                              <div className="mt-1 text-xs text-muted-foreground">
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
        ) : (
          <Card className="p-6">
            <p className="text-sm text-muted-foreground">Select an agent.</p>
          </Card>
        )}
      </main>
    </div>
  );
}

