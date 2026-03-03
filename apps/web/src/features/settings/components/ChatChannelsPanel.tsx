"use client";

import * as React from "react";
import { MessageCircle, Send, Trash2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Checkbox } from "@/components/ui/checkbox";
import { Badge } from "@/components/ui/badge";
import { Separator } from "@/components/ui/separator";
import { listChatChannels, createChatChannel, updateChatChannel, deleteChatChannel } from "../api/chat-channels-api";
import type { ChatChannelKind, ChatChannelPublic } from "../types/chat-channels-types";

interface Props {
  apiBaseUrl: string;
}

interface ChannelFormState {
  kind: ChatChannelKind;
  displayName: string;
  isEnabled: boolean;
  telegramBotToken: string;
  telegramChatId: string;
  discordWebhookUrl: string;
}

const initialForm: ChannelFormState = {
  kind: "telegram",
  displayName: "",
  isEnabled: true,
  telegramBotToken: "",
  telegramChatId: "",
  discordWebhookUrl: "",
};

export function ChatChannelsPanel({ apiBaseUrl }: Props): React.JSX.Element {
  const [channels, setChannels] = React.useState<ChatChannelPublic[]>([]);
  const [loading, setLoading] = React.useState(false);
  const [saving, setSaving] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [form, setForm] = React.useState<ChannelFormState>(initialForm);

  const telegramWebhookUrl = React.useMemo(() => {
    if (!form.kind || form.kind !== "telegram") return "";
    const token = channels.find((c) => c.kind === "telegram" && c.webhookToken)?.webhookToken;
    if (!token) return "";
    return `${apiBaseUrl.replace(/\/$/, "")}/webhooks/telegram/${token}`;
  }, [apiBaseUrl, channels, form.kind]);

  async function reload() {
    setLoading(true);
    setError(null);
    try {
      const items = await listChatChannels();
      setChannels(items);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load chat channels");
    } finally {
      setLoading(false);
    }
  }

  React.useEffect(() => {
    void reload();
  }, []);

  function onFieldChange<K extends keyof ChannelFormState>(key: K, value: ChannelFormState[K]) {
    setForm((prev) => ({ ...prev, [key]: value }));
  }

  async function onCreate(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      await createChatChannel({
        kind: form.kind,
        displayName: form.displayName || (form.kind === "telegram" ? "Telegram" : "Discord"),
        isEnabled: form.isEnabled,
        telegramBotToken: form.kind === "telegram" ? form.telegramBotToken : undefined,
        // Chat ID is optional – only send it if the user actually filled it.
        telegramChatId:
          form.kind === "telegram" && form.telegramChatId.trim().length > 0
            ? form.telegramChatId
            : undefined,
        discordWebhookUrl:
          form.kind === "discord" && form.discordWebhookUrl.trim().length > 0
            ? form.discordWebhookUrl
            : undefined,
      });
      setForm(initialForm);
      await reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to create chat channel");
    } finally {
      setSaving(false);
    }
  }

  async function onToggleEnabled(channel: ChatChannelPublic) {
    setSaving(true);
    setError(null);
    try {
      await updateChatChannel(channel.id, { isEnabled: !channel.isEnabled });
      await reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to update channel");
    } finally {
      setSaving(false);
    }
  }

  async function onDeleteChannel(channel: ChatChannelPublic) {
    if (!window.confirm(`Delete chat channel "${channel.displayName}"?`)) return;
    setSaving(true);
    setError(null);
    try {
      await deleteChatChannel(channel.id);
      await reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to delete channel");
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="mb-8">
      <div className="mb-4 flex items-center justify-between">
        <h2 className="text-lg font-semibold">Chat Channels</h2>
        <Badge variant="outline" className="gap-1">
          <MessageCircle className="size-3" />
          External chat endpoints
        </Badge>
      </div>

      <Card className="border-border">
        <CardHeader>
          <CardTitle className="text-base">Connected Channels</CardTitle>
          <CardDescription>Telegram and Discord endpoints the main agent can send messages to.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {loading ? <p className="text-sm text-muted-foreground">Loading channels…</p> : null}
          {!loading && channels.length === 0 ? (
            <p className="text-sm text-muted-foreground">No chat channels connected yet.</p>
          ) : null}
          {!loading && channels.length > 0 ? (
            <div className="space-y-3">
              {channels.map((c) => (
                <div key={c.id} className="flex items-center justify-between rounded-lg border border-border px-3 py-2">
                  <div className="flex flex-col gap-0.5">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-medium">{c.displayName}</span>
                      <Badge variant="outline" className="text-[10px] uppercase tracking-wide">
                        {c.kind}
                      </Badge>
                    </div>
                    {c.kind === "telegram" && c.webhookToken ? (
                      <p className="text-xs text-muted-foreground">
                        Webhook: <code className="break-all text-[10px]">{`${apiBaseUrl.replace(/\/$/, "")}/webhooks/telegram/${c.webhookToken}`}</code>
                      </p>
                    ) : null}
                  </div>
                  <div className="flex items-center gap-2">
                    <label className="flex items-center gap-1 text-xs text-muted-foreground">
                      <span>{c.isEnabled ? "Enabled" : "Disabled"}</span>
                      <Checkbox
                        checked={c.isEnabled}
                        onCheckedChange={() => void onToggleEnabled(c)}
                        disabled={saving}
                      />
                    </label>
                    <Button
                      variant="ghost"
                      size="icon"
                      className="size-8 text-muted-foreground hover:text-destructive"
                      disabled={saving}
                      onClick={() => void onDeleteChannel(c)}
                    >
                      <Trash2 className="size-4" />
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          ) : null}

          <Separator className="my-4" />

          <form className="space-y-3" onSubmit={onCreate}>
            <div className="flex flex-wrap items-center gap-3">
              <Button
                type="button"
                size="sm"
                variant={form.kind === "telegram" ? "default" : "outline"}
                onClick={() => onFieldChange("kind", "telegram")}
              >
                Telegram
              </Button>
              <Button
                type="button"
                size="sm"
                variant={form.kind === "discord" ? "default" : "outline"}
                onClick={() => onFieldChange("kind", "discord")}
              >
                Discord
              </Button>
            </div>

            <div className="flex flex-col gap-2">
              <label className="text-xs font-medium text-muted-foreground">
                Display name
                <Input
                  className="mt-1 h-8"
                  placeholder={form.kind === "telegram" ? "Personal Telegram" : "Discord alerts"}
                  value={form.displayName}
                  onChange={(e) => onFieldChange("displayName", e.target.value)}
                  disabled={saving}
                />
              </label>
            </div>

            {form.kind === "telegram" ? (
              <div className="space-y-2">
                <label className="text-xs font-medium text-muted-foreground">
                  Bot token
                  <Input
                    className="mt-1 h-8"
                    placeholder="123456789:ABCDEF..."
                    value={form.telegramBotToken}
                    onChange={(e) => onFieldChange("telegramBotToken", e.target.value)}
                    disabled={saving}
                  />
                </label>
                <label className="text-xs font-medium text-muted-foreground">
                  Chat ID
                  <Input
                    className="mt-1 h-8"
                    placeholder="Telegram chat or channel id"
                    value={form.telegramChatId}
                    onChange={(e) => onFieldChange("telegramChatId", e.target.value)}
                    disabled={saving}
                  />
                </label>
                {telegramWebhookUrl ? (
                  <p className="text-xs text-muted-foreground">
                    Set your bot&apos;s webhook URL to:
                    <br />
                    <code className="break-all text-[10px]">{telegramWebhookUrl}</code>
                  </p>
                ) : (
                  <p className="text-xs text-muted-foreground">
                    After creating the channel, you&apos;ll see a webhook URL here to configure in BotFather.
                  </p>
                )}
              </div>
            ) : (
              <div className="space-y-2">
                <label className="text-xs font-medium text-muted-foreground">
                  Discord webhook URL
                  <Input
                    className="mt-1 h-8"
                    placeholder="https://discord.com/api/webhooks/..."
                    value={form.discordWebhookUrl}
                    onChange={(e) => onFieldChange("discordWebhookUrl", e.target.value)}
                    disabled={saving}
                  />
                </label>
                <p className="text-xs text-muted-foreground">
                  Create a channel webhook in Discord and paste the URL here. The main agent can then send alerts using
                  this channel.
                </p>
              </div>
            )}

            <div className="flex items-center justify-between">
              <label className="flex items-center gap-2 text-xs text-muted-foreground">
                <Checkbox
                  checked={form.isEnabled}
                  onCheckedChange={(checked) => onFieldChange("isEnabled", Boolean(checked))}
                  disabled={saving}
                />
                <span>Enabled</span>
              </label>
              <Button type="submit" size="sm" className="gap-1" disabled={saving}>
                <Send className="size-4" />
                Add Channel
              </Button>
            </div>
          </form>

          {error ? <p className="text-sm text-destructive">{error}</p> : null}
        </CardContent>
      </Card>
    </section>
  );
}

