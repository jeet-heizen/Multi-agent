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

export type AttachmentItem = {
  id: string;
  filename: string;
  mimeType: string;
  size: number;
};

export type Artifact = {
  type: string;
  tool: string;
  data: Record<string, unknown>;
  args: Record<string, unknown>;
};

export type MessagePublic = {
  id: string;
  role: MessageRole;
  content: string;
  metadata?: { activities?: ActivityItemRaw[]; artifacts?: Artifact[] } | null;
  attachments?: AttachmentItem[];
  createdAt: string;
};

export type ActivityItemRaw = {
  type: string;
  tool?: string;
  agent?: string;
  task?: string;
  args?: Record<string, unknown>;
};

export type BrowserPanelEvent = { type: "browser_panel"; viewer_url: string };
export type BrowserPanelCloseEvent = { type: "browser_panel_close" };

