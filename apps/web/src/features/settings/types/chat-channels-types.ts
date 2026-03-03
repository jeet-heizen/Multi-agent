export type ChatChannelKind = "telegram" | "discord";

export interface ChatChannelPublic {
  id: string;
  kind: ChatChannelKind;
  displayName: string;
  isEnabled: boolean;
  createdAt: string;
  updatedAt: string;
  webhookToken?: string | null;
}

