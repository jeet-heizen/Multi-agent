export interface LabelConfig {
  name: string;
  color: string;
  description: string;
}

export interface GmailAgentSettings {
  labelingEnabled: boolean;
  labelingLabels: LabelConfig[];
  labelingPrompt: string;
  labelingMaxEmails: number;
  labelingDaysBack: number;
  lastLabelingProcessedAt: string | null;
  draftingEnabled: boolean;
  draftingLabels: string[];
  draftingPrompt: string;
  lastDraftingProcessedAt: string | null;
  followupEnabled: boolean;
  followupLabels: string[];
  followupPrompt: string;
  lastFollowupProcessedAt: string | null;
  memories: string;
  userName: string;
}

export interface RunResult {
  success: boolean;
  message: string;
  data: Record<string, unknown>;
}
