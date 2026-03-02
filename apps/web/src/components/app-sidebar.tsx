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
} from "lucide-react";
import { useAuth } from "@/features/auth/hooks/auth-context";
import { ThemeToggle } from "@/components/theme-provider";

const navItems = [
  { href: "/chat", icon: MessageSquare, label: "Chat" },
  { href: "/agents", icon: Bot, label: "Agents" },
  { href: "/workflows", icon: GitBranch, label: "Workflows" },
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
