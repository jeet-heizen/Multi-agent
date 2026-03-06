"use client";

import * as React from "react";
import Link from "next/link";
import {
  Bell,
  CheckCheck,
  Clock,
  Bot,
  Cog,
  ExternalLink,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { useAuth } from "@/features/auth/hooks/auth-context";
import {
  listNotifications,
  markNotificationRead,
  markAllNotificationsRead,
  type NotificationPublic,
} from "@/features/notifications/api/notifications-api";

const typeConfig: Record<
  string,
  { icon: React.ComponentType<{ className?: string }>; color: string }
> = {
  cron_run: { icon: Clock, color: "text-blue-500" },
  agent: { icon: Bot, color: "text-purple-500" },
  system: { icon: Cog, color: "text-orange-500" },
};

function timeAgo(dateStr: string): string {
  const diff = Date.now() - new Date(dateStr).getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  return `${days}d ago`;
}

export default function NotificationsPage(): React.JSX.Element {
  const { state } = useAuth();
  const [notifications, setNotifications] = React.useState<NotificationPublic[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [filter, setFilter] = React.useState<"all" | "unread">("all");

  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    setLoading(true);
    listNotifications({ unreadOnly: filter === "unread", limit: 100 })
      .then(setNotifications)
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [state.status, filter]);

  async function handleMarkRead(id: string) {
    try {
      const updated = await markNotificationRead(id);
      setNotifications((prev) =>
        prev.map((n) => (n.id === updated.id ? updated : n))
      );
    } catch {}
  }

  async function handleMarkAllRead() {
    try {
      await markAllNotificationsRead();
      setNotifications((prev) => prev.map((n) => ({ ...n, read: true })));
    } catch {}
  }

  const unreadCount = notifications.filter((n) => !n.read).length;

  return (
    <div className="flex h-full flex-col">
      {/* Header */}
      <header className="border-b border-border px-6 py-4">
        <div className="flex items-center justify-between">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-primary">
              Notifications
            </p>
            <h1 className="mt-1 text-2xl font-bold">Inbox</h1>
            <p className="mt-1 text-sm text-muted-foreground">
              Stay updated on cron job runs, agent messages, and system events.
            </p>
          </div>
          {unreadCount > 0 && (
            <Button
              variant="outline"
              size="sm"
              className="gap-2"
              onClick={() => void handleMarkAllRead()}
            >
              <CheckCheck className="size-4" />
              Mark all read
            </Button>
          )}
        </div>

        <div className="mt-4 flex items-center gap-2">
          <button
            className={[
              "rounded-full px-4 py-1.5 text-xs font-medium transition-colors",
              filter === "all"
                ? "bg-primary/10 text-primary"
                : "bg-muted text-muted-foreground hover:text-foreground",
            ].join(" ")}
            onClick={() => setFilter("all")}
          >
            All
          </button>
          <button
            className={[
              "rounded-full px-4 py-1.5 text-xs font-medium transition-colors",
              filter === "unread"
                ? "bg-primary/10 text-primary"
                : "bg-muted text-muted-foreground hover:text-foreground",
            ].join(" ")}
            onClick={() => setFilter("unread")}
          >
            Unread{unreadCount > 0 && ` (${unreadCount})`}
          </button>
        </div>
      </header>

      {/* Notification list */}
      <ScrollArea className="flex-1 min-h-0">
        {loading ? (
          <div className="flex items-center justify-center py-20 text-sm text-muted-foreground">
            Loading notifications...
          </div>
        ) : notifications.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-20 text-center">
            <Bell className="size-10 text-muted-foreground/40" />
            <p className="mt-3 text-sm text-muted-foreground">
              {filter === "unread"
                ? "No unread notifications."
                : "No notifications yet."}
            </p>
          </div>
        ) : (
          <div className="divide-y divide-border">
            {notifications.map((n) => {
              const cfg = typeConfig[n.type] ?? typeConfig.system;
              const Icon = cfg.icon;

              return (
                <div
                  key={n.id}
                  className={[
                    "group flex items-start gap-4 px-6 py-4 transition-colors hover:bg-accent/30",
                    !n.read ? "bg-primary/[0.03]" : "",
                  ].join(" ")}
                >
                  {/* Icon */}
                  <div
                    className={[
                      "mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-lg",
                      !n.read ? "bg-primary/10" : "bg-muted",
                    ].join(" ")}
                  >
                    <Icon className={`size-4 ${cfg.color}`} />
                  </div>

                  {/* Content */}
                  <div className="min-w-0 flex-1">
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <p
                          className={[
                            "text-sm",
                            !n.read ? "font-semibold" : "font-medium text-muted-foreground",
                          ].join(" ")}
                        >
                          {n.title}
                        </p>
                        {n.body && (
                          <p className="mt-0.5 text-sm text-muted-foreground line-clamp-2">
                            {n.body}
                          </p>
                        )}
                      </div>
                      <span className="shrink-0 text-xs text-muted-foreground/70">
                        {timeAgo(n.createdAt)}
                      </span>
                    </div>

                    {/* Actions */}
                    <div className="mt-2 flex items-center gap-3">
                      {n.linkUrl && (
                        <Link
                          href={n.linkUrl}
                          className="flex items-center gap-1 text-xs font-medium text-primary hover:underline"
                        >
                          <ExternalLink className="size-3" />
                          View
                        </Link>
                      )}
                      {!n.read && (
                        <button
                          className="text-xs text-muted-foreground hover:text-foreground"
                          onClick={() => void handleMarkRead(n.id)}
                        >
                          Mark as read
                        </button>
                      )}
                    </div>
                  </div>

                  {/* Unread dot */}
                  {!n.read && (
                    <div className="mt-2 size-2 shrink-0 rounded-full bg-primary" />
                  )}
                </div>
              );
            })}
          </div>
        )}
      </ScrollArea>
    </div>
  );
}
