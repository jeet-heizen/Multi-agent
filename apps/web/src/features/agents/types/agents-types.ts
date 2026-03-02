export type AgentKind = "main" | "sub";

export type AgentPublic = {
  id: string;
  templateId?: string | null;
  name: string;
  kind: AgentKind;
  systemPrompt: string | null;
  enabledToolNames: string[];
  enabledSkillNames: string[];
  createdAt: string;
  updatedAt: string;
};

