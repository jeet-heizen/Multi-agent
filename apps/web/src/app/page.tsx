"use client";

import * as React from "react";
import { useRouter } from "next/navigation";

import { useAuth } from "@/features/auth/hooks/auth-context";

export default function Home(): React.JSX.Element | null {
  const router = useRouter();
  const { state } = useAuth();

  React.useEffect(() => {
    if (state.status === "loading") return;
    router.replace(state.status === "authenticated" ? "/chat" : "/login");
  }, [router, state.status]);

  return null;
}
