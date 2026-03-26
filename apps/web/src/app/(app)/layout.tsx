"use client";

import * as React from "react";
import { useRouter, usePathname } from "next/navigation";
import { useAuth } from "@/features/auth/hooks/auth-context";
import { AppSidebar } from "@/components/app-sidebar";
import { MobileNav } from "@/components/mobile-nav";

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const { state } = useAuth();

  React.useEffect(() => {
    if (state.status === "unauthenticated") router.replace("/login");
    if (state.status === "authenticated" && !state.user.onboardingCompleted) {
      // Allow /settings during onboarding (for Google account connection)
      if (pathname !== "/settings") {
        router.replace("/onboarding");
      }
    }
  }, [router, state, pathname]);

  if (state.status !== "authenticated") {
    return null;
  }

  return (
    <div className="relative flex h-screen overflow-hidden">
      {/* Mobile navigation */}
      <div className="md:hidden absolute top-4 left-4 z-50 mobile-safe-area">
        <MobileNav />
      </div>

      {/* Desktop sidebar */}
      <div className="hidden md:block">
        <AppSidebar />
      </div>

      <main className="flex flex-1 flex-col overflow-hidden pt-16 md:pt-0">
        {children}
      </main>
    </div>
  );
}
