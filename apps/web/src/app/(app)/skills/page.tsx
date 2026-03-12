"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { Upload, Zap } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Separator } from "@/components/ui/separator";
import { useAuth } from "@/features/auth/hooks/auth-context";
import { disableSkill, enableSkill, installSkillZip, listSkills } from "@/features/skills/api/skills-api";
import type { SkillPublic } from "@/features/skills/types/skills-types";
import { getUsageRankings } from "@/features/usage/api/usage-api";

export default function SkillsPage(): React.JSX.Element {
  const router = useRouter();
  const { state } = useAuth();

  const [skills, setSkills] = React.useState<SkillPublic[]>([]);
  const [skillRankings, setSkillRankings] = React.useState<Map<string, number>>(
    new Map(),
  );
  const [error, setError] = React.useState<string | null>(null);
  const [isBusy, setIsBusy] = React.useState(false);

  async function reload() {
    const [s, r] = await Promise.all([
      listSkills(),
      getUsageRankings({ days: 30 }).catch(() => null),
    ]);
    setSkills(s);
    if (r) {
      const skillMap = new Map<string, number>();
      for (const item of r.skills) {
        skillMap.set(item.name, item.count);
      }
      setSkillRankings(skillMap);
    }
  }

  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    reload().catch((e) => setError(e instanceof Error ? e.message : "Failed to load"));
  }, [router, state.status]);

  async function toggle(skill: SkillPublic) {
    setIsBusy(true);
    setError(null);
    try {
      if (skill.enabled) await disableSkill(skill.name);
      else await enableSkill(skill.name);
      await reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed");
    } finally {
      setIsBusy(false);
    }
  }

  async function onInstall(file: File | null) {
    if (!file) return;
    setIsBusy(true);
    setError(null);
    try {
      await installSkillZip(file);
      await reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to install");
    } finally {
      setIsBusy(false);
    }
  }

  return (
    <ScrollArea className="h-full">
      <div className="mx-auto max-w-4xl p-6">
        {/* Header */}
        <div className="mb-6">
          <h1 className="text-2xl font-bold">Skills</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Manage bundled and user-installed skills for your agents.
          </p>
        </div>

        {/* Install */}
        <Card className="mb-6">
          <CardHeader>
            <div className="flex items-center gap-2">
              <Upload className="size-5 text-primary" />
              <CardTitle className="text-base">Install Skill</CardTitle>
            </div>
            <CardDescription>Upload a zip containing one skill folder with SKILL.md.</CardDescription>
          </CardHeader>
          <CardContent>
            <Input
              type="file"
              accept=".zip,application/zip"
              disabled={isBusy}
              onChange={(e) => void onInstall(e.target.files?.[0] ?? null)}
              className="max-w-sm"
            />
          </CardContent>
        </Card>

        {/* Skills list */}
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-lg font-semibold">Available Skills</h2>
          <span className="text-sm text-muted-foreground">{skills.length} skills</span>
        </div>

        <div className="space-y-3">
          {skills.map((s) => {
            const usageCount = skillRankings.get(s.name) ?? 0;
            return (
              <div
                key={s.name}
                className="flex items-start justify-between gap-4 rounded-xl border border-border p-4 transition-colors hover:bg-accent/20"
              >
                <div className="flex items-start gap-3">
                  <div className="mt-0.5 flex size-9 items-center justify-center rounded-lg bg-primary/15 text-primary">
                    <Zap className="size-4" />
                  </div>
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <div className="text-sm font-medium">{s.name}</div>
                      {usageCount > 0 && (
                        <span className="rounded-full bg-muted px-2 py-0.5 text-xs text-muted-foreground tabular-nums">
                          {usageCount.toLocaleString()} uses
                        </span>
                      )}
                    </div>
                    <div className="mt-0.5 text-sm text-muted-foreground">{s.description}</div>
                    <div className="mt-1.5 flex items-center gap-2 text-xs text-muted-foreground">
                      <span className="rounded-full bg-muted px-2 py-0.5">{s.location}</span>
                      <span className={`rounded-full px-2 py-0.5 ${s.eligible ? "bg-green-500/15 text-green-500" : "bg-destructive/15 text-destructive"}`}>
                        {s.eligible ? "Eligible" : "Ineligible"}
                      </span>
                      {!s.eligible && s.ineligibilityReasons.length > 0 && (
                        <span className="text-destructive/70">{s.ineligibilityReasons.join(", ")}</span>
                      )}
                    </div>
                  </div>
                </div>
                <Button
                  size="sm"
                  variant={s.enabled ? "secondary" : "default"}
                  disabled={isBusy}
                  onClick={() => void toggle(s)}
                  className="shrink-0"
                >
                  {s.enabled ? "Disable" : "Enable"}
                </Button>
              </div>
            );
          })}
        </div>

        {error ? <p className="mt-4 text-sm text-destructive">{error}</p> : null}
      </div>
    </ScrollArea>
  );
}
