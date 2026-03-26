"use client";

import * as React from "react";
import { Check, GitBranch, Loader2, Plus, AlertCircle } from "lucide-react";

import { Button } from "@/components/ui/button";
import { addWorkflowToWorkspace, getWorkflowRecommendations } from "../api/onboarding-api";
import type { WorkflowRecommendation } from "../types/onboarding-types";

const categoryColors: Record<string, string> = {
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

interface WorkflowRecommendationsStepProps {
  onComplete: (addedCount: number) => void;
}

export function WorkflowRecommendationsStep({
  onComplete,
}: WorkflowRecommendationsStepProps) {
  const [loading, setLoading] = React.useState(true);
  const [workflows, setWorkflows] = React.useState<WorkflowRecommendation[]>([]);
  const [visibleCount, setVisibleCount] = React.useState(4);
  const [addedIds, setAddedIds] = React.useState<Set<string>>(new Set());
  const [addingId, setAddingId] = React.useState<string | null>(null);
  const [skippedIds, setSkippedIds] = React.useState<Set<string>>(new Set());

  React.useEffect(() => {
    async function load() {
      try {
        const result = await getWorkflowRecommendations();
        setWorkflows(result.workflows);
      } catch {
        // If loading fails, just show empty state
      } finally {
        setLoading(false);
      }
    }
    void load();
  }, []);

  async function handleAdd(workflow: WorkflowRecommendation) {
    setAddingId(workflow.id);
    try {
      await addWorkflowToWorkspace(workflow.id);
      setAddedIds((prev) => new Set(prev).add(workflow.id));
    } catch {
      // silently fail
    } finally {
      setAddingId(null);
    }
  }

  function handleSkip(workflowId: string) {
    setSkippedIds((prev) => new Set(prev).add(workflowId));
    // Show more workflows if available
    setVisibleCount((c) => Math.min(c + 1, workflows.length));
  }

  const visibleWorkflows = workflows
    .filter((w) => !skippedIds.has(w.id) && !addedIds.has(w.id))
    .slice(0, visibleCount);

  const addedWorkflows = workflows.filter((w) => addedIds.has(w.id));

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center gap-4 py-16">
        <Loader2 className="size-8 animate-spin text-primary" />
        <p className="text-sm text-muted-foreground">Finding workflows for you...</p>
      </div>
    );
  }

  return (
    <div className="space-y-8">
      <div className="text-center">
        <div className="mx-auto flex size-12 items-center justify-center rounded-full bg-primary/10">
          <GitBranch className="size-6 text-primary" />
        </div>
        <h2 className="mt-4 text-2xl font-bold text-foreground">Recommended workflows</h2>
        <p className="mt-2 text-sm text-muted-foreground">
          Based on your preferences, here are some workflows to get you started
        </p>
      </div>

      {/* Added workflows */}
      {addedWorkflows.length > 0 && (
        <div className="mx-auto max-w-lg space-y-2">
          {addedWorkflows.map((w) => (
            <div
              key={w.id}
              className="flex items-center gap-3 rounded-lg border border-green-500/20 bg-green-500/5 px-4 py-3"
            >
              <Check className="size-4 text-green-500 shrink-0" />
              <span className="text-sm font-medium text-foreground">{w.name}</span>
              <span className="text-xs text-muted-foreground">Added to workspace</span>
            </div>
          ))}
        </div>
      )}

      {/* Available workflows */}
      <div className="mx-auto max-w-lg space-y-3">
        {visibleWorkflows.length === 0 && addedWorkflows.length === 0 && (
          <p className="text-center text-sm text-muted-foreground py-8">
            No workflow recommendations available. You can explore the library later.
          </p>
        )}

        {visibleWorkflows.map((w) => {
          const colorClass =
            categoryColors[w.category] ?? "bg-gray-500/15 text-gray-400";
          const isAdding = addingId === w.id;

          return (
            <div
              key={w.id}
              className="rounded-xl border border-border bg-card p-4 space-y-3"
            >
              <div className="flex items-start justify-between gap-3">
                <div className="space-y-1 min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="font-medium text-foreground">{w.name}</span>
                    <span
                      className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-medium ${colorClass}`}
                    >
                      {w.category}
                    </span>
                  </div>
                  <p className="text-xs text-muted-foreground line-clamp-2">
                    {w.description}
                  </p>
                </div>
              </div>

              {w.requiresGoogle && (
                <div className="flex items-center gap-1.5 text-xs text-amber-400">
                  <AlertCircle className="size-3" />
                  <span>Requires Google — connect in Settings after onboarding</span>
                </div>
              )}

              <div className="flex items-center gap-2">
                <Button
                  size="sm"
                  className="h-8 gap-1.5"
                  disabled={isAdding}
                  onClick={() => handleAdd(w)}
                >
                  {isAdding ? (
                    <Loader2 className="size-3.5 animate-spin" />
                  ) : (
                    <Plus className="size-3.5" />
                  )}
                  Add to Workspace
                </Button>
                <button
                  type="button"
                  className="text-xs text-muted-foreground hover:text-foreground"
                  onClick={() => handleSkip(w.id)}
                >
                  Skip
                </button>
              </div>
            </div>
          );
        })}
      </div>

      <div className="flex flex-col items-center gap-3">
        <Button onClick={() => onComplete(addedIds.size)}>
          {addedIds.size > 0 ? "Continue" : "Skip all"}
        </Button>
        {visibleWorkflows.length > 0 && addedIds.size === 0 && (
          <p className="text-xs text-muted-foreground">
            You can always add workflows from the Library later
          </p>
        )}
      </div>
    </div>
  );
}
