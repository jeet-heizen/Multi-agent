"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Textarea } from "@/components/ui/textarea";
import { useAuth } from "@/features/auth/hooks/auth-context";
import { listAgents } from "@/features/agents/api/agents-api";
import type { AgentPublic } from "@/features/agents/types/agents-types";
import {
  createCronJob,
  deleteCronJob,
  listCronJobs,
  toggleCronJob,
  type CronJobPublic,
} from "@/features/cron/api/cron-api";

export default function CronJobsPage(): React.JSX.Element | null {
  const router = useRouter();
  const { state } = useAuth();

  const [agents, setAgents] = React.useState<AgentPublic[]>([]);
  const [jobs, setJobs] = React.useState<CronJobPublic[]>([]);
  const [selectedJobId, setSelectedJobId] = React.useState<string | null>(null);
  const [name, setName] = React.useState("");
  const [agentId, setAgentId] = React.useState("");
  const [cronExpression, setCronExpression] = React.useState("");
  const [prompt, setPrompt] = React.useState("");
  const [isBusy, setIsBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (state.status === "unauthenticated") router.replace("/login");
  }, [router, state.status]);

  React.useEffect(() => {
    if (state.status !== "authenticated") return;

    async function load() {
      const [a, j] = await Promise.all([listAgents(), listCronJobs()]);
      setAgents(a);
      setJobs(j);
      if (a.length > 0) {
        setAgentId((prev) => prev || a[0]!.id);
      }
    }

    load().catch((e) => setError(e instanceof Error ? e.message : "Failed to load cron jobs"));
  }, [state.status]);

  const agentById = React.useMemo(
    () => Object.fromEntries(agents.map((a) => [a.id, a] as const)),
    [agents],
  );

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    if (!agentId || !name || !cronExpression || !prompt) {
      setError("Please fill in all fields.");
      return;
    }

    setIsBusy(true);
    setError(null);
    try {
      const created = await createCronJob({ agentId, name, cronExpression, prompt });
      setJobs((prev) => [created, ...prev]);
      setSelectedJobId(created.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create cron job");
    } finally {
      setIsBusy(false);
    }
  }

  async function handleToggle(job: CronJobPublic) {
    setIsBusy(true);
    setError(null);
    try {
      const updated = await toggleCronJob(job.id, !job.enabled);
      setJobs((prev) => prev.map((j) => (j.id === updated.id ? updated : j)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update cron job");
    } finally {
      setIsBusy(false);
    }
  }

  async function handleDelete(job: CronJobPublic) {
    setIsBusy(true);
    setError(null);
    try {
      await deleteCronJob(job.id);
      setJobs((prev) => prev.filter((j) => j.id !== job.id));
      if (selectedJobId === job.id) {
        setSelectedJobId(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete cron job");
    } finally {
      setIsBusy(false);
    }
  }

  if (state.status !== "authenticated") return null;

  return (
    <div className="flex h-screen flex-col bg-background text-foreground">
      <header className="flex items-center justify-between border-b px-4 py-2">
        <div className="flex items-center gap-3">
          <Link href="/chat" className="text-lg font-bold">
            ← Chat
          </Link>
          <span className="text-muted-foreground">|</span>
          <span className="text-lg font-semibold">Cron Jobs</span>
        </div>
      </header>

      <div className="grid flex-1 grid-cols-[320px_1fr] overflow-hidden">
        {/* Left: jobs list */}
        <div className="border-r flex flex-col">
          <div className="p-3 border-b">
            <div className="text-sm font-medium">Existing jobs</div>
          </div>
          <ScrollArea className="flex-1">
            <div className="p-2 space-y-2">
              {jobs.map((job) => {
                const agent = agentById[job.agentId];
                return (
                  <button
                    key={job.id}
                    type="button"
                    className={`w-full rounded-md border px-3 py-2 text-left text-sm transition-colors ${
                      selectedJobId === job.id ? "border-primary bg-primary/5" : "hover:bg-muted"
                    }`}
                    onClick={() => {
                      setSelectedJobId(job.id);
                      // Show the job values in the form fields for convenience
                      setAgentId(job.agentId);
                      setName(job.name);
                      setCronExpression(job.cronExpression);
                      setPrompt(job.prompt);
                    }}
                  >
                    <div className="flex items-center justify-between">
                      <div className="font-medium truncate">{job.name}</div>
                      <span
                        className={`ml-2 rounded-full px-2 py-0.5 text-[10px] font-medium ${
                          job.enabled
                            ? "bg-emerald-500/10 text-emerald-500"
                            : "bg-slate-500/10 text-slate-400"
                        }`}
                      >
                        {job.enabled ? "Enabled" : "Disabled"}
                      </span>
                    </div>
                    <div className="mt-1 text-xs text-muted-foreground">
                      {agent ? agent.name : "Unknown agent"} · {job.cronExpression}
                    </div>
                    {job.lastRunAt && (
                      <div className="mt-1 text-[11px] text-muted-foreground">
                        Last run: {new Date(job.lastRunAt).toLocaleString()}
                      </div>
                    )}
                  </button>
                );
              })}
              {jobs.length === 0 && (
                <p className="px-3 py-4 text-center text-xs text-muted-foreground">
                  No cron jobs yet. Create one on the right.
                </p>
              )}
            </div>
          </ScrollArea>
        </div>

        {/* Right: create / manage */}
        <div className="p-4 overflow-auto">
          <Card className="max-w-xl">
            <CardHeader>
              <CardTitle>Create cron job</CardTitle>
              <CardDescription>
                Run an agent automatically on a schedule with a fixed prompt.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form className="space-y-4" onSubmit={handleCreate}>
                <div className="space-y-1.5">
                  <Label className="text-xs">Agent</Label>
                  <select
                    className="w-full rounded-md border bg-background px-3 py-2 text-sm"
                    value={agentId}
                    onChange={(e) => setAgentId(e.target.value)}
                    disabled={isBusy}
                  >
                    {agents.length === 0 && <option value="">No agents available</option>}
                    {agents.map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.name} ({a.kind})
                      </option>
                    ))}
                  </select>
                </div>

                <div className="space-y-1.5">
                  <Label className="text-xs">Name</Label>
                  <Input
                    className="text-sm"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="Morning summary"
                    disabled={isBusy}
                  />
                </div>

                <div className="space-y-1.5">
                  <Label className="text-xs">Cron expression</Label>
                  <Input
                    className="text-sm"
                    value={cronExpression}
                    onChange={(e) => setCronExpression(e.target.value)}
                    placeholder="0 9 * * 1-5"
                    disabled={isBusy}
                  />
                  <p className="text-[11px] text-muted-foreground">
                    Standard crontab format. Example: <code>0 9 * * 1-5</code> (weekdays at 09:00).
                  </p>
                </div>

                <div className="space-y-1.5">
                  <Label className="text-xs">Prompt</Label>
                  <Textarea
                    className="text-sm"
                    rows={4}
                    value={prompt}
                    onChange={(e) => setPrompt(e.target.value)}
                    placeholder="Summarize my new emails from the last 24 hours."
                    disabled={isBusy}
                  />
                </div>

                <div className="flex items-center justify-between pt-2">
                  <Button type="submit" size="sm" disabled={isBusy || !agentId}>
                    {isBusy ? "Working..." : "Create job"}
                  </Button>
                </div>
              </form>

              {selectedJobId && (
                <div className="mt-6 border-t pt-4">
                  {jobs
                    .filter((j) => j.id === selectedJobId)
                    .map((job) => (
                      <div key={job.id} className="flex items-center justify-between gap-4">
                        <label className="flex items-center gap-2 text-sm">
                          <Checkbox
                            checked={job.enabled}
                            onCheckedChange={() => void handleToggle(job)}
                            disabled={isBusy}
                          />
                          <span>Enabled</span>
                        </label>
                        <Button
                          type="button"
                          size="sm"
                          variant="destructive"
                          onClick={() => void handleDelete(job)}
                          disabled={isBusy}
                        >
                          Delete job
                        </Button>
                      </div>
                    ))}
                </div>
              )}

              {error && <p className="mt-4 text-sm text-destructive">{error}</p>}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}

