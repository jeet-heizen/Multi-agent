"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { Key, Trash2, Plus, AlertTriangle } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Separator } from "@/components/ui/separator";
import { useAuth } from "@/features/auth/hooks/auth-context";
import { deleteSecret, listSecretKeys, upsertSecret } from "@/features/settings/api/secrets-api";
import { GoogleIntegrationCard } from "@/features/settings/components/GoogleIntegrationCard";
import { ChatChannelsPanel } from "@/features/settings/components/ChatChannelsPanel";
import { apiFetch } from "@/lib/api";
import type { SecretKeyItem } from "@/features/settings/types/secrets-types";

function getApiBaseUrlFromEnv(): string {
  return process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
}

export default function SettingsPage(): React.JSX.Element {
  const router = useRouter();
  const { state } = useAuth();

  const [keys, setKeys] = React.useState<SecretKeyItem[]>([]);
  const [key, setKey] = React.useState("");
  const [value, setValue] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);
  const [isBusy, setIsBusy] = React.useState(false);

  async function reload() {
    setKeys(await listSecretKeys());
  }

  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    reload().catch((e) => setError(e instanceof Error ? e.message : "Failed to load"));
  }, [router, state.status]);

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

  return (
    <ScrollArea className="h-full">
      <div className="mx-auto max-w-4xl p-6">
        {/* Page header */}
        <div className="mb-8">
          <h1 className="text-2xl font-bold">Settings</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Manage your API keys, secrets, and external account connections to power your agents.
          </p>
        </div>

        {/* Secrets section */}
        <section className="mb-8">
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

        {/* Danger Zone */}
        <section className="mb-8">
          <h2 className="mb-4 text-lg font-semibold text-destructive">Danger Zone</h2>
          <div className="rounded-xl border border-destructive/30 bg-destructive/5 p-6">
            <div className="flex items-center justify-between">
              <div>
                <div className="flex items-center gap-2 text-sm font-semibold">
                  <AlertTriangle className="size-4 text-destructive" />
                  Reset Playground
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
      </div>
    </ScrollArea>
  );
}
