export type NotionNangoStatus = {
  connected: boolean;
  integrationId?: string | null;
  connectionId?: string | null;
  details?: Record<string, unknown> | null;
};
