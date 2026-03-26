"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { Loader2 } from "lucide-react";

import { useAuth } from "@/features/auth/hooks/auth-context";
import { getOnboardingStatus } from "@/features/onboarding/api/onboarding-api";
import { OnboardingWizard } from "@/features/onboarding/components/OnboardingWizard";

export default function OnboardingPage() {
  const router = useRouter();
  const { state } = useAuth();

  const [initialStep, setInitialStep] = React.useState<number | null>(null);
  const [initialAnswers, setInitialAnswers] = React.useState<Record<string, string>>({});

  React.useEffect(() => {
    if (state.status === "unauthenticated") {
      router.replace("/login");
    }
    if (state.status === "authenticated" && state.user.onboardingCompleted) {
      router.replace("/chat");
    }
  }, [router, state]);

  // Fetch persisted onboarding status for resume
  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    if (state.user.onboardingCompleted) return;

    async function loadStatus() {
      try {
        const status = await getOnboardingStatus();
        setInitialStep(status.step);
        setInitialAnswers(status.answers ?? {});
      } catch {
        // Default to step 0
        setInitialStep(0);
      }
    }
    void loadStatus();
  }, [state]);

  if (state.status !== "authenticated" || initialStep === null) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-background">
        <Loader2 className="size-8 animate-spin text-primary" />
      </div>
    );
  }

  return <OnboardingWizard initialStep={initialStep} initialAnswers={initialAnswers} />;
}
