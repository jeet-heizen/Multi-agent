import {
  Calendar,
  CalendarX2,
  Mail,
  FileText,
  GitBranch,
  Play,
  Clock,
  CheckSquare,
  StickyNote,
  MessageCircle,
  ExternalLink,
  ArrowRight,
} from "lucide-react";
import { useRouter } from "next/navigation";
import type { Artifact } from "@/features/chat/types/chat-types";

type CardConfig = {
  icon: React.ElementType;
  color: string;
  borderColor: string;
  getTitle: (data: Record<string, unknown>, args: Record<string, unknown>) => string;
  getDetails: (data: Record<string, unknown>, args: Record<string, unknown>) => string;
  getLink?: (data: Record<string, unknown>, args: Record<string, unknown>) => { url: string; label: string } | null;
};

function formatEventTime(start: unknown, end: unknown): string {
  const parts: string[] = [];
  if (start && typeof start === "object") {
    const s = start as Record<string, string>;
    const dateStr = s.dateTime || s.date || "";
    if (dateStr) {
      try {
        const d = new Date(dateStr);
        parts.push(
          d.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" }) +
            (s.dateTime ? " " + d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" }) : ""),
        );
      } catch {
        parts.push(dateStr);
      }
    }
  }
  if (end && typeof end === "object") {
    const e = end as Record<string, string>;
    const dateStr = e.dateTime || e.date || "";
    if (dateStr && parts.length > 0) {
      try {
        const d = new Date(dateStr);
        parts.push(
          d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" }),
        );
      } catch {
        /* ignore */
      }
    }
  }
  return parts.length > 0 ? parts.join(" - ") : "";
}

const CARD_CONFIGS: Record<string, CardConfig> = {
  calendar_event_created: {
    icon: Calendar,
    color: "text-blue-500",
    borderColor: "border-l-blue-500",
    getTitle: (d) => (d.summary as string) || "Calendar Event",
    getDetails: (d) => formatEventTime(d.start, d.end) || "Event created",
    getLink: (d) =>
      d.htmlLink ? { url: d.htmlLink as string, label: "Open in Calendar" } : null,
  },
  calendar_event_updated: {
    icon: Calendar,
    color: "text-blue-500",
    borderColor: "border-l-blue-500",
    getTitle: (d) => (d.summary as string) || "Calendar Event",
    getDetails: (d) => `Updated ${formatEventTime(d.start, d.end)}`.trim(),
    getLink: (d) =>
      d.htmlLink ? { url: d.htmlLink as string, label: "Open in Calendar" } : null,
  },
  calendar_event_deleted: {
    icon: CalendarX2,
    color: "text-red-500",
    borderColor: "border-l-red-500",
    getTitle: () => "Event Deleted",
    getDetails: (d) => `Event ${(d.id as string) || ""} removed from calendar`.trim(),
  },
  email_sent: {
    icon: Mail,
    color: "text-green-500",
    borderColor: "border-l-green-500",
    getTitle: () => "Email Sent",
    getDetails: (d, a) => {
      const to = (a.to as string) || (d.to as string) || "";
      const subject = (a.subject as string) || "";
      const parts: string[] = [];
      if (to) parts.push(`To: ${Array.isArray(to) ? (to as string[]).join(", ") : to}`);
      if (subject) parts.push(`Subject: ${subject}`);
      return parts.join(" | ") || "Email delivered";
    },
  },
  page_created: {
    icon: FileText,
    color: "text-purple-500",
    borderColor: "border-l-purple-500",
    getTitle: (d) => {
      const page = d.page as Record<string, unknown> | undefined;
      return (page?.title as string) || "New Page";
    },
    getDetails: () => "Page created",
    getLink: (d) => {
      const page = d.page as Record<string, unknown> | undefined;
      const url = page?.view_url as string;
      return url ? { url, label: "View Page" } : null;
    },
  },
  page_edited: {
    icon: FileText,
    color: "text-purple-500",
    borderColor: "border-l-purple-500",
    getTitle: () => "Page Updated",
    getDetails: () => "Page content edited",
    getLink: (d) =>
      d.view_url ? { url: d.view_url as string, label: "View Page" } : null,
  },
  workflow_created: {
    icon: GitBranch,
    color: "text-orange-500",
    borderColor: "border-l-orange-500",
    getTitle: (d) => {
      const wf = d.workflow as Record<string, unknown> | undefined;
      return (wf?.name as string) || (d.name as string) || "Workflow";
    },
    getDetails: () => "Workflow created",
    getLink: (d) => {
      const wf = d.workflow as Record<string, unknown> | undefined;
      const url = (d.url as string) || (wf?.url as string);
      return url ? { url, label: "View Workflow" } : null;
    },
  },
  workflow_updated: {
    icon: GitBranch,
    color: "text-orange-500",
    borderColor: "border-l-orange-500",
    getTitle: (d) => (d.name as string) || "Workflow",
    getDetails: () => "Workflow updated",
    getLink: (d) =>
      d.url ? { url: d.url as string, label: "View Workflow" } : null,
  },
  workflow_run: {
    icon: Play,
    color: "text-orange-500",
    borderColor: "border-l-orange-500",
    getTitle: () => "Workflow Executed",
    getDetails: (d) => `Status: ${(d.status as string) || "completed"}`,
  },
  cron_created: {
    icon: Clock,
    color: "text-amber-500",
    borderColor: "border-l-amber-500",
    getTitle: (d) => (d.name as string) || "Cron Job",
    getDetails: (d) => (d.cronExpression as string) || "Scheduled",
  },
  todo_created: {
    icon: CheckSquare,
    color: "text-emerald-500",
    borderColor: "border-l-emerald-500",
    getTitle: (d) => (d.title as string) || "Todo",
    getDetails: (d) => {
      const parts: string[] = [];
      if (d.priority) parts.push(`Priority: ${d.priority}`);
      if (d.dueDate) parts.push(`Due: ${d.dueDate}`);
      return parts.join(" | ") || "Todo created";
    },
  },
  note_created: {
    icon: StickyNote,
    color: "text-sky-500",
    borderColor: "border-l-sky-500",
    getTitle: (d) => (d.title as string) || "Note",
    getDetails: (d) => {
      const content = (d.content as string) || "";
      return content.length > 80 ? content.slice(0, 80) + "..." : content || "Note created";
    },
  },
  page_referenced: {
    icon: FileText,
    color: "text-purple-500",
    borderColor: "border-l-purple-500",
    getTitle: (d) => (d.title as string) || "Page",
    getDetails: () => "Referenced page",
    getLink: (d) =>
      d.view_url ? { url: d.view_url as string, label: "View Page" } : null,
  },
  message_sent: {
    icon: MessageCircle,
    color: "text-cyan-500",
    borderColor: "border-l-cyan-500",
    getTitle: () => "Message Sent",
    getDetails: (d) => {
      const count = d.messagesSent as number;
      return count ? `${count} message${count > 1 ? "s" : ""} delivered` : "Message delivered";
    },
  },
};

export function ArtifactCard({ artifact }: { artifact: Artifact }) {
  const config = CARD_CONFIGS[artifact.type];
  const router = useRouter();
  if (!config) return null;

  const Icon = config.icon;
  const title = config.getTitle(artifact.data, artifact.args);
  const details = config.getDetails(artifact.data, artifact.args);
  const link = config.getLink?.(artifact.data, artifact.args);

  const isInternal = link?.url.startsWith("/");

  const handleLinkClick = (e: React.MouseEvent) => {
    if (!link) return;
    if (isInternal) {
      e.preventDefault();
      router.push(link.url);
    }
  };

  return (
    <div
      className={`flex items-center gap-3 rounded-lg border border-border/60 border-l-4 ${config.borderColor} bg-muted/30 px-3 py-2.5`}
    >
      <Icon className={`size-4 ${config.color} shrink-0`} />
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium truncate">{title}</p>
        {details && (
          <p className="text-xs text-muted-foreground truncate">{details}</p>
        )}
      </div>
      {link && (
        <a
          href={link.url}
          target={isInternal ? undefined : "_blank"}
          rel={isInternal ? undefined : "noopener noreferrer"}
          onClick={handleLinkClick}
          className="inline-flex items-center gap-1 text-xs text-primary hover:underline shrink-0"
        >
          {link.label}
          {isInternal ? (
            <ArrowRight className="size-3" />
          ) : (
            <ExternalLink className="size-3" />
          )}
        </a>
      )}
    </div>
  );
}
