"use client";

import * as React from "react";

import { QuestionnaireStep } from "./QuestionnaireStep";
import { CalendarSetupStep } from "./CalendarSetupStep";
import { WorkflowRecommendationsStep } from "./WorkflowRecommendationsStep";
import { CompletionStep } from "./CompletionStep";

const STEP_LABELS = ["Questions", "Calendar", "Workflows", "Done"];

interface OnboardingWizardProps {
  initialStep: number;
  initialAnswers: Record<string, string>;
}

export function OnboardingWizard({ initialStep, initialAnswers }: OnboardingWizardProps) {
  const [currentStep, setCurrentStep] = React.useState(initialStep);
  const [answers, setAnswers] = React.useState<Record<string, string>>(initialAnswers);
  const [meetingLinksCreated, setMeetingLinksCreated] = React.useState(0);
  const [workflowsAdded, setWorkflowsAdded] = React.useState(0);

  return (
    <div className="flex min-h-screen flex-col bg-background">
      {/* Header */}
      <header className="flex items-center justify-between px-6 py-4">
        <div className="flex items-center gap-2">
          <div className="flex size-8 items-center justify-center rounded-lg bg-primary">
            <span className="text-sm font-bold text-primary-foreground">M</span>
          </div>
          <span className="text-sm font-semibold text-foreground">Multi-Agent Playground</span>
        </div>
      </header>

      {/* Progress indicator */}
      <div className="mx-auto flex w-full max-w-md items-center justify-center gap-2 px-6 py-4">
        {STEP_LABELS.map((label, i) => (
          <React.Fragment key={label}>
            {i > 0 && (
              <div
                className={`h-px flex-1 transition-colors ${
                  i <= currentStep ? "bg-primary" : "bg-border"
                }`}
              />
            )}
            <div className="flex flex-col items-center gap-1">
              <div
                className={`flex size-8 items-center justify-center rounded-full text-xs font-medium transition-colors ${
                  i < currentStep
                    ? "bg-primary text-primary-foreground"
                    : i === currentStep
                      ? "bg-primary text-primary-foreground"
                      : "bg-muted text-muted-foreground"
                }`}
              >
                {i < currentStep ? "\u2713" : i + 1}
              </div>
              <span
                className={`text-[10px] font-medium ${
                  i <= currentStep ? "text-foreground" : "text-muted-foreground"
                }`}
              >
                {label}
              </span>
            </div>
          </React.Fragment>
        ))}
      </div>

      {/* Step content */}
      <div className="flex flex-1 items-start justify-center px-4 pt-8 pb-16">
        <div className="w-full max-w-2xl">
          {currentStep === 0 && (
            <QuestionnaireStep
              initialAnswers={answers}
              onComplete={(newAnswers) => {
                setAnswers(newAnswers);
                setCurrentStep(1);
              }}
            />
          )}

          {currentStep === 1 && (
            <CalendarSetupStep
              onComplete={() => {
                setMeetingLinksCreated(3);
                setCurrentStep(2);
              }}
              onSkip={() => setCurrentStep(2)}
            />
          )}

          {currentStep === 2 && (
            <WorkflowRecommendationsStep
              onComplete={(addedCount) => {
                setWorkflowsAdded(addedCount);
                setCurrentStep(3);
              }}
            />
          )}

          {currentStep === 3 && (
            <CompletionStep
              meetingLinksCreated={meetingLinksCreated}
              workflowsAdded={workflowsAdded}
            />
          )}
        </div>
      </div>
    </div>
  );
}
