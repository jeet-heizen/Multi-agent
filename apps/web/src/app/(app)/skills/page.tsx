"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { AlertTriangle, CheckCircle, Loader2, ShieldAlert, Upload, Zap } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { ScrollArea } from "@/components/ui/scroll-area";
import { useAuth } from "@/features/auth/hooks/auth-context";
import { disableSkill, enableSkill, installSkillZip, listSkills, scanSkillZip } from "@/features/skills/api/skills-api";
import type { ScanResult, SkillPublic } from "@/features/skills/types/skills-types";
import { getUsageRankings } from "@/features/usage/api/usage-api";

type ScanPhase = "idle" | "scanning" | "clean" | "installing" | "warning" | "installed";

export default function SkillsPage(): React.JSX.Element {
  const router = useRouter();
  const { state } = useAuth();

  const [skills, setSkills] = React.useState<SkillPublic[]>([]);
  const [skillRankings, setSkillRankings] = React.useState<Map<string, number>>(new Map());
  const [error, setError] = React.useState<string | null>(null);
  const [isBusy, setIsBusy] = React.useState(false);

  const [scanPhase, setScanPhase] = React.useState<ScanPhase>("idle");
  const [scanResult, setScanResult] = React.useState<ScanResult | null>(null);
  const [pendingFile, setPendingFile] = React.useState<File | null>(null);

  const fileInputRef = React.useRef<HTMLInputElement>(null);
  const dialogOpen = scanPhase !== "idle";

  async function reload() {
    const [s, r] = await Promise.all([
      listSkills(),
      getUsageRankings({ days: 30 }).catch(() => null),
    ]);
    setSkills(s);
    if (r) {
      const skillMap = new Map<string, number>();
      for (const item of r.skills) skillMap.set(item.name, item.count);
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

  function resetDialog() {
    setScanPhase("idle");
    setScanResult(null);
    setPendingFile(null);
    if (fileInputRef.current) fileInputRef.current.value = "";
  }

  async function doInstall(file: File) {
    setScanPhase("installing");
    setError(null);
    try {
      await installSkillZip(file);
      await reload();
      setScanPhase("installed");
      // Auto-close after showing success briefly
      setTimeout(resetDialog, 1500);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to install");
      resetDialog();
    }
  }

  async function onFileSelected(file: File | null) {
    if (!file) return;
    setPendingFile(file);
    setScanResult(null);
    setScanPhase("scanning");

    let result: ScanResult;
    try {
      result = await scanSkillZip(file);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Scan failed");
      resetDialog();
      return;
    }

    setScanResult(result);

    if (result.status === "clean") {
      setScanPhase("clean");
      // Brief pause so user sees "clean" result, then auto-install
      await new Promise((r) => setTimeout(r, 1200));
      await doInstall(file);
    } else {
      setScanPhase("warning");
    }
  }

  async function forceInstall() {
    if (pendingFile) await doInstall(pendingFile);
  }

  // Prevent closing the dialog while actively scanning or installing
  function onDialogOpenChange(open: boolean) {
    if (!open && scanPhase !== "scanning" && scanPhase !== "installing") {
      resetDialog();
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

        {/* Install Card */}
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
              ref={fileInputRef}
              type="file"
              accept=".zip,application/zip"
              disabled={isBusy || dialogOpen}
              onChange={(e) => void onFileSelected(e.target.files?.[0] ?? null)}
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

      {/* Single scan modal — transitions through all phases */}
      <Dialog open={dialogOpen} onOpenChange={onDialogOpenChange}>
        <DialogContent
          className="max-w-md"
          // Prevent close via Escape while scanning/installing
          onInteractOutside={(e) => {
            if (scanPhase === "scanning" || scanPhase === "installing") e.preventDefault();
          }}
          onEscapeKeyDown={(e) => {
            if (scanPhase === "scanning" || scanPhase === "installing") e.preventDefault();
          }}
        >
          {/* ── Scanning ── */}
          {(scanPhase === "scanning") && (
            <>
              <DialogHeader>
                <DialogTitle className="flex items-center gap-2">
                  <Loader2 className="size-5 animate-spin text-primary" />
                  Scanning Skill
                </DialogTitle>
                <DialogDescription>
                  Checking <span className="font-medium">{pendingFile?.name}</span> for security issues…
                </DialogDescription>
              </DialogHeader>
              <div className="flex flex-col items-center gap-3 py-6 text-sm text-muted-foreground">
                <div className="flex gap-1.5">
                  {["Checking file structure", "Scanning for threats", "Validating content"].map((label, i) => (
                    <span key={label} className="rounded-full bg-muted px-2.5 py-1 text-xs animate-pulse" style={{ animationDelay: `${i * 200}ms` }}>
                      {label}
                    </span>
                  ))}
                </div>
              </div>
            </>
          )}

          {/* ── Clean result (brief, then auto-installs) ── */}
          {(scanPhase === "clean" || scanPhase === "installing" || scanPhase === "installed") && (
            <>
              <DialogHeader>
                <DialogTitle className="flex items-center gap-2">
                  <CheckCircle className="size-5 text-green-500" />
                  {scanPhase === "installed" ? "Skill Installed" : "Scan Passed"}
                </DialogTitle>
                <DialogDescription>
                  {scanPhase === "installed"
                    ? "The skill was installed successfully."
                    : scanPhase === "installing"
                    ? "No threats found. Installing skill…"
                    : "No threats found. Proceeding to install…"}
                </DialogDescription>
              </DialogHeader>
              <div className="flex items-center justify-center py-6">
                {scanPhase === "installed" ? (
                  <div className="flex size-16 items-center justify-center rounded-full bg-green-500/15">
                    <CheckCircle className="size-8 text-green-500" />
                  </div>
                ) : (
                  <div className="flex flex-col items-center gap-3">
                    <div className="flex size-16 items-center justify-center rounded-full bg-green-500/15">
                      <Loader2 className="size-8 animate-spin text-green-500" />
                    </div>
                    <p className="text-sm text-muted-foreground">
                      {scanPhase === "installing" ? "Installing…" : "Starting installation…"}
                    </p>
                  </div>
                )}
              </div>
              {scanResult && (
                <p className="text-center text-xs text-muted-foreground">
                  Scanned by <span className="font-medium">{scanResult.scanner}</span>
                </p>
              )}
            </>
          )}

          {/* ── Warning / Malicious ── */}
          {scanPhase === "warning" && scanResult && (
            <>
              <DialogHeader>
                <DialogTitle className="flex items-center gap-2">
                  {scanResult.status === "malicious" ? (
                    <ShieldAlert className="size-5 text-destructive" />
                  ) : (
                    <AlertTriangle className="size-5 text-yellow-500" />
                  )}
                  {scanResult.status === "malicious" ? "Malicious Skill Detected" : "Suspicious Content Detected"}
                </DialogTitle>
                <DialogDescription>
                  {scanResult.status === "malicious"
                    ? "This skill has been flagged as potentially malicious. Installing it may harm your system."
                    : "This skill contains patterns that may be suspicious. Review the findings below."}
                </DialogDescription>
              </DialogHeader>

              {scanResult.findings.length > 0 && (
                <div className="rounded-lg border border-destructive/20 bg-destructive/5 p-3">
                  <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-destructive/70">Findings</p>
                  <ul className="space-y-1">
                    {scanResult.findings.map((f, i) => (
                      <li key={i} className="flex items-start gap-1.5 text-sm text-destructive/80">
                        <span className="mt-0.5 shrink-0">•</span>
                        <span>{f}</span>
                      </li>
                    ))}
                  </ul>
                  <p className="mt-2 text-right text-xs text-muted-foreground">
                    Scanned by <span className="font-medium">{scanResult.scanner}</span>
                  </p>
                </div>
              )}

              <DialogFooter className="gap-2 sm:gap-0">
                <Button variant="outline" onClick={resetDialog}>
                  Cancel
                </Button>
                <Button variant="destructive" onClick={() => void forceInstall()}>
                  Install Anyway
                </Button>
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>
    </ScrollArea>
  );
}
