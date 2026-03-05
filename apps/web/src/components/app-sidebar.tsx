"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  MessageSquare,
  Bot,
  GitBranch,
  Wrench,
  Settings,
  Shield,
  Library,
  LogOut,
  Hammer,
  Clock,
  Zap,
  LayoutDashboard,
} from "lucide-react";
import { useAuth } from "@/features/auth/hooks/auth-context";
import { ThemeToggle } from "@/components/theme-provider";

const navItems = [
  { href: "/chat", icon: MessageSquare, label: "Chat" },
  { href: "/agents", icon: Bot, label: "Agents" },
  { href: "/workflows", icon: GitBranch, label: "Workflows" },
  { href: "/pages", icon: LayoutDashboard, label: "Pages" },
  { href: "/skills", icon: Wrench, label: "Skills" },
  { href: "/tools/builder", icon: Hammer, label: "Tools" },
  { href: "/library", icon: Library, label: "Library" },
  { href: "/cron", icon: Clock, label: "Cron" },
  { href: "/settings", icon: Settings, label: "Settings" },
  { href: "/admin", icon: Shield, label: "Admin" },
];

export function AppSidebar() {
  const pathname = usePathname();
  const router = useRouter();
  const { state, logout } = useAuth();

  const userInitial = React.useMemo(() => {
    if (state.status !== "authenticated") return "?";
    return (state.user.email?.[0] ?? "U").toUpperCase();
  }, [state]);

  const planCredits: Record<string, number> = { free: 100, plus: 1000, pro: 5000 };
  const credits = state.status === "authenticated" ? state.user.credits : null;
  const plan = state.status === "authenticated" ? state.user.plan : null;
  const maxCredits = plan ? (planCredits[plan] ?? 100) : 100;
  const creditPct = credits !== null ? Math.max(0, Math.min(100, (credits / maxCredits) * 100)) : 0;

  return (
    <aside className="flex h-screen w-16 flex-col items-center border-r border-sidebar-border bg-sidebar py-4">
      {/* Logo */}
      <Link
        href="/chat"
        className="mb-6 flex size-9 items-center justify-center rounded-lg bg-primary text-primary-foreground"
      >
        <Bot className="size-5" />
      </Link>

      {/* Nav */}
      <nav className="flex flex-1 flex-col items-center gap-1">
        {navItems.map((item) => {
          const isActive =
            pathname === item.href || pathname.startsWith(item.href + "/");
          return (
            <Link
              key={item.href}
              href={item.href}
              className={[
                "group relative flex size-10 items-center justify-center rounded-lg transition-colors",
                isActive
                  ? "bg-sidebar-accent text-sidebar-primary"
                  : "text-sidebar-foreground/60 hover:bg-sidebar-accent/50 hover:text-sidebar-foreground",
              ].join(" ")}
              title={item.label}
            >
              <item.icon className="size-5" />
              {/* Tooltip */}
              <span className="pointer-events-none absolute left-full ml-2 hidden rounded-md bg-popover px-2 py-1 text-xs text-popover-foreground shadow-md group-hover:block">
                {item.label}
              </span>
            </Link>
          );
        })}
      </nav>

      {/* Credits indicator */}
      {credits !== null && (
        <Link
          href="/settings"
          title={`${credits} / ${maxCredits} credits (${plan})`}
          className="group relative mb-2 flex flex-col items-center gap-0.5"
        >
          <div className="flex size-10 items-center justify-center rounded-lg text-sidebar-foreground/60 hover:bg-sidebar-accent/50 hover:text-sidebar-foreground transition-colors">
            <Zap className="size-4" />
          </div>
          <div className="h-1 w-8 rounded-full bg-sidebar-accent overflow-hidden">
            <div
              className="h-full rounded-full bg-primary transition-all"
              style={{ width: `${creditPct}%` }}
            />
          </div>
          <span className="pointer-events-none absolute left-full ml-2 hidden rounded-md bg-popover px-2 py-1.5 text-xs text-popover-foreground shadow-md group-hover:block whitespace-nowrap">
            <span className="font-semibold capitalize">{plan}</span> plan<br />
            {credits.toLocaleString()} / {maxCredits.toLocaleString()} credits
          </span>
        </Link>
      )}

      {/* Bottom actions */}
      <div className="flex flex-col items-center gap-2">
        <ThemeToggle className="size-10 rounded-lg text-sidebar-foreground/60 hover:bg-sidebar-accent/50 hover:text-sidebar-foreground" />

        <button
          onClick={() => void logout().then(() => router.replace("/login"))}
          className="flex size-10 items-center justify-center rounded-lg text-sidebar-foreground/60 transition-colors hover:bg-sidebar-accent/50 hover:text-sidebar-foreground"
          title="Logout"
        >
          <LogOut className="size-5" />
        </button>

        {/* User avatar */}
        <div className="flex size-9 items-center justify-center rounded-full bg-primary/20 text-xs font-semibold text-primary">
          {userInitial}
        </div>
      </div>
    </aside>
  );
}
