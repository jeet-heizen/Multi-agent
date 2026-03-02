"use client";

import Link from "next/link";
import * as React from "react";

import { useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Separator } from "@/components/ui/separator";
import { ScrollArea } from "@/components/ui/scroll-area";
import { useAuth } from "@/features/auth/hooks/auth-context";
import { disableSkill, enableSkill, installSkillZip, listSkills } from "@/features/skills/api/skills-api";
import type { SkillPublic } from "@/features/skills/types/skills-types";

export default function SkillsPage(): React.JSX.Element {
  const router = useRouter();
  const { state } = useAuth();

  const [skills, setSkills] = React.useState<SkillPublic[]>([]);
  const [error, setError] = React.useState<string | null>(null);
  const [isBusy, setIsBusy] = React.useState(false);

  async function reload() {
    setSkills(await listSkills());
  }

  React.useEffect(() => {
    if (state.status === "unauthenticated") router.replace("/login");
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
    <div className="mx-auto flex min-h-screen w-full max-w-4xl flex-col gap-4 p-4">
      <div className="flex items-center justify-between">
        <div className="space-y-1">
          <h1 className="text-lg font-semibold">Skills</h1>
          <p className="text-sm text-muted-foreground">Bundled + user-installed skills.</p>
        </div>
        <Button variant="ghost" asChild>
          <Link href="/chat">Back</Link>
        </Button>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Install skill (zip)</CardTitle>
          <CardDescription>Upload a zip containing one skill folder with `SKILL.md`.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-2">
          <Input
            type="file"
            accept=".zip,application/zip"
            disabled={isBusy}
            onChange={(e) => void onInstall(e.target.files?.[0] ?? null)}
          />
        </CardContent>
      </Card>

      <Card className="flex-1">
        <CardHeader>
          <CardTitle>Available skills</CardTitle>
          <CardDescription>{skills.length} skills</CardDescription>
        </CardHeader>
        <Separator />
        <ScrollArea className="h-[calc(100vh-320px)]">
          <CardContent className="grid gap-3 py-4">
            {skills.map((s) => (
              <div key={s.name} className="rounded-md border p-3">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="truncate text-sm font-medium">{s.name}</div>
                    <div className="mt-1 text-sm text-muted-foreground">{s.description}</div>
                    <div className="mt-2 text-xs text-muted-foreground">
                      {s.location} • {s.eligible ? "eligible" : "ineligible"}
                      {!s.eligible && s.ineligibilityReasons.length
                        ? ` • ${s.ineligibilityReasons.join(", ")}`
                        : ""}
                    </div>
                  </div>
                  <Button
                    size="sm"
                    variant={s.enabled ? "secondary" : "default"}
                    disabled={isBusy}
                    onClick={() => void toggle(s)}
                  >
                    {s.enabled ? "Disable" : "Enable"}
                  </Button>
                </div>
              </div>
            ))}
            {error ? <p className="text-sm text-destructive">{error}</p> : null}
          </CardContent>
        </ScrollArea>
      </Card>
    </div>
  );
}

