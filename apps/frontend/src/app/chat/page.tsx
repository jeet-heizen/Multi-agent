"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";

import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Separator } from "@/components/ui/separator";
import { Textarea } from "@/components/ui/textarea";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import rehypeHighlight from "rehype-highlight";
import { useAuth } from "@/features/auth/hooks/auth-context";
import { createAgent, listAgents } from "@/features/agents/api/agents-api";
import type { AgentPublic } from "@/features/agents/types/agents-types";
import {
  createConversation,
  listConversations,
  listMessages,
  runTurnStream,
} from "@/features/chat/api/chat-api";
import type { ActivityItemRaw, ConversationPublic, MessagePublic } from "@/features/chat/types/chat-types";

type ActivityItem =
  | { kind: "tool_start"; tool: string; ts: number }
  | { kind: "tool_end"; tool: string; ts: number }
  | { kind: "delegate_start"; agent: string; task: string; ts: number }
  | { kind: "delegate_end"; agent: string; ts: number };

function ActivityLog({ items }: { items: ActivityItem[] }) {
  const [expanded, setExpanded] = React.useState(false);
  if (items.length === 0) return null;

  const summary = React.useMemo(() => {
    const tools = new Set<string>();
    const agents = new Set<string>();
    for (const item of items) {
      if (item.kind === "tool_start" || item.kind === "tool_end") tools.add(item.tool);
      if (item.kind === "delegate_start" || item.kind === "delegate_end") agents.add(item.agent);
    }
    const parts: string[] = [];
    if (tools.size > 0) parts.push(`${tools.size} tool${tools.size > 1 ? "s" : ""}`);
    if (agents.size > 0) parts.push(`${agents.size} agent${agents.size > 1 ? "s" : ""}`);
    return `Used ${parts.join(" and ")}`;
  }, [items]);

  return (
    <div className="my-2 rounded-md border border-border/60 bg-muted/30 text-xs">
      <button
        className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-muted-foreground hover:text-foreground"
        onClick={() => setExpanded((v) => !v)}
      >
        <span className={`inline-block transition-transform ${expanded ? "rotate-90" : ""}`}>&#9654;</span>
        <span>{summary}</span>
      </button>
      {expanded && (
        <div className="border-t border-border/40 px-3 py-2 space-y-1">
          {items.map((item, i) => (
            <div key={i} className="flex items-center gap-2 text-muted-foreground">
              {item.kind === "tool_start" && (
                <>
                  <span className="inline-block h-1.5 w-1.5 rounded-full bg-yellow-500" />
                  <span>Calling <span className="font-mono text-foreground">{item.tool}</span></span>
                </>
              )}
              {item.kind === "tool_end" && (
                <>
                  <span className="inline-block h-1.5 w-1.5 rounded-full bg-green-500" />
                  <span><span className="font-mono text-foreground">{item.tool}</span> completed</span>
                </>
              )}
              {item.kind === "delegate_start" && (
                <>
                  <span className="inline-block h-1.5 w-1.5 rounded-full bg-blue-500" />
                  <span>Delegating to <span className="font-semibold text-foreground">{item.agent}</span>: {item.task.slice(0, 120)}{item.task.length > 120 ? "…" : ""}</span>
                </>
              )}
              {item.kind === "delegate_end" && (
                <>
                  <span className="inline-block h-1.5 w-1.5 rounded-full bg-green-500" />
                  <span><span className="font-semibold text-foreground">{item.agent}</span> finished</span>
                </>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function rawToActivityItem(raw: ActivityItemRaw): ActivityItem | null {
  switch (raw.type) {
    case "tool_start":
      return raw.tool ? { kind: "tool_start", tool: raw.tool, ts: 0 } : null;
    case "tool_end":
      return raw.tool ? { kind: "tool_end", tool: raw.tool, ts: 0 } : null;
    case "delegate_start":
      return raw.agent ? { kind: "delegate_start", agent: raw.agent, task: raw.task ?? "", ts: 0 } : null;
    case "delegate_end":
      return raw.agent ? { kind: "delegate_end", agent: raw.agent, ts: 0 } : null;
    default:
      return null;
  }
}

function buildActivitiesMap(msgs: MessagePublic[]): Record<string, ActivityItem[]> {
  const map: Record<string, ActivityItem[]> = {};
  for (const m of msgs) {
    const raw = m.metadata?.activities;
    if (!raw || raw.length === 0) continue;
    const items = raw.map(rawToActivityItem).filter((x): x is ActivityItem => x !== null);
    if (items.length > 0) map[m.id] = items;
  }
  return map;
}

function pickDefaultAgent(agents: AgentPublic[]): AgentPublic | null {
  const main = agents.find((a) => a.kind === "main");
  return main ?? agents[0] ?? null;
}

function ChatInner(): React.JSX.Element {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { state, logout } = useAuth();

  const [agents, setAgents] = React.useState<AgentPublic[]>([]);
  const [conversations, setConversations] = React.useState<ConversationPublic[]>([]);
  const [selectedAgentId, setSelectedAgentId] = React.useState<string | null>(null);
  const [selectedConversationId, setSelectedConversationId] = React.useState<string | null>(null);
  const [messages, setMessages] = React.useState<MessagePublic[]>([]);
  const [draft, setDraft] = React.useState("");
  const [isRunning, setIsRunning] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [activitiesMap, setActivitiesMap] = React.useState<Record<string, ActivityItem[]>>({});

  const [newAgentName, setNewAgentName] = React.useState("");

  React.useEffect(() => {
    if (state.status === "unauthenticated") router.replace("/login");
  }, [router, state.status]);

  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    setError(null);

    async function load() {
      const [a, c] = await Promise.all([listAgents(), listConversations()]);
      setAgents(a);
      setConversations(c);

      const requestedConversationId = searchParams.get("conversation");
      if (requestedConversationId) {
        const convo = c.find((x) => x.id === requestedConversationId) ?? null;
        if (convo) {
          setSelectedAgentId(convo.agentId);
          setSelectedConversationId(convo.id);
          const msgs = await listMessages(convo.id);
          setMessages(msgs);
          setActivitiesMap(buildActivitiesMap(msgs));
          return;
        }
      }

      const requestedAgentId = searchParams.get("agent");
      const requestedAgent = requestedAgentId ? a.find((x) => x.id === requestedAgentId) ?? null : null;
      const defaultAgent = requestedAgent ?? pickDefaultAgent(a);
      if (!defaultAgent) return;
      setSelectedAgentId(defaultAgent.id);

      const convoForAgent = c.find((x) => x.agentId === defaultAgent.id) ?? null;
      if (convoForAgent) {
        setSelectedConversationId(convoForAgent.id);
        const msgs = await listMessages(convoForAgent.id);
        setMessages(msgs);
        setActivitiesMap(buildActivitiesMap(msgs));
        router.replace(`/chat?agent=${defaultAgent.id}&conversation=${convoForAgent.id}`);
        return;
      }

      const created = await createConversation({ agentId: defaultAgent.id, title: null });
      setConversations((prev) => [created, ...prev]);
      setSelectedConversationId(created.id);
      setMessages([]);
      router.replace(`/chat?agent=${defaultAgent.id}&conversation=${created.id}`);
    }

    load().catch((e) => setError(e instanceof Error ? e.message : "Failed to load"));
  }, [router, searchParams, state.status]);

  const visibleConversations = React.useMemo(() => {
    if (!selectedAgentId) return [];
    return conversations.filter((c) => c.agentId === selectedAgentId);
  }, [conversations, selectedAgentId]);

  async function onSelectConversation(conversationId: string) {
    setSelectedConversationId(conversationId);
    setError(null);
    try {
      const msgs = await listMessages(conversationId);
      setMessages(msgs);
      setActivitiesMap(buildActivitiesMap(msgs));
      const convo = conversations.find((x) => x.id === conversationId) ?? null;
      if (convo) {
        setSelectedAgentId(convo.agentId);
        router.replace(`/chat?agent=${convo.agentId}&conversation=${convo.id}`);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load messages");
    }
  }

  async function onSend() {
    if (!selectedConversationId) return;
    const content = draft.trim();
    if (!content) return;
    setDraft("");
    setError(null);

    const tempUser: MessagePublic = {
      id: `temp-user-${Date.now()}`,
      role: "user",
      content,
      createdAt: new Date().toISOString(),
    };
    const tempAssistant: MessagePublic = {
      id: `temp-assistant-${Date.now()}`,
      role: "assistant",
      content: "",
      createdAt: new Date().toISOString(),
    };

    const tempId = tempAssistant.id;
    setMessages((prev) => [...prev, tempUser, tempAssistant]);
    setIsRunning(true);
    setActivitiesMap((prev) => ({ ...prev, [tempId]: [] }));

    const pushActivity = (item: ActivityItem) => {
      setActivitiesMap((prev) => ({ ...prev, [tempId]: [...(prev[tempId] ?? []), item] }));
    };

    try {
      let acc = "";
      for await (const ev of runTurnStream({ conversationId: selectedConversationId, content })) {
        if (ev.type === "token") {
          acc += ev.value;
          setMessages((prev) =>
            prev.map((m) => (m.id === tempId ? { ...m, content: acc } : m)),
          );
        } else if (ev.type === "replace") {
          acc = ev.value;
          setMessages((prev) =>
            prev.map((m) => (m.id === tempId ? { ...m, content: acc } : m)),
          );
        } else if (ev.type === "title") {
          const newTitle = ev.value;
          setConversations((prev) =>
            prev.map((c) => (c.id === selectedConversationId ? { ...c, title: newTitle } : c)),
          );
        } else if (ev.type === "tool_start") {
          pushActivity({ kind: "tool_start", tool: ev.tool, ts: Date.now() });
        } else if (ev.type === "tool_end") {
          pushActivity({ kind: "tool_end", tool: ev.tool, ts: Date.now() });
        } else if (ev.type === "delegate_start") {
          pushActivity({ kind: "delegate_start", agent: ev.agent, task: ev.task, ts: Date.now() });
        } else if (ev.type === "delegate_end") {
          pushActivity({ kind: "delegate_end", agent: ev.agent, ts: Date.now() });
        }
      }

      const freshMessages = await listMessages(selectedConversationId);
      setMessages(freshMessages);

      // Build activities from persisted metadata, merge with any prior entries
      const persisted = buildActivitiesMap(freshMessages);
      setActivitiesMap((prev) => {
        const { [tempId]: _, ...rest } = prev;
        return { ...rest, ...persisted };
      });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to run turn");
    } finally {
      setIsRunning(false);
    }
  }

  async function onNewChat() {
    if (!selectedAgentId) return;
    setError(null);
    try {
      const convo = await createConversation({ agentId: selectedAgentId, title: null });
      setConversations((prev) => [convo, ...prev]);
      setSelectedConversationId(convo.id);
      setMessages([]);
      router.replace(`/chat?agent=${selectedAgentId}&conversation=${convo.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to create conversation");
    }
  }

  async function onCreateAgent() {
    const name = newAgentName.trim();
    if (!name) return;
    setNewAgentName("");
    setError(null);
    try {
      const created = await createAgent({ name, kind: "sub" });
      setAgents((prev) => [...prev, created]);
      setSelectedAgentId(created.id);

      const convo = await createConversation({ agentId: created.id, title: null });
      setConversations((prev) => [convo, ...prev]);
      setSelectedConversationId(convo.id);
      setMessages([]);
      router.replace(`/chat?agent=${created.id}&conversation=${convo.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to create agent");
    }
  }

  return (
    <div className="grid min-h-screen grid-cols-[280px_1fr]">
      <aside className="border-r bg-card">
        <div className="flex items-center justify-between p-4">
          <div className="text-sm font-medium">Agents</div>
          <Dialog>
            <DialogTrigger asChild>
              <Button size="sm" variant="secondary">
                New
              </Button>
            </DialogTrigger>
            <DialogContent>
              <DialogHeader>
                <DialogTitle>Create sub-agent</DialogTitle>
              </DialogHeader>
              <div className="grid gap-3">
                <Input
                  placeholder="Agent name"
                  value={newAgentName}
                  onChange={(e) => setNewAgentName(e.target.value)}
                />
                <Button onClick={() => void onCreateAgent()}>Create</Button>
              </div>
            </DialogContent>
          </Dialog>
        </div>
        <Separator />
        <ScrollArea className="h-[calc(100vh-57px)]">
          <div className="p-2">
            {agents.map((a) => (
              <button
                key={a.id}
                className={[
                  "flex w-full items-center justify-between rounded-md px-3 py-2 text-left text-sm",
                  selectedAgentId === a.id ? "bg-accent text-accent-foreground" : "hover:bg-accent/50",
                ].join(" ")}
                onClick={() => {
                  setSelectedAgentId(a.id);
                  const first = conversations.find((c) => c.agentId === a.id) ?? null;
                  if (first) void onSelectConversation(first.id);
                }}
              >
                <span className="truncate">{a.name}</span>
                <span className="text-xs text-muted-foreground">{a.kind}</span>
              </button>
            ))}
          </div>
        </ScrollArea>
      </aside>

      <main className="flex min-h-screen flex-col">
        <header className="flex items-center justify-between border-b p-4">
          <div className="text-sm text-muted-foreground">
            {state.status === "authenticated" ? state.user.email : ""}
          </div>
          <div className="flex items-center gap-2">
            <Button variant="ghost" size="sm" asChild>
              <Link href="/workflows">Workflows</Link>
            </Button>
            <Button variant="ghost" size="sm" asChild>
              <Link href="/library">Library</Link>
            </Button>
            <Button variant="ghost" size="sm" asChild>
              <Link href="/agents">Agent settings</Link>
            </Button>
            <Button variant="ghost" size="sm" asChild>
              <Link href="/skills">Skills</Link>
            </Button>
            <Button variant="ghost" size="sm" asChild>
              <Link href="/settings">Settings</Link>
            </Button>
            <Button variant="ghost" size="sm" asChild>
              <Link href="/admin">Admin</Link>
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                void logout().then(() => router.replace("/login"));
              }}
            >
              Logout
            </Button>
          </div>
        </header>

        <div className="grid flex-1 grid-cols-[260px_1fr]">
          <section className="border-r bg-card">
            <div className="flex items-center justify-between p-4">
              <div className="text-sm font-medium">Conversations</div>
              <Button
                size="sm"
                variant="secondary"
                disabled={!selectedAgentId}
                onClick={() => void onNewChat()}
              >
                New Chat
              </Button>
            </div>
            <Separator />
            <ScrollArea className="h-[calc(100vh-113px)]">
              <div className="p-2">
                {visibleConversations.map((c) => (
                  <button
                    key={c.id}
                    className={[
                      "w-full rounded-md px-3 py-2 text-left text-sm",
                      selectedConversationId === c.id
                        ? "bg-accent text-accent-foreground"
                        : "hover:bg-accent/50",
                    ].join(" ")}
                    onClick={() => void onSelectConversation(c.id)}
                  >
                    <div className="truncate">{c.title ?? "Untitled"}</div>
                  </button>
                ))}
              </div>
            </ScrollArea>
          </section>

          <section className="flex flex-col">
            <ScrollArea className="flex-1">
              <div className="mx-auto flex w-full max-w-3xl flex-col gap-3 p-4">
                {messages.map((m) => (
                  <Card
                    key={m.id}
                    className={[
                      "p-3 text-sm",
                      m.role === "user" ? "border-primary/30" : "border-border",
                    ].join(" ")}
                  >
                    <div className="mb-1 text-xs text-muted-foreground">{m.role}</div>
                    {m.role === "assistant" && activitiesMap[m.id] && activitiesMap[m.id].length > 0 && (
                      <ActivityLog items={activitiesMap[m.id]} />
                    )}
                    {m.role === "assistant" ? (
                      <div className="prose prose-sm dark:prose-invert max-w-none prose-pre:bg-[#0d1117] prose-pre:text-sm prose-code:before:content-none prose-code:after:content-none">
                        <ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={[rehypeHighlight]}>
                          {m.content}
                        </ReactMarkdown>
                      </div>
                    ) : (
                      <div className="whitespace-pre-wrap">{m.content}</div>
                    )}
                  </Card>
                ))}
                {error ? <p className="text-sm text-destructive">{error}</p> : null}
              </div>
            </ScrollArea>

            <div className="border-t p-4">
              <div className="mx-auto grid w-full max-w-3xl gap-2">
                <Textarea
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  placeholder="Message…"
                  rows={3}
                  disabled={isRunning || !selectedConversationId}
                />
                <div className="flex justify-end">
                  <Button onClick={() => void onSend()} disabled={isRunning || !draft.trim()}>
                    {isRunning ? "Running…" : "Send"}
                  </Button>
                </div>
              </div>
            </div>
          </section>
        </div>
      </main>
    </div>
  );
}

export default function ChatPage(): React.JSX.Element {
  return (
    <React.Suspense fallback={null}>
      <ChatInner />
    </React.Suspense>
  );
}

