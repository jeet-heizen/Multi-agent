"use client";

import Link from "next/link";
import * as React from "react";

import { useSearchParams } from "next/navigation";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

function GoogleCallbackContent(): React.JSX.Element {
  const params = useSearchParams();
  const success = params.get("success") === "true";
  const errorMsg = params.get("error");

  return (
    <Card className="w-full max-w-sm">
      <CardHeader>
        <CardTitle>{success ? "Google Account Connected" : "Connection Failed"}</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {success ? (
          <p className="text-sm text-muted-foreground">
            Your Google account has been connected successfully. You can now use Gmail and Google
            Calendar tools in your agents.
          </p>
        ) : (
          <p className="text-sm text-destructive">
            {errorMsg
              ? `Connection failed: ${errorMsg}`
              : "Something went wrong while connecting your Google account. Please try again."}
          </p>
        )}
        <Button asChild>
          <Link href="/settings">Back to Settings</Link>
        </Button>
      </CardContent>
    </Card>
  );
}

export default function GoogleCallbackPage(): React.JSX.Element {
  return (
    <div className="flex min-h-screen items-center justify-center p-4">
      <React.Suspense fallback={<div className="text-sm text-muted-foreground">Loading…</div>}>
        <GoogleCallbackContent />
      </React.Suspense>
    </div>
  );
}
