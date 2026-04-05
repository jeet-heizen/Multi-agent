export type SlackNangoStatus = {
  connected: boolean;
  integrationId?: string | null;
  connectionId?: string | null;
  details?: Record<string, unknown> | null;
};
