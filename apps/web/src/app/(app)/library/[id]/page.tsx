"use client";

import * as React from "react";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import {
  ArrowLeft,
  Bot,
  Download,
  GitBranch,
  Plus,
  Send,
  Sparkles,
  Star,
  Users,
  Wrench,
} from "lucide-react";
import {
  ReactFlow,
  Background,
  BackgroundVariant,
  Controls,
  MiniMap,
  MarkerType,
  type Node,
  type Edge,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";

import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { useAuth } from "@/features/auth/hooks/auth-context";
import { createConversation } from "@/features/chat/api/chat-api";
import {
  addTemplateToWorkspace,
  addWorkflowTemplateToWorkspace,
  listAgentLibrary,
  listWorkflowLibrary,
} from "@/features/library/api/library-api";
import type {
  AgentTemplatePublic,
  WorkflowTemplatePublic,
} from "@/features/library/types/library-types";
import {
  listMessages,
  runTurnStream,
} from "@/features/chat/api/chat-api";
import type { MessagePublic } from "@/features/chat/types/chat-types";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

// ── Helpers ──────────────────────────────────────────────────────────

const PUBLISHER = "Pags";

function getUserCount(id: string): number {
  let hash = 0;
  for (let i = 0; i < id.length; i++) {
    hash = (hash << 5) - hash + id.charCodeAt(i);
    hash |= 0;
  }
  return 100 + Math.abs(hash % 9900);
}

function getRating(id: string): number {
  let hash = 0;
  for (let i = 0; i < id.length; i++) {
    hash = (hash << 3) + hash + id.charCodeAt(i);
    hash |= 0;
  }
  return 3.5 + (Math.abs(hash % 15) / 10);
}

function formatCount(n: number): string {
  if (n >= 1000) return `${(n / 1000).toFixed(1)}k`;
  return String(n);
}

// ── Inner component (needs Suspense for useSearchParams) ─────────────

function LibraryDetailInner(): React.JSX.Element {
  const params = useParams();
  const searchParams = useSearchParams();
  const router = useRouter();
  const { state } = useAuth();

  const id = params.id as string;
  const type = (searchParams.get("type") ?? "agent") as "agent" | "workflow";

  const [agentTemplate, setAgentTemplate] =
    React.useState<AgentTemplatePublic | null>(null);
  const [workflowTemplate, setWorkflowTemplate] =
    React.useState<WorkflowTemplatePublic | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [isBusy, setIsBusy] = React.useState(false);

  // Chat state (for agent detail)
  const [agentId, setAgentId] = React.useState<string | null>(null);
  const [conversationId, setConversationId] = React.useState<string | null>(null);
  const [messages, setMessages] = React.useState<MessagePublic[]>([]);
  const [draft, setDraft] = React.useState("");
  const [isStreaming, setIsStreaming] = React.useState(false);
  const [streamContent, setStreamContent] = React.useState("");
  const streamAccRef = React.useRef("");
  const rafRef = React.useRef<number | null>(null);
  const messagesEndRef = React.useRef<HTMLDivElement>(null);

  // Load template data
  React.useEffect(() => {
    if (state.status !== "authenticated") return;

    if (type === "agent") {
      listAgentLibrary()
        .then((items) => {
          const found = items.find((t) => t.id === id) ?? null;
          setAgentTemplate(found);
        })
        .catch((e) =>
          setError(e instanceof Error ? e.message : "Failed to load"),
        );
    } else {
      listWorkflowLibrary()
        .then((items) => {
          const found = items.find((t) => t.id === id) ?? null;
          setWorkflowTemplate(found);
        })
        .catch((e) =>
          setError(e instanceof Error ? e.message : "Failed to load"),
        );
    }
  }, [state.status, id, type]);

  // Auto-provision agent + conversation for test chat
  async function provisionChat() {
    if (agentId && conversationId) return { agentId, conversationId };
    if (!agentTemplate) return null;
    setIsBusy(true);
    try {
      const { agentId: newAgentId } = await addTemplateToWorkspace(
        agentTemplate.id,
      );
      const convo = await createConversation({
        agentId: newAgentId,
        title: `Test: ${agentTemplate.name}`,
      });
      setAgentId(newAgentId);
      setConversationId(convo.id);
      setIsBusy(false);
      return { agentId: newAgentId, conversationId: convo.id };
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to create test chat");
      setIsBusy(false);
      return null;
    }
  }

  async function onSend() {
    const content = draft.trim();
    if (!content || isStreaming) return;

    const chat = await provisionChat();
    if (!chat) return;

    setDraft("");
    setIsStreaming(true);
    setStreamContent("");
    streamAccRef.current = "";

    const tempUser: MessagePublic = {
      id: `temp-${Date.now()}`,
      role: "user",
      content,
      createdAt: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, tempUser]);

    const scheduleFlush = () => {
      if (rafRef.current !== null) return;
      rafRef.current = requestAnimationFrame(() => {
        rafRef.current = null;
        setStreamContent(streamAccRef.current);
        messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
      });
    };

    try {
      for await (const ev of runTurnStream({
        conversationId: chat.conversationId,
        content,
        mentions: [],
      })) {
        if (ev.type === "token") {
          streamAccRef.current += ev.value;
          scheduleFlush();
        } else if (ev.type === "replace") {
          streamAccRef.current = ev.value;
          scheduleFlush();
        }
      }

      if (rafRef.current !== null) {
        cancelAnimationFrame(rafRef.current);
        rafRef.current = null;
      }

      const freshMessages = await listMessages(chat.conversationId);
      setMessages(freshMessages);
      setStreamContent("");
      streamAccRef.current = "";
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed");
      if (streamAccRef.current) {
        setMessages((prev) => [
          ...prev,
          {
            id: `err-${Date.now()}`,
            role: "assistant" as const,
            content: streamAccRef.current,
            createdAt: new Date().toISOString(),
          },
        ]);
      }
      setStreamContent("");
      streamAccRef.current = "";
    } finally {
      setIsStreaming(false);
    }
  }

  async function handleAddToWorkspace() {
    setIsBusy(true);
    setError(null);
    try {
      if (type === "agent" && agentTemplate) {
        const { agentId: newId } = await addTemplateToWorkspace(agentTemplate.id);
        const convo = await createConversation({ agentId: newId, title: null });
        router.push(`/chat?agent=${newId}&conversation=${convo.id}`);
      } else if (type === "workflow" && workflowTemplate) {
        const { workflowId } = await addWorkflowTemplateToWorkspace(
          workflowTemplate.id,
        );
        router.push(`/workflows?id=${workflowId}`);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to add");
    } finally {
      setIsBusy(false);
    }
  }

  // Build ReactFlow nodes/edges for workflow preview
  const flowNodes: Node[] = React.useMemo(() => {
    if (!workflowTemplate) return [];
    return workflowTemplate.graph.nodes.map((n) => ({
      id: n.id,
      type: "default",
      position: n.position,
      data: {
        label: (n.data as Record<string, unknown>).label ?? n.type,
      },
      style: {
        background:
          n.type === "start"
            ? "oklch(0.65 0.17 160 / 0.08)"
            : n.type === "end"
              ? "oklch(0.63 0.2 25 / 0.08)"
              : "oklch(0.55 0.02 260 / 0.12)",
        border: `1px solid ${
          n.type === "start"
            ? "oklch(0.65 0.17 160 / 0.45)"
            : n.type === "end"
              ? "oklch(0.63 0.2 25 / 0.45)"
              : "oklch(1 0 0 / 17%)"
        }`,
        borderRadius: "10px",
        padding: "10px 12px",
        fontSize: "13px",
        fontWeight: 500,
        color: "var(--foreground)",
        boxShadow: "none",
      },
    }));
  }, [workflowTemplate]);

  const flowEdges: Edge[] = React.useMemo(() => {
    if (!workflowTemplate) return [];
    return workflowTemplate.graph.edges.map((e) => ({
      id: e.id,
      source: e.source,
      target: e.target,
      sourceHandle: e.sourceHandle ?? undefined,
      label: e.label ?? undefined,
      animated: true,
      style: { stroke: "oklch(0.62 0.02 265 / 0.42)", strokeWidth: 1.5 },
      markerEnd: {
        type: MarkerType.ArrowClosed,
        width: 12,
        height: 12,
        color: "oklch(0.62 0.02 265 / 0.5)",
      },
    }));
  }, [workflowTemplate]);

  React.useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages.length]);

  const template = type === "agent" ? agentTemplate : workflowTemplate;

  if (error && !template) {
    return (
      <div className="flex h-full items-center justify-center">
        <div className="text-center">
          <p className="text-sm text-destructive">{error}</p>
          <Link href="/library" className="mt-2 text-sm text-primary hover:underline">
            Back to Library
          </Link>
        </div>
      </div>
    );
  }

  if (!template) {
    return (
      <div className="flex h-full items-center justify-center">
        <p className="text-sm text-muted-foreground">Loading...</p>
      </div>
    );
  }

  const users = getUserCount(template.id);
  const rating = getRating(template.id);

  return (
    <div className="flex h-full flex-col">
      {/* Header */}
      <div className="border-b border-border px-6 py-4">
        <div className="flex items-start gap-4">
          <Link
            href="/library"
            className="mt-1 flex size-8 items-center justify-center rounded-lg text-muted-foreground hover:bg-accent hover:text-foreground transition-colors"
          >
            <ArrowLeft className="size-4" />
          </Link>

          <div className="flex size-14 shrink-0 items-center justify-center rounded-2xl bg-primary/15 text-primary">
            {type === "agent" ? (
              <Bot className="size-7" />
            ) : (
              <GitBranch className="size-7" />
            )}
          </div>

          <div className="min-w-0 flex-1">
            <h1 className="text-lg font-bold">{template.name}</h1>
            <p className="mt-0.5 text-sm text-muted-foreground">
              {template.description}
            </p>
            <div className="mt-2 flex flex-wrap items-center gap-4 text-xs text-muted-foreground">
              <span className="font-semibold text-foreground">{PUBLISHER}</span>
              <span className="flex items-center gap-1">
                <Star className="size-3.5 text-yellow-500 fill-yellow-500" />
                {rating.toFixed(1)}
              </span>
              <span className="flex items-center gap-1">
                <Download className="size-3.5" />
                {formatCount(users)} downloads
              </span>
              <span className="flex items-center gap-1">
                <Users className="size-3.5" />
                {formatCount(users)} users
              </span>
              {type === "agent" && agentTemplate && (
                <>
                  <span className="flex items-center gap-1">
                    <Wrench className="size-3.5" />
                    {agentTemplate.defaultEnabledToolNames.length} tools
                  </span>
                  <span className="flex items-center gap-1">
                    <Sparkles className="size-3.5" />
                    {agentTemplate.defaultEnabledSkillNames.length} skills
                  </span>
                </>
              )}
              {type === "workflow" && workflowTemplate && (
                <span>
                  {workflowTemplate.graph.nodes.length} nodes &middot;{" "}
                  {workflowTemplate.graph.edges.length} edges
                </span>
              )}
            </div>
          </div>

          <Button
            className="gap-2 shrink-0"
            onClick={() => void handleAddToWorkspace()}
            disabled={isBusy}
          >
            <Plus className="size-4" />
            Add to Workspace
          </Button>
        </div>
      </div>

      {error && (
        <div className="px-6 pt-3">
          <p className="text-sm text-destructive">{error}</p>
        </div>
      )}

      {/* Content area */}
      <div className="flex-1 min-h-0">
        {type === "agent" && agentTemplate ? (
          /* ═══ Agent: Test Chat ═══ */
          <div className="flex h-full flex-col">
            <div className="border-b border-border px-6 py-2">
              <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                Test this agent
              </p>
            </div>

            {/* Messages */}
            <ScrollArea className="flex-1 min-h-0">
              <div className="mx-auto flex w-full max-w-3xl flex-col gap-3 p-6">
                {messages.length === 0 && !isStreaming && (
                  <div className="flex flex-col items-center justify-center py-16 text-center">
                    <Bot className="size-12 text-muted-foreground/30" />
                    <p className="mt-4 text-sm text-muted-foreground">
                      Send a message to test <strong>{agentTemplate.name}</strong>
                    </p>
                  </div>
                )}
                {messages.map((m) => (
                  <div
                    key={m.id}
                    className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}
                  >
                    <div
                      className={`max-w-[85%] rounded-2xl px-4 py-3 text-sm ${
                        m.role === "user"
                          ? "bg-primary text-primary-foreground"
                          : "bg-card border border-border"
                      }`}
                    >
                      {m.role === "assistant" ? (
                        <div className="prose prose-sm dark:prose-invert max-w-none">
                          <ReactMarkdown remarkPlugins={[remarkGfm]}>
                            {m.content}
                          </ReactMarkdown>
                        </div>
                      ) : (
                        <div className="whitespace-pre-wrap">{m.content}</div>
                      )}
                    </div>
                  </div>
                ))}
                {isStreaming && streamContent && (
                  <div className="flex justify-start">
                    <div className="max-w-[85%] rounded-2xl px-4 py-3 text-sm bg-card border border-border">
                      <div className="prose prose-sm dark:prose-invert max-w-none">
                        <ReactMarkdown remarkPlugins={[remarkGfm]}>
                          {streamContent}
                        </ReactMarkdown>
                      </div>
                    </div>
                  </div>
                )}
                {isStreaming && !streamContent && (
                  <div className="flex justify-start">
                    <div className="rounded-2xl px-4 py-3 text-sm bg-card border border-border text-muted-foreground">
                      ...
                    </div>
                  </div>
                )}
                <div ref={messagesEndRef} />
              </div>
            </ScrollArea>

            {/* Input */}
            <div className="border-t border-border p-4">
              <div className="mx-auto flex max-w-3xl items-end gap-2">
                <textarea
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      void onSend();
                    }
                  }}
                  placeholder={`Message ${agentTemplate.name}...`}
                  disabled={isStreaming}
                  rows={1}
                  className="flex flex-1 rounded-xl border border-input bg-card px-3 py-3 text-sm ring-offset-background placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50 resize-none min-h-[48px] max-h-40 overflow-y-auto"
                  style={{ height: "48px", lineHeight: "1.5" }}
                  onInput={(e) => {
                    const t = e.currentTarget;
                    t.style.height = "48px";
                    t.style.height = Math.min(t.scrollHeight, 160) + "px";
                  }}
                />
                <Button
                  size="icon"
                  className="size-10 rounded-xl shrink-0"
                  onClick={() => void onSend()}
                  disabled={isStreaming || !draft.trim()}
                >
                  <Send className="size-4" />
                </Button>
              </div>
            </div>
          </div>
        ) : type === "workflow" && workflowTemplate ? (
          /* ═══ Workflow: Flow Preview ═══ */
          <div className="workflow-flow-canvas h-full overflow-hidden rounded-xl">
            <ReactFlow
              nodes={flowNodes}
              edges={flowEdges}
              fitView
              proOptions={{ hideAttribution: true }}
              nodesDraggable={false}
              nodesConnectable={false}
              elementsSelectable={false}
              panOnDrag
              zoomOnScroll
              className="!bg-transparent"
              defaultEdgeOptions={{
                type: "smoothstep",
                style: { strokeWidth: 1.5, stroke: "oklch(0.62 0.02 265 / 0.42)" },
                markerEnd: {
                  type: MarkerType.ArrowClosed,
                  width: 12,
                  height: 12,
                  color: "oklch(0.62 0.02 265 / 0.5)",
                },
              }}
            >
              <Background variant={BackgroundVariant.Dots} gap={22} size={1} color="oklch(0.55 0.025 270 / 0.3)" />
              <Controls showInteractive={false} className="!rounded-lg !border !border-border !bg-card !shadow-none backdrop-blur-sm" />
              <MiniMap nodeStrokeWidth={2} className="!rounded-lg !border !border-border !bg-card !shadow-none backdrop-blur-sm" />
            </ReactFlow>
          </div>
        ) : (
          <div className="flex h-full items-center justify-center">
            <p className="text-sm text-muted-foreground">Loading...</p>
          </div>
        )}
      </div>
    </div>
  );
}

// ── Page wrapper with Suspense ───────────────────────────────────────

export default function LibraryDetailPage(): React.JSX.Element {
  return (
    <React.Suspense fallback={null}>
      <LibraryDetailInner />
    </React.Suspense>
  );
}
