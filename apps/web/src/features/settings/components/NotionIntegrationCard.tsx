"use client";

import * as React from "react";
import Nango from "@nangohq/frontend";
import { NotebookText } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

import {
  createNotionConnectSession,
  createNotionReconnectSession,
  disconnectNotion,
  getNotionStatus,
  saveNotionConnection,
} from "../api/notion-nango-api";
import type { NotionNangoStatus } from "../types/notion-nango-types";
import { runtimeEnv } from "@/lib/runtime-env";

function getNangoConnectBaseUrl(): string | undefined {
  return runtimeEnv("NEXT_PUBLIC_NANGO_CONNECT_BASE_URL") || undefined;
}

function getNangoApiBaseUrl(): string | undefined {
  return runtimeEnv("NEXT_PUBLIC_NANGO_API_BASE_URL") || undefined;
}

async function pollUntilConnected(reload: () => Promise<NotionNangoStatus>, timeoutMs = 15_000): Promise<void> {
  const startedAt = Date.now();
  while (Date.now() - startedAt < timeoutMs) {
    const status = await reload();
    if (status.connected) return;
    await new Promise((r) => setTimeout(r, 750));
  }
}

export function NotionIntegrationCard(): React.JSX.Element {
  const [status, setStatus] = React.useState<NotionNangoStatus | null>(null);
  const [isBusy, setIsBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [finishing, setFinishing] = React.useState(false);

  async function reload(): Promise<NotionNangoStatus> {
    const s = await getNotionStatus();
    setStatus(s);
    return s;
  }

  React.useEffect(() => {
    reload().catch((e) => setError(e instanceof Error ? e.message : "Failed to load Notion status"));
  }, []);

  async function openConnect(sessionToken: string): Promise<void> {
    const nango = new Nango();
    const connectUI = nango.openConnectUI({
      baseURL: getNangoConnectBaseUrl(),
      apiURL: getNangoApiBaseUrl(),
      onEvent: async (event) => {
        if (event.type === "connect") {
          const { connectionId } = event.payload;
          if (connectionId) {
            await saveNotionConnection(connectionId).catch(() => undefined);
          }
          setFinishing(true);
          void pollUntilConnected(reload)
            .catch(() => undefined)
            .finally(() => setFinishing(false));
        }
      },
    });

    connectUI.setSessionToken(sessionToken);
  }

  async function onConnect(): Promise<void> {
    setIsBusy(true);
    setError(null);
    try {
      const { sessionToken } = await createNotionConnectSession();
      await openConnect(sessionToken);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to start Notion connection");
    } finally {
      setIsBusy(false);
    }
  }

  async function onReconnect(): Promise<void> {
    setIsBusy(true);
    setError(null);
    try {
      const { sessionToken } = await createNotionReconnectSession();
      await openConnect(sessionToken);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to start Notion reconnect");
    } finally {
      setIsBusy(false);
    }
  }

  async function onDisconnect(): Promise<void> {
    setIsBusy(true);
    setError(null);
    try {
      await disconnectNotion();
      await reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to disconnect Notion");
    } finally {
      setIsBusy(false);
    }
  }

  const connected = status?.connected ?? false;

  return (
    <Card>
      <CardHeader>
        <CardTitle>Notion Integration</CardTitle>
        <CardDescription>
          Connect Notion to enable Nango-powered Notion actions for your agents.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <div className="flex items-center justify-between rounded-md border px-3 py-3">
          <div className="flex items-center gap-3">
            <div className="flex size-8 shrink-0 items-center justify-center rounded-md bg-muted">
              <NotebookText className="size-4 text-muted-foreground" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="text-sm font-medium">Notion</span>
                {connected && (
                  <span className="rounded-full bg-green-500/15 px-2 py-0.5 text-[10px] font-medium text-green-600 dark:text-green-400">
                    Connected
                  </span>
                )}
                {finishing && (
                  <span className="rounded-full bg-amber-500/15 px-2 py-0.5 text-[10px] font-medium text-amber-700 dark:text-amber-300">
                    Finishing...
                  </span>
                )}
              </div>
              <div className="text-xs text-muted-foreground">
                {connected ? "Connected via Nango" : "Authorize Notion to enable actions"}
              </div>
            </div>
          </div>
          {connected ? (
            <div className="flex items-center gap-2">
              <Button variant="outline" size="sm" disabled={isBusy} onClick={() => void onReconnect()}>
                Reconnect
              </Button>
              <Button variant="outline" size="sm" disabled={isBusy} onClick={() => void onDisconnect()}>
                Disconnect
              </Button>
            </div>
          ) : (
            <Button size="sm" disabled={isBusy || status === null} onClick={() => void onConnect()}>
              Connect
            </Button>
          )}
        </div>

        {error && <p className="text-sm text-destructive">{error}</p>}
      </CardContent>
    </Card>
  );
}
