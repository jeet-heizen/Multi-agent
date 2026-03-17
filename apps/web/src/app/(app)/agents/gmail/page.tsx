"use client";

import * as React from "react";
import Link from "next/link";
import {
  Mail,
  ChevronDown,
  ChevronUp,
  Plus,
  Trash2,
  Pencil,
  Check,
  X,
  Clock,
  Zap,
  PenLine,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import { Separator } from "@/components/ui/separator";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

import {
  getGmailAgentSettings,
  updateGmailAgentSettings,
  runGmailLabeling,
  runGmailDraftingAction,
  runGmailDraftingFollowup,
} from "@/features/gmail-agent/api/gmail-agent-api";
import type { GmailAgentSettings, LabelConfig } from "@/features/gmail-agent/types/gmail-agent-types";

// ─── helpers ────────────────────────────────────────────────────────────────

function formatDate(iso: string | null | undefined): string {
  if (!iso) return "Never";
  return new Date(iso).toLocaleString(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  });
}

// ─── Label editor row ────────────────────────────────────────────────────────

interface LabelRowProps {
  label: LabelConfig;
  onUpdate: (updated: LabelConfig) => void;
  onDelete: () => void;
}

function LabelRow({ label, onUpdate, onDelete }: LabelRowProps) {
  const [editing, setEditing] = React.useState(false);
  const [draft, setDraft] = React.useState(label);

  function save() {
    onUpdate(draft);
    setEditing(false);
  }

  function cancel() {
    setDraft(label);
    setEditing(false);
  }

  if (editing) {
    return (
      <div className="flex items-center gap-2 py-2">
        <input
          type="color"
          value={draft.color}
          onChange={(e) => setDraft({ ...draft, color: e.target.value })}
          className="size-5 shrink-0 cursor-pointer rounded-full border-0 bg-transparent p-0"
        />
        <Input
          value={draft.name}
          onChange={(e) => setDraft({ ...draft, name: e.target.value })}
          className="h-7 w-44 text-sm"
          placeholder="Label name"
        />
        <Input
          value={draft.description}
          onChange={(e) => setDraft({ ...draft, description: e.target.value })}
          className="h-7 flex-1 text-sm"
          placeholder="Description (optional)"
        />
        <button onClick={save} className="text-green-600 hover:text-green-700">
          <Check className="size-4" />
        </button>
        <button onClick={cancel} className="text-muted-foreground hover:text-foreground">
          <X className="size-4" />
        </button>
      </div>
    );
  }

  return (
    <div className="flex items-center gap-3 py-2 group">
      <span
        className="size-3 shrink-0 rounded-full"
        style={{ backgroundColor: label.color }}
      />
      <span className="text-sm font-medium flex-1">{label.name}</span>
      {label.description && (
        <span className="text-xs text-muted-foreground hidden sm:block">{label.description}</span>
      )}
      <Badge variant="outline" className="text-[10px] px-1.5 py-0 h-5">
        Default
      </Badge>
      <div className="flex items-center gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
        <button
          onClick={() => setEditing(true)}
          className="text-muted-foreground hover:text-foreground"
        >
          <Pencil className="size-3.5" />
        </button>
        <button onClick={onDelete} className="text-muted-foreground hover:text-destructive">
          <Trash2 className="size-3.5" />
        </button>
      </div>
    </div>
  );
}

// ─── Add-label form ──────────────────────────────────────────────────────────

interface AddLabelFormProps {
  onAdd: (label: LabelConfig) => void;
  onCancel: () => void;
}

function AddLabelForm({ onAdd, onCancel }: AddLabelFormProps) {
  const [draft, setDraft] = React.useState<LabelConfig>({
    name: "",
    color: "#6366f1",
    description: "",
  });

  function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!draft.name.trim()) return;
    onAdd(draft);
  }

  return (
    <form onSubmit={submit} className="flex items-center gap-2 py-2">
      <input
        type="color"
        value={draft.color}
        onChange={(e) => setDraft({ ...draft, color: e.target.value })}
        className="size-5 shrink-0 cursor-pointer rounded-full border-0 bg-transparent p-0"
      />
      <Input
        value={draft.name}
        onChange={(e) => setDraft({ ...draft, name: e.target.value })}
        className="h-7 w-44 text-sm"
        placeholder="Label name"
        autoFocus
      />
      <Input
        value={draft.description}
        onChange={(e) => setDraft({ ...draft, description: e.target.value })}
        className="h-7 flex-1 text-sm"
        placeholder="Description (optional)"
      />
      <Button type="submit" size="sm" className="h-7 px-3 text-xs">
        Add
      </Button>
      <button type="button" onClick={onCancel} className="text-muted-foreground hover:text-foreground">
        <X className="size-4" />
      </button>
    </form>
  );
}

// ─── Main page ───────────────────────────────────────────────────────────────

export default function GmailAgentPage() {
  const [settings, setSettings] = React.useState<GmailAgentSettings | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [saving, setSaving] = React.useState(false);
  const [saveMsg, setSaveMsg] = React.useState<string | null>(null);
  const [labelsExpanded, setLabelsExpanded] = React.useState(true);
  const [addingLabel, setAddingLabel] = React.useState(false);
  const [runMsg, setRunMsg] = React.useState<string | null>(null);
  const [running, setRunning] = React.useState<"labeling" | "action" | "followup" | null>(null);

  React.useEffect(() => {
    getGmailAgentSettings()
      .then(setSettings)
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  function update<K extends keyof GmailAgentSettings>(key: K, value: GmailAgentSettings[K]) {
    setSettings((s) => s ? { ...s, [key]: value } : s);
  }

  async function save() {
    if (!settings) return;
    setSaving(true);
    setSaveMsg(null);
    try {
      const updated = await updateGmailAgentSettings(settings);
      setSettings(updated);
      setSaveMsg("Settings saved.");
      setTimeout(() => setSaveMsg(null), 3000);
    } catch {
      setSaveMsg("Failed to save settings.");
    } finally {
      setSaving(false);
    }
  }

  async function handleRun(kind: "labeling" | "action" | "followup") {
    setRunning(kind);
    setRunMsg(null);
    try {
      // Save first so latest settings are used
      if (settings) await updateGmailAgentSettings(settings);
      const fn =
        kind === "labeling"
          ? runGmailLabeling
          : kind === "action"
          ? runGmailDraftingAction
          : runGmailDraftingFollowup;
      const result = await fn();
      setRunMsg(result.message);
      // Refresh to get updated lastProcessedAt
      const updated = await getGmailAgentSettings();
      setSettings(updated);
    } catch (e: unknown) {
      setRunMsg(e instanceof Error ? e.message : "Processing failed.");
    } finally {
      setRunning(null);
      setTimeout(() => setRunMsg(null), 6000);
    }
  }

  function updateLabel(index: number, updated: LabelConfig) {
    if (!settings) return;
    const labels = [...settings.labelingLabels];
    labels[index] = updated;
    update("labelingLabels", labels);
  }

  function deleteLabel(index: number) {
    if (!settings) return;
    update("labelingLabels", settings.labelingLabels.filter((_, i) => i !== index));
  }

  function addLabel(label: LabelConfig) {
    if (!settings) return;
    update("labelingLabels", [...settings.labelingLabels, label]);
    setAddingLabel(false);
  }

  // Label string arrays for drafting/followup (comma-separated input)
  const [draftingLabelInput, setDraftingLabelInput] = React.useState("");
  const [followupLabelInput, setFollowupLabelInput] = React.useState("");

  React.useEffect(() => {
    if (settings) {
      setDraftingLabelInput(settings.draftingLabels.join(", "));
      setFollowupLabelInput(settings.followupLabels.join(", "));
    }
  }, [settings?.draftingLabels.join(","), settings?.followupLabels.join(",")]); // eslint-disable-line

  function parseLabelList(raw: string): string[] {
    return raw
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
  }

  if (loading) {
    return (
      <div className="flex h-64 items-center justify-center text-muted-foreground text-sm">
        Loading...
      </div>
    );
  }

  if (!settings) {
    return (
      <div className="flex h-64 items-center justify-center text-muted-foreground text-sm">
        Failed to load Gmail Agent settings.
      </div>
    );
  }

  return (
    <div className="h-full overflow-y-auto">
    <div className="p-6 max-w-3xl mx-auto">
      {/* Breadcrumb */}
      <nav className="mb-4 flex items-center gap-1.5 text-sm text-muted-foreground">
        <Link href="/" className="hover:text-foreground">Home</Link>
        <span>/</span>
        <Link href="/agents" className="hover:text-foreground">Agents</Link>
        <span>/</span>
        <span className="text-foreground">Gmail Service</span>
      </nav>

      {/* Header */}
      <div className="mb-6 flex items-center gap-3">
        <Mail className="size-7 shrink-0" />
        <div>
          <h1 className="text-2xl font-bold leading-tight">Gmail Agent</h1>
          <p className="text-sm text-muted-foreground">
            Configure your Gmail automation settings with auto-labeling, auto-drafting, and custom prompts
          </p>
        </div>
      </div>

      {/* Run feedback */}
      {runMsg && (
        <div className="mb-4 rounded-lg border border-border bg-muted/50 px-4 py-3 text-sm">
          {runMsg}
        </div>
      )}

      {/* Tabs */}
      <Tabs defaultValue="labeling">
        <TabsList className="w-full mb-6">
          <TabsTrigger value="labeling" className="flex-1">Labeling</TabsTrigger>
          <TabsTrigger value="drafting" className="flex-1">Drafting</TabsTrigger>
        </TabsList>

        {/* ── LABELING TAB ─────────────────────────────────────────────── */}
        <TabsContent value="labeling" className="space-y-4">
          <Card className="border-border">
            <CardContent className="p-6 space-y-4">
              {/* Toggle */}
              <div className="flex items-center justify-between">
                <div className="flex-1">
                  <div className="flex items-center gap-2 mb-1">
                    <span className="text-sm font-semibold">Auto-Labeling Enabled</span>
                    <Badge
                      variant={settings.labelingEnabled ? "default" : "outline"}
                      className="text-[11px] h-5 px-2"
                    >
                      {settings.labelingEnabled ? "Enabled" : "Disabled"}
                    </Badge>
                  </div>
                  <p className="text-xs text-muted-foreground">
                    Automatically categorize your emails into actionable labels using AI
                  </p>
                </div>
                <Switch
                  checked={settings.labelingEnabled}
                  onCheckedChange={(v) => update("labelingEnabled", v)}
                />
              </div>

              <Separator />

              {/* Labels section */}
              <div>
                <button
                  onClick={() => setLabelsExpanded((v) => !v)}
                  className="flex w-full items-center justify-between text-sm font-medium"
                >
                  <span>Default Labels Created</span>
                  {labelsExpanded ? (
                    <ChevronUp className="size-4 text-muted-foreground" />
                  ) : (
                    <ChevronDown className="size-4 text-muted-foreground" />
                  )}
                </button>

                {labelsExpanded && (
                  <div className="mt-3 divide-y divide-border">
                    {settings.labelingLabels.map((lbl, i) => (
                      <LabelRow
                        key={i}
                        label={lbl}
                        onUpdate={(updated) => updateLabel(i, updated)}
                        onDelete={() => deleteLabel(i)}
                      />
                    ))}
                    {addingLabel ? (
                      <AddLabelForm
                        onAdd={addLabel}
                        onCancel={() => setAddingLabel(false)}
                      />
                    ) : (
                      <div className="pt-3">
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => setAddingLabel(true)}
                          className="h-7 gap-1.5 text-xs"
                        >
                          <Plus className="size-3.5" />
                          Add Label
                        </Button>
                      </div>
                    )}
                  </div>
                )}
              </div>

              <Separator />

              {/* Custom prompt */}
              <div className="space-y-1.5">
                <Label className="text-sm font-medium">Classification Prompt</Label>
                <Textarea
                  value={settings.labelingPrompt}
                  onChange={(e) => update("labelingPrompt", e.target.value)}
                  placeholder="Describe how emails should be classified into the labels above..."
                  rows={4}
                  className="text-sm resize-none"
                />
              </div>

              {/* Max emails + days back */}
              <div className="flex gap-4">
                <div className="flex-1 space-y-1.5">
                  <Label className="text-sm font-medium">Max Emails</Label>
                  <Input
                    type="number"
                    min={1}
                    max={500}
                    value={settings.labelingMaxEmails}
                    onChange={(e) => update("labelingMaxEmails", Number(e.target.value))}
                    className="text-sm"
                  />
                </div>
                <div className="flex-1 space-y-1.5">
                  <Label className="text-sm font-medium">Days Back</Label>
                  <Input
                    type="number"
                    min={1}
                    max={30}
                    value={settings.labelingDaysBack}
                    onChange={(e) => update("labelingDaysBack", Number(e.target.value))}
                    className="text-sm"
                  />
                </div>
              </div>

              {/* Last processed */}
              <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
                <Clock className="size-3.5" />
                <span>Last processed: {formatDate(settings.lastLabelingProcessedAt)}</span>
              </div>

              {/* Process now */}
              <div className="flex items-center justify-between pt-1">
                <div>
                  <p className="text-sm font-medium">Process Now</p>
                  <p className="text-xs text-muted-foreground">
                    Manually trigger auto-label processing for your inbox
                  </p>
                </div>
                <Button
                  size="sm"
                  onClick={() => handleRun("labeling")}
                  disabled={running === "labeling"}
                  className="gap-1.5"
                >
                  <Zap className="size-3.5" />
                  {running === "labeling" ? "Processing..." : "Process"}
                </Button>
              </div>
            </CardContent>
          </Card>
        </TabsContent>

        {/* ── DRAFTING TAB ─────────────────────────────────────────────── */}
        <TabsContent value="drafting" className="space-y-4">
          {/* Action-Needed Drafting */}
          <Card className="border-border">
            <CardContent className="p-6 space-y-4">
              <div className="flex items-center gap-2 mb-2">
                <PenLine className="size-4" />
                <span className="font-semibold text-sm">Auto-Drafting</span>
              </div>
              <p className="text-xs text-muted-foreground -mt-2">
                Automatically generate draft replies based on your conversation history and writing style
              </p>

              {/* Toggle */}
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <span className="text-sm font-medium">Auto-Drafting</span>
                  <Badge
                    variant={settings.draftingEnabled ? "default" : "outline"}
                    className="text-[11px] h-5 px-2"
                  >
                    {settings.draftingEnabled ? "Enabled" : "Disabled"}
                  </Badge>
                </div>
                <Switch
                  checked={settings.draftingEnabled}
                  onCheckedChange={(v) => update("draftingEnabled", v)}
                />
              </div>

              {/* Last processed */}
              <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
                <Clock className="size-3.5" />
                <span>Last processed: {formatDate(settings.lastDraftingProcessedAt)}</span>
              </div>

              <Separator />

              {/* Labels input */}
              <div className="space-y-1.5">
                <Label className="text-sm font-medium">Email Labels to Process</Label>
                <Input
                  value={draftingLabelInput}
                  onChange={(e) => {
                    setDraftingLabelInput(e.target.value);
                    update("draftingLabels", parseLabelList(e.target.value));
                  }}
                  placeholder="e.g. 01-Action Needed, Urgent"
                  className="text-sm"
                />
                <p className="text-xs text-muted-foreground">Comma-separated label names</p>
              </div>

              {/* Prompt */}
              <div className="space-y-1.5">
                <Label className="text-sm font-medium">Draft Reply Prompt</Label>
                <Textarea
                  value={settings.draftingPrompt}
                  onChange={(e) => update("draftingPrompt", e.target.value)}
                  placeholder="Instructions for how to draft replies (tone, format, key information to include)..."
                  rows={4}
                  className="text-sm resize-none"
                />
              </div>

              {/* Process now */}
              <div className="flex items-center justify-between pt-1">
                <div>
                  <p className="text-sm font-medium">Process Now</p>
                  <p className="text-xs text-muted-foreground">
                    Manually trigger auto-draft processing for Action Needed emails
                  </p>
                </div>
                <Button
                  size="sm"
                  onClick={() => handleRun("action")}
                  disabled={running === "action"}
                  className="gap-1.5"
                >
                  <Zap className="size-3.5" />
                  {running === "action" ? "Processing..." : "Process"}
                </Button>
              </div>
            </CardContent>
          </Card>

          {/* Follow-up Drafting */}
          <Card className="border-border">
            <CardContent className="p-6 space-y-4">
              <div className="flex items-center gap-2 mb-2">
                <PenLine className="size-4" />
                <span className="font-semibold text-sm">Follow-up Drafting</span>
              </div>
              <p className="text-xs text-muted-foreground -mt-2">
                Draft follow-ups for emails that haven&apos;t received a reply in 2+ days
              </p>

              {/* Toggle */}
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <span className="text-sm font-medium">Auto Follow-up</span>
                  <Badge
                    variant={settings.followupEnabled ? "default" : "outline"}
                    className="text-[11px] h-5 px-2"
                  >
                    {settings.followupEnabled ? "Enabled" : "Disabled"}
                  </Badge>
                </div>
                <Switch
                  checked={settings.followupEnabled}
                  onCheckedChange={(v) => update("followupEnabled", v)}
                />
              </div>

              {/* Last processed */}
              <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
                <Clock className="size-3.5" />
                <span>Last processed: {formatDate(settings.lastFollowupProcessedAt)}</span>
              </div>

              <Separator />

              {/* Labels input */}
              <div className="space-y-1.5">
                <Label className="text-sm font-medium">Email Labels to Process</Label>
                <Input
                  value={followupLabelInput}
                  onChange={(e) => {
                    setFollowupLabelInput(e.target.value);
                    update("followupLabels", parseLabelList(e.target.value));
                  }}
                  placeholder="e.g. 04-Awaiting Reply, Follow Up"
                  className="text-sm"
                />
                <p className="text-xs text-muted-foreground">Comma-separated label names</p>
              </div>

              {/* Prompt */}
              <div className="space-y-1.5">
                <Label className="text-sm font-medium">Follow-up Prompt</Label>
                <Textarea
                  value={settings.followupPrompt}
                  onChange={(e) => update("followupPrompt", e.target.value)}
                  placeholder="Instructions for how to write follow-up messages..."
                  rows={4}
                  className="text-sm resize-none"
                />
              </div>

              {/* Process now */}
              <div className="flex items-center justify-between pt-1">
                <div>
                  <p className="text-sm font-medium">Process Now</p>
                  <p className="text-xs text-muted-foreground">
                    Manually trigger follow-up draft processing
                  </p>
                </div>
                <Button
                  size="sm"
                  onClick={() => handleRun("followup")}
                  disabled={running === "followup"}
                  className="gap-1.5"
                >
                  <Zap className="size-3.5" />
                  {running === "followup" ? "Processing..." : "Process"}
                </Button>
              </div>
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>

      {/* ── Shared settings ─────────────────────────────────────────────── */}
      <div className="mt-6 space-y-4">
        <Separator />
        <h2 className="text-sm font-semibold">Shared Settings</h2>

        <div className="space-y-1.5">
          <Label className="text-sm font-medium">Your Name</Label>
          <Input
            value={settings.userName}
            onChange={(e) => update("userName", e.target.value)}
            placeholder="Used to sign drafts (e.g. John Doe)"
            className="text-sm"
          />
        </div>

        <div className="space-y-1.5">
          <Label className="text-sm font-medium">Memories / Context</Label>
          <Textarea
            value={settings.memories}
            onChange={(e) => update("memories", e.target.value)}
            placeholder="Background information about you that helps AI write better drafts (role, communication style, company, etc.)..."
            rows={4}
            className="text-sm resize-none"
          />
        </div>

        <div className="flex items-center justify-between pt-1">
          {saveMsg && (
            <p className="text-sm text-muted-foreground">{saveMsg}</p>
          )}
          {!saveMsg && <span />}
          <Button onClick={save} disabled={saving}>
            {saving ? "Saving..." : "Save Settings"}
          </Button>
        </div>
      </div>
    </div>
    </div>
  );
}
