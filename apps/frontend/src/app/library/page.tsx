"use client";

import Link from "next/link";
import * as React from "react";

import { useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Separator } from "@/components/ui/separator";
import { Textarea } from "@/components/ui/textarea";
import { useAuth } from "@/features/auth/hooks/auth-context";
import { createConversation } from "@/features/chat/api/chat-api";
import { addTemplateToWorkspace, listAgentLibrary, publishTemplate } from "@/features/library/api/library-api";
import type { AgentTemplatePublic } from "@/features/library/types/library-types";

export default function LibraryPage(): React.JSX.Element {
  const router = useRouter();
  const { state } = useAuth();

  const [items, setItems] = React.useState<AgentTemplatePublic[]>([]);
  const [error, setError] = React.useState<string | null>(null);
  const [isBusy, setIsBusy] = React.useState(false);

  const [name, setName] = React.useState("");
  const [description, setDescription] = React.useState("");
  const [systemPrompt, setSystemPrompt] = React.useState("");

  async function reload() {
    setItems(await listAgentLibrary());
  }

  React.useEffect(() => {
    if (state.status === "unauthenticated") router.replace("/login");
    if (state.status !== "authenticated") return;
    reload().catch((e) => setError(e instanceof Error ? e.message : "Failed to load"));
  }, [router, state.status]);

  async function onAdd(templateId: string) {
    setIsBusy(true);
    setError(null);
    try {
      const { agentId } = await addTemplateToWorkspace(templateId);
      const convo = await createConversation({ agentId, title: null });
      router.push(`/chat?agent=${agentId}&conversation=${convo.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to add");
    } finally {
      setIsBusy(false);
    }
  }

  async function onPublish() {
    const n = name.trim();
    const d = description.trim();
    if (!n || !d) return;
    setIsBusy(true);
    setError(null);
    try {
      await publishTemplate({
        name: n,
        description: d,
        systemPrompt: systemPrompt.trim() ? systemPrompt : null,
        defaultEnabledToolNames: [],
        defaultEnabledSkillNames: [],
        visibility: "public",
      });
      setName("");
      setDescription("");
      setSystemPrompt("");
      await reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to publish");
    } finally {
      setIsBusy(false);
    }
  }

  return (
    <div className="mx-auto flex min-h-screen w-full max-w-5xl flex-col gap-4 p-4">
      <div className="flex items-center justify-between">
        <div className="space-y-1">
          <h1 className="text-lg font-semibold">Agent Library</h1>
          <p className="text-sm text-muted-foreground">Starter templates + public templates.</p>
        </div>
        <div className="flex items-center gap-2">
          <Dialog>
            <DialogTrigger asChild>
              <Button variant="secondary" disabled={isBusy}>
                Publish template
              </Button>
            </DialogTrigger>
            <DialogContent>
              <DialogHeader>
                <DialogTitle>Publish agent template</DialogTitle>
              </DialogHeader>
              <div className="grid gap-3">
                <div className="grid gap-2">
                  <Label htmlFor="tpl-name">Name</Label>
                  <Input id="tpl-name" value={name} onChange={(e) => setName(e.target.value)} />
                </div>
                <div className="grid gap-2">
                  <Label htmlFor="tpl-desc">Description</Label>
                  <Input id="tpl-desc" value={description} onChange={(e) => setDescription(e.target.value)} />
                </div>
                <div className="grid gap-2">
                  <Label htmlFor="tpl-prompt">System prompt (optional)</Label>
                  <Textarea
                    id="tpl-prompt"
                    value={systemPrompt}
                    onChange={(e) => setSystemPrompt(e.target.value)}
                    rows={6}
                  />
                </div>
                <Button onClick={() => void onPublish()} disabled={isBusy || !name.trim() || !description.trim()}>
                  Publish
                </Button>
              </div>
            </DialogContent>
          </Dialog>
          <Button variant="ghost" asChild>
            <Link href="/chat">Back</Link>
          </Button>
        </div>
      </div>

      <Card className="flex-1">
        <CardHeader>
          <CardTitle>Templates</CardTitle>
          <CardDescription>{items.length} templates</CardDescription>
        </CardHeader>
        <Separator />
        <ScrollArea className="h-[calc(100vh-160px)]">
          <CardContent className="grid gap-3 py-4">
            {items.map((t) => (
              <div key={t.id} className="rounded-md border p-3">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="truncate text-sm font-medium">{t.name}</div>
                    <div className="mt-1 text-sm text-muted-foreground">{t.description}</div>
                    <div className="mt-2 text-xs text-muted-foreground">{t.visibility}</div>
                  </div>
                  <Button size="sm" disabled={isBusy} onClick={() => void onAdd(t.id)}>
                    Add
                  </Button>
                </div>
              </div>
            ))}
            {error ? <p className="text-sm text-destructive">{error}</p> : null}
          </CardContent>
        </ScrollArea>
      </Card>
    </div>
  );
}

