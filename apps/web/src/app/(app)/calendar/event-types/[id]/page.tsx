"use client";

import Link from "next/link";
import * as React from "react";
import { useParams, useRouter } from "next/navigation";
import {
  ArrowLeft,
  ChevronDown,
  ChevronUp,
  Copy,
  ExternalLink,
  GripVertical,
  Phone,
  Plus,
  Save,
  Trash2,
  Video,
  MapPin,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ScrollArea } from "@/components/ui/scroll-area";
import { useAuth } from "@/features/auth/hooks/auth-context";
import {
  getEventType,
  updateEventType,
  setCustomFields,
  listAvailabilities,
  deleteEventType,
} from "@/features/calendar/api/calendar-api";
import type {
  EventTypePublic,
  CustomFieldPublic,
  CustomFieldPayload,
  AvailabilityPublic,
} from "@/features/calendar/types/calendar-types";
import { apiFetch } from "@/lib/api";

const DURATION_OPTIONS = [
  { value: 15, label: "15 minutes" },
  { value: 30, label: "30 minutes" },
  { value: 45, label: "45 minutes" },
  { value: 60, label: "60 minutes" },
  { value: 90, label: "90 minutes" },
  { value: 120, label: "2 hours" },
];

const NOTICE_OPTIONS = [
  { value: 0, label: "No minimum" },
  { value: 1, label: "1 hour notice" },
  { value: 2, label: "2 hours notice" },
  { value: 4, label: "4 hours notice" },
  { value: 12, label: "12 hours notice" },
  { value: 24, label: "24 hours notice" },
  { value: 48, label: "48 hours notice" },
];

const FIELD_TYPES = [
  { value: "text", label: "Short Text" },
  { value: "textarea", label: "Long Text" },
  { value: "email", label: "Email" },
  { value: "phone", label: "Phone Number" },
  { value: "number", label: "Number" },
  { value: "select", label: "Dropdown" },
  { value: "radio", label: "Radio Buttons" },
  { value: "checkbox", label: "Checkboxes" },
  { value: "date", label: "Date" },
  { value: "url", label: "URL" },
];

const LOCATION_OPTIONS = [
  { value: "video", label: "Video call", icon: Video },
  { value: "phone", label: "Phone call", icon: Phone },
  { value: "in_person", label: "In person", icon: MapPin },
];

export default function EventTypeEditorPage() {
  const params = useParams();
  const router = useRouter();
  const { state } = useAuth();
  const id = params.id as string;

  const [et, setEt] = React.useState<EventTypePublic | null>(null);
  const [availabilities, setAvailabilities] = React.useState<
    AvailabilityPublic[]
  >([]);
  const [username, setUsername] = React.useState<string | null>(null);
  const [dirty, setDirty] = React.useState(false);
  const [saving, setSaving] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  // Draft state for event setup
  const [title, setTitle] = React.useState("");
  const [description, setDescription] = React.useState("");
  const [durationMinutes, setDurationMinutes] = React.useState(30);
  const [minNoticeHours, setMinNoticeHours] = React.useState(1);
  const [location, setLocation] = React.useState("video");
  const [availabilityId, setAvailabilityId] = React.useState<string | null>(
    null,
  );

  // Custom fields draft
  const [fields, setFields] = React.useState<CustomFieldPayload[]>([]);
  const [fieldsDirty, setFieldsDirty] = React.useState(false);
  const [fieldsSaving, setFieldsSaving] = React.useState(false);
  const [selectedFieldIdx, setSelectedFieldIdx] = React.useState<number | null>(
    null,
  );

  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    async function load() {
      const [eventType, avails, me] = await Promise.all([
        getEventType(id),
        listAvailabilities(),
        apiFetch<{ username: string | null }>("/me"),
      ]);
      setEt(eventType);
      setAvailabilities(avails);
      setUsername(me.username);
      setTitle(eventType.title);
      setDescription(eventType.description || "");
      setDurationMinutes(eventType.durationMinutes);
      setMinNoticeHours(eventType.minNoticeHours);
      setLocation(eventType.location);
      setAvailabilityId(eventType.availabilityId);
      setFields(
        eventType.customFields.map((cf) => ({
          label: cf.label,
          fieldType: cf.fieldType,
          required: cf.required,
          options: cf.options,
          sortOrder: cf.sortOrder,
        })),
      );
    }
    load().catch(console.error);
  }, [state.status, id]);

  async function handleSave() {
    if (!et || saving) return;
    setSaving(true);
    setError(null);
    try {
      const updated = await updateEventType(id, {
        title,
        description: description || undefined,
        durationMinutes,
        minNoticeHours,
        location,
        availabilityId: availabilityId || undefined,
      });
      setEt(updated);
      setDirty(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to save");
    } finally {
      setSaving(false);
    }
  }

  async function handleSaveFields() {
    if (fieldsSaving) return;
    setFieldsSaving(true);
    try {
      await setCustomFields(
        id,
        fields.map((f, i) => ({ ...f, sortOrder: i })),
      );
      setFieldsDirty(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to save fields");
    } finally {
      setFieldsSaving(false);
    }
  }

  async function handleDelete() {
    if (!confirm("Delete this event type? This cannot be undone.")) return;
    try {
      await deleteEventType(id);
      router.push("/calendar/event-types");
    } catch (e) {
      console.error(e);
    }
  }

  function markDirty() {
    setDirty(true);
  }

  function addField() {
    setFields((prev) => [
      ...prev,
      { label: "", fieldType: "text", required: false, sortOrder: prev.length },
    ]);
    setSelectedFieldIdx(fields.length);
    setFieldsDirty(true);
  }

  function removeField(idx: number) {
    setFields((prev) => prev.filter((_, i) => i !== idx));
    setSelectedFieldIdx(null);
    setFieldsDirty(true);
  }

  function moveField(idx: number, direction: "up" | "down") {
    setFields((prev) => {
      const next = [...prev];
      const targetIdx = direction === "up" ? idx - 1 : idx + 1;
      if (targetIdx < 0 || targetIdx >= next.length) return prev;
      [next[idx], next[targetIdx]] = [next[targetIdx], next[idx]];
      return next;
    });
    setFieldsDirty(true);
  }

  function updateField(idx: number, key: string, value: unknown) {
    setFields((prev) =>
      prev.map((f, i) => (i === idx ? { ...f, [key]: value } : f)),
    );
    setFieldsDirty(true);
  }

  const slug = et?.slug ?? "";
  const publicUrl = username ? `pags.ai/cal/${username}/${slug}` : "";

  if (!et) {
    return (
      <div className="flex h-full items-center justify-center">
        <p className="text-sm text-muted-foreground">Loading...</p>
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col">
      {/* Header */}
      <header className="flex items-center justify-between border-b border-border px-6 py-3">
        <div className="flex items-center gap-3">
          <Link href="/calendar/event-types">
            <Button variant="ghost" size="sm" className="gap-1">
              <ArrowLeft className="size-4" />
              {et.title}
            </Button>
          </Link>
        </div>
        <div className="flex items-center gap-2">
          {username && (
            <Link href={`/cal/${username}/${slug}`} target="_blank">
              <Button variant="ghost" size="sm">
                <ExternalLink className="size-4" />
              </Button>
            </Link>
          )}
          <button
            onClick={() => {
              if (publicUrl) navigator.clipboard.writeText(publicUrl);
            }}
            className="rounded p-1.5 hover:bg-muted"
            title="Copy link"
          >
            <Copy className="size-4 text-muted-foreground" />
          </button>
          <button
            onClick={() => void handleDelete()}
            className="rounded p-1.5 hover:bg-muted"
            title="Delete"
          >
            <Trash2 className="size-4 text-muted-foreground hover:text-destructive" />
          </button>
          {dirty && (
            <span className="text-xs text-orange-500">Unsaved changes</span>
          )}
          <Button
            size="sm"
            onClick={() => void handleSave()}
            disabled={saving || !dirty}
          >
            {saving ? "Saving..." : "Save"}
          </Button>
        </div>
      </header>

      {/* Body */}
      <div className="flex flex-1 min-h-0">
        <Tabs defaultValue="setup" orientation="vertical" className="flex flex-1 min-h-0">
          {/* Sidebar */}
          <div className="w-56 shrink-0 border-r border-border p-3">
            <TabsList variant="line" className="flex flex-col w-full h-auto gap-0.5">
              <TabsTrigger
                value="setup"
                className="w-full justify-start px-3 py-2.5 h-auto"
              >
                <div className="text-left">
                  <div className="text-sm font-medium">Event Setup</div>
                  <div className="text-xs text-muted-foreground">
                    {durationMinutes} mins
                  </div>
                </div>
              </TabsTrigger>
              <TabsTrigger
                value="availability"
                className="w-full justify-start px-3 py-2.5 h-auto"
              >
                <div className="text-left">
                  <div className="text-sm font-medium">Availability</div>
                  <div className="text-xs text-muted-foreground">
                    Working Hours
                  </div>
                </div>
              </TabsTrigger>
              <TabsTrigger
                value="fields"
                className="w-full justify-start px-3 py-2.5 h-auto"
              >
                <div className="text-left">
                  <div className="text-sm font-medium">Custom Fields</div>
                  <div className="text-xs text-muted-foreground">
                    Collect Information
                  </div>
                </div>
              </TabsTrigger>
            </TabsList>
          </div>

          {/* Tab Content */}
          <ScrollArea className="flex-1 min-h-0">
            <div className="max-w-2xl p-6">
              {/* ── Event Setup ── */}
              <TabsContent value="setup" className="mt-0 space-y-6">
                <h2 className="text-lg font-semibold">Event Setup</h2>

                <div className="space-y-4">
                  <div>
                    <Label>Title</Label>
                    <Input
                      value={title}
                      onChange={(e) => {
                        setTitle(e.target.value);
                        markDirty();
                      }}
                      className="mt-1"
                    />
                  </div>

                  <div>
                    <Label>Description</Label>
                    <Textarea
                      value={description}
                      onChange={(e) => {
                        setDescription(e.target.value);
                        markDirty();
                      }}
                      placeholder="A quick video meeting."
                      className="mt-1 min-h-[100px]"
                    />
                  </div>

                  <div>
                    <Label>URL</Label>
                    <div className="mt-1 flex items-center gap-2">
                      <Input
                        value={publicUrl}
                        readOnly
                        className="bg-muted text-muted-foreground"
                      />
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => navigator.clipboard.writeText(publicUrl)}
                      >
                        <Copy className="size-4" />
                      </Button>
                    </div>
                  </div>

                  <div>
                    <Label>Duration</Label>
                    <select
                      value={durationMinutes}
                      onChange={(e) => {
                        setDurationMinutes(Number(e.target.value));
                        markDirty();
                      }}
                      className="mt-1 h-9 w-48 rounded-md border border-input bg-background px-3 text-sm text-foreground"
                    >
                      {DURATION_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {opt.label}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <Label>Minimum booking notice</Label>
                    <p className="text-xs text-muted-foreground">
                      How much advance notice do you require for bookings?
                    </p>
                    <select
                      value={minNoticeHours}
                      onChange={(e) => {
                        setMinNoticeHours(Number(e.target.value));
                        markDirty();
                      }}
                      className="mt-1 h-9 w-48 rounded-md border border-input bg-background px-3 text-sm text-foreground"
                    >
                      {NOTICE_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {opt.label}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <Label>Meeting Location</Label>
                    <p className="text-xs text-muted-foreground">
                      How will this meeting be conducted?
                    </p>
                    <div className="mt-2 space-y-2">
                      {LOCATION_OPTIONS.map((opt) => (
                        <label
                          key={opt.value}
                          className={`flex items-center gap-3 rounded-lg border p-3 cursor-pointer transition-colors ${
                            location === opt.value
                              ? "border-primary bg-primary/5"
                              : "border-border hover:bg-accent/30"
                          }`}
                        >
                          <input
                            type="radio"
                            name="location"
                            value={opt.value}
                            checked={location === opt.value}
                            onChange={() => {
                              setLocation(opt.value);
                              markDirty();
                            }}
                            className="sr-only"
                          />
                          <opt.icon className="size-4 text-muted-foreground" />
                          <span className="text-sm">{opt.label}</span>
                        </label>
                      ))}
                    </div>
                  </div>
                </div>
              </TabsContent>

              {/* ── Availability ── */}
              <TabsContent value="availability" className="mt-0 space-y-6">
                <h2 className="text-lg font-semibold">Availability</h2>
                <p className="text-sm text-muted-foreground">
                  Which availability schedule should this event use?
                </p>

                <select
                  value={availabilityId || ""}
                  onChange={(e) => {
                    setAvailabilityId(e.target.value || null);
                    markDirty();
                  }}
                  className="h-9 w-full rounded-md border border-input bg-background px-3 text-sm text-foreground"
                >
                  <option value="">-- Select schedule --</option>
                  {availabilities.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.name}
                      {a.isDefault ? " (Default)" : ""}
                    </option>
                  ))}
                </select>

                {availabilityId && (
                  <div className="rounded-lg border border-border p-4">
                    {(() => {
                      const avail = availabilities.find(
                        (a) => a.id === availabilityId,
                      );
                      if (!avail) return null;
                      const dayNames = [
                        "Sun",
                        "Mon",
                        "Tue",
                        "Wed",
                        "Thu",
                        "Fri",
                        "Sat",
                      ];
                      const daysWithRules = [
                        ...new Set(avail.rules.map((r) => r.dayOfWeek)),
                      ].sort();
                      const dayRange =
                        daysWithRules.length > 0
                          ? `${dayNames[daysWithRules[0]]} - ${dayNames[daysWithRules[daysWithRules.length - 1]]}`
                          : "No days set";
                      const timeRange =
                        avail.rules.length > 0
                          ? `${avail.rules[0].startTime} - ${avail.rules[0].endTime}`
                          : "";
                      return (
                        <div className="flex items-center justify-between">
                          <div>
                            <p className="text-sm font-medium">
                              {avail.name}
                              {avail.isDefault && (
                                <span className="ml-2 rounded-full bg-emerald-500/15 px-2 py-0.5 text-xs text-emerald-500">
                                  Default
                                </span>
                              )}
                            </p>
                            <p className="text-xs text-muted-foreground">
                              {dayRange}
                              {timeRange && `, ${timeRange}`}
                            </p>
                          </div>
                          <Link href={`/calendar/availability/${avail.id}`}>
                            <Button variant="outline" size="sm" className="gap-1">
                              Edit availability
                              <ExternalLink className="size-3" />
                            </Button>
                          </Link>
                        </div>
                      );
                    })()}
                  </div>
                )}

                <Link href="/calendar/availability">
                  <Button variant="outline" size="sm">
                    View all availability
                  </Button>
                </Link>
              </TabsContent>

              {/* ── Custom Fields ── */}
              <TabsContent value="fields" className="mt-0 space-y-4">
                <div className="flex items-center justify-between">
                  <div>
                    <h2 className="text-lg font-semibold">Custom Fields</h2>
                    <p className="text-sm text-muted-foreground">
                      Add custom fields to collect additional information from
                      guests
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Button
                      size="sm"
                      onClick={() => void handleSaveFields()}
                      disabled={fieldsSaving || !fieldsDirty}
                    >
                      {fieldsSaving ? "Saving..." : "Save Fields"}
                    </Button>
                  </div>
                </div>

                <div className="flex gap-4">
                  {/* Fields list */}
                  <div className="flex-1 space-y-2">
                    {fields.map((f, idx) => (
                      <div
                        key={idx}
                        role="button"
                        tabIndex={0}
                        onClick={() => setSelectedFieldIdx(idx)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") setSelectedFieldIdx(idx);
                        }}
                        className={`flex items-center gap-2 rounded-lg border p-3 cursor-pointer transition-colors ${
                          selectedFieldIdx === idx
                            ? "border-primary bg-primary/5"
                            : "border-border hover:bg-accent/30"
                        }`}
                      >
                        <GripVertical className="size-4 text-muted-foreground" />
                        <div className="flex-1 min-w-0">
                          <p className="text-sm font-medium">
                            {f.label || "Untitled Field"}
                          </p>
                          <p className="text-xs text-muted-foreground">
                            {
                              FIELD_TYPES.find((ft) => ft.value === f.fieldType)
                                ?.label
                            }{" "}
                            input
                          </p>
                        </div>
                        {f.required && (
                          <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] font-medium">
                            Required
                          </span>
                        )}
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            moveField(idx, "up");
                          }}
                          disabled={idx === 0}
                          className="rounded p-0.5 hover:bg-muted disabled:opacity-30"
                        >
                          <ChevronUp className="size-4" />
                        </button>
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            moveField(idx, "down");
                          }}
                          disabled={idx === fields.length - 1}
                          className="rounded p-0.5 hover:bg-muted disabled:opacity-30"
                        >
                          <ChevronDown className="size-4" />
                        </button>
                      </div>
                    ))}
                    <button
                      onClick={addField}
                      className="flex w-full items-center justify-center gap-2 rounded-lg border border-dashed border-border py-3 text-sm text-muted-foreground hover:bg-accent/30 transition-colors"
                    >
                      <Plus className="size-4" />
                      Add Field
                    </button>
                  </div>

                  {/* Field editor */}
                  <div className="w-64 shrink-0">
                    {selectedFieldIdx !== null &&
                    fields[selectedFieldIdx] ? (
                      <div className="rounded-lg border border-border p-4 space-y-4">
                        <div className="flex items-center justify-between">
                          <h3 className="text-sm font-semibold">
                            Field Properties
                          </h3>
                          <button
                            onClick={() => removeField(selectedFieldIdx)}
                            className="text-muted-foreground hover:text-destructive"
                          >
                            <Trash2 className="size-4" />
                          </button>
                        </div>
                        <div>
                          <Label>Label</Label>
                          <Input
                            value={fields[selectedFieldIdx].label}
                            onChange={(e) =>
                              updateField(
                                selectedFieldIdx,
                                "label",
                                e.target.value,
                              )
                            }
                            className="mt-1"
                          />
                        </div>
                        <div>
                          <Label>Type</Label>
                          <select
                            value={fields[selectedFieldIdx].fieldType}
                            onChange={(e) =>
                              updateField(
                                selectedFieldIdx,
                                "fieldType",
                                e.target.value,
                              )
                            }
                            className="mt-1 h-9 w-full rounded-md border border-input bg-background px-3 text-sm text-foreground"
                          >
                            {FIELD_TYPES.map((ft) => (
                              <option key={ft.value} value={ft.value}>
                                {ft.label}
                              </option>
                            ))}
                          </select>
                        </div>
                        <label className="flex items-center gap-2">
                          <Checkbox
                            checked={fields[selectedFieldIdx].required}
                            onCheckedChange={(v) =>
                              updateField(selectedFieldIdx, "required", !!v)
                            }
                          />
                          <span className="text-sm">Required</span>
                        </label>
                      </div>
                    ) : (
                      <div className="rounded-lg border border-border p-4 text-center">
                        <Settings className="mx-auto size-8 text-muted-foreground/30" />
                        <p className="mt-2 text-xs text-muted-foreground">
                          Select a field to edit its properties
                        </p>
                      </div>
                    )}
                  </div>
                </div>
              </TabsContent>
            </div>
          </ScrollArea>
        </Tabs>
      </div>

      {error && (
        <div className="border-t border-border px-6 py-2">
          <p className="text-sm text-destructive">{error}</p>
        </div>
      )}
    </div>
  );
}

function Settings(props: React.SVGProps<SVGSVGElement>) {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      width="24"
      height="24"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      {...props}
    >
      <path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z" />
      <circle cx="12" cy="12" r="3" />
    </svg>
  );
}
