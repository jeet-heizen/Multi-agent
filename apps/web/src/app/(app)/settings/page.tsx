"use client";

import * as React from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Key, Trash2, Plus, AlertTriangle, Zap, User, Check, RefreshCw, Bot, LogOut } from "lucide-react";
import { MobileHeader } from "@/components/mobile-header";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Separator } from "@/components/ui/separator";
import { useAuth } from "@/features/auth/hooks/auth-context";
import { updateProfile } from "@/features/auth/api/auth-api";
import { deleteSecret, listSecretKeys, upsertSecret } from "@/features/settings/api/secrets-api";
import { GoogleIntegrationCard } from "@/features/settings/components/GoogleIntegrationCard";
import { NotionIntegrationCard } from "@/features/settings/components/NotionIntegrationCard";
import { ChatChannelsPanel } from "@/features/settings/components/ChatChannelsPanel";
import { apiFetch } from "@/lib/api";
import { runtimeEnv } from "@/lib/runtime-env";
import type { SecretKeyItem } from "@/features/settings/types/secrets-types";

function getApiBaseUrlFromEnv(): string {
  return runtimeEnv("NEXT_PUBLIC_API_URL", "http://localhost:8000");
}

const PLAN_CREDITS: Record<string, number> = { free: 10.0, plus: 50.0, pro: 100.0 };
const PLAN_COLORS: Record<string, string> = {
  free: "text-muted-foreground border-border",
  plus: "text-blue-600 border-blue-300 dark:text-blue-400 dark:border-blue-700",
  pro: "text-purple-600 border-purple-300 dark:text-purple-400 dark:border-purple-700",
};

function AgentRoutingCacheSection(): React.JSX.Element {
  const [cacheInfo, setCacheInfo] = React.useState<{ builtAt: string | null; agentCount: number | null } | null>(null);
  const [rebuilding, setRebuilding] = React.useState(false);
  const [rebuildDone, setRebuildDone] = React.useState(false);
  const [rebuildError, setRebuildError] = React.useState<string | null>(null);

  React.useEffect(() => {
    apiFetch<{ builtAt: string | null; agentCount: number | null }>("/me/agent-routing-cache")
      .then((data) => setCacheInfo(data))
      .catch(() => setCacheInfo(null));
  }, []);

  async function onRebuild() {
    setRebuilding(true);
    setRebuildError(null);
    setRebuildDone(false);
    try {
      const data = await apiFetch<{ builtAt: string | null; agentCount: number | null }>(
        "/me/agent-routing-cache/rebuild",
        { method: "POST" },
      );
      setCacheInfo(data);
      setRebuildDone(true);
      setTimeout(() => setRebuildDone(false), 3000);
    } catch (e) {
      setRebuildError(e instanceof Error ? e.message : "Rebuild failed");
    } finally {
      setRebuilding(false);
    }
  }

  function formatDate(iso: string | null | undefined): string {
    if (!iso) return "Never";
    const d = new Date(iso);
    return d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
  }

  return (
    <section className="mb-8">
      <h2 className="mb-4 text-lg font-semibold">Agent Routing</h2>
      <Card className="border-border">
        <CardContent className="p-6">
          <div className="flex items-start gap-4">
            <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-primary/10">
              <Bot className="size-5 text-primary" />
            </div>
            <div className="flex-1">
              <p className="text-sm font-medium">Routing Cache</p>
              <p className="mt-1 text-sm text-muted-foreground">
                The main agent uses a pre-built routing guide to know which sub-agent handles each type of request.
                It rebuilds automatically when you add or update agents, and nightly at 2 AM UTC.
                Rebuild manually after making changes to ensure the latest configuration is active immediately.
              </p>
              <div className="mt-4 flex flex-wrap items-center gap-6 text-xs text-muted-foreground">
                <div>
                  <span className="font-medium text-foreground">Last rebuilt: </span>
                  {formatDate(cacheInfo?.builtAt)}
                </div>
                {cacheInfo?.agentCount != null && (
                  <div>
                    <span className="font-medium text-foreground">Sub-agents indexed: </span>
                    {cacheInfo.agentCount}
                  </div>
                )}
              </div>
              {rebuildError && (
                <p className="mt-2 text-sm text-destructive">{rebuildError}</p>
              )}
              <div className="mt-4">
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => void onRebuild()}
                  disabled={rebuilding}
                  className="gap-2"
                >
                  <RefreshCw className={`size-4 ${rebuilding ? "animate-spin" : ""}`} />
                  {rebuildDone ? "Rebuilt!" : rebuilding ? "Rebuilding…" : "Rebuild Now"}
                </Button>
              </div>
            </div>
          </div>
        </CardContent>
      </Card>
    </section>
  );
}


export default function SettingsPage(): React.JSX.Element {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { state, refreshUser, logout } = useAuth();

  const [keys, setKeys] = React.useState<SecretKeyItem[]>([]);
  const [key, setKey] = React.useState("");
  const [value, setValue] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);
  const [isBusy, setIsBusy] = React.useState(false);
  const secretsSectionRef = React.useRef<HTMLElement>(null);

  const [usernameInput, setUsernameInput] = React.useState("");
  const [displayNameInput, setDisplayNameInput] = React.useState("");
  const [profileError, setProfileError] = React.useState<string | null>(null);
  const [profileSaving, setProfileSaving] = React.useState(false);
  const [profileSaved, setProfileSaved] = React.useState(false);
  const [loggingOut, setLoggingOut] = React.useState(false);
  const [logoutError, setLogoutError] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    setUsernameInput(state.user.username ?? "");
    setDisplayNameInput(state.user.displayName ?? "");
  }, [state.status]);

  async function reload() {
    setKeys(await listSecretKeys());
  }

  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    reload().catch((e) => setError(e instanceof Error ? e.message : "Failed to load"));
  }, [router, state.status]);

  // Handle deep link: ?tab=secrets&prefill=KEY_NAME
  React.useEffect(() => {
    const tab = searchParams.get("tab");
    const prefill = searchParams.get("prefill");
    if (tab === "secrets") {
      secretsSectionRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
      if (prefill) setKey(prefill);
    }
  }, [searchParams]);

  async function onSave() {
    const k = key.trim();
    if (!k) return;
    if (!value) return;
    setIsBusy(true);
    setError(null);
    try {
      await upsertSecret({ key: k, value });
      setKey("");
      setValue("");
      await reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to save");
    } finally {
      setIsBusy(false);
    }
  }

  async function onDelete(k: string) {
    setIsBusy(true);
    setError(null);
    try {
      await deleteSecret(k);
      await reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to delete");
    } finally {
      setIsBusy(false);
    }
  }

  async function onSaveProfile() {
    setProfileSaving(true);
    setProfileError(null);
    setProfileSaved(false);
    try {
      const payload: { username?: string; displayName?: string } = {};
      const currentUsername = state.status === "authenticated" ? state.user.username : null;
      const currentDisplayName = state.status === "authenticated" ? state.user.displayName : null;
      if (usernameInput.trim() !== (currentUsername ?? "")) {
        payload.username = usernameInput.trim() || undefined;
      }
      if (displayNameInput.trim() !== (currentDisplayName ?? "")) {
        payload.displayName = displayNameInput.trim() || undefined;
      }
      if (Object.keys(payload).length === 0) {
        setProfileSaving(false);
        return;
      }
      await updateProfile(payload);
      await refreshUser();
      setProfileSaved(true);
      setTimeout(() => setProfileSaved(false), 2000);
    } catch (e) {
      setProfileError(e instanceof Error ? e.message : "Failed to update profile");
    } finally {
      setProfileSaving(false);
    }
  }

  async function onLogout() {
    setLoggingOut(true);
    setLogoutError(null);
    try {
      await logout();
      router.replace("/login");
    } catch (e) {
      setLogoutError(e instanceof Error ? e.message : "Failed to log out");
    } finally {
      setLoggingOut(false);
    }
  }

  const user = state.status === "authenticated" ? state.user : null;
  const userPlan = user?.plan ?? "free";
  const userBalance = user?.balance ?? 0;
  const maxCredits = PLAN_CREDITS[userPlan] ?? 10.0;
  const creditPct = Math.max(0, Math.min(100, (userBalance / maxCredits) * 100));
  const nextReset = user?.creditsResetAt
    ? new Date(new Date(user.creditsResetAt).getFullYear(), new Date(user.creditsResetAt).getMonth() + 1, 1).toLocaleDateString(undefined, { month: "long", day: "numeric", year: "numeric" })
    : null;

  return (
    <ScrollArea className="h-full">
      <div className="mx-auto max-w-4xl p-6">
        <MobileHeader title="Settings" />
        {/* Page header */}
        <div className="mb-8">
          <h1 className="text-2xl font-bold">Settings</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Manage your API keys, secrets, and external account connections to power your agents.
          </p>
        </div>

        {/* Profile section */}
        <section className="mb-8">
          <h2 className="mb-4 text-lg font-semibold">Profile</h2>
          <Card className="border-border">
            <CardContent className="p-6">
              <div className="flex items-start gap-4">
                <div className="flex size-12 shrink-0 items-center justify-center rounded-xl bg-primary/10">
                  <User className="size-6 text-primary" />
                </div>
                <div className="flex-1 space-y-4">
                  <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                    <div className="space-y-2">
                      <Label htmlFor="username" className="text-sm font-medium">
                        Username
                      </Label>
                      <Input
                        id="username"
                        placeholder="Choose a username"
                        value={usernameInput}
                        onChange={(e) => setUsernameInput(e.target.value)}
                        disabled={profileSaving}
                        className="h-9"
                      />
                      <p className="text-[11px] text-muted-foreground">
                        Used for your public calendar URL and mentions.
                      </p>
                    </div>
                    <div className="space-y-2">
                      <Label htmlFor="displayName" className="text-sm font-medium">
                        Display Name
                      </Label>
                      <Input
                        id="displayName"
                        placeholder="Your display name"
                        value={displayNameInput}
                        onChange={(e) => setDisplayNameInput(e.target.value)}
                        disabled={profileSaving}
                        className="h-9"
                      />
                      <p className="text-[11px] text-muted-foreground">
                        Shown in the sidebar and team views.
                      </p>
                    </div>
                  </div>
                  <div className="space-y-1">
                    <Label className="text-sm font-medium text-muted-foreground">Email</Label>
                    <p className="text-sm">{user?.email ?? ""}</p>
                  </div>
                  {profileError && (
                    <p className="text-sm text-destructive">{profileError}</p>
                  )}
                  <div className="flex flex-wrap items-center gap-3">
                    <Button
                      size="sm"
                      onClick={() => void onSaveProfile()}
                      disabled={profileSaving}
                    >
                      {profileSaved ? (
                        <>
                          <Check className="mr-1.5 size-4" />
                          Saved
                        </>
                      ) : profileSaving ? (
                        "Saving..."
                      ) : (
                        "Save Changes"
                      )}
                    </Button>
                  </div>
                </div>
              </div>
            </CardContent>
          </Card>
        </section>

        <Separator className="my-8" />

        {/* Subscription section */}
        <section className="mb-8">
          <h2 className="mb-4 text-lg font-semibold">Subscription</h2>
          <Card className="border-border">
            <CardContent className="p-6">
              <div className="flex items-start justify-between gap-4">
                <div className="flex items-center gap-3">
                  <div className="flex size-10 items-center justify-center rounded-lg bg-primary/10">
                    <Zap className="size-5 text-primary" />
                  </div>
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-semibold">Current Plan</span>
                      <span className={`rounded-full border px-2.5 py-0.5 text-xs font-semibold capitalize ${PLAN_COLORS[userPlan] ?? PLAN_COLORS.free}`}>
                        {userPlan}
                      </span>
                    </div>
                    {nextReset && (
                      <p className="mt-0.5 text-xs text-muted-foreground">Resets {nextReset}</p>
                    )}
                  </div>
                </div>
                <div className="text-right text-sm">
                  <span className="font-semibold">${userBalance.toFixed(2)}</span>
                  <span className="text-muted-foreground"> / ${maxCredits.toFixed(2)} USD</span>
                </div>
              </div>
              <div className="mt-4">
                <div className="mb-1 flex justify-between text-xs text-muted-foreground">
                  <span>USD balance used</span>
                  <span>{Math.round(100 - creditPct)}%</span>
                </div>
                <div className="h-2 w-full rounded-full bg-muted overflow-hidden">
                  <div
                    className="h-full rounded-full bg-primary transition-all"
                    style={{ width: `${creditPct}%` }}
                  />
                </div>
              </div>
              <div className="mt-4 grid grid-cols-3 gap-3 text-center text-xs">
                {(["free", "plus", "pro"] as const).map((p) => (
                  <div
                    key={p}
                    className={`rounded-lg border p-3 ${userPlan === p ? "border-primary bg-primary/5" : "border-border"}`}
                  >
                    <div className="font-semibold capitalize">{p}</div>
                    <div className="text-muted-foreground">${PLAN_CREDITS[p]?.toFixed(2)}/mo USD</div>
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>
        </section>

        <Separator className="my-8" />

        {/* Secrets section */}
        <section className="mb-8" ref={secretsSectionRef}>
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-lg font-semibold">Secrets</h2>
            <button className="text-sm text-primary hover:underline">Documentation</button>
          </div>

          <div className="rounded-xl border border-border">
            {/* Table header */}
            <div className="grid grid-cols-[1fr_1fr_auto] gap-4 border-b border-border px-6 py-3 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              <div>Key Name</div>
              <div>Value</div>
              <div>Action</div>
            </div>

            {/* Existing keys */}
            {keys.map((k) => (
              <div key={k.key} className="grid grid-cols-[1fr_1fr_auto] items-center gap-4 border-b border-border px-6 py-3">
                <div className="flex items-center gap-2">
                  <Key className="size-4 text-muted-foreground" />
                  <span className="text-sm font-medium">{k.key}</span>
                </div>
                <div className="text-sm text-muted-foreground">
                  {"•".repeat(24)}
                </div>
                <Button
                  variant="ghost"
                  size="icon"
                  className="size-8 text-muted-foreground hover:text-destructive"
                  disabled={isBusy}
                  onClick={() => void onDelete(k.key)}
                >
                  <Trash2 className="size-4" />
                </Button>
              </div>
            ))}

            {/* Add new secret row */}
            <div className="grid grid-cols-[1fr_1fr_auto] items-center gap-4 px-6 py-3">
              <Input
                placeholder="NEW_SECRET_NAME"
                value={key}
                onChange={(e) => setKey(e.target.value)}
                disabled={isBusy}
                className="h-9"
              />
              <Input
                placeholder="Paste value here..."
                value={value}
                onChange={(e) => setValue(e.target.value)}
                disabled={isBusy}
                className="h-9"
              />
              <Button
                size="sm"
                className="gap-1"
                onClick={() => void onSave()}
                disabled={isBusy || !key.trim() || !value}
              >
                <Plus className="size-4" />
                Add Secret
              </Button>
            </div>
          </div>
          {error ? <p className="mt-2 text-sm text-destructive">{error}</p> : null}
        </section>

        <Separator className="my-8" />

        {/* Integrations section */}
        <section className="mb-8">
          <h2 className="mb-4 text-lg font-semibold">Integrations</h2>
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <GoogleIntegrationCard />
            <NotionIntegrationCard />

            {/* Slack placeholder */}
            <Card className="border-border">
              <CardHeader>
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-3">
                    <div className="flex size-10 items-center justify-center rounded-lg bg-muted">
                      <span className="text-lg">💬</span>
                    </div>
                    <div>
                      <CardTitle className="text-base">Slack Workspace</CardTitle>
                      <CardDescription>Messaging & Alerts</CardDescription>
                    </div>
                  </div>
                  <span className="rounded-full border border-border px-2.5 py-0.5 text-xs text-muted-foreground">
                    Not Connected
                  </span>
                </div>
              </CardHeader>
              <CardContent>
                <Button variant="outline" size="sm" disabled>
                  Connect
                </Button>
              </CardContent>
            </Card>
          </div>
        </section>

        <Separator className="my-8" />

        {/* Chat Channels */}
        <ChatChannelsPanel apiBaseUrl={getApiBaseUrlFromEnv()} />

        <Separator className="my-8" />

        {/* Agent Routing Cache */}
        <AgentRoutingCacheSection />

        <Separator className="my-8" />

        {/* Danger Zone */}
        <section className="mb-8">
          <h2 className="mb-4 text-lg font-semibold text-destructive">Danger Zone</h2>
          <div className="rounded-xl border border-destructive/30 bg-destructive/5 p-6">
            <div className="flex items-center justify-between">
              <div>
                <div className="flex items-center gap-2 text-sm font-semibold">
                  <AlertTriangle className="size-4 text-destructive" />
                  Reset Nexus Flow
                </div>
                <p className="mt-1 text-sm text-muted-foreground">
                  This will remove all agents and chat history. This action cannot be undone.
                </p>
              </div>
              <Button variant="destructive">
                Reset All Data
              </Button>
            </div>
          </div>
        </section>

        {/* Logout section */}
        <section className="mt-8">
          {logoutError && (
            <p className="mb-2 text-sm text-destructive">{logoutError}</p>
          )}
          <Button
            variant="outline"
            onClick={() => void onLogout()}
            disabled={loggingOut}
            className="gap-2"
          >
            <LogOut className="size-4" />
            {loggingOut ? "Logging out…" : "Log out"}
          </Button>
        </section>
      </div>
    </ScrollArea>
  );
}
