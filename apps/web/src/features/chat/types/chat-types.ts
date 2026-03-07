export type ConversationChannel = "web" | "telegram" | "discord" | "cron" | "workflow";

export type ConversationPublic = {
  id: string;
  agentId: string;
  title: string | null;
  channel: ConversationChannel;
  createdAt: string;
  updatedAt: string;
};

export type MessageRole = "user" | "assistant" | "tool";

export type MessagePublic = {
  id: string;
  role: MessageRole;
  content: string;
  metadata?: { activities?: ActivityItemRaw[] } | null;
  createdAt: string;
};

export type ActivityItemRaw = {
  type: string;
  tool?: string;
  agent?: string;
  task?: string;
  args?: Record<string, unknown>;
};

