export type TemplateVisibility = "public" | "private";

export type AgentTemplatePublic = {
  id: string;
  ownerUserId: string | null;
  name: string;
  description: string;
  systemPrompt: string | null;
  defaultEnabledToolNames: string[];
  defaultEnabledSkillNames: string[];
  visibility: TemplateVisibility;
  createdAt: string;
  updatedAt: string;
};

