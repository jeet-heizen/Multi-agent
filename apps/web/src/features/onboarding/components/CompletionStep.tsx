"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { CheckCircle2, Loader2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { useAuth } from "@/features/auth/hooks/auth-context";
import { completeOnboarding } from "../api/onboarding-api";

interface CompletionStepProps {
  meetingLinksCreated: number;
  workflowsAdded: number;
}

export function CompletionStep({ meetingLinksCreated, workflowsAdded }: CompletionStepProps) {
  const router = useRouter();
  const { refreshUser } = useAuth();
  const [completing, setCompleting] = React.useState(true);

  React.useEffect(() => {
    async function finish() {
      try {
        await completeOnboarding();
        await refreshUser();
      } catch {
        // best-effort
      } finally {
        setCompleting(false);
      }
    }
    void finish();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (completing) {
    return (
      <div className="flex flex-col items-center justify-center gap-4 py-16">
        <Loader2 className="size-8 animate-spin text-primary" />
        <p className="text-sm text-muted-foreground">Finishing up...</p>
      </div>
    );
  }

  return (
    <div className="flex flex-col items-center gap-8 py-8">
      <div className="flex size-16 items-center justify-center rounded-full bg-green-500/10">
        <CheckCircle2 className="size-8 text-green-500" />
      </div>

      <div className="text-center space-y-2">
        <h2 className="text-2xl font-bold text-foreground">You&apos;re all set!</h2>
        <p className="text-sm text-muted-foreground max-w-md">
          Your workspace is ready. Here&apos;s what we set up for you:
        </p>
      </div>

      <div className="flex flex-col items-center gap-2 text-sm">
        {meetingLinksCreated > 0 && (
          <div className="flex items-center gap-2 text-muted-foreground">
            <CheckCircle2 className="size-4 text-green-500" />
            <span>{meetingLinksCreated} meeting link{meetingLinksCreated !== 1 ? "s" : ""} created</span>
          </div>
        )}
        {workflowsAdded > 0 && (
          <div className="flex items-center gap-2 text-muted-foreground">
            <CheckCircle2 className="size-4 text-green-500" />
            <span>{workflowsAdded} workflow{workflowsAdded !== 1 ? "s" : ""} added to workspace</span>
          </div>
        )}
      </div>

      <Button size="lg" onClick={() => router.replace("/chat")}>
        Go to Dashboard
      </Button>
    </div>
  );
}
