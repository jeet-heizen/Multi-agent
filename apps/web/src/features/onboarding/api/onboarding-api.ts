import { apiFetch } from "@/lib/api";

import type {
  CalendarSetupResult,
  GoogleStatus,
  OnboardingQuestion,
  OnboardingStatus,
  WorkflowRecommendationsResponse,
} from "../types/onboarding-types";

export async function getOnboardingStatus(): Promise<OnboardingStatus> {
  return apiFetch<OnboardingStatus>("/onboarding/status", { method: "GET" });
}

export async function generateQuestion(
  questionIndex: number,
  previousAnswers: Record<string, string>,
): Promise<OnboardingQuestion> {
  return apiFetch<OnboardingQuestion>("/onboarding/question", {
    method: "POST",
    body: { questionIndex, previousAnswers },
  });
}

export async function submitAnswers(
  step: number,
  answers: Record<string, string>,
): Promise<{ success: boolean; nextStep: number }> {
  return apiFetch<{ success: boolean; nextStep: number }>("/onboarding/answers", {
    method: "POST",
    body: { step, answers },
  });
}

export async function getGoogleStatus(): Promise<GoogleStatus> {
  return apiFetch<GoogleStatus>("/onboarding/google-status", { method: "GET" });
}

export async function setupCalendar(): Promise<CalendarSetupResult> {
  return apiFetch<CalendarSetupResult>("/onboarding/calendar-setup", { method: "POST" });
}

export async function getWorkflowRecommendations(): Promise<WorkflowRecommendationsResponse> {
  return apiFetch<WorkflowRecommendationsResponse>("/onboarding/workflow-recommendations", {
    method: "GET",
  });
}

export async function addWorkflowToWorkspace(templateId: string): Promise<{ workflowId: string }> {
  return apiFetch<{ workflowId: string }>(
    `/onboarding/add-workflow/${encodeURIComponent(templateId)}`,
    { method: "POST" },
  );
}

export async function completeOnboarding(): Promise<{ success: boolean }> {
  return apiFetch<{ success: boolean }>("/onboarding/complete", { method: "POST" });
}
