"use client";

import Link from "next/link";
import * as React from "react";
import { useRouter } from "next/navigation";
import {
  AlignLeft,
  Calendar,
  CheckCircle,
  CheckSquare,
  ChevronDown,
  ChevronUp,
  Clock,
  Copy,
  ExternalLink,
  Globe,
  GripVertical,
  Hash,
  Link as LinkIcon,
  List,
  Mail,
  MapPin,
  Phone,
  Plus,
  Radio,
  Search,
  Text,
  Trash2,
  Type,
  Video,
  X,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { ScrollArea } from "@/components/ui/scroll-area";
import { useAuth } from "@/features/auth/hooks/auth-context";
import {
  listEventTypes,
  listAvailabilities,
  createEventType,
  setCustomFields,
  deleteEventType,
} from "@/features/calendar/api/calendar-api";
import type {
  EventTypePublic,
  AvailabilityPublic,
  CustomFieldPayload,
} from "@/features/calendar/types/calendar-types";
import { apiFetch } from "@/lib/api";

// ── Constants ────────────────────────────────────────────────────────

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
  { value: 1, label: "1 hour" },
  { value: 2, label: "2 hours" },
  { value: 4, label: "4 hours" },
  { value: 12, label: "12 hours" },
  { value: 24, label: "24 hours" },
  { value: 48, label: "48 hours" },
];

const LOCATION_OPTIONS = [
  { value: "video", label: "Video call", icon: Video },
  { value: "phone", label: "Phone call", icon: Phone },
  { value: "in_person", label: "In person", icon: MapPin },
];

const FIELD_TYPE_GRID = [
  { value: "text", label: "Short Text", icon: Type },
  { value: "textarea", label: "Long Text", icon: AlignLeft },
  { value: "email", label: "Email", icon: Mail },
  { value: "phone", label: "Phone Number", icon: Phone },
  { value: "number", label: "Number", icon: Hash },
  { value: "select", label: "Dropdown", icon: List },
  { value: "radio", label: "Radio Buttons", icon: Radio },
  { value: "checkbox", label: "Checkboxes", icon: CheckSquare },
  { value: "date", label: "Date", icon: Calendar },
  { value: "url", label: "URL", icon: LinkIcon },
];

// ── Helper ───────────────────────────────────────────────────────────

function slugify(s: string) {
  return s
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");
}

// ── Wizard Modal ─────────────────────────────────────────────────────

interface WizardProps {
  open: boolean;
  onClose: () => void;
  onCreated: (et: EventTypePublic) => void;
  availabilities: AvailabilityPublic[];
  username: string | null;
}

function CreateEventWizard({
  open,
  onClose,
  onCreated,
  availabilities,
  username,
}: WizardProps) {
  const [step, setStep] = React.useState<1 | 2 | 3>(1);
  const [saving, setSaving] = React.useState(false);
  const [createdEvent, setCreatedEvent] = React.useState<EventTypePublic | null>(null);
  const [copied, setCopied] = React.useState(false);

  // Step 1 state
  const [title, setTitle] = React.useState("");
  const [description, setDescription] = React.useState("");
  const [slug, setSlug] = React.useState("");
  const [slugManual, setSlugManual] = React.useState(false);
  const [durationMinutes, setDurationMinutes] = React.useState(30);
  const [minNoticeHours, setMinNoticeHours] = React.useState(1);
  const [location, setLocation] = React.useState("video");
  const [availabilityId, setAvailabilityId] = React.useState("");

  // Step 2 state
  const [fields, setFields] = React.useState<CustomFieldPayload[]>([]);
  const [selectedFieldIdx, setSelectedFieldIdx] = React.useState<number | null>(
    null,
  );

  // Auto-generate slug from title
  React.useEffect(() => {
    if (!slugManual) setSlug(slugify(title));
  }, [title, slugManual]);

  // Reset on open
  React.useEffect(() => {
    if (open) {
      setStep(1);
      setTitle("");
      setDescription("");
      setSlug("");
      setSlugManual(false);
      setDurationMinutes(30);
      setMinNoticeHours(1);
      setLocation("video");
      setAvailabilityId("");
      setFields([]);
      setSelectedFieldIdx(null);
      setSaving(false);
      setCreatedEvent(null);
      setCopied(false);
    }
  }, [open]);

  if (!open) return null;

  const canProceedStep1 = title.trim().length > 0;

  async function handleSave() {
    if (saving || !canProceedStep1) return;
    setSaving(true);
    try {
      const et = await createEventType({
        title: title.trim(),
        slug: slug || undefined,
        description: description.trim() || undefined,
        durationMinutes,
        minNoticeHours,
        location,
        availabilityId: availabilityId || undefined,
      });
      // Save custom fields if any
      if (fields.length > 0) {
        const validFields = fields
          .filter((f) => f.label.trim())
          .map((f, i) => ({ ...f, label: f.label.trim(), sortOrder: i }));
        if (validFields.length > 0) {
          await setCustomFields(et.id, validFields);
        }
      }
      onCreated(et);
      setCreatedEvent(et);
      setStep(3);
    } catch (e) {
      console.error(e);
    } finally {
      setSaving(false);
    }
  }

  function addField(fieldType: string) {
    const newField: CustomFieldPayload = {
      label: "",
      fieldType,
      required: false,
      sortOrder: fields.length,
    };
    setFields((prev) => [...prev, newField]);
    setSelectedFieldIdx(fields.length);
  }

  function removeField(idx: number) {
    setFields((prev) => prev.filter((_, i) => i !== idx));
    setSelectedFieldIdx(null);
  }

  function moveField(idx: number, direction: "up" | "down") {
    setFields((prev) => {
      const next = [...prev];
      const targetIdx = direction === "up" ? idx - 1 : idx + 1;
      if (targetIdx < 0 || targetIdx >= next.length) return prev;
      [next[idx], next[targetIdx]] = [next[targetIdx], next[idx]];
      return next;
    });
  }

  function updateField(idx: number, key: string, value: unknown) {
    setFields((prev) =>
      prev.map((f, i) => (i === idx ? { ...f, [key]: value } : f)),
    );
  }

  const bookingUrl = username
    ? `pags.ai/cal/${username}/${slug || "..."}`
    : slug || "...";

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      {/* Backdrop */}
      <div
        className="absolute inset-0 bg-black/50"
        onClick={onClose}
      />
      {/* Modal */}
      <div className="relative z-10 flex w-full max-w-2xl flex-col rounded-xl border border-border bg-background shadow-2xl max-h-[85vh]">
        {/* Header */}
        <div className="shrink-0 flex items-center justify-between border-b border-border px-6 py-4">
          <div>
            <h2 className="text-lg font-semibold">
              {step === 3 ? "Event Type Created" : "Create New Event Type"}
            </h2>
            {step < 3 && (
              <p className="text-sm text-muted-foreground">
                Step {step} of 2 —{" "}
                {step === 1 ? "Basic Info" : "Custom Fields"}
              </p>
            )}
          </div>
          <button
            onClick={onClose}
            className="rounded-lg p-1.5 text-muted-foreground hover:bg-accent hover:text-foreground transition-colors"
          >
            <X className="size-5" />
          </button>
        </div>

        {/* Progress bar */}
        {step < 3 && (
          <div className="shrink-0 h-1 w-full bg-muted">
            <div
              className="h-full bg-primary transition-all duration-300"
              style={{ width: step === 1 ? "50%" : "100%" }}
            />
          </div>
        )}

        {/* Body */}
        <div className="flex-1 overflow-y-auto min-h-0">
          <div className="p-6">
            {step === 3 && createdEvent ? (
              <div className="flex flex-col items-center text-center py-4">
                <div className="flex size-16 items-center justify-center rounded-full bg-emerald-500/10 mb-4">
                  <CheckCircle className="size-8 text-emerald-500" />
                </div>
                <h3 className="text-lg font-semibold">
                  {createdEvent.title}
                </h3>
                <p className="mt-1 text-sm text-muted-foreground">
                  Your event type has been created. Share the link below so
                  people can book a time with you.
                </p>

                <div className="mt-6 w-full rounded-lg border border-border bg-muted/30 p-4">
                  <Label className="text-xs text-muted-foreground">
                    Public Booking URL
                  </Label>
                  <div className="mt-2 flex items-center gap-2">
                    <div className="flex-1 rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground select-all truncate text-left">
                      {username
                        ? `${typeof window !== "undefined" ? window.location.origin : ""}/cal/${username}/${createdEvent.slug}`
                        : `/${createdEvent.slug}`}
                    </div>
                    <Button
                      variant="outline"
                      size="sm"
                      className="shrink-0 gap-1.5"
                      onClick={() => {
                        const url = username
                          ? `${window.location.origin}/cal/${username}/${createdEvent.slug}`
                          : createdEvent.slug;
                        navigator.clipboard.writeText(url);
                        setCopied(true);
                        setTimeout(() => setCopied(false), 2000);
                      }}
                    >
                      {copied ? (
                        <>
                          <CheckCircle className="size-4 text-emerald-500" />
                          Copied
                        </>
                      ) : (
                        <>
                          <Copy className="size-4" />
                          Copy
                        </>
                      )}
                    </Button>
                  </div>
                  {!username && (
                    <p className="mt-2 text-xs text-orange-500">
                      Set up your username in Calendar settings to get a
                      shareable link.
                    </p>
                  )}
                </div>

                <div className="mt-4 flex items-center gap-3 text-sm text-muted-foreground">
                  <Clock className="size-4" />
                  {createdEvent.durationMinutes} minutes
                  <span className="text-border">|</span>
                  <Globe className="size-4" />
                  {createdEvent.location === "video"
                    ? "Video call"
                    : createdEvent.location === "phone"
                      ? "Phone call"
                      : "In person"}
                </div>
              </div>
            ) : step === 1 ? (
              <div className="space-y-5">
                {/* Title */}
                <div>
                  <Label>
                    Event Title <span className="text-destructive">*</span>
                  </Label>
                  <Input
                    value={title}
                    onChange={(e) => setTitle(e.target.value)}
                    placeholder="e.g. Quick Chat, Design Review"
                    className="mt-1.5"
                    autoFocus
                  />
                </div>

                {/* Duration */}
                <div>
                  <Label>Duration</Label>
                  <select
                    value={durationMinutes}
                    onChange={(e) =>
                      setDurationMinutes(Number(e.target.value))
                    }
                    className="mt-1.5 h-9 w-full rounded-md border border-input bg-background px-3 text-sm text-foreground"
                  >
                    {DURATION_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </div>

                {/* Description */}
                <div>
                  <Label>Description</Label>
                  <Textarea
                    value={description}
                    onChange={(e) => setDescription(e.target.value)}
                    placeholder="A quick video meeting to discuss..."
                    className="mt-1.5 min-h-[80px]"
                  />
                </div>

                {/* Booking URL */}
                <div>
                  <Label>Booking URL</Label>
                  <div className="mt-1.5 flex items-center gap-0 rounded-md border border-input overflow-hidden">
                    <span className="shrink-0 bg-muted px-3 py-2 text-sm text-muted-foreground border-r border-input">
                      {username
                        ? `pags.ai/cal/${username}/`
                        : "pags.ai/cal/.../"}
                    </span>
                    <input
                      value={slug}
                      onChange={(e) => {
                        setSlugManual(true);
                        setSlug(slugify(e.target.value));
                      }}
                      placeholder="event-slug"
                      className="flex-1 bg-background px-3 py-2 text-sm text-foreground outline-none"
                    />
                  </div>
                </div>

                {/* Meeting Location */}
                <div>
                  <Label>Meeting Location</Label>
                  <select
                    value={location}
                    onChange={(e) => setLocation(e.target.value)}
                    className="mt-1.5 h-9 w-full rounded-md border border-input bg-background px-3 text-sm text-foreground"
                  >
                    {LOCATION_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </div>

                {/* Availability Schedule */}
                <div>
                  <Label>Availability Schedule</Label>
                  <select
                    value={availabilityId}
                    onChange={(e) => setAvailabilityId(e.target.value)}
                    className="mt-1.5 h-9 w-full rounded-md border border-input bg-background px-3 text-sm text-foreground"
                  >
                    <option value="">Default schedule</option>
                    {availabilities.map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.name}
                        {a.isDefault ? " (Default)" : ""}
                      </option>
                    ))}
                  </select>
                </div>

                {/* Min Notice */}
                <div>
                  <Label>Minimum Booking Notice</Label>
                  <select
                    value={minNoticeHours}
                    onChange={(e) =>
                      setMinNoticeHours(Number(e.target.value))
                    }
                    className="mt-1.5 h-9 w-full rounded-md border border-input bg-background px-3 text-sm text-foreground"
                  >
                    {NOTICE_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
            ) : (
              <div className="space-y-5">
                {/* Field type picker grid */}
                <div>
                  <Label>Add a Field</Label>
                  <p className="text-xs text-muted-foreground mb-3">
                    Click a field type to add it to your booking form
                  </p>
                  <div className="grid grid-cols-5 gap-2">
                    {FIELD_TYPE_GRID.map((ft) => (
                      <button
                        key={ft.value}
                        onClick={() => addField(ft.value)}
                        className="flex flex-col items-center gap-1.5 rounded-lg border border-border p-3 text-center transition-colors hover:bg-accent/50 hover:border-primary/50"
                      >
                        <ft.icon className="size-5 text-muted-foreground" />
                        <span className="text-[11px] leading-tight font-medium text-muted-foreground">
                          {ft.label}
                        </span>
                      </button>
                    ))}
                  </div>
                </div>

                {/* Fields list */}
                {fields.length > 0 && (
                  <div>
                    <Label>Fields ({fields.length})</Label>
                    <div className="mt-2 space-y-2">
                      {fields.map((f, idx) => {
                        const typeMeta = FIELD_TYPE_GRID.find(
                          (ft) => ft.value === f.fieldType,
                        );
                        const isSelected = selectedFieldIdx === idx;
                        return (
                          <div key={idx}>
                            <div
                              role="button"
                              tabIndex={0}
                              onClick={() =>
                                setSelectedFieldIdx(isSelected ? null : idx)
                              }
                              onKeyDown={(e) => {
                                if (e.key === "Enter")
                                  setSelectedFieldIdx(
                                    isSelected ? null : idx,
                                  );
                              }}
                              className={`flex items-center gap-2 rounded-lg border p-3 cursor-pointer transition-colors ${
                                isSelected
                                  ? "border-primary bg-primary/5"
                                  : "border-border hover:bg-accent/30"
                              }`}
                            >
                              <GripVertical className="size-4 text-muted-foreground shrink-0" />
                              {typeMeta && (
                                <typeMeta.icon className="size-4 text-muted-foreground shrink-0" />
                              )}
                              <div className="flex-1 min-w-0">
                                <p className="text-sm font-medium truncate">
                                  {f.label || "Untitled Field"}
                                </p>
                                <p className="text-xs text-muted-foreground">
                                  {typeMeta?.label ?? f.fieldType}
                                  {f.required && " · Required"}
                                </p>
                              </div>
                              <div className="flex items-center gap-0.5 shrink-0">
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
                                <button
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    removeField(idx);
                                  }}
                                  className="rounded p-0.5 hover:bg-muted text-muted-foreground hover:text-destructive"
                                >
                                  <Trash2 className="size-4" />
                                </button>
                              </div>
                            </div>

                            {/* Inline field editor */}
                            {isSelected && (
                              <div className="mt-2 ml-6 rounded-lg border border-border p-4 space-y-3 bg-muted/30">
                                <div>
                                  <Label className="text-xs">Label</Label>
                                  <Input
                                    value={f.label}
                                    onChange={(e) =>
                                      updateField(
                                        idx,
                                        "label",
                                        e.target.value,
                                      )
                                    }
                                    placeholder="Field label"
                                    className="mt-1 h-8 text-sm"
                                    autoFocus
                                  />
                                </div>
                                {(f.fieldType === "select" ||
                                  f.fieldType === "radio") && (
                                  <div>
                                    <Label className="text-xs">
                                      Options (one per line)
                                    </Label>
                                    <Textarea
                                      value={(f.options ?? []).join("\n")}
                                      onChange={(e) =>
                                        updateField(
                                          idx,
                                          "options",
                                          e.target.value
                                            .split("\n")
                                            .filter(Boolean),
                                        )
                                      }
                                      placeholder="Option 1&#10;Option 2&#10;Option 3"
                                      className="mt-1 min-h-[60px] text-sm"
                                    />
                                  </div>
                                )}
                                <label className="flex items-center gap-2">
                                  <Checkbox
                                    checked={f.required}
                                    onCheckedChange={(v) =>
                                      updateField(idx, "required", !!v)
                                    }
                                  />
                                  <span className="text-sm">Required</span>
                                </label>
                              </div>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}

                {fields.length === 0 && (
                  <div className="rounded-lg border border-dashed border-border py-8 text-center">
                    <Text className="mx-auto size-8 text-muted-foreground/40" />
                    <p className="mt-2 text-sm text-muted-foreground">
                      No custom fields yet. Click a field type above to add
                      one.
                    </p>
                    <p className="mt-1 text-xs text-muted-foreground/70">
                      Custom fields are optional — you can skip this step.
                    </p>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>

        {/* Footer */}
        <div className="shrink-0 flex items-center justify-between border-t border-border px-6 py-4">
          {step === 3 ? (
            <>
              <div />
              <div className="flex items-center gap-2">
                <Button variant="outline" onClick={onClose}>
                  Done
                </Button>
                {username && createdEvent && (
                  <Button
                    onClick={() =>
                      window.open(
                        `/cal/${username}/${createdEvent.slug}`,
                        "_blank",
                      )
                    }
                  >
                    <ExternalLink className="size-4 mr-1.5" />
                    Preview Page
                  </Button>
                )}
              </div>
            </>
          ) : (
            <>
              <div>
                {step === 2 && (
                  <Button
                    variant="ghost"
                    onClick={() => setStep(1)}
                    className="gap-1"
                  >
                    Go Back
                  </Button>
                )}
              </div>
              <div className="flex items-center gap-2">
                <Button variant="outline" onClick={onClose}>
                  Cancel
                </Button>
                {step === 1 ? (
                  <Button
                    onClick={() => setStep(2)}
                    disabled={!canProceedStep1}
                  >
                    Next: Custom Fields
                  </Button>
                ) : (
                  <Button
                    onClick={() => void handleSave()}
                    disabled={saving || !canProceedStep1}
                  >
                    {saving ? "Creating..." : "Create Event Type"}
                  </Button>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

// ── Main Page ────────────────────────────────────────────────────────

export default function EventTypesPage() {
  const router = useRouter();
  const { state } = useAuth();
  const [eventTypes, setEventTypes] = React.useState<EventTypePublic[]>([]);
  const [availabilities, setAvailabilities] = React.useState<
    AvailabilityPublic[]
  >([]);
  const [search, setSearch] = React.useState("");
  const [showWizard, setShowWizard] = React.useState(false);
  const [username, setUsername] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    async function load() {
      const [types, avails, me] = await Promise.all([
        listEventTypes(),
        listAvailabilities(),
        apiFetch<{ username: string | null }>("/me"),
      ]);
      setEventTypes(types);
      setAvailabilities(avails);
      setUsername(me.username);
    }
    load().catch(console.error);
  }, [state.status]);

  const filtered = React.useMemo(() => {
    if (!search) return eventTypes;
    const q = search.toLowerCase();
    return eventTypes.filter((et) => et.title.toLowerCase().includes(q));
  }, [eventTypes, search]);

  async function handleDelete(id: string, e: React.MouseEvent) {
    e.stopPropagation();
    if (!confirm("Delete this event type? This cannot be undone.")) return;
    try {
      await deleteEventType(id);
      setEventTypes((prev) => prev.filter((et) => et.id !== id));
    } catch (err) {
      console.error(err);
    }
  }

  function copyLink(slug: string, e: React.MouseEvent) {
    e.stopPropagation();
    const url = username
      ? `${window.location.origin}/cal/${username}/${slug}`
      : slug;
    navigator.clipboard.writeText(url);
  }

  const durationLabel = (m: number) => (m >= 60 ? `${m / 60}h` : `${m}m`);

  return (
    <div className="flex h-full flex-col">
      <header className="flex items-center justify-between border-b border-border px-6 py-4">
        <div>
          <div className="flex items-center gap-2 text-sm text-muted-foreground">
            <Link href="/chat" className="hover:text-foreground">
              Home
            </Link>
            <span>/</span>
            <Link href="/calendar" className="hover:text-foreground">
              Calendar
            </Link>
            <span>/</span>
            <span className="text-foreground">Event Types</span>
          </div>
          <h1 className="mt-1 text-2xl font-bold">Event Types</h1>
          <p className="text-sm text-muted-foreground">
            Create events to share for people to book on your calendar.
          </p>
        </div>
        <Button onClick={() => setShowWizard(true)} className="gap-2">
          <Plus className="size-4" />
          New Event Type
        </Button>
      </header>

      <ScrollArea className="flex-1 min-h-0">
        <div className="mx-auto max-w-3xl p-6">
          {/* Search */}
          <div className="relative mb-4">
            <Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              placeholder="Search event types..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="h-9 pl-9"
            />
          </div>

          {/* Event type list */}
          <div className="space-y-3">
            {filtered.map((et) => {
              const publicUrl = username
                ? `${typeof window !== "undefined" ? window.location.origin : ""}/cal/${username}/${et.slug}`
                : null;
              return (
                <div
                  key={et.id}
                  role="button"
                  tabIndex={0}
                  onClick={() => router.push(`/calendar/event-types/${et.id}`)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter")
                      router.push(`/calendar/event-types/${et.id}`);
                  }}
                  className="group rounded-lg border border-border p-4 cursor-pointer transition-all duration-200 ease-out hover:-translate-y-0.5 hover:shadow-md hover:border-primary/20 hover:bg-accent/50"
                >
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-semibold">{et.title}</span>
                      <span className="flex items-center gap-1 rounded-full bg-muted px-2 py-0.5 text-xs text-muted-foreground">
                        <Clock className="size-3" />
                        {durationLabel(et.durationMinutes)}
                      </span>
                    </div>
                    <div className="flex items-center gap-1 opacity-0 transition-opacity group-hover:opacity-100">
                      <Link
                        href={`/calendar/event-types/${et.id}`}
                        onClick={(e) => e.stopPropagation()}
                        className="rounded p-1.5 hover:bg-muted"
                        title="Edit"
                      >
                        <ExternalLink className="size-4 text-muted-foreground" />
                      </Link>
                      <button
                        onClick={(e) => void handleDelete(et.id, e)}
                        className="rounded p-1.5 hover:bg-muted"
                        title="Delete"
                      >
                        <Trash2 className="size-4 text-muted-foreground hover:text-destructive" />
                      </button>
                    </div>
                  </div>

                  {/* Public URL row */}
                  <div className="mt-2 flex items-center gap-2">
                    {publicUrl ? (
                      <>
                        <div className="flex flex-1 items-center gap-1.5 min-w-0 rounded-md border border-border bg-muted/40 px-2.5 py-1.5">
                          <Globe className="size-3.5 shrink-0 text-muted-foreground" />
                          <span className="truncate text-xs text-muted-foreground">
                            {publicUrl}
                          </span>
                        </div>
                        <Button
                          variant="outline"
                          size="sm"
                          className="shrink-0 h-8 gap-1.5 text-xs"
                          onClick={(e) => copyLink(et.slug, e)}
                        >
                          <Copy className="size-3.5" />
                          Copy Link
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          className="shrink-0 h-8 text-xs"
                          onClick={(e) => {
                            e.stopPropagation();
                            window.open(publicUrl, "_blank");
                          }}
                        >
                          <ExternalLink className="size-3.5" />
                        </Button>
                      </>
                    ) : (
                      <div className="flex items-center gap-1.5 rounded-md border border-dashed border-orange-500/40 bg-orange-500/5 px-2.5 py-1.5">
                        <Globe className="size-3.5 shrink-0 text-orange-500" />
                        <span className="text-xs text-orange-500">
                          Set up your username in{" "}
                          <Link
                            href="/calendar"
                            onClick={(e) => e.stopPropagation()}
                            className="underline"
                          >
                            Calendar settings
                          </Link>{" "}
                          to get a public link
                        </span>
                      </div>
                    )}
                  </div>
                </div>
              );
            })}
            {filtered.length === 0 && (
              <p className="py-12 text-center text-sm text-muted-foreground">
                {search
                  ? "No event types match your search"
                  : "No event types yet. Create one to get started."}
              </p>
            )}
          </div>
        </div>
      </ScrollArea>

      {/* Wizard Modal */}
      <CreateEventWizard
        open={showWizard}
        onClose={() => setShowWizard(false)}
        onCreated={(et) => {
          setEventTypes((prev) => [et, ...prev]);
        }}
        availabilities={availabilities}
        username={username}
      />
    </div>
  );
}
