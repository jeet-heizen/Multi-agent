export type UserToolImplementationType = "webhook" | "script";

export type UserToolPublic = {
  id: string;
  name: string;
  description: string;
  parametersSchema: Record<string, unknown>;
  implementationType: UserToolImplementationType;
  webhookUrl: string | null;
  webhookMethod: string | null;
  webhookHeaders: Record<string, string> | null;
  scriptBody: string | null;
  scriptLanguage: string | null;
  createdAt: string;
  updatedAt: string;
};

export type UserToolCreatePayload = {
  name: string;
  description: string;
  parametersSchema: Record<string, unknown>;
  implementationType: UserToolImplementationType;
  webhookUrl?: string | null;
  webhookMethod?: string | null;
  webhookHeaders?: Record<string, string> | null;
  scriptBody?: string | null;
  scriptLanguage?: string | null;
};

export type UserToolUpdatePayload = {
  name?: string;
  description?: string;
  parametersSchema?: Record<string, unknown>;
  implementationType?: UserToolImplementationType;
  webhookUrl?: string | null;
  webhookMethod?: string | null;
  webhookHeaders?: Record<string, string> | null;
  scriptBody?: string | null;
  scriptLanguage?: string | null;
};
