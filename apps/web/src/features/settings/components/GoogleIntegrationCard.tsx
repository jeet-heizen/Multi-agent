"use client";

import * as React from "react";
import { Mail, Calendar } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

import { disconnectGoogle, getGoogleConnectUrl, getGoogleStatus } from "../api/google-auth-api";
import type { GoogleStatus } from "../types/google-auth-types";

const SERVICES = [
  {
    key: "gmail",
    icon: Mail,
    label: "Gmail",
    description: "Read, send, label, and draft emails",
  },
  {
    key: "calendar",
    icon: Calendar,
    label: "Google Calendar",
    description: "Create and manage calendar events",
  },
] as const;

export function GoogleIntegrationCard(): React.JSX.Element {
  const [status, setStatus] = React.useState<GoogleStatus | null>(null);
  const [isBusy, setIsBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  async function reload() {
    const s = await getGoogleStatus();
    setStatus(s);
  }

  React.useEffect(() => {
    reload().catch((e) => setError(e instanceof Error ? e.message : "Failed to load Google status"));
  }, []);

  async function onConnect() {
    setIsBusy(true);
    setError(null);
    try {
      const { connect_url } = await getGoogleConnectUrl();
      window.location.href = connect_url;
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to start Google connection");
      setIsBusy(false);
    }
  }

  async function onDisconnect() {
    setIsBusy(true);
    setError(null);
    try {
      await disconnectGoogle();
      await reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to disconnect Google");
    } finally {
      setIsBusy(false);
    }
  }

  const connected = status?.connected ?? false;

  return (
    <Card>
      <CardHeader>
        <CardTitle>Google Integration</CardTitle>
        <CardDescription>
          Connect your Google account to enable Gmail and Calendar tools for your agents.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {SERVICES.map(({ key, icon: Icon, label, description }) => (
          <div key={key} className="flex items-center justify-between rounded-md border px-3 py-3">
            <div className="flex items-center gap-3">
              <div className="flex size-8 shrink-0 items-center justify-center rounded-md bg-muted">
                <Icon className="size-4 text-muted-foreground" />
              </div>
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-sm font-medium">{label}</span>
                  {connected && (
                    <span className="rounded-full bg-green-500/15 px-2 py-0.5 text-[10px] font-medium text-green-600 dark:text-green-400">
                      Connected
                    </span>
                  )}
                </div>
                <div className="text-xs text-muted-foreground">
                  {connected ? status?.email : description}
                </div>
              </div>
            </div>
            {connected ? (
              <Button
                variant="outline"
                size="sm"
                disabled={isBusy}
                onClick={() => void onDisconnect()}
              >
                Disconnect
              </Button>
            ) : (
              <Button
                size="sm"
                disabled={isBusy || status === null}
                onClick={() => void onConnect()}
              >
                Connect
              </Button>
            )}
          </div>
        ))}
        {error && <p className="text-sm text-destructive">{error}</p>}
        {connected && (
          <p className="text-xs text-muted-foreground">
            Both services share the same Google account. Disconnecting will remove access to all Google tools.
          </p>
        )}
      </CardContent>
    </Card>
  );
}
