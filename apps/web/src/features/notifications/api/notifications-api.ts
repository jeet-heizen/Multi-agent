import { apiFetch } from "@/lib/api";

export type NotificationPublic = {
  id: string;
  type: string; // "cron_run" | "agent" | "system"
  title: string;
  body: string | null;
  read: boolean;
  linkUrl: string | null;
  meta: Record<string, unknown> | null;
  createdAt: string;
};

export type UnreadCount = {
  unread: number;
};

export async function listNotifications(opts?: {
  unreadOnly?: boolean;
  limit?: number;
}): Promise<NotificationPublic[]> {
  const params = new URLSearchParams();
  if (opts?.unreadOnly) params.set("unread_only", "true");
  if (opts?.limit) params.set("limit", String(opts.limit));
  const qs = params.toString();
  return apiFetch<NotificationPublic[]>(`/notifications${qs ? `?${qs}` : ""}`, {
    method: "GET",
  });
}

export async function getUnreadCount(): Promise<UnreadCount> {
  return apiFetch<UnreadCount>("/notifications/count", { method: "GET" });
}

export async function markNotificationRead(id: string): Promise<NotificationPublic> {
  return apiFetch<NotificationPublic>(`/notifications/${id}/read`, {
    method: "PATCH",
  });
}

export async function markAllNotificationsRead(): Promise<void> {
  return apiFetch<void>("/notifications/read-all", { method: "POST" });
}
