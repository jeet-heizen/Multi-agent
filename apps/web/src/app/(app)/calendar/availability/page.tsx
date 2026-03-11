"use client";

import Link from "next/link";
import * as React from "react";
import { useRouter } from "next/navigation";
import { Clock, Plus, Trash2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ScrollArea } from "@/components/ui/scroll-area";
import { useAuth } from "@/features/auth/hooks/auth-context";
import {
  listAvailabilities,
  createAvailability,
  deleteAvailability,
} from "@/features/calendar/api/calendar-api";
import type { AvailabilityPublic } from "@/features/calendar/types/calendar-types";

const DAY_NAMES = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

export default function AvailabilityListPage() {
  const router = useRouter();
  const { state } = useAuth();
  const [items, setItems] = React.useState<AvailabilityPublic[]>([]);
  const [showCreate, setShowCreate] = React.useState(false);
  const [newName, setNewName] = React.useState("");
  const [creating, setCreating] = React.useState(false);

  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    listAvailabilities().then(setItems).catch(console.error);
  }, [state.status]);

  async function handleCreate() {
    if (!newName.trim() || creating) return;
    setCreating(true);
    try {
      const avail = await createAvailability({
        name: newName.trim(),
        timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
        rules: [1, 2, 3, 4, 5].map((day) => ({
          dayOfWeek: day,
          startTime: "09:00",
          endTime: "17:00",
        })),
      });
      router.push(`/calendar/availability/${avail.id}`);
    } catch (e) {
      console.error(e);
    } finally {
      setCreating(false);
    }
  }

  async function handleDelete(id: string, e: React.MouseEvent) {
    e.stopPropagation();
    if (!confirm("Delete this availability schedule?")) return;
    try {
      await deleteAvailability(id);
      setItems((prev) => prev.filter((a) => a.id !== id));
    } catch (err) {
      console.error(err);
    }
  }

  function summarize(avail: AvailabilityPublic): string {
    const days = [...new Set(avail.rules.map((r) => r.dayOfWeek))].sort();
    if (days.length === 0) return "No hours set";
    const dayRange = `${DAY_NAMES[days[0]]} - ${DAY_NAMES[days[days.length - 1]]}`;
    const time =
      avail.rules.length > 0
        ? `${avail.rules[0].startTime} - ${avail.rules[0].endTime}`
        : "";
    return `${dayRange}${time ? `, ${time}` : ""}`;
  }

  return (
    <div className="flex h-full flex-col">
      <header className="flex items-center justify-between border-b border-border px-6 py-4">
        <div>
          <div className="flex items-center gap-2 text-sm text-muted-foreground">
            <Link href="/chat" className="hover:text-foreground">Home</Link>
            <span>/</span>
            <Link href="/calendar" className="hover:text-foreground">Calendar</Link>
            <span>/</span>
            <span className="text-foreground">Availability</span>
          </div>
          <h1 className="mt-1 text-2xl font-bold">Availability</h1>
          <p className="text-sm text-muted-foreground">
            Set your working hours and availability schedules
          </p>
        </div>
        <Button onClick={() => setShowCreate(true)} className="gap-2">
          <Plus className="size-4" />
          New Schedule
        </Button>
      </header>

      <ScrollArea className="flex-1 min-h-0">
        <div className="mx-auto max-w-3xl p-6">
          {showCreate && (
            <div className="mb-6 rounded-lg border border-border p-4">
              <h3 className="text-sm font-semibold">New Schedule</h3>
              <div className="mt-3 flex items-center gap-2">
                <Input
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  placeholder="Schedule name (e.g. Working Hours)"
                  className="h-9"
                  onKeyDown={(e) => { if (e.key === "Enter") void handleCreate(); }}
                  autoFocus
                />
                <Button size="sm" onClick={() => void handleCreate()} disabled={creating || !newName.trim()}>
                  {creating ? "Creating..." : "Create"}
                </Button>
                <Button size="sm" variant="ghost" onClick={() => { setShowCreate(false); setNewName(""); }}>
                  Cancel
                </Button>
              </div>
            </div>
          )}

          <div className="space-y-3">
            {items.map((avail) => (
              <div
                key={avail.id}
                role="button"
                tabIndex={0}
                onClick={() => router.push(`/calendar/availability/${avail.id}`)}
                onKeyDown={(e) => { if (e.key === "Enter") router.push(`/calendar/availability/${avail.id}`); }}
                className="group flex items-center justify-between rounded-lg border border-border p-4 cursor-pointer transition-all duration-200 ease-out hover:-translate-y-0.5 hover:shadow-md hover:border-primary/20 hover:bg-accent/50"
              >
                <div className="flex items-center gap-3">
                  <Clock className="size-5 text-muted-foreground" />
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-semibold">{avail.name}</span>
                      {avail.isDefault && (
                        <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-xs text-emerald-500">
                          Default
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-muted-foreground">
                      {summarize(avail)}
                    </p>
                  </div>
                </div>
                <button
                  onClick={(e) => void handleDelete(avail.id, e)}
                  className="rounded p-1.5 opacity-0 transition-opacity group-hover:opacity-100 hover:bg-muted"
                >
                  <Trash2 className="size-4 text-muted-foreground hover:text-destructive" />
                </button>
              </div>
            ))}
            {items.length === 0 && (
              <p className="py-12 text-center text-sm text-muted-foreground">
                No availability schedules yet. Create one to get started.
              </p>
            )}
          </div>
        </div>
      </ScrollArea>
    </div>
  );
}
