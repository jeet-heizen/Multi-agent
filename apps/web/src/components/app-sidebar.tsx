"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  MessageSquare,
  Bot,
  GitBranch,
  Hammer,
  Library,
  Zap,
  LayoutDashboard,
  ListTodo,
  Bell,
  Plus,
  Sun,
  Moon,
  Settings,
  Shield,
} from "lucide-react";
import { useAuth } from "@/features/auth/hooks/auth-context";
import { useTheme } from "@/components/theme-provider";
import { listAgents } from "@/features/agents/api/agents-api";
import type { AgentPublic } from "@/features/agents/types/agents-types";
import { getUnreadCount } from "@/features/notifications/api/notifications-api";

interface NavItem {
  href: string;
  icon: React.ComponentType<{ className?: string }>;
  label: string;
}

const navItems: NavItem[] = [
  { href: "/chat", icon: MessageSquare, label: "Chat" },
  { href: "/agents", icon: Bot, label: "Team" },
  { href: "/pages", icon: LayoutDashboard, label: "Hub" },
  { href: "/cron", icon: ListTodo, label: "Tasks" },
  { href: "/workflows", icon: GitBranch, label: "Workflows" },
  { href: "/tools/builder", icon: Hammer, label: "Tools" },
  { href: "/library", icon: Library, label: "Library" },
  { href: "/notifications", icon: Bell, label: "Notifications" },
  { href: "/admin", icon: Shield, label: "Admin" },
];

export function AppSidebar() {
  const pathname = usePathname();
  const { state } = useAuth();
  const { theme, setTheme } = useTheme();
  const [agents, setAgents] = React.useState<AgentPublic[]>([]);
  const [unreadCount, setUnreadCount] = React.useState(0);

  const userInitial = React.useMemo(() => {
    if (state.status !== "authenticated") return "?";
    return (state.user.email?.[0] ?? "U").toUpperCase();
  }, [state]);

  const userName = React.useMemo(() => {
    if (state.status !== "authenticated") return "User";
    return state.user.email?.split("@")[0] ?? "User";
  }, [state]);

  // Fetch agents for Team sub-items
  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    listAgents()
      .then(setAgents)
      .catch(() => {});
  }, [state.status]);

  // Poll unread notification count every 30s
  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    const fetchCount = () =>
      getUnreadCount()
        .then((r) => setUnreadCount(r.unread))
        .catch(() => {});
    fetchCount();
    const interval = setInterval(fetchCount, 30_000);
    return () => clearInterval(interval);
  }, [state.status]);

  const planCredits: Record<string, number> = { free: 100, plus: 1000, pro: 5000 };
  const credits = state.status === "authenticated" ? state.user.credits : null;
  const plan = state.status === "authenticated" ? state.user.plan : null;
  const maxCredits = plan ? (planCredits[plan] ?? 100) : 100;
  const creditPct = credits !== null ? Math.max(0, Math.min(100, (credits / maxCredits) * 100)) : 0;
  const planPrice: Record<string, string> = { free: "$0/mo", plus: "$10/mo", pro: "$30/mo" };

  const isActive = (href: string) =>
    pathname === href || pathname.startsWith(href + "/");

  // Hub is expanded when we're on /agents
  const hubExpanded = isActive("/agents");

  return (
    <aside className="flex h-screen w-64 flex-col border-r border-sidebar-border bg-sidebar">
      {/* User / Workspace header */}
      <div className="px-4 pt-5 pb-4">
        <div className="flex items-center gap-3">
          <div className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground text-sm font-bold">
            {userInitial}
          </div>
          <div className="flex flex-1 items-center justify-between min-w-0">
            <span className="truncate text-sm font-semibold text-sidebar-foreground capitalize">
              {userName}
            </span>
            <span className="ml-1 rounded bg-sidebar-accent px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wider text-sidebar-foreground/60">
              Beta
            </span>
          </div>
        </div>

        {/* Workspace selector */}
        <button className="mt-3 flex w-full items-center gap-2 rounded-lg border border-sidebar-border bg-sidebar-accent/40 px-3 py-2 text-sm text-sidebar-foreground transition-colors hover:bg-sidebar-accent/70">
          <LayoutDashboard className="size-4 text-sidebar-foreground/60" />
          <span className="flex-1 truncate text-left font-medium">Workspace</span>
        </button>
      </div>

      {/* Main nav */}
      <nav className="flex-1 overflow-y-auto px-3">
        <div className="flex flex-col gap-0.5">
          {navItems.map((item) => {
            const active = isActive(item.href);
            const isTeam = item.href === "/agents";
            const isNotif = item.href === "/notifications";
            const badgeCount = isTeam && agents.length > 0
              ? agents.length
              : isNotif && unreadCount > 0
                ? unreadCount
                : null;

            return (
              <div key={item.href}>
                <Link
                  href={item.href}
                  className={[
                    "group flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
                    active
                      ? "bg-sidebar-accent text-sidebar-foreground"
                      : "text-sidebar-foreground/70 hover:bg-sidebar-accent/50 hover:text-sidebar-foreground",
                  ].join(" ")}
                >
                  <item.icon className="size-[18px] shrink-0" />
                  <span className="flex-1 truncate">{item.label}</span>
                  {badgeCount !== null && (
                    <span className="flex h-5 min-w-5 items-center justify-center rounded-full bg-sidebar-foreground/10 px-1.5 text-[11px] font-semibold">
                      {badgeCount}
                    </span>
                  )}
                </Link>

                {/* Hub agent sub-items */}
                {isTeam && hubExpanded && agents.length > 0 && (
                  <div className="ml-5 mt-0.5 flex flex-col gap-0.5 border-l border-sidebar-border pl-3">
                    {agents.map((agent) => (
                      <Link
                        key={agent.id}
                        href={`/agents?id=${agent.id}`}
                        className="flex items-center gap-2 rounded-md px-2 py-1.5 text-sm text-sidebar-foreground/60 transition-colors hover:text-sidebar-foreground"
                      >
                        <Bot className="size-4 shrink-0" />
                        <span className="truncate">{agent.name}</span>
                      </Link>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </div>

        {/* New Project */}
        <div className="mt-4 px-1">
          <Link
            href="/pages"
            className="flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium text-sidebar-foreground/60 transition-colors hover:bg-sidebar-accent/50 hover:text-sidebar-foreground"
          >
            <Plus className="size-[18px]" />
            <span>New Project</span>
          </Link>
        </div>
      </nav>

      {/* Bottom section */}
      <div className="border-t border-sidebar-border px-3 pt-3 pb-4">
        {/* Credits */}
        {credits !== null && (
          <Link
            href="/settings"
            className="mb-3 block rounded-lg px-3 py-2 transition-colors hover:bg-sidebar-accent/50"
          >
            <div className="flex items-center justify-between text-xs text-sidebar-foreground/60">
              <span className="flex items-center gap-1.5">
                <Zap className="size-3.5" />
                Credits Used
              </span>
              <span className="font-medium text-sidebar-foreground/80">
                {credits.toLocaleString()}/{maxCredits.toLocaleString()}
              </span>
            </div>
            <div className="mt-1.5 h-1.5 w-full rounded-full bg-sidebar-accent overflow-hidden">
              <div
                className="h-full rounded-full bg-primary transition-all"
                style={{ width: `${creditPct}%` }}
              />
            </div>
            <div className="mt-1 flex items-center justify-between text-[11px] text-sidebar-foreground/50">
              <span className="capitalize">{planPrice[plan ?? "free"] ?? "$0/mo"} plan</span>
              <span>{(maxCredits - (credits ?? 0)).toLocaleString()} remaining</span>
            </div>
          </Link>
        )}

        {/* Theme & Settings row */}
        <div className="flex items-center gap-1 px-1">
          <button
            onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
            className="flex size-9 items-center justify-center rounded-lg text-sidebar-foreground/60 transition-colors hover:bg-sidebar-accent/50 hover:text-sidebar-foreground"
            title="Toggle theme"
          >
            {theme === "dark" ? <Sun className="size-[18px]" /> : <Moon className="size-[18px]" />}
          </button>
          <Link
            href="/settings"
            className="flex size-9 items-center justify-center rounded-lg text-sidebar-foreground/60 transition-colors hover:bg-sidebar-accent/50 hover:text-sidebar-foreground"
            title="Settings"
          >
            <Settings className="size-[18px]" />
          </Link>
        </div>
      </div>
    </aside>
  );
}
