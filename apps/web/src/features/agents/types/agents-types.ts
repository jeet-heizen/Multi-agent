export type AgentKind = "main" | "sub";

export type AgentPublic = {
  id: string;
  templateId?: string | null;
  name: string;
  kind: AgentKind;
  systemPrompt: string | null;
  description?: string | null;
  enabledToolNames: string[];
  enabledSkillNames: string[];
  provider: string | null;
  model: string | null;
  createdAt: string;
  updatedAt: string;
};
