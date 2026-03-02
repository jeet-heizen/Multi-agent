"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/features/auth/hooks/auth-context";
import { AppSidebar } from "@/components/app-sidebar";

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const { state } = useAuth();

  React.useEffect(() => {
    if (state.status === "unauthenticated") router.replace("/login");
  }, [router, state.status]);

  if (state.status !== "authenticated") {
    return null;
  }

  return (
    <div className="flex h-screen overflow-hidden">
      <AppSidebar />
      {/* Let each app page manage its own internal scroll areas.
          The main area itself is fixed-height so, for example, the chat
          header and input stay static while only the message list scrolls. */}
      <main className="flex flex-1 flex-col overflow-hidden">
        {children}
      </main>
    </div>
  );
}
