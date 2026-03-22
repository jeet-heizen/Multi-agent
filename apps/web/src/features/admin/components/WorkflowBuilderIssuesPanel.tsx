"use client";

import * as React from "react";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { adminListWorkflowBuilderIssues } from "@/features/admin/api/admin-api";
import type { WorkflowBuilderIssuePublic } from "@/features/admin/api/admin-api";

function formatDate(iso: string): string {
  const d = new Date(iso);
  return d.toLocaleString(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  });
}

export function WorkflowBuilderIssuesPanel(): React.JSX.Element {
  const [issues, setIssues] = React.useState<WorkflowBuilderIssuePublic[]>([]);
  const [error, setError] = React.useState<string | null>(null);
  const [loading, setLoading] = React.useState(true);

  React.useEffect(() => {
    adminListWorkflowBuilderIssues(100)
      .then(setIssues)
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load"))
      .finally(() => setLoading(false));
  }, []);

  if (loading) {
    return (
      <div className="p-6">
        <p className="text-sm text-muted-foreground">Loading workflow builder issues…</p>
      </div>
    );
  }

  if (error) {
    return (
      <div className="p-6">
        <p className="text-sm text-destructive">{error}</p>
      </div>
    );
  }

  if (issues.length === 0) {
    return (
      <div className="p-6">
        <p className="text-sm text-muted-foreground">
          No workflow builder issues recorded yet. Issues are logged when workflows fail or
          partially complete and the self-improvement flow runs.
        </p>
      </div>
    );
  }

  return (
    <div className="p-6">
      <ScrollArea className="h-[calc(100vh-180px)]">
        <div className="space-y-4">
          {issues.map((item) => (
            <Card key={item.id}>
              <CardHeader className="pb-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium">
                    {item.workflowName ?? "Unknown workflow"}
                  </span>
                  <Badge variant={item.patchApplied ? "default" : "secondary"}>
                    {item.classification}
                  </Badge>
                  {item.patchApplied && (
                    <Badge variant="outline">Auto-fixed</Badge>
                  )}
                  <span className="text-xs text-muted-foreground">
                    {formatDate(item.createdAt)}
                  </span>
                </div>
              </CardHeader>
              <CardContent className="space-y-2 text-sm">
                {item.explanation && (
                  <p className="text-muted-foreground">{item.explanation}</p>
                )}
                {item.issues.length > 0 && (
                  <div>
                    <span className="font-medium">Issues:</span>
                    <ul className="mt-1 list-inside list-disc space-y-0.5 text-muted-foreground">
                      {item.issues.map((iss, i) => (
                        <li key={i}>
                          {iss.node_label && `"${iss.node_label}"`}
                          {iss.issue_type && ` — ${iss.issue_type}`}
                          {iss.error_type && ` (${iss.error_type})`}
                          {iss.error_category && ` [${iss.error_category}]`}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                {item.fixInstruction && (
                  <p>
                    <span className="font-medium">Fix:</span>{" "}
                    <span className="text-muted-foreground">{item.fixInstruction}</span>
                  </p>
                )}
                {item.requiredAction && !item.fixInstruction && (
                  <p>
                    <span className="font-medium">Required action:</span>{" "}
                    <span className="text-muted-foreground">{item.requiredAction}</span>
                  </p>
                )}
              </CardContent>
            </Card>
          ))}
        </div>
      </ScrollArea>
    </div>
  );
}
