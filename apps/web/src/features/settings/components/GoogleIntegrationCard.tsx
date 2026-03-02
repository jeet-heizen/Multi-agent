"use client";

import * as React from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

import { disconnectGoogle, getGoogleConnectUrl, getGoogleStatus } from "../api/google-auth-api";
import type { GoogleStatus } from "../types/google-auth-types";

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

  return (
    <Card>
      <CardHeader>
        <CardTitle>Google Integration</CardTitle>
        <CardDescription>
          Connect your Google account to enable Gmail and Google Calendar tools for your agents.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {status?.connected ? (
          <div className="flex items-center justify-between rounded-md border px-3 py-2">
            <div>
              <div className="text-sm font-medium">Connected</div>
              <div className="text-xs text-muted-foreground">{status.email}</div>
            </div>
            <Button variant="secondary" size="sm" disabled={isBusy} onClick={() => void onDisconnect()}>
              Disconnect
            </Button>
          </div>
        ) : (
          <div className="flex flex-col gap-2">
            <p className="text-sm text-muted-foreground">
              No Google account connected. Connect to use gmail_list_emails, gmail_send_email,
              gcal_create_event, and other Google tools.
            </p>
            <Button
              className="w-fit"
              disabled={isBusy || status === null}
              onClick={() => void onConnect()}
            >
              Connect Google Account
            </Button>
          </div>
        )}
        {error ? <p className="text-sm text-destructive">{error}</p> : null}
      </CardContent>
    </Card>
  );
}
