import { apiFetch } from "@/lib/api";

import type { ChatChannelPublic } from "../types/chat-channels-types";

export async function listChatChannels(): Promise<ChatChannelPublic[]> {
  return apiFetch<ChatChannelPublic[]>("/settings/chat-channels", { method: "GET" });
}

export async function createChatChannel(values: {
  kind: "telegram" | "discord";
  displayName: string;
  isEnabled?: boolean;
  telegramBotToken?: string;
  telegramChatId?: string;
  discordWebhookUrl?: string;
}): Promise<ChatChannelPublic> {
  return apiFetch<ChatChannelPublic>("/settings/chat-channels", { method: "POST", body: values });
}

export async function updateChatChannel(
  id: string,
  values: {
    displayName?: string;
    isEnabled?: boolean;
    telegramBotToken?: string;
    telegramChatId?: string;
    discordWebhookUrl?: string;
  },
): Promise<ChatChannelPublic> {
  return apiFetch<ChatChannelPublic>(`/settings/chat-channels/${encodeURIComponent(id)}`, {
    method: "PUT",
    body: values,
  });
}

export async function deleteChatChannel(id: string): Promise<void> {
  return apiFetch<void>(`/settings/chat-channels/${encodeURIComponent(id)}`, {
    method: "DELETE",
  });
}

