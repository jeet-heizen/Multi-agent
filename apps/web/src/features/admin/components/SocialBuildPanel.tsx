"use client";

import * as React from "react";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import { Accordion, AccordionItem, AccordionTrigger, AccordionContent } from "@/components/ui/accordion";
import { adminListUsers } from "@/features/admin/api/admin-api";
import type { AdminUserPublic } from "@/features/admin/api/admin-api";
import {
  socialBuildAnalyze,
  socialBuildQuestions,
  socialBuildPlan,
  socialBuildRefinePlan,
  socialBuildExecute,
} from "@/features/admin/api/social-build-api";
import type {
  AnalyzeResponse,
  QuestionSchema,
  PlanResponse,
  BuildStreamEvent,
  BuildPlanJSON,
} from "@/features/admin/api/social-build-api";

// ── Wizard step type ──────────────────────────────────────────────────────────

type WizardStep =
  | "url_input"
  | "analyzing"
  | "paste_content"       // scrape failed — ask user to paste text
  | "loading_questions"
  | "questions"
  | "generating_plan"
  | "plan_review"
  | "refining_plan"
  | "building"
  | "done"
  | "error";

// ── State & Actions ──────────────────────────────────────────────────────────

type WizardState = {
  step: WizardStep;
  url: string;
  manualPostText: string;
  targetUserId: string;
  analyzeResult: AnalyzeResponse | null;
  questions: QuestionSchema[];
  answers: string[];
  planResult: PlanResponse | null;
  feedbackText: string;
  buildEvents: BuildStreamEvent[];
  finalResult: (BuildStreamEvent & { type: "build_complete" }) | null;
  error: string | null;
};

type WizardAction =
  | { type: "SET_URL"; url: string }
  | { type: "SET_MANUAL_TEXT"; text: string }
  | { type: "SET_TARGET_USER"; userId: string }
  | { type: "START_ANALYZE" }
  | { type: "SCRAPE_FAILED"; reason: string }   // scrape blocked — go to paste step
  | { type: "ANALYZE_DONE"; result: AnalyzeResponse }
  | { type: "LOADING_QUESTIONS" }
  | { type: "QUESTIONS_DONE"; questions: QuestionSchema[] }
  | { type: "SET_ANSWER"; index: number; answer: string }
  | { type: "GENERATING_PLAN" }
  | { type: "PLAN_DONE"; result: PlanResponse }
  | { type: "SET_FEEDBACK"; text: string }
  | { type: "REFINING_PLAN" }
  | { type: "START_BUILDING" }
  | { type: "BUILD_EVENT"; event: BuildStreamEvent }
  | { type: "BUILD_DONE"; event: BuildStreamEvent & { type: "build_complete" } }
  | { type: "ERROR"; message: string }
  | { type: "RESET" };

function wizardReducer(state: WizardState, action: WizardAction): WizardState {
  switch (action.type) {
    case "SET_URL":
      return { ...state, url: action.url };
    case "SET_MANUAL_TEXT":
      return { ...state, manualPostText: action.text };
    case "SET_TARGET_USER":
      return { ...state, targetUserId: action.userId };
    case "START_ANALYZE":
      return { ...state, step: "analyzing", error: null };
    case "SCRAPE_FAILED":
      return { ...state, step: "paste_content", error: action.reason };
    case "ANALYZE_DONE":
      return { ...state, analyzeResult: action.result, step: "loading_questions" };
    case "LOADING_QUESTIONS":
      return { ...state, step: "loading_questions" };
    case "QUESTIONS_DONE":
      return { ...state, questions: action.questions, answers: action.questions.map(() => ""), step: "questions" };
    case "SET_ANSWER": {
      const next = [...state.answers];
      next[action.index] = action.answer;
      return { ...state, answers: next };
    }
    case "GENERATING_PLAN":
      return { ...state, step: "generating_plan" };
    case "PLAN_DONE":
      return { ...state, planResult: action.result, feedbackText: "", step: "plan_review" };
    case "SET_FEEDBACK":
      return { ...state, feedbackText: action.text };
    case "REFINING_PLAN":
      return { ...state, step: "refining_plan" };
    case "START_BUILDING":
      return { ...state, step: "building", buildEvents: [] };
    case "BUILD_EVENT":
      return { ...state, buildEvents: [...state.buildEvents, action.event] };
    case "BUILD_DONE":
      return { ...state, finalResult: action.event, step: "done" };
    case "ERROR":
      return { ...state, step: "error", error: action.message };
    case "RESET":
      return initialState;
    default:
      return state;
  }
}

const initialState: WizardState = {
  step: "url_input",
  url: "",
  manualPostText: "",
  targetUserId: "",
  analyzeResult: null,
  questions: [],
  answers: [],
  planResult: null,
  feedbackText: "",
  buildEvents: [],
  finalResult: null,
  error: null,
};

// ── Sub-components ────────────────────────────────────────────────────────────

function StepIndicator({ step }: { step: WizardStep }) {
  const steps: { key: WizardStep[]; label: string }[] = [
    { key: ["url_input", "analyzing", "paste_content", "loading_questions"], label: "1. Analyze" },
    { key: ["questions"], label: "2. Clarify" },
    { key: ["generating_plan", "plan_review", "refining_plan"], label: "3. Plan" },
    { key: ["building", "done"], label: "4. Build" },
  ];

  return (
    <div className="flex items-center gap-0 mb-6">
      {steps.map((s, i) => {
        const active = s.key.includes(step);
        const completed =
          (step === "questions" && i === 0) ||
          (["generating_plan", "plan_review", "refining_plan"].includes(step) && i <= 1) ||
          (["building", "done"].includes(step) && i <= 2) ||
          (step === "done" && i <= 3) ||
          (step === "error" && false);
        return (
          <React.Fragment key={s.label}>
            <div
              className={[
                "rounded-full px-3 py-1 text-xs font-medium",
                active
                  ? "bg-primary text-primary-foreground"
                  : completed
                    ? "bg-primary/20 text-primary"
                    : "bg-muted text-muted-foreground",
              ].join(" ")}
            >
              {s.label}
            </div>
            {i < steps.length - 1 && <div className="h-px flex-1 bg-border" />}
          </React.Fragment>
        );
      })}
    </div>
  );
}

function LoadingCard({ message }: { message: string }) {
  return (
    <Card>
      <CardContent className="py-10 flex items-center justify-center gap-3">
        <div className="h-4 w-4 animate-spin rounded-full border-2 border-primary border-t-transparent" />
        <span className="text-sm text-muted-foreground">{message}</span>
      </CardContent>
    </Card>
  );
}

// ── Main component ────────────────────────────────────────────────────────────

export function SocialBuildPanel(): React.JSX.Element {
  const [state, dispatch] = React.useReducer(wizardReducer, initialState);
  const [users, setUsers] = React.useState<AdminUserPublic[]>([]);

  React.useEffect(() => {
    adminListUsers(0, 100)
      .then(setUsers)
      .catch(() => {/* silently ignore */});
  }, []);

  // Default targetUserId to first user
  React.useEffect(() => {
    if (users.length > 0 && !state.targetUserId) {
      dispatch({ type: "SET_TARGET_USER", userId: users[0].id });
    }
  }, [users, state.targetUserId]);

  // ── Step: analyze + questions (sequential) ──────────────────────────────────
  async function handleAnalyze() {
    if (!state.url.trim()) return;
    dispatch({ type: "START_ANALYZE" });
    try {
      const result = await socialBuildAnalyze(state.url.trim());
      // If scraping was blocked, stop and ask user to paste
      if (result.scrape_warning) {
        dispatch({
          type: "SCRAPE_FAILED",
          reason: result.scrape_error ?? "Could not scrape this page.",
        });
        return;
      }
      await _proceedToQuestions(result);
    } catch (e) {
      dispatch({ type: "ERROR", message: e instanceof Error ? e.message : "Analysis failed" });
    }
  }

  // ── Step: re-analyze using pasted text ───────────────────────────────────────
  async function handleAnalyzeWithPastedText() {
    if (!state.manualPostText.trim()) return;
    dispatch({ type: "START_ANALYZE" });
    try {
      const result = await socialBuildAnalyze(state.url.trim(), state.manualPostText.trim());
      await _proceedToQuestions(result);
    } catch (e) {
      dispatch({ type: "ERROR", message: e instanceof Error ? e.message : "Analysis failed" });
    }
  }

  async function _proceedToQuestions(result: AnalyzeResponse) {
    dispatch({ type: "ANALYZE_DONE", result });
    const questions = await socialBuildQuestions(
      result.analysis,
      result.post_content,
      result.research_snippets,
    );
    dispatch({ type: "QUESTIONS_DONE", questions });
  }

  // ── Step: generate plan ──────────────────────────────────────────────────────
  async function handleGeneratePlan() {
    if (!state.analyzeResult) return;
    dispatch({ type: "GENERATING_PLAN" });
    try {
      const result = await socialBuildPlan({
        analysis: state.analyzeResult.analysis,
        post_content: state.analyzeResult.post_content,
        questions: state.questions,
        answers: state.answers,
        research_snippets: state.analyzeResult.research_snippets,
        target_user_id: state.targetUserId,
      });
      dispatch({ type: "PLAN_DONE", result });
    } catch (e) {
      dispatch({ type: "ERROR", message: e instanceof Error ? e.message : "Plan generation failed" });
    }
  }

  // ── Step: refine plan ────────────────────────────────────────────────────────
  async function handleRefinePlan() {
    if (!state.planResult || !state.feedbackText.trim()) return;
    dispatch({ type: "REFINING_PLAN" });
    try {
      const result = await socialBuildRefinePlan({
        plan_markdown: state.planResult.plan_markdown,
        plan_json: state.planResult.plan_json as BuildPlanJSON,
        feedback: state.feedbackText,
        target_user_id: state.targetUserId,
      });
      dispatch({ type: "PLAN_DONE", result });
    } catch (e) {
      dispatch({ type: "ERROR", message: e instanceof Error ? e.message : "Plan refinement failed" });
    }
  }

  // ── Step: build (SSE) ────────────────────────────────────────────────────────
  React.useEffect(() => {
    if (state.step !== "building") return;
    if (!state.planResult || !state.targetUserId) return;

    let cancelled = false;

    async function drain() {
      const planJson = state.planResult!.plan_json as BuildPlanJSON;
      for await (const event of socialBuildExecute(planJson, state.targetUserId)) {
        if (cancelled) return;
        dispatch({ type: "BUILD_EVENT", event });
        if (event.type === "build_complete") {
          dispatch({ type: "BUILD_DONE", event });
          return;
        }
        if (event.type === "error") {
          dispatch({ type: "ERROR", message: event.message });
          return;
        }
        if (event.type === "done") return;
      }
    }

    drain().catch((e) =>
      dispatch({ type: "ERROR", message: e instanceof Error ? e.message : "Build failed" })
    );

    return () => {
      cancelled = true;
    };
  }, [state.step]); // eslint-disable-line react-hooks/exhaustive-deps

  const allAnswered = state.answers.length > 0 && state.answers.every((a) => a !== "");

  // ── Render ───────────────────────────────────────────────────────────────────

  return (
    <div className="p-6 max-w-3xl mx-auto">
      <StepIndicator step={state.step} />

      {/* ── Step 1: URL Input ── */}
      {state.step === "url_input" && (
        <Card>
          <CardHeader>
            <CardTitle>Build from Social Post</CardTitle>
            <CardDescription>
              Paste any social media post URL — the system will scrape it, ask you a few questions, generate a build plan, and create the workflow or agent for you.
            </CardDescription>
          </CardHeader>
          <CardContent className="grid gap-4">
            <div className="grid gap-2">
              <Label htmlFor="post-url">Post URL</Label>
              <Input
                id="post-url"
                placeholder="https://twitter.com/... or https://linkedin.com/..."
                value={state.url}
                onChange={(e) => dispatch({ type: "SET_URL", url: e.target.value })}
                onKeyDown={(e) => { if (e.key === "Enter") void handleAnalyze(); }}
              />
            </div>
            <div className="grid gap-2">
              <Label htmlFor="target-user">Create assets for user</Label>
              <select
                id="target-user"
                className="h-9 rounded-md border border-border bg-background px-3 text-sm"
                value={state.targetUserId}
                onChange={(e) => dispatch({ type: "SET_TARGET_USER", userId: e.target.value })}
              >
                {users.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.email}
                  </option>
                ))}
              </select>
            </div>
            <Button
              disabled={!state.url.trim() || !state.targetUserId}
              onClick={() => void handleAnalyze()}
            >
              Analyze Post
            </Button>
          </CardContent>
        </Card>
      )}

      {/* ── Loading: analyzing ── */}
      {(state.step === "analyzing" || state.step === "loading_questions") && (
        <LoadingCard
          message={
            state.step === "analyzing"
              ? "Scraping and analyzing post..."
              : "Generating clarifying questions..."
          }
        />
      )}

      {/* ── Step 1b: Paste content (scrape blocked) ── */}
      {state.step === "paste_content" && (
        <div className="grid gap-4">
          <Card className="border-amber-500/40">
            <CardHeader>
              <CardTitle className="text-base">Could not scrape this page</CardTitle>
              <CardDescription>
                {state.error ?? "This page is behind a login wall or blocks scrapers (common for Twitter/X and LinkedIn)."}
              </CardDescription>
            </CardHeader>
            <CardContent>
              <p className="text-sm text-muted-foreground">
                Please copy the full text of the post and paste it below so we can continue.
              </p>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-sm font-medium">Paste the post content</CardTitle>
            </CardHeader>
            <CardContent className="grid gap-3">
              <Textarea
                autoFocus
                placeholder="Paste the full post text here…"
                value={state.manualPostText}
                onChange={(e) => dispatch({ type: "SET_MANUAL_TEXT", text: e.target.value })}
                rows={8}
              />
              <div className="flex gap-2">
                <Button
                  variant="outline"
                  onClick={() => dispatch({ type: "RESET" })}
                >
                  Start over
                </Button>
                <Button
                  disabled={!state.manualPostText.trim()}
                  onClick={() => void handleAnalyzeWithPastedText()}
                >
                  Continue with pasted text
                </Button>
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* ── Step 3: Questions ── */}
      {state.step === "questions" && state.analyzeResult && (
        <div className="grid gap-4">
          {/* Analysis summary */}
          <Card>
            <CardHeader>
              <CardTitle className="text-base">What we found</CardTitle>
            </CardHeader>
            <CardContent className="grid gap-3">
              <p className="text-sm">{state.analyzeResult.analysis}</p>
              {state.analyzeResult.detected_platforms.length > 0 && (
                <div className="flex flex-wrap gap-2">
                  {state.analyzeResult.detected_platforms.map((p) => (
                    <Badge key={p} variant="secondary">{p}</Badge>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          {/* MCQ questions */}
          {state.questions.map((q, qi) => (
            <Card key={qi}>
              <CardHeader>
                <CardTitle className="text-sm font-medium">{q.text}</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="grid gap-2">
                  {q.options.map((opt) => (
                    <button
                      key={opt}
                      onClick={() => dispatch({ type: "SET_ANSWER", index: qi, answer: opt })}
                      className={[
                        "w-full rounded-md border px-4 py-2.5 text-left text-sm transition-colors",
                        state.answers[qi] === opt
                          ? "border-primary bg-primary/10 text-primary font-medium"
                          : "border-border hover:bg-accent/50",
                      ].join(" ")}
                    >
                      {opt}
                    </button>
                  ))}
                </div>
              </CardContent>
            </Card>
          ))}

          <Button disabled={!allAnswered} onClick={() => void handleGeneratePlan()}>
            Generate Plan
          </Button>
        </div>
      )}

      {/* ── Loading: generating plan ── */}
      {state.step === "generating_plan" && (
        <LoadingCard message="Researching APIs and generating build plan..." />
      )}

      {/* ── Step 4: Plan Review ── */}
      {(state.step === "plan_review" || state.step === "refining_plan") && state.planResult && (
        <div className="grid gap-4">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Build Plan</CardTitle>
              <CardDescription>
                Review the plan below. You can request changes or proceed to build.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <pre className="whitespace-pre-wrap rounded-md bg-muted p-4 text-sm leading-relaxed">
                {state.planResult.plan_markdown}
              </pre>
            </CardContent>
          </Card>

          {state.planResult.plan_json && (state.planResult.plan_json as BuildPlanJSON).workflow_description && (
            <Accordion type="single" collapsible>
              <AccordionItem value="desc" className="border rounded-md">
                <AccordionTrigger className="px-4 text-sm">View workflow build spec</AccordionTrigger>
                <AccordionContent className="px-4 pb-4">
                  <pre className="whitespace-pre-wrap rounded bg-muted p-3 text-xs overflow-auto max-h-80 leading-relaxed">
                    {(state.planResult.plan_json as BuildPlanJSON).workflow_description}
                  </pre>
                </AccordionContent>
              </AccordionItem>
            </Accordion>
          )}

          <Card>
            <CardHeader>
              <CardTitle className="text-sm font-medium">Request changes</CardTitle>
            </CardHeader>
            <CardContent className="grid gap-3">
              <Textarea
                placeholder="e.g. Use a cron trigger instead of manual, add a Slack notification at the end..."
                value={state.feedbackText}
                onChange={(e) => dispatch({ type: "SET_FEEDBACK", text: e.target.value })}
                rows={3}
                disabled={state.step === "refining_plan"}
              />
              <div className="flex gap-2">
                <Button
                  variant="outline"
                  disabled={!state.feedbackText.trim() || state.step === "refining_plan"}
                  onClick={() => void handleRefinePlan()}
                >
                  {state.step === "refining_plan" ? "Refining..." : "Request Edits"}
                </Button>
                <Button
                  disabled={state.step === "refining_plan"}
                  onClick={() => dispatch({ type: "START_BUILDING" })}
                >
                  Build it
                </Button>
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* ── Step 5: Building ── */}
      {state.step === "building" && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Building workflow...</CardTitle>
          </CardHeader>
          <CardContent>
            <BuildEventFeed events={state.buildEvents} isBuilding />
          </CardContent>
        </Card>
      )}

      {/* ── Done ── */}
      {state.step === "done" && state.finalResult && (
        <div className="grid gap-4">
          <Card className="border-green-500/40 bg-green-500/5">
            <CardHeader>
              <CardTitle className="text-base text-green-700 dark:text-green-400">
                Build complete!
              </CardTitle>
            </CardHeader>
            <CardContent className="grid gap-3">
              <BuildEventFeed events={state.buildEvents} />
              {state.finalResult.createdWorkflowId && (
                <Link
                  href={state.finalResult.workflowUrl ?? `/workflows?id=${state.finalResult.createdWorkflowId}`}
                  className="inline-flex items-center gap-1 text-sm text-primary underline underline-offset-2"
                >
                  Open workflow →
                </Link>
              )}
            </CardContent>
          </Card>
          <Button variant="outline" onClick={() => dispatch({ type: "RESET" })}>
            Build another
          </Button>
        </div>
      )}

      {/* ── Error ── */}
      {state.step === "error" && (
        <div className="grid gap-4">
          <Card className="border-destructive/40 bg-destructive/5">
            <CardHeader>
              <CardTitle className="text-base text-destructive">Something went wrong</CardTitle>
            </CardHeader>
            <CardContent>
              <p className="text-sm text-destructive">{state.error}</p>
            </CardContent>
          </Card>
          <Button variant="outline" onClick={() => dispatch({ type: "RESET" })}>
            Start over
          </Button>
        </div>
      )}
    </div>
  );
}

// ── Build event feed ──────────────────────────────────────────────────────────

function BuildEventFeed({ events, isBuilding = false }: { events: BuildStreamEvent[]; isBuilding?: boolean }) {
  const rows: { icon: "spin" | "check" | "warn" | "info"; label: string }[] = [];
  let workflowDone = false;

  for (const ev of events) {
    if (ev.type === "workflow_start") {
      rows.push({ icon: "spin", label: `Creating workflow: ${ev.name}` });
    } else if (ev.type === "workflow_done") {
      // Mark the last spin item as done
      const lastSpin = [...rows].reverse().find((r) => r.icon === "spin");
      if (lastSpin) lastSpin.icon = "check";
      workflowDone = true;
    } else if (ev.type === "progress") {
      rows.push({ icon: workflowDone ? "info" : "info", label: ev.message });
    } else if (ev.type === "build_complete") {
      rows.push({ icon: "check", label: "Build complete!" });
    }
  }

  if (rows.length === 0) {
    return (
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <div className="h-3 w-3 animate-spin rounded-full border-2 border-primary border-t-transparent" />
        Starting build...
      </div>
    );
  }

  return (
    <ul className="grid gap-2">
      {rows.map((item, i) => {
        const isLast = i === rows.length - 1;
        return (
          <li key={i} className="flex items-center gap-3 text-sm">
            {item.icon === "check" ? (
              <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-green-500/15 text-green-600 text-xs font-bold">✓</span>
            ) : item.icon === "spin" ? (
              <span className="flex h-5 w-5 shrink-0 items-center justify-center">
                <span className="h-3 w-3 animate-spin rounded-full border-2 border-primary border-t-transparent" />
              </span>
            ) : (
              <span className="flex h-5 w-5 shrink-0 items-center justify-center text-muted-foreground text-xs">→</span>
            )}
            <span className={item.icon === "check" ? "font-medium" : "text-muted-foreground"}>
              {item.label}
            </span>
            {isLast && isBuilding && item.icon !== "check" && (
              <span className="ml-1 h-3 w-3 animate-spin rounded-full border-2 border-primary border-t-transparent" />
            )}
          </li>
        );
      })}
    </ul>
  );
}
