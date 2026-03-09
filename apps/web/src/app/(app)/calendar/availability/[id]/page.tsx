"use client";

import Link from "next/link";
import * as React from "react";
import { useParams, useRouter } from "next/navigation";
import { ArrowLeft, Save } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ScrollArea } from "@/components/ui/scroll-area";
import { useAuth } from "@/features/auth/hooks/auth-context";
import {
  getAvailability,
  updateAvailability,
} from "@/features/calendar/api/calendar-api";
import type {
  AvailabilityPublic,
  AvailabilityRule,
} from "@/features/calendar/types/calendar-types";

const DAY_NAMES = [
  "Sunday",
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
];

const TIMEZONE_OPTIONS = [
  "America/New_York",
  "America/Chicago",
  "America/Denver",
  "America/Los_Angeles",
  "America/Sao_Paulo",
  "Europe/London",
  "Europe/Paris",
  "Europe/Berlin",
  "Asia/Dubai",
  "Asia/Kolkata",
  "Asia/Calcutta",
  "Asia/Shanghai",
  "Asia/Tokyo",
  "Australia/Sydney",
  "Pacific/Auckland",
];

interface DaySchedule {
  enabled: boolean;
  startTime: string;
  endTime: string;
}

export default function AvailabilityEditorPage() {
  const params = useParams();
  const router = useRouter();
  const { state } = useAuth();
  const id = params.id as string;

  const [avail, setAvail] = React.useState<AvailabilityPublic | null>(null);
  const [name, setName] = React.useState("");
  const [timezone, setTimezone] = React.useState("Asia/Calcutta");
  const [days, setDays] = React.useState<DaySchedule[]>(
    Array.from({ length: 7 }, () => ({
      enabled: false,
      startTime: "09:00",
      endTime: "17:00",
    })),
  );
  const [dirty, setDirty] = React.useState(false);
  const [saving, setSaving] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    getAvailability(id)
      .then((a) => {
        setAvail(a);
        setName(a.name);
        setTimezone(a.timezone);
        const newDays: DaySchedule[] = Array.from({ length: 7 }, () => ({
          enabled: false,
          startTime: "09:00",
          endTime: "17:00",
        }));
        for (const rule of a.rules) {
          newDays[rule.dayOfWeek] = {
            enabled: true,
            startTime: rule.startTime,
            endTime: rule.endTime,
          };
        }
        setDays(newDays);
      })
      .catch(console.error);
  }, [state.status, id]);

  function markDirty() {
    setDirty(true);
  }

  function updateDay(idx: number, key: keyof DaySchedule, value: unknown) {
    setDays((prev) =>
      prev.map((d, i) => (i === idx ? { ...d, [key]: value } : d)),
    );
    markDirty();
  }

  async function handleSave() {
    if (saving) return;
    setSaving(true);
    setError(null);
    try {
      const rules: AvailabilityRule[] = [];
      days.forEach((d, i) => {
        if (d.enabled) {
          rules.push({
            dayOfWeek: i,
            startTime: d.startTime,
            endTime: d.endTime,
          });
        }
      });
      const updated = await updateAvailability(id, {
        name,
        timezone,
        rules,
      });
      setAvail(updated);
      setDirty(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to save");
    } finally {
      setSaving(false);
    }
  }

  if (!avail) {
    return (
      <div className="flex h-full items-center justify-center">
        <p className="text-sm text-muted-foreground">Loading...</p>
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col">
      <header className="flex items-center justify-between border-b border-border px-6 py-3">
        <Link href="/calendar/availability">
          <Button variant="ghost" size="sm" className="gap-1">
            <ArrowLeft className="size-4" />
            {avail.name}
          </Button>
        </Link>
        <div className="flex items-center gap-2">
          {dirty && (
            <span className="text-xs text-orange-500">Unsaved changes</span>
          )}
          <Button
            size="sm"
            onClick={() => void handleSave()}
            disabled={saving || !dirty}
            className="gap-1"
          >
            <Save className="size-3.5" />
            {saving ? "Saving..." : "Save"}
          </Button>
        </div>
      </header>

      <ScrollArea className="flex-1 min-h-0">
        <div className="mx-auto max-w-2xl p-6 space-y-6">
          <div className="grid grid-cols-2 gap-4">
            <div>
              <Label>Schedule Name</Label>
              <Input
                value={name}
                onChange={(e) => {
                  setName(e.target.value);
                  markDirty();
                }}
                className="mt-1"
              />
            </div>
            <div>
              <Label>Timezone</Label>
              <select
                value={timezone}
                onChange={(e) => {
                  setTimezone(e.target.value);
                  markDirty();
                }}
                className="mt-1 h-9 w-full rounded-md border border-input bg-background px-3 text-sm"
              >
                {TIMEZONE_OPTIONS.map((tz) => (
                  <option key={tz} value={tz}>
                    {tz.replace(/_/g, " ")}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <Label>Working Hours</Label>
            <div className="mt-3 space-y-2">
              {days.map((day, idx) => (
                <div
                  key={idx}
                  className="flex items-center gap-4 rounded-lg border border-border px-4 py-3"
                >
                  <label className="flex items-center gap-2 w-32">
                    <Checkbox
                      checked={day.enabled}
                      onCheckedChange={(v) => updateDay(idx, "enabled", !!v)}
                    />
                    <span
                      className={`text-sm ${day.enabled ? "font-medium" : "text-muted-foreground"}`}
                    >
                      {DAY_NAMES[idx]}
                    </span>
                  </label>
                  {day.enabled ? (
                    <div className="flex items-center gap-2">
                      <input
                        type="time"
                        value={day.startTime}
                        onChange={(e) =>
                          updateDay(idx, "startTime", e.target.value)
                        }
                        className="h-9 rounded-md border border-input bg-background px-3 text-sm"
                      />
                      <span className="text-sm text-muted-foreground">to</span>
                      <input
                        type="time"
                        value={day.endTime}
                        onChange={(e) =>
                          updateDay(idx, "endTime", e.target.value)
                        }
                        className="h-9 rounded-md border border-input bg-background px-3 text-sm"
                      />
                    </div>
                  ) : (
                    <span className="text-sm text-muted-foreground">
                      Unavailable
                    </span>
                  )}
                </div>
              ))}
            </div>
          </div>

          {error && <p className="text-sm text-destructive">{error}</p>}
        </div>
      </ScrollArea>
    </div>
  );
}
