"use client";

import Link from "next/link";
import * as React from "react";
import { useParams } from "next/navigation";
import { Calendar, Clock } from "lucide-react";

import { getPublicProfile } from "@/features/calendar/api/calendar-api";
import type { PublicUserProfile } from "@/features/calendar/types/calendar-types";

export default function PublicProfilePage() {
  const params = useParams();
  const username = params.username as string;
  const [profile, setProfile] = React.useState<PublicUserProfile | null>(null);
  const [error, setError] = React.useState(false);

  React.useEffect(() => {
    getPublicProfile(username)
      .then(setProfile)
      .catch(() => setError(true));
  }, [username]);

  if (error) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <p className="text-muted-foreground">User not found</p>
      </div>
    );
  }

  if (!profile) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <p className="text-muted-foreground">Loading...</p>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-2xl px-4 py-12">
      <div className="text-center mb-8">
        {profile.avatarUrl && (
          <img
            src={profile.avatarUrl}
            alt={profile.displayName || username}
            className="mx-auto size-20 rounded-full object-cover"
          />
        )}
        <h1 className="mt-4 text-2xl font-bold">
          {profile.displayName || username}
        </h1>
        <p className="text-muted-foreground">
          Choose an event type to schedule a meeting
        </p>
      </div>

      <div className="space-y-3">
        {profile.eventTypes.map((et) => (
          <Link
            key={et.id}
            href={`/cal/${username}/${et.slug}`}
            className="flex items-center justify-between rounded-lg border border-border p-4 transition-all duration-200 ease-out hover:-translate-y-0.5 hover:shadow-md hover:border-primary/20 hover:bg-accent/50"
          >
            <div className="flex items-center gap-3">
              <div className="flex size-3 rounded-full bg-primary" />
              <div>
                <p className="font-medium">{et.title}</p>
                {et.description && (
                  <p className="text-sm text-muted-foreground">
                    {et.description}
                  </p>
                )}
              </div>
            </div>
            <div className="flex items-center gap-1 text-sm text-muted-foreground">
              <Clock className="size-4" />
              {et.durationMinutes} min
            </div>
          </Link>
        ))}
        {profile.eventTypes.length === 0 && (
          <p className="py-12 text-center text-muted-foreground">
            No event types available
          </p>
        )}
      </div>
    </div>
  );
}
