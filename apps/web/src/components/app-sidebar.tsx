"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  MessageSquare,
  Bot,
  GitBranch,
  Library,
  Zap,
  LayoutDashboard,
  ListTodo,
  Bell,
  Sun,
  Moon,
  Settings,
  Shield,
  PieChart,
  PanelLeftClose,
  PanelLeft,
  Sparkles,
} from "lucide-react";
import { useAuth } from "@/features/auth/hooks/auth-context";
import { useTheme } from "@/components/theme-provider";
import { getUnreadCount } from "@/features/notifications/api/notifications-api";

interface NavItem {
  href: string;
  icon: React.ComponentType<{ className?: string }>;
  label: string;
}

interface NavSection {
  title: string;
  items: NavItem[];
}

const navSections: NavSection[] = [
  {
    title: "Workspace",
    items: [
      { href: "/chat", icon: MessageSquare, label: "Chat" },
      { href: "/team", icon: Bot, label: "Team" },
      { href: "/pages", icon: LayoutDashboard, label: "Hub" },
    ],
  },
  {
    title: "Automate",
    items: [
      { href: "/workflows", icon: GitBranch, label: "Workflows" },
      { href: "/cron", icon: ListTodo, label: "Tasks" },
      { href: "/library", icon: Library, label: "Library" },
      { href: "/usage", icon: PieChart, label: "Usage" },
    ],
  },
  {
    title: "System",
    items: [
      { href: "/notifications", icon: Bell, label: "Notifications" },
      { href: "/admin", icon: Shield, label: "Admin" },
    ],
  },
];

const STORAGE_KEY = "sidebar-collapsed";

export function AppSidebar({ 
  mobileMode = false,
  onClose
}: { 
  mobileMode?: boolean;
  onClose?: () => void;
}) {
  const pathname = usePathname();
  const { state } = useAuth();
  const { theme, setTheme } = useTheme();
  const [unreadCount, setUnreadCount] = React.useState(0);

  const [collapsed, setCollapsed] = React.useState(() => {
    if (typeof window === "undefined") return false;
    return localStorage.getItem(STORAGE_KEY) === "true";
  });
  const [hovered, setHovered] = React.useState(false);
  const hoverTimeoutRef = React.useRef<ReturnType<typeof setTimeout> | null>(null);

  // "panelExpanded" drives what the visible panel shows
  // In mobile mode, we always show the expanded panel
  // On desktop, when collapsed + hovered, the panel is expanded but overlaid (absolute)
  const panelExpanded = mobileMode || !collapsed || hovered;

  const toggleCollapsed = React.useCallback(() => {
    // In mobile mode, we don't collapse the sidebar but close the sheet instead
    if (mobileMode) {
      onClose?.();
      return;
    }
    
    setCollapsed((prev) => {
      const next = !prev;
      localStorage.setItem(STORAGE_KEY, String(next));
      return next;
    });
    setHovered(false);
  }, [mobileMode, onClose]);

  const handleMouseEnter = React.useCallback(() => {
    // Disable hover behavior in mobile mode
    if (mobileMode) return;
    if (!collapsed) return;
    if (hoverTimeoutRef.current) clearTimeout(hoverTimeoutRef.current);
    hoverTimeoutRef.current = setTimeout(() => setHovered(true), 120);
  }, [collapsed, mobileMode]);

  const handleMouseLeave = React.useCallback(() => {
    // Disable hover behavior in mobile mode
    if (mobileMode) return;
    if (hoverTimeoutRef.current) clearTimeout(hoverTimeoutRef.current);
    setHovered(false);
  }, [mobileMode]);

  React.useEffect(() => {
    return () => {
      if (hoverTimeoutRef.current) clearTimeout(hoverTimeoutRef.current);
    };
  }, []);

  const userInitial = React.useMemo(() => {
    if (state.status !== "authenticated") return "?";
    const name = state.user.displayName || state.user.email;
    return (name?.[0] ?? "U").toUpperCase();
  }, [state]);

  const userName = React.useMemo(() => {
    if (state.status !== "authenticated") return "User";
    return state.user.displayName || state.user.email?.split("@")[0] || "User";
  }, [state]);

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

  const planCredits: Record<string, number> = { free: 10.0, plus: 50.0, pro: 100.0 };
  const balance = state.status === "authenticated" ? state.user.balance : null;
  const plan = state.status === "authenticated" ? state.user.plan : null;
  const maxCredits = plan ? (planCredits[plan] ?? 10.0) : 10.0;
  const creditPct = balance !== null ? Math.max(0, Math.min(100, (balance / maxCredits) * 100)) : 0;

  const isActive = (href: string) =>
    pathname === href || pathname.startsWith(href + "/");

  return (
    /*
     * Outer shell — always holds space in the flex layout at the true
     * collapsed/expanded width.  The inner panel can expand beyond this
     * as an overlay when collapsed + hovered.
     * In mobile mode, we don't need the outer shell sizing since it's in a sheet.
     */
    <aside
      onMouseEnter={handleMouseEnter}
      onMouseLeave={handleMouseLeave}
      className={[
        "relative h-screen shrink-0 transition-[width] duration-200 ease-in-out",
        mobileMode ? "w-full" : (collapsed ? "w-15" : "w-64"),
      ].join(" ")}
    >
      {/*
       * Inner panel — when collapsed + hovered it becomes absolute so it
       * overlays the main content without pushing it.
       */}
      <div
        className={[
          "flex h-full flex-col border-r border-sidebar-border bg-sidebar overflow-hidden",
          "transition-[width] duration-200 ease-in-out",
          mobileMode 
            ? "w-full" 
            : (collapsed && hovered
                ? "absolute left-0 top-0 z-50 w-64 shadow-2xl"
                : "w-full"),
        ].join(" ")}
      >
        {/* ── Header ────────────────────────────────────────────────── */}
        <div className="px-3 pt-4 pb-3">
          {/* Avatar row — always same height */}
          <div className="flex items-center gap-2.5 min-w-0 rounded-xl p-1.5 transition-colors hover:bg-sidebar-accent/40">
            <div className="relative flex size-9 shrink-0 items-center justify-center rounded-xl bg-linear-to-br from-primary to-primary/70 text-primary-foreground text-sm font-bold shadow-sm ring-1 ring-inset ring-white/10">
              {userInitial}
              <span className="absolute -bottom-0.5 -right-0.5 size-2.5 rounded-full border-2 border-sidebar bg-[var(--status-active)]" />
            </div>
            {/* Name + BETA + toggle — invisible (not removed) when collapsed */}
            <div className={["flex min-w-0 flex-1 flex-col transition-opacity duration-150", panelExpanded ? "opacity-100" : "opacity-0"].join(" ")}>
              <span className="truncate text-sm font-semibold leading-tight text-sidebar-foreground capitalize">
                {userName}
              </span>
              <span className="flex items-center gap-1 text-[11px] leading-tight text-sidebar-foreground/50">
                <Sparkles className="size-3" />
                {(plan ?? "free")} plan
              </span>
            </div>
            <span className={["shrink-0 rounded-md bg-primary/10 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-primary transition-opacity duration-150", panelExpanded ? "opacity-100" : "opacity-0"].join(" ")}>
              Beta
            </span>
            <button
              onClick={toggleCollapsed}
              className="shrink-0 flex size-7 items-center justify-center rounded-md text-sidebar-foreground/50 transition-colors hover:bg-sidebar-accent hover:text-sidebar-foreground"
              title={mobileMode ? "Close sidebar" : (collapsed ? "Expand sidebar" : "Collapse sidebar")}
            >
              {mobileMode ? (
                <PanelLeftClose className="size-3.75" />
              ) : collapsed && !hovered ? (
                <PanelLeft className="size-3.75" />
              ) : (
                <PanelLeftClose className="size-3.75" />
              )}
            </button>
          </div>
        </div>

        {/* subtle divider under header */}
        <div className="mx-3 mb-1 h-px bg-linear-to-r from-transparent via-sidebar-border to-transparent" />

        {/* ── Main nav ──────────────────────────────────────────────── */}
        <nav className="flex-1 overflow-x-hidden overflow-y-auto px-2 py-1">
          {navSections.map((section, sectionIdx) => (
            <div key={section.title} className={sectionIdx > 0 ? "mt-4" : "mt-1"}>
              {/* Section label (expanded) or slim divider (collapsed) */}
              {panelExpanded ? (
                <div className="px-3 pb-1.5 pt-0.5">
                  <span className="text-[10px] font-semibold uppercase tracking-[0.09em] text-sidebar-foreground/40">
                    {section.title}
                  </span>
                </div>
              ) : (
                sectionIdx > 0 && <div className="mx-auto mb-2 h-px w-6 bg-sidebar-border" />
              )}

              <div className="flex flex-col gap-0.5">
                {section.items.map((item) => {
                  const active = isActive(item.href);
                  const isNotif = item.href === "/notifications";
                  const badgeCount = isNotif && unreadCount > 0 ? unreadCount : null;

                  return (
                    <div key={item.href} className="relative group/item">
                      <Link
                        href={item.href}
                        onClick={() => mobileMode && onClose?.()}
                        className={[
                          "relative flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
                          active
                            ? "bg-primary/10 text-sidebar-foreground"
                            : "text-sidebar-foreground/70 hover:bg-sidebar-accent/60 hover:text-sidebar-foreground",
                        ].join(" ")}
                      >
                        {/* active accent bar */}
                        {active && (
                          <span className="absolute left-0 top-1/2 h-5 w-1 -translate-y-1/2 rounded-r-full bg-primary" />
                        )}
                        <item.icon
                          className={[
                            "size-4.5 shrink-0 transition-colors",
                            active ? "text-primary" : "text-sidebar-foreground/60 group-hover/item:text-sidebar-foreground",
                          ].join(" ")}
                        />
                        <span className={["flex-1 truncate transition-opacity duration-150", panelExpanded ? "opacity-100" : "opacity-0 w-0 overflow-hidden"].join(" ")}>
                          {item.label}
                        </span>
                        {panelExpanded && badgeCount !== null && (
                          <span className="flex h-5 min-w-5 items-center justify-center rounded-full bg-primary px-1.5 text-[11px] font-semibold text-primary-foreground">
                            {badgeCount}
                          </span>
                        )}
                        {!panelExpanded && badgeCount !== null && (
                          <span className="absolute top-0.5 right-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-primary text-[9px] font-bold text-primary-foreground">
                            {badgeCount}
                          </span>
                        )}
                      </Link>

                      {/* Tooltip shown only when truly collapsed (not hover-expanded) and not in mobile mode */}
                      {!mobileMode && collapsed && !hovered && (
                        <div className="pointer-events-none absolute left-full top-1/2 z-50 ml-2 -translate-y-1/2 rounded-md bg-popover px-2.5 py-1.5 text-xs font-medium text-popover-foreground shadow-md border border-border opacity-0 group-hover/item:opacity-100 transition-opacity whitespace-nowrap">
                          {item.label}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          ))}
        </nav>

        {/* ── Bottom section ────────────────────────────────────────── */}
        <div className="border-t border-sidebar-border px-3 pt-3 pb-4">
          {/* USD Balance — invisible (not removed) when collapsed so height stays constant */}
          {balance !== null && (
            <Link
              href="/settings"
              className={[
                "mb-3 block rounded-xl border border-sidebar-border/70 bg-sidebar-accent/25 px-3 py-2.5 transition-[opacity,colors] duration-150 hover:border-sidebar-border hover:bg-sidebar-accent/50",
                panelExpanded ? "opacity-100 pointer-events-auto" : "opacity-0 pointer-events-none",
              ].join(" ")}
            >
              <div className="flex items-center justify-between text-xs text-sidebar-foreground/70">
                <span className="flex items-center gap-1.5 font-medium">
                  <span className="flex size-5 items-center justify-center rounded-md bg-primary/15 text-primary">
                    <Zap className="size-3" />
                  </span>
                  USD Balance
                </span>
                <span className="font-semibold text-sidebar-foreground">
                  ${balance.toFixed(2)}
                </span>
              </div>
              <div className="mt-2 h-1.5 w-full rounded-full bg-sidebar-border/60 overflow-hidden">
                <div
                  className="h-full rounded-full bg-linear-to-r from-primary/80 to-primary transition-all"
                  style={{ width: `${creditPct}%` }}
                />
              </div>
              <div className="mt-1.5 flex items-center justify-between text-[11px] text-sidebar-foreground/50">
                <span className="capitalize">{plan ?? "free"} plan</span>
                <span>${(maxCredits - (balance ?? 0)).toFixed(2)} of ${maxCredits.toFixed(2)} used</span>
              </div>
            </Link>
          )}

          {/* Theme & Settings row — always same layout */}
          <div className="flex items-center gap-1">
            <button
              onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
              className="flex size-9 items-center justify-center rounded-lg text-sidebar-foreground/60 transition-colors hover:bg-sidebar-accent hover:text-sidebar-foreground"
              title="Toggle theme"
            >
              {theme === "dark" ? <Sun className="size-4.5" /> : <Moon className="size-4.5" />}
            </button>
            <Link
              href="/settings"
              className="flex size-9 items-center justify-center rounded-lg text-sidebar-foreground/60 transition-colors hover:bg-sidebar-accent hover:text-sidebar-foreground"
              title="Settings"
            >
              <Settings className="size-4.5" />
            </Link>
          </div>
        </div>
      </div>
    </aside>
  );
}
