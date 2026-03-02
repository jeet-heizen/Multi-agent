"use client";

import Link from "next/link";
import * as React from "react";

import { useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Textarea } from "@/components/ui/textarea";
import { useAuth } from "@/features/auth/hooks/auth-context";
import {
  createUserTool,
  deleteUserTool,
  listUserTools,
  updateUserTool,
} from "@/features/user-tools/api/user-tools-api";
import type { UserToolPublic, UserToolImplementationType } from "@/features/user-tools/types/user-tool-types";

type ParamRow = { id: string; name: string; type: string; required: boolean; description: string };

function schemaToParams(schema: Record<string, unknown>): ParamRow[] {
  const props = (schema.properties as Record<string, { type?: string; description?: string }>) || {};
  const required = new Set((schema.required as string[]) || []);
  return Object.entries(props).map(([name, spec]) => ({
    id: crypto.randomUUID(),
    name,
    type: spec?.type ?? "string",
    required: required.has(name),
    description: spec?.description ?? "",
  }));
}

function paramsToSchema(params: ParamRow[]): Record<string, unknown> {
  const properties: Record<string, { type: string; description?: string }> = {};
  const required: string[] = [];
  for (const p of params) {
    const n = p.name.trim();
    if (!n) continue;
    properties[n] = { type: p.type || "string", description: p.description.trim() || undefined };
    if (p.required) required.push(n);
  }
  return { type: "object", properties, required };
}

export default function ToolBuilderPage(): React.JSX.Element {
  const router = useRouter();
  const { state } = useAuth();

  const [tools, setTools] = React.useState<UserToolPublic[]>([]);
  const [error, setError] = React.useState<string | null>(null);
  const [isBusy, setIsBusy] = React.useState(false);
  const [dialogOpen, setDialogOpen] = React.useState(false);
  const [editingId, setEditingId] = React.useState<string | null>(null);

  const [name, setName] = React.useState("");
  const [description, setDescription] = React.useState("");
  const [implementationType, setImplementationType] = React.useState<UserToolImplementationType>("webhook");
  const [webhookUrl, setWebhookUrl] = React.useState("");
  const [webhookMethod, setWebhookMethod] = React.useState("POST");
  const [webhookHeadersJson, setWebhookHeadersJson] = React.useState("");
  const [scriptBody, setScriptBody] = React.useState("");
  const [scriptLanguage, setScriptLanguage] = React.useState("python3");
  const [parameters, setParameters] = React.useState<ParamRow[]>([]);

  async function reload() {
    setTools(await listUserTools());
  }

  React.useEffect(() => {
    if (state.status === "unauthenticated") router.replace("/login");
    if (state.status !== "authenticated") return;
    reload().catch((e) => setError(e instanceof Error ? e.message : "Failed to load"));
  }, [router, state.status]);

  function resetForm() {
    setName("");
    setDescription("");
    setImplementationType("webhook");
    setWebhookUrl("");
    setWebhookMethod("POST");
    setWebhookHeadersJson("");
    setScriptBody("");
    setScriptLanguage("python3");
    setParameters([]);
    setEditingId(null);
  }

  function openCreate() {
    resetForm();
    setDialogOpen(true);
  }

  function openEdit(tool: UserToolPublic) {
    setEditingId(tool.id);
    setName(tool.name);
    setDescription(tool.description);
    setImplementationType(tool.implementationType);
    setWebhookUrl(tool.webhookUrl ?? "");
    setWebhookMethod(tool.webhookMethod ?? "POST");
    setWebhookHeadersJson(
      tool.webhookHeaders ? JSON.stringify(tool.webhookHeaders, null, 2) : "",
    );
    setScriptBody(tool.scriptBody ?? "");
    setScriptLanguage(tool.scriptLanguage ?? "python3");
    setParameters(
      schemaToParams((tool.parametersSchema as Record<string, unknown>) || {}),
    );
    setDialogOpen(true);
  }

  function addParameter() {
    setParameters((prev) => [
      ...prev,
      { id: crypto.randomUUID(), name: "", type: "string", required: false, description: "" },
    ]);
  }

  function updateParameter(id: string, updates: Partial<ParamRow>) {
    setParameters((prev) =>
      prev.map((p) => (p.id === id ? { ...p, ...updates } : p)),
    );
  }

  function removeParameter(id: string) {
    setParameters((prev) => prev.filter((p) => p.id !== id));
  }

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    const n = name.trim();
    const d = description.trim();
    if (!n || !d) return;
    if (implementationType === "webhook" && !webhookUrl.trim()) {
      setError("Webhook URL is required.");
      return;
    }
    if (implementationType === "script" && !scriptBody.trim()) {
      setError("Script body is required.");
      return;
    }

    let headers: Record<string, string> | null = null;
    if (webhookHeadersJson.trim()) {
      try {
        headers = JSON.parse(webhookHeadersJson) as Record<string, string>;
      } catch {
        setError("Invalid JSON for headers.");
        return;
      }
    }

    const parametersSchema = paramsToSchema(parameters);

    setIsBusy(true);
    setError(null);
    try {
      if (editingId) {
        await updateUserTool(editingId, {
          name: n,
          description: d,
          parametersSchema,
          implementationType,
          webhookUrl: implementationType === "webhook" ? webhookUrl.trim() : null,
          webhookMethod: implementationType === "webhook" ? webhookMethod : null,
          webhookHeaders: implementationType === "webhook" ? headers : null,
          scriptBody: implementationType === "script" ? scriptBody.trim() : null,
          scriptLanguage: implementationType === "script" ? scriptLanguage : null,
        });
      } else {
        await createUserTool({
          name: n,
          description: d,
          parametersSchema,
          implementationType,
          webhookUrl: implementationType === "webhook" ? webhookUrl.trim() : null,
          webhookMethod: implementationType === "webhook" ? webhookMethod : null,
          webhookHeaders: implementationType === "webhook" ? headers : null,
          scriptBody: implementationType === "script" ? scriptBody.trim() : null,
          scriptLanguage: implementationType === "script" ? scriptLanguage : null,
        });
      }
      setDialogOpen(false);
      resetForm();
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save");
    } finally {
      setIsBusy(false);
    }
  }

  async function onDelete(toolId: string) {
    if (!confirm("Delete this tool? Agents using it will no longer have access.")) return;
    setIsBusy(true);
    setError(null);
    try {
      await deleteUserTool(toolId);
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete");
    } finally {
      setIsBusy(false);
    }
  }

  return (
    <div className="mx-auto flex min-h-screen w-full max-w-3xl flex-col gap-4 p-4">
      <div className="flex items-center justify-between">
        <div className="space-y-1">
          <h1 className="text-lg font-semibold">Tool builder</h1>
          <p className="text-sm text-muted-foreground">
            Create custom tools (webhook or script) and assign them to agents.
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="ghost" asChild>
            <Link href="/agents">Agents</Link>
          </Button>
          <Button variant="ghost" asChild>
            <Link href="/chat">Back</Link>
          </Button>
        </div>
      </div>

      {error ? <p className="text-sm text-destructive">{error}</p> : null}

      <Dialog open={dialogOpen} onOpenChange={setDialogOpen}>
        <DialogTrigger asChild>
          <Button onClick={openCreate}>Create tool</Button>
        </DialogTrigger>
        <DialogContent className="max-h-[90vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle>{editingId ? "Edit tool" : "Create tool"}</DialogTitle>
          </DialogHeader>
          <form onSubmit={(e) => void onSubmit(e)} className="grid gap-4">
            <div className="grid gap-2">
              <Label htmlFor="tool-name">Name</Label>
              <Input
                id="tool-name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. my_webhook"
                disabled={!!editingId}
              />
              <p className="text-xs text-muted-foreground">
                Lowercase letters, numbers, underscores only. Cannot change after create.
              </p>
            </div>
            <div className="grid gap-2">
              <Label htmlFor="tool-desc">Description</Label>
              <Textarea
                id="tool-desc"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                rows={2}
                placeholder="What this tool does (shown to the agent)."
              />
            </div>
            <div className="grid gap-2">
              <Label>Implementation</Label>
              <select
                value={implementationType}
                onChange={(e) => setImplementationType(e.target.value as UserToolImplementationType)}
                className="flex h-9 w-full rounded-md border border-input bg-transparent px-3 py-1 text-sm shadow-sm"
              >
                <option value="webhook">Webhook (HTTP)</option>
                <option value="script">Script (sandbox)</option>
              </select>
            </div>

            <div className="grid gap-2">
              <Label>Input parameters</Label>
              <p className="text-xs text-muted-foreground">
                Define the inputs the agent must provide. For webhooks these become the request body; for scripts they are passed as JSON on stdin.
              </p>
              <div className="space-y-2 rounded-md border p-3">
                {parameters.map((p) => (
                  <div key={p.id} className="grid grid-cols-[1fr_1fr_auto_1fr_auto] gap-2 items-start">
                    <Input
                      placeholder="param_name"
                      value={p.name}
                      onChange={(e) => updateParameter(p.id, { name: e.target.value })}
                      className="font-mono text-sm"
                    />
                    <select
                      value={p.type}
                      onChange={(e) => updateParameter(p.id, { type: e.target.value })}
                      className="flex h-9 rounded-md border border-input bg-transparent px-2 text-sm"
                    >
                      <option value="string">string</option>
                      <option value="number">number</option>
                      <option value="integer">integer</option>
                      <option value="boolean">boolean</option>
                      <option value="object">object</option>
                      <option value="array">array</option>
                    </select>
                    <label className="flex items-center gap-1.5 text-sm whitespace-nowrap">
                      <input
                        type="checkbox"
                        checked={p.required}
                        onChange={(e) => updateParameter(p.id, { required: e.target.checked })}
                      />
                      Required
                    </label>
                    <Input
                      placeholder="Description for agent"
                      value={p.description}
                      onChange={(e) => updateParameter(p.id, { description: e.target.value })}
                      className="text-sm"
                    />
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => removeParameter(p.id)}
                    >
                      Remove
                    </Button>
                  </div>
                ))}
                <Button type="button" variant="outline" size="sm" onClick={addParameter}>
                  Add parameter
                </Button>
              </div>
            </div>

            {implementationType === "webhook" ? (
              <>
                <div className="grid gap-2">
                  <Label htmlFor="webhook-url">URL</Label>
                  <Input
                    id="webhook-url"
                    type="url"
                    value={webhookUrl}
                    onChange={(e) => setWebhookUrl(e.target.value)}
                    placeholder="https://..."
                  />
                </div>
                <div className="grid gap-2">
                  <Label htmlFor="webhook-method">Method</Label>
                  <select
                    id="webhook-method"
                    value={webhookMethod}
                    onChange={(e) => setWebhookMethod(e.target.value)}
                    className="flex h-9 w-full rounded-md border border-input bg-transparent px-3 py-1 text-sm shadow-sm"
                  >
                    <option value="GET">GET</option>
                    <option value="POST">POST</option>
                    <option value="PUT">PUT</option>
                    <option value="PATCH">PATCH</option>
                    <option value="DELETE">DELETE</option>
                  </select>
                </div>
                <div className="grid gap-2">
                  <Label htmlFor="webhook-headers">Headers (optional JSON)</Label>
                  <Textarea
                    id="webhook-headers"
                    value={webhookHeadersJson}
                    onChange={(e) => setWebhookHeadersJson(e.target.value)}
                    rows={3}
                    placeholder='{"Authorization": "Bearer ..."}'
                    className="font-mono text-sm"
                  />
                </div>
              </>
            ) : (
              <>
                <div className="grid gap-2">
                  <Label htmlFor="script-lang">Language</Label>
                  <select
                    id="script-lang"
                    value={scriptLanguage}
                    onChange={(e) => setScriptLanguage(e.target.value)}
                    className="flex h-9 w-full rounded-md border border-input bg-transparent px-3 py-1 text-sm shadow-sm"
                  >
                    <option value="python3">Python 3</option>
                    <option value="shell">Shell</option>
                  </select>
                </div>
                <div className="grid gap-2">
                  <Label htmlFor="script-body">Script body</Label>
                  <Textarea
                    id="script-body"
                    value={scriptBody}
                    onChange={(e) => setScriptBody(e.target.value)}
                    rows={8}
                    placeholder={'# Input params (from above) are passed as JSON on stdin.\n# Example (Python): import sys,json; d=json.load(sys.stdin); print(d["param_name"])\n# Print a JSON object to stdout as the result.'}
                    className="font-mono text-sm"
                  />
                </div>
              </>
            )}

            <div className="flex justify-end gap-2">
              <Button type="button" variant="outline" onClick={() => setDialogOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" disabled={isBusy}>
                {editingId ? "Save" : "Create"}
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>

      <Card className="flex-1">
        <CardHeader>
          <CardTitle>Your custom tools</CardTitle>
          <CardDescription>
            {tools.length} tool{tools.length !== 1 ? "s" : ""}. Enable them per agent on the Agents page.
          </CardDescription>
        </CardHeader>
        <ScrollArea className="h-[calc(100vh-280px)]">
          <CardContent className="grid gap-3 py-4">
            {tools.length === 0 ? (
              <p className="py-6 text-center text-sm text-muted-foreground">
                No custom tools yet. Create one to use with your agents.
              </p>
            ) : (
              tools.map((t) => (
                <div
                  key={t.id}
                  className="flex items-start justify-between gap-3 rounded-md border p-3"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2 text-sm font-medium">
                      {t.name}
                      <span className="rounded bg-primary/20 px-1.5 py-0.5 text-xs text-primary">
                        {t.implementationType}
                      </span>
                    </div>
                    <p className="mt-1 text-sm text-muted-foreground">{t.description}</p>
                  </div>
                  <div className="flex shrink-0 gap-2">
                    <Button variant="outline" size="sm" onClick={() => openEdit(t)} disabled={isBusy}>
                      Edit
                    </Button>
                    <Button
                      variant="destructive"
                      size="sm"
                      onClick={() => void onDelete(t.id)}
                      disabled={isBusy}
                    >
                      Delete
                    </Button>
                  </div>
                </div>
              ))
            )}
          </CardContent>
        </ScrollArea>
      </Card>
    </div>
  );
}
