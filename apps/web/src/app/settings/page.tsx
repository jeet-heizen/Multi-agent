"use client";

import Link from "next/link";
import * as React from "react";

import { useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Separator } from "@/components/ui/separator";
import { ScrollArea } from "@/components/ui/scroll-area";
import { useAuth } from "@/features/auth/hooks/auth-context";
import { deleteSecret, listSecretKeys, upsertSecret } from "@/features/settings/api/secrets-api";
import type { SecretKeyItem } from "@/features/settings/types/secrets-types";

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
    if (state.status === "unauthenticated") router.replace("/login");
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
    <div className="mx-auto flex min-h-screen w-full max-w-4xl flex-col gap-4 p-4">
      <div className="flex items-center justify-between">
        <div className="space-y-1">
          <h1 className="text-lg font-semibold">Settings</h1>
          <p className="text-sm text-muted-foreground">User env/secrets (write-only).</p>
        </div>
        <Button variant="ghost" asChild>
          <Link href="/chat">Back</Link>
        </Button>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Add / update secret</CardTitle>
          <CardDescription>Values are never shown again after saving.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-3">
          <div className="grid gap-2">
            <Label htmlFor="secret-key">Key</Label>
            <Input
              id="secret-key"
              placeholder="OPENAI_API_KEY"
              value={key}
              onChange={(e) => setKey(e.target.value)}
              disabled={isBusy}
            />
          </div>
          <div className="grid gap-2">
            <Label htmlFor="secret-value">Value</Label>
            <Input
              id="secret-value"
              placeholder="sk-…"
              value={value}
              onChange={(e) => setValue(e.target.value)}
              disabled={isBusy}
            />
          </div>
          {error ? <p className="text-sm text-destructive">{error}</p> : null}
          <div className="flex justify-end">
            <Button onClick={() => void onSave()} disabled={isBusy || !key.trim() || !value}>
              Save
            </Button>
          </div>
        </CardContent>
      </Card>

      <Card className="flex-1">
        <CardHeader>
          <CardTitle>Saved keys</CardTitle>
          <CardDescription>{keys.length} keys</CardDescription>
        </CardHeader>
        <Separator />
        <ScrollArea className="h-[calc(100vh-380px)]">
          <CardContent className="grid gap-2 py-4">
            {keys.map((k) => (
              <div key={k.key} className="flex items-center justify-between rounded-md border px-3 py-2">
                <div className="min-w-0">
                  <div className="truncate text-sm font-medium">{k.key}</div>
                  <div className="text-xs text-muted-foreground">{k.updatedAt}</div>
                </div>
                <Button variant="secondary" size="sm" disabled={isBusy} onClick={() => void onDelete(k.key)}>
                  Delete
                </Button>
              </div>
            ))}
          </CardContent>
        </ScrollArea>
      </Card>
    </div>
  );
}

