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
  FolderOpen,
  Phone,
} from "lucide-react";
import { useAuth } from "@/features/auth/hooks/auth-context";
import { useTheme } from "@/components/theme-provider";
import { getUnreadCount } from "@/features/notifications/api/notifications-api";

interface NavItem {
  href: string;
  icon: React.ComponentType<{ className?: string }>;
  label: string;
}

const navItems: NavItem[] = [
  { href: "/chat", icon: MessageSquare, label: "Chat" },
  { href: "/team", icon: Bot, label: "Team" },
  { href: "/pages", icon: LayoutDashboard, label: "Hub" },
  { href: "/usage", icon: PieChart, label: "Usage" },
  { href: "/cron", icon: ListTodo, label: "Tasks" },
  { href: "/workflows", icon: GitBranch, label: "Workflows" },
  { href: "/phone", icon: Phone, label: "Phone" },
  { href: "/workspace", icon: FolderOpen, label: "Files & DB" },
  { href: "/library", icon: Library, label: "Library" },
  { href: "/notifications", icon: Bell, label: "Notifications" },
  { href: "/admin", icon: Shield, label: "Admin" },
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
  const planPrice: Record<string, string> = { free: "$0/mo", plus: "$10/mo", pro: "$30/mo" };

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
        mobileMode ? "w-full" : (collapsed ? "w-[60px]" : "w-64"),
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
        <div className="px-3 pt-5 pb-4">
          {/* Avatar row — always same height */}
          <div className="flex items-center gap-2 min-w-0">
            <div className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground text-sm font-bold">
              {userInitial}
            </div>
            {/* Name + BETA + toggle — invisible (not removed) when collapsed */}
            <span className={["flex-1 truncate text-sm font-semibold text-sidebar-foreground capitalize transition-opacity duration-150", panelExpanded ? "opacity-100" : "opacity-0"].join(" ")}>
              {userName}
            </span>
            <span className={["shrink-0 rounded bg-sidebar-accent px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wider text-sidebar-foreground/60 transition-opacity duration-150", panelExpanded ? "opacity-100" : "opacity-0"].join(" ")}>
              Beta
            </span>
            <button
              onClick={toggleCollapsed}
              className="shrink-0 flex size-7 items-center justify-center rounded-md text-sidebar-foreground/50 transition-colors hover:bg-sidebar-accent/60 hover:text-sidebar-foreground"
              title={mobileMode ? "Close sidebar" : (collapsed ? "Expand sidebar" : "Collapse sidebar")}
            >
              {mobileMode ? (
                <PanelLeftClose className="size-[15px]" />
              ) : collapsed && !hovered ? (
                <PanelLeft className="size-[15px]" />
              ) : (
                <PanelLeftClose className="size-[15px]" />
              )}
            </button>
          </div>

          {/* Workspace selector — invisible (not removed) when collapsed */}
          <button
            className={[
              "mt-3 flex w-full items-center gap-2 rounded-lg border border-sidebar-border bg-sidebar-accent/40 px-3 py-2 text-sm text-sidebar-foreground transition-[opacity,colors] duration-150 hover:bg-sidebar-accent/70",
              panelExpanded ? "opacity-100 pointer-events-auto" : "opacity-0 pointer-events-none",
            ].join(" ")}
          >
            <LayoutDashboard className="size-4 text-sidebar-foreground/60" />
            <span className="flex-1 truncate text-left font-medium">Files & DB</span>
          </button>
        </div>

        {/* ── Main nav ──────────────────────────────────────────────── */}
        <nav className="flex-1 overflow-x-hidden px-2">
          <div className="flex flex-col gap-0.5">
            {navItems.map((item) => {
              const active = isActive(item.href);
              const isNotif = item.href === "/notifications";
              const badgeCount = isNotif && unreadCount > 0 ? unreadCount : null;

              return (
                <div key={item.href} className="relative group/item">
                  <Link
                    href={item.href}
                    onClick={() => mobileMode && onClose?.()}
                    className={[
                      "flex items-center gap-3 px-3 py-2 rounded-lg text-sm font-medium transition-colors",
                      active
                        ? "bg-sidebar-accent text-sidebar-foreground"
                        : "text-sidebar-foreground/70 hover:bg-sidebar-accent/50 hover:text-sidebar-foreground",
                    ].join(" ")}
                  >
                    <item.icon className="size-[18px] shrink-0" />
                    <span className={["flex-1 truncate transition-opacity duration-150", panelExpanded ? "opacity-100" : "opacity-0 w-0 overflow-hidden"].join(" ")}>
                      {item.label}
                    </span>
                    {panelExpanded && badgeCount !== null && (
                      <span className="flex h-5 min-w-5 items-center justify-center rounded-full bg-sidebar-foreground/10 px-1.5 text-[11px] font-semibold">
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
        </nav>

        {/* ── Bottom section ────────────────────────────────────────── */}
        <div className="border-t border-sidebar-border px-3 pt-3 pb-4">
          {/* USD Balance — invisible (not removed) when collapsed so height stays constant */}
          {balance !== null && (
            <Link
              href="/settings"
              className={[
                "mb-3 block rounded-lg px-3 py-2 transition-[opacity,colors] duration-150 hover:bg-sidebar-accent/50",
                panelExpanded ? "opacity-100 pointer-events-auto" : "opacity-0 pointer-events-none",
              ].join(" ")}
            >
              <div className="flex items-center justify-between text-xs text-sidebar-foreground/60">
                <span className="flex items-center gap-1.5">
                  <Zap className="size-3.5" />
                  USD Balance
                </span>
                <span className="font-medium text-sidebar-foreground/80">
                  ${balance.toFixed(2)} / ${maxCredits.toFixed(2)}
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
                <span>${(maxCredits - (balance ?? 0)).toFixed(2)} remaining</span>
              </div>
            </Link>
          )}

          {/* Theme & Settings row — always same layout */}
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
      </div>
    </aside>
  );
}
