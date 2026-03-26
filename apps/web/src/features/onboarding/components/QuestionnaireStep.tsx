"use client";

import * as React from "react";
import { Loader2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { generateQuestion, submitAnswers } from "../api/onboarding-api";

interface QuestionnaireStepProps {
  initialAnswers: Record<string, string>;
  onComplete: (answers: Record<string, string>) => void;
}

export function QuestionnaireStep({ initialAnswers, onComplete }: QuestionnaireStepProps) {
  const [questionIndex, setQuestionIndex] = React.useState(
    Object.keys(initialAnswers).length,
  );
  const [answers, setAnswers] = React.useState<Record<string, string>>(initialAnswers);
  const [currentQuestion, setCurrentQuestion] = React.useState<{
    question: string;
    options: string[];
  } | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [submitting, setSubmitting] = React.useState(false);
  const [fadeIn, setFadeIn] = React.useState(false);

  const fetchQuestion = React.useCallback(
    async (idx: number, prevAnswers: Record<string, string>) => {
      setLoading(true);
      setFadeIn(false);
      try {
        const result = await generateQuestion(idx, prevAnswers);
        if (result.done || !result.question) {
          // All questions answered, submit
          setSubmitting(true);
          await submitAnswers(1, prevAnswers);
          onComplete(prevAnswers);
          return;
        }
        setCurrentQuestion({ question: result.question, options: result.options });
        setTimeout(() => setFadeIn(true), 50);
      } catch {
        // Fallback: just complete with whatever we have
        setSubmitting(true);
        await submitAnswers(1, prevAnswers);
        onComplete(prevAnswers);
      } finally {
        setLoading(false);
      }
    },
    [onComplete],
  );

  React.useEffect(() => {
    void fetchQuestion(questionIndex, answers);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function handleSelect(option: string) {
    const newAnswers = { ...answers, [String(questionIndex)]: option };
    setAnswers(newAnswers);

    const nextIndex = questionIndex + 1;
    setQuestionIndex(nextIndex);
    await fetchQuestion(nextIndex, newAnswers);
  }

  if (loading || submitting) {
    return (
      <div className="flex flex-col items-center justify-center gap-4 py-16">
        <Loader2 className="size-8 animate-spin text-primary" />
        <p className="text-sm text-muted-foreground">
          {submitting ? "Saving your preferences..." : "Loading..."}
        </p>
      </div>
    );
  }

  if (!currentQuestion) return null;

  return (
    <div
      className={`space-y-8 transition-opacity duration-300 ${fadeIn ? "opacity-100" : "opacity-0"}`}
    >
      <div className="text-center">
        <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
          Question {questionIndex + 1} of 3
        </p>
        <h2 className="mt-3 text-2xl font-bold text-foreground">
          {currentQuestion.question}
        </h2>
      </div>

      <div className="mx-auto grid max-w-lg gap-3">
        {currentQuestion.options.map((option) => (
          <Button
            key={option}
            variant="outline"
            className="h-auto min-h-[3rem] whitespace-normal px-6 py-3 text-left text-sm hover:border-primary hover:bg-primary/5"
            onClick={() => handleSelect(option)}
          >
            {option}
          </Button>
        ))}
      </div>

      {questionIndex > 0 && Object.keys(answers).length > 0 && (
        <div className="text-center">
          <button
            type="button"
            className="text-sm text-muted-foreground hover:text-foreground"
            onClick={async () => {
              setSubmitting(true);
              await submitAnswers(1, answers);
              onComplete(answers);
            }}
          >
            Skip remaining questions
          </button>
        </div>
      )}
    </div>
  );
}
