export type TemplateVisibility = "public" | "private";

export type WorkflowTemplatePublic = {
  id: string;
  name: string;
  description: string;
  category: string;
  graph: {
    nodes: { id: string; type: string; position: { x: number; y: number }; data: Record<string, unknown> }[];
    edges: { id: string; source: string; target: string; sourceHandle?: string; label?: string }[];
  };
  ownerUserId: string | null;
  createdAt: string;
  updatedAt: string;
};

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

