"use client";

import * as React from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Plus, Send, ChevronDown, ChevronRight, ArrowLeft, ArrowUp, ArrowDown, Search, Loader2, Mic, MoreHorizontal, Pencil, Trash2, FileText, GitBranch, X, Globe, MessageCircle, Bot, Clock, Workflow, Monitor, Paperclip, File as FileIcon, MessageSquare } from "lucide-react";
import { MobileHeader } from "@/components/mobile-header";
import { Button } from "@/components/ui/button";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import rehypeHighlight from "rehype-highlight";
import { useAuth } from "@/features/auth/hooks/auth-context";
import { listAgents } from "@/features/agents/api/agents-api";
import type { AgentPublic } from "@/features/agents/types/agents-types";
import {
  createConversation,
  deleteConversation,
  getUploadUrl,
  getMentionSuggestions,
  listConversations,
  listMessages,
  renameConversation,
  runTurnStream,
  uploadFile,
} from "@/features/chat/api/chat-api";
import type { MentionItem, MentionSuggestion } from "@/features/chat/api/chat-api";
import type { ActivityItemRaw, AttachmentItem, Artifact, ConversationChannel, ConversationPublic, MessagePublic } from "@/features/chat/types/chat-types";
import { ArtifactCard } from "./artifact-card";
import { listPages } from "@/features/pages/api/pages-api";
import type { PagePublic } from "@/features/pages/types/pages-types";
import { listWorkflows } from "@/features/workflows/api/workflow-api";
import type { WorkflowPublic } from "@/features/workflows/api/workflow-api";
import { ScrollArea } from "@/components/ui/scroll-area";

type ActivityItem =
  | { kind: "tool_start"; tool: string; ts: number }
  | { kind: "tool_end"; tool: string; ts: number }
  | { kind: "delegate_start"; agent: string; task: string; ts: number }
  | { kind: "delegate_end"; agent: string; ts: number };

// --- MCQ parsing and rendering ---

type ParsedMCQ = { question: string; options: { letter: string; text: string }[] };

/**
 * Parse MCQ questions from assistant message content.
 * Uses a bottom-up approach: find groups of consecutive option lines (A/B/C...),
 * then look backwards for their question line. Works even when MCQ is buried
 * in a wall of text.
 */
function parseMCQQuestions(content: string): { preamble: string; questions: ParsedMCQ[] } | null {
  // Quick check: need at least 2 option-like lines
  const optHits = content.match(/(?:^|\n)\s*(?:\*\*)?[A-J]\)(?:\*\*)?\s/gm);
  if (!optHits || optHits.length < 2) return null;

  const optRegex = /^\s*(?:\*\*)?([A-J])\)(?:\*\*)?\s+(.+)/;
  const lines = content.split("\n");

  // Step 1: tag every line as "option" or "other"
  type OptLine = { idx: number; letter: string; text: string };
  const opts: OptLine[] = [];
  for (let i = 0; i < lines.length; i++) {
    const m = lines[i].match(optRegex);
    if (m) opts.push({ idx: i, letter: m[1], text: m[2].trim() });
  }
  if (opts.length < 2) return null;

  // Step 2: group consecutive option lines (allow 1 blank-line gap)
  const blocks: { firstOptIdx: number; options: { letter: string; text: string }[] }[] = [];
  let bStart = 0;
  for (let i = 1; i <= opts.length; i++) {
    const consecutive = i < opts.length && opts[i].idx - opts[i - 1].idx <= 2;
    if (!consecutive) {
      const group = opts.slice(bStart, i);
      if (group.length >= 2) {
        blocks.push({
          firstOptIdx: group[0].idx,
          options: group.map((o) => ({ letter: o.letter, text: o.text })),
        });
      }
      bStart = i;
    }
  }
  if (blocks.length === 0) return null;

  // Step 3: for each block, find the question line (first non-empty line above options)
  const questions: ParsedMCQ[] = [];
  for (const block of blocks) {
    let qIdx = block.firstOptIdx - 1;
    while (qIdx >= 0 && !lines[qIdx].trim()) qIdx--;
    let qText = qIdx >= 0 ? lines[qIdx].trim() : "Choose one:";
    // Strip leading numbering: "1." or "**1.**"
    qText = qText.replace(/^(?:\*\*)?(\d+)\.(?:\*\*)?\s*/, "");
    // Strip leading bold markers
    qText = qText.replace(/^\*\*(.+?)\*\*$/, "$1");
    if (!qText) qText = "Choose one:";
    questions.push({ question: qText, options: block.options });
  }

  // Preamble: only keep a short intro (last 2 lines before first question)
  const firstQIdx = blocks[0].firstOptIdx - 1;
  let preambleEnd = firstQIdx;
  while (preambleEnd >= 0 && !lines[preambleEnd].trim()) preambleEnd--;
  // The question line itself is already used, so take 1 line before it
  const pLines = lines
    .slice(Math.max(0, preambleEnd - 1), preambleEnd)
    .map((l) => l.trim())
    .filter((l) => l && !/^\[relay/i.test(l) && !/^_?reply with/i.test(l));
  const preamble = pLines.join(" ").trim();

  return { preamble, questions };
}

function MCQOptions({
  questions,
  preamble,
  onSubmit,
  disabled,
}: {
  questions: ParsedMCQ[];
  preamble: string;
  onSubmit: (answers: string) => void;
  disabled: boolean;
}) {
  const [selections, setSelections] = React.useState<Record<number, string>>({});
  const [otherTexts, setOtherTexts] = React.useState<Record<number, string>>({});
  const [submitted, setSubmitted] = React.useState(disabled);

  const allAnswered = Object.keys(selections).length === questions.length;

  function handleSelect(qi: number, letter: string) {
    if (submitted) return;
    setSelections((prev) => ({ ...prev, [qi]: letter }));
  }

  function handleSubmit() {
    if (!allAnswered || submitted) return;
    setSubmitted(true);
    const parts = questions.map((q, i) => {
      const letter = selections[i];
      const opt = q.options.find((o) => o.letter === letter);
      const isOther = opt && opt.text.toLowerCase().startsWith("other");
      if (isOther && otherTexts[i]) return `${i + 1}. ${otherTexts[i]}`;
      return questions.length > 1 ? `${i + 1}. ${letter}` : letter;
    });
    onSubmit(parts.join(", "));
  }

  return (
    <div className="space-y-4">
      {preamble && <p className="text-sm text-muted-foreground mb-2">{preamble}</p>}
      {questions.map((q, qi) => {
        const selectedOpt = q.options.find((o) => o.letter === selections[qi]);
        const showOtherInput = selectedOpt && selectedOpt.text.toLowerCase().startsWith("other");
        return (
          <div key={qi} className="space-y-2">
            <p className="text-sm font-medium">
              {questions.length > 1 ? `${qi + 1}. ` : ""}
              {q.question}
            </p>
            <div className="flex flex-wrap gap-2">
              {q.options.map((opt) => (
                <button
                  key={opt.letter}
                  type="button"
                  disabled={submitted}
                  onClick={() => handleSelect(qi, opt.letter)}
                  className={[
                    "px-3 py-1.5 rounded-lg text-xs border transition-all",
                    submitted ? "opacity-60 cursor-default" : "cursor-pointer hover:border-indigo-400/50",
                    selections[qi] === opt.letter
                      ? "border-indigo-500 bg-indigo-500/20 text-indigo-300"
                      : "border-white/10 text-white/70",
                  ].join(" ")}
                >
                  <span className="font-semibold mr-1">{opt.letter})</span>
                  {opt.text}
                </button>
              ))}
            </div>
            {showOtherInput && !submitted && (
              <input
                type="text"
                placeholder="Type your answer..."
                value={otherTexts[qi] ?? ""}
                onChange={(e) => setOtherTexts((prev) => ({ ...prev, [qi]: e.target.value }))}
                className="mt-1 w-full rounded-md border border-white/10 bg-white/5 px-3 py-1.5 text-xs text-white placeholder:text-white/30 focus:border-indigo-500 focus:outline-none"
              />
            )}
          </div>
        );
      })}
      {allAnswered && !submitted && (
        <button
          type="button"
          onClick={handleSubmit}
          className="mt-1 px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-sm font-medium transition-colors"
        >
          Continue
        </button>
      )}
    </div>
  );
}

function ActivityLog({ items }: { items: ActivityItem[] }) {
  const [expanded, setExpanded] = React.useState(false);
  
  const summary = React.useMemo(() => {
    if (items.length === 0) return "";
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
  
  if (items.length === 0) return null;

  return (
    <div className="my-2 rounded-lg border border-border/60 bg-muted/40 text-xs">
      <button
        className="flex w-full items-center gap-2 px-3 py-2 text-left text-muted-foreground hover:text-foreground"
        onClick={() => setExpanded((v) => !v)}
      >
        <ChevronDown className={`size-3 transition-transform ${expanded ? "" : "-rotate-90"}`} />
        <span className="font-mono text-primary">{summary}</span>
      </button>
      {expanded && (
        <div className="border-t border-border/40 px-3 py-2 space-y-1.5">
          {items.map((item, i) => (
            <div key={i} className="flex items-center gap-2 text-muted-foreground">
              {item.kind === "tool_start" && (
                <>
                  <span className="inline-block size-2 rounded-full bg-yellow-500" />
                  <span className="font-mono text-foreground">{item.tool}</span>
                  <span className="text-muted-foreground">running...</span>
                </>
              )}
              {item.kind === "tool_end" && (
                <>
                  <span className="inline-block size-2 rounded-full bg-green-500" />
                  <span className="font-mono text-foreground">{item.tool}</span>
                  <span className="text-muted-foreground">completed</span>
                </>
              )}
              {item.kind === "delegate_start" && (
                <>
                  <span className="inline-block size-2 rounded-full bg-blue-500" />
                  <span>Delegating to <span className="font-semibold text-foreground">{item.agent}</span></span>
                </>
              )}
              {item.kind === "delegate_end" && (
                <>
                  <span className="inline-block size-2 rounded-full bg-green-500" />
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

function buildArtifactsMap(msgs: MessagePublic[]): Record<string, Artifact[]> {
  const map: Record<string, Artifact[]> = {};
  for (const m of msgs) {
    const artifacts = m.metadata?.artifacts;
    if (artifacts && artifacts.length > 0) map[m.id] = artifacts;
  }
  return map;
}

function pickDefaultAgent(agents: AgentPublic[]): AgentPublic | null {
  const main = agents.find((a) => a.kind === "main");
  return main ?? agents[0] ?? null;
}

function groupConversationsByDate(conversations: ConversationPublic[]) {
  const today = new Date();
  const yesterday = new Date(today);
  yesterday.setDate(yesterday.getDate() - 1);

  const groups: { label: string; items: ConversationPublic[] }[] = [
    { label: "TODAY", items: [] },
    { label: "YESTERDAY", items: [] },
    { label: "OLDER", items: [] },
  ];

  for (const c of conversations) {
    const d = new Date(c.createdAt ?? 0);
    if (d.toDateString() === today.toDateString()) groups[0].items.push(c);
    else if (d.toDateString() === yesterday.toDateString()) groups[1].items.push(c);
    else groups[2].items.push(c);
  }

  return groups.filter((g) => g.items.length > 0);
}

function extractConversationGroupKey(c: ConversationPublic): string | null {
  const channel = c.channel ?? "web";
  if (channel !== "cron" && channel !== "workflow") return null;
  const title = c.title ?? "";
  if (channel === "cron") {
    const base = title.replace(/^\[Cron\]\s*/i, "").replace(/\s*-\s*\d{4}-\d{2}-\d{2}.*$/, "").trim();
    return `cron:${base || "Unnamed Cron Job"}`;
  }
  const base = title.replace(/^\[Workflow\]\s*/i, "").replace(/\s*-\s*\d{4}-\d{2}-\d{2}.*$/, "").trim();
  return `workflow:${base || "Unnamed Workflow"}`;
}

type ConversationGroup = {
  groupKey: string;
  label: string;
  channel: ConversationChannel;
  conversations: ConversationPublic[];
};

function buildConversationGroups(conversations: ConversationPublic[]): {
  groups: ConversationGroup[];
  ungrouped: ConversationPublic[];
} {
  const groupMap = new Map<string, ConversationGroup>();
  const ungrouped: ConversationPublic[] = [];
  for (const c of conversations) {
    const key = extractConversationGroupKey(c);
    if (!key) {
      ungrouped.push(c);
      continue;
    }
    if (!groupMap.has(key)) {
      groupMap.set(key, {
        groupKey: key,
        label: key.replace(/^(cron|workflow):/, ""),
        channel: (c.channel ?? "web") as ConversationChannel,
        conversations: [],
      });
    }
    groupMap.get(key)!.conversations.push(c);
  }
  for (const group of groupMap.values()) {
    group.conversations.sort(
      (a, b) => new Date(b.createdAt ?? 0).getTime() - new Date(a.createdAt ?? 0).getTime(),
    );
  }
  const groups = Array.from(groupMap.values()).sort((a, b) => {
    const aT = new Date(a.conversations[0]?.createdAt ?? 0).getTime();
    const bT = new Date(b.conversations[0]?.createdAt ?? 0).getTime();
    return bT - aT;
  });
  return { groups, ungrouped };
}

function formatRunTimestamp(dateStr: string): string {
  const d = new Date(dateStr);
  const now = new Date();
  const yesterday = new Date(now);
  yesterday.setDate(yesterday.getDate() - 1);
  const time = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  if (d.toDateString() === now.toDateString()) return `Today, ${time}`;
  if (d.toDateString() === yesterday.toDateString()) return `Yesterday, ${time}`;
  const dateFormatted = d.toLocaleDateString([], { day: "2-digit", month: "short", year: "numeric" }).toUpperCase();
  return `${dateFormatted}, ${time}`;
}

function renderContentWithMentionPills(content: string, variant: "user" | "assistant" = "user") {
  // Support encoded type prefix: <@page:Name>, <@workflow:Name>, <@agent:Name>, or legacy <@Name>
  const parts = content.split(/(<@[^>]+>)/g);
  if (parts.length === 1) return <span className="whitespace-pre-wrap">{content}</span>;
  return (
    <span className="whitespace-pre-wrap">
      {parts.map((part, i) => {
        const match = part.match(/^<@(.+)>$/);
        if (match) {
          const raw = match[1];
          const typeMatch = raw.match(/^(page|workflow|agent):(.+)$/);
          const mentionType = typeMatch ? typeMatch[1] : "workflow";
          const mentionName = typeMatch ? typeMatch[2] : raw;
          const isAgent = mentionType === "agent";
          return (
            <span
              key={i}
              className={[
                "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium align-middle mx-0.5",
                variant === "user"
                  ? isAgent ? "bg-purple-500/20 text-purple-200" : "bg-primary-foreground/20 text-primary-foreground"
                  : isAgent ? "border border-purple-500/30 bg-purple-500/10 text-purple-400" : "border border-primary/30 bg-primary/10 text-primary",
              ].join(" ")}
            >
              {mentionType === "page"
                ? <FileText className="size-3 inline" />
                : mentionType === "workflow"
                ? <GitBranch className="size-3 inline" />
                : <Bot className="size-3 inline" />
              }
              {mentionName}
            </span>
          );
        }
        return <React.Fragment key={i}>{part}</React.Fragment>;
      })}
    </span>
  );
}

// Memoized message bubble — prevents re-rendering every message when one is streaming
const MessageBubble = React.memo(function MessageBubble({
  message,
  activities,
  artifacts,
  onSendMessage,
  isLastAssistant,
}: {
  message: MessagePublic;
  activities?: ActivityItem[];
  artifacts?: Artifact[];
  onSendMessage?: (text: string) => void;
  isLastAssistant?: boolean;
}) {
  const mcq = React.useMemo(
    () => (message.role === "assistant" ? parseMCQQuestions(message.content) : null),
    [message.role, message.content],
  );

  return (
    <div
      className={[
        "flex",
        message.role === "user" ? "justify-end" : "justify-start",
      ].join(" ")}
    >
      <div
        className={[
          "max-w-[85%] rounded-2xl px-4 py-3 text-sm",
          message.role === "user"
            ? "bg-primary text-primary-foreground"
            : "bg-card border border-border",
        ].join(" ")}
      >
        {message.role === "assistant" && activities && activities.length > 0 && (
          <ActivityLog items={activities} />
        )}
        {message.role === "assistant" && artifacts && artifacts.length > 0 && (
          <div className="my-2 space-y-2">
            {artifacts.map((a, i) => <ArtifactCard key={i} artifact={a} />)}
          </div>
        )}
        {message.role === "assistant" ? (
          mcq ? (
            <MCQOptions
              questions={mcq.questions}
              preamble={mcq.preamble}
              onSubmit={(answers) => onSendMessage?.(answers)}
              disabled={!isLastAssistant}
            />
          ) : (
            <div className="prose prose-sm dark:prose-invert max-w-none prose-pre:bg-[#0d1117] prose-pre:text-sm prose-code:before:content-none prose-code:after:content-none">
              <ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={[rehypeHighlight]}>
                {message.content}
              </ReactMarkdown>
            </div>
          )
        ) : (
          <>
            {message.attachments && message.attachments.length > 0 && (
              <div className="flex gap-2 flex-wrap mb-2">
                {message.attachments.map((att) =>
                  att.mimeType.startsWith("image/") ? (
                    <img
                      key={att.id}
                      src={getUploadUrl(att.id)}
                      alt={att.filename}
                      className="max-w-[200px] max-h-[160px] rounded-lg object-cover border border-primary-foreground/20"
                    />
                  ) : (
                    <div key={att.id} className="flex items-center gap-1.5 rounded-lg border border-primary-foreground/20 bg-primary-foreground/10 px-2 py-1 text-xs">
                      <FileIcon className="size-3 shrink-0" />
                      <span className="max-w-[120px] truncate">{att.filename}</span>
                    </div>
                  )
                )}
              </div>
            )}
            <div>{renderContentWithMentionPills(message.content, "user")}</div>
          </>
        )}
        <div className={[
          "mt-1 text-[10px]",
          message.role === "user" ? "text-primary-foreground/60" : "text-muted-foreground",
        ].join(" ")}>
          {message.createdAt ? new Date(message.createdAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : ""}
        </div>
      </div>
    </div>
  );
});

// Streaming message — only this component re-renders during token streaming
function StreamingMessage({
  content,
  activities,
  artifacts,
  onSendMessage,
}: {
  content: string;
  activities: ActivityItem[];
  artifacts: Artifact[];
  onSendMessage?: (text: string) => void;
}) {
  const mcq = React.useMemo(
    () => (content ? parseMCQQuestions(content) : null),
    [content],
  );

  return (
    <div className="flex justify-start">
      <div className="max-w-[85%] rounded-2xl px-4 py-3 text-sm bg-card border border-border">
        {activities.length > 0 && <ActivityLog items={activities} />}
        {artifacts.length > 0 && (
          <div className="my-2 space-y-2">
            {artifacts.map((a, i) => <ArtifactCard key={i} artifact={a} />)}
          </div>
        )}
        {mcq ? (
          <MCQOptions
            questions={mcq.questions}
            preamble={mcq.preamble}
            onSubmit={(answers) => onSendMessage?.(answers)}
            disabled={false}
          />
        ) : (
          <div className="prose prose-sm dark:prose-invert max-w-none prose-pre:bg-[#0d1117] prose-pre:text-sm prose-code:before:content-none prose-code:after:content-none">
            <ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={[rehypeHighlight]}>
              {content || "..."}
            </ReactMarkdown>
          </div>
        )}
      </div>
    </div>
  );
}

function ChatInner(): React.JSX.Element {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { state } = useAuth();

  const [agents, setAgents] = React.useState<AgentPublic[]>([]);
  const [conversations, setConversations] = React.useState<ConversationPublic[]>([]);
  const [selectedAgentId, setSelectedAgentId] = React.useState<string | null>(null);
  const [selectedChannel, setSelectedChannel] = React.useState<ConversationChannel | "all">("web");
  const [selectedConversationId, setSelectedConversationId] = React.useState<string | null>(null);
  const [messages, setMessages] = React.useState<MessagePublic[]>([]);
  const [draft, setDraft] = React.useState("");
  const [runningConversationId, setRunningConversationId] = React.useState<string | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [activitiesMap, setActivitiesMap] = React.useState<Record<string, ActivityItem[]>>({});
  const [artifactsMap, setArtifactsMap] = React.useState<Record<string, Artifact[]>>({});
  const [renamingId, setRenamingId] = React.useState<string | null>(null);
  const [renameValue, setRenameValue] = React.useState("");
  const [openMenuId, setOpenMenuId] = React.useState<string | null>(null);
  const [mentions, setMentions] = React.useState<MentionItem[]>([]);
  const [mentionQuery, setMentionQuery] = React.useState<string | null>(null);
  const [mentionIndex, setMentionIndex] = React.useState(0);
  const [pages, setPages] = React.useState<PagePublic[]>([]);
  const [workflows, setWorkflows] = React.useState<WorkflowPublic[]>([]);
  const [mentionAgents, setMentionAgents] = React.useState<AgentPublic[]>([]);
  const [mentionSuggestions, setMentionSuggestions] = React.useState<MentionSuggestion[]>([]);

  const [pendingAttachments, setPendingAttachments] = React.useState<AttachmentItem[]>([]);
  const [uploading, setUploading] = React.useState(false);
  const fileInputRef = React.useRef<HTMLInputElement>(null);

  const [browserViewerUrl, setBrowserViewerUrl] = React.useState<string | null>(null);
  const [expandedGroup, setExpandedGroup] = React.useState<string | null>(null);
  const [groupSearchQuery, setGroupSearchQuery] = React.useState("");
  const [groupReaderMode, setGroupReaderMode] = React.useState(false);
  const [groupReaderData, setGroupReaderData] = React.useState<{ conversation: ConversationPublic; messages: MessagePublic[] }[]>([]);
  const [groupReaderLoading, setGroupReaderLoading] = React.useState(false);
  const [groupReaderCount, setGroupReaderCount] = React.useState(5);

  // Streaming state — kept in refs to avoid re-rendering all messages on every token
  const [streamContent, setStreamContent] = React.useState("");
  const [streamActivities, setStreamActivities] = React.useState<ActivityItem[]>([]);
  const [streamArtifacts, setStreamArtifacts] = React.useState<Artifact[]>([]);
  const streamAccRef = React.useRef("");
  const rafRef = React.useRef<number | null>(null);

  const messagesEndRef = React.useRef<HTMLDivElement>(null);
  const renameInputRef = React.useRef<HTMLInputElement>(null);
  const chatInputRef = React.useRef<HTMLTextAreaElement>(null);
  const scrollContainerRef = React.useRef<HTMLDivElement>(null);
  const [showScrollToTop, setShowScrollToTop] = React.useState(false);
  const [showScrollToBottom, setShowScrollToBottom] = React.useState(false);

  // Resizable sidebar
  const [sidebarWidth, setSidebarWidth] = React.useState(288);
  const isDraggingRef = React.useRef(false);
  const startXRef = React.useRef(0);
  const startWidthRef = React.useRef(288);

  React.useEffect(() => {
    function onMouseMove(e: MouseEvent) {
      if (!isDraggingRef.current) return;
      const delta = e.clientX - startXRef.current;
      const newWidth = Math.min(Math.max(startWidthRef.current + delta, 200), 600);
      setSidebarWidth(newWidth);
    }
    function onMouseUp() {
      if (!isDraggingRef.current) return;
      isDraggingRef.current = false;
      document.body.style.cursor = "";
      document.body.style.userSelect = "";
    }
    window.addEventListener("mousemove", onMouseMove);
    window.addEventListener("mouseup", onMouseUp);
    return () => {
      window.removeEventListener("mousemove", onMouseMove);
      window.removeEventListener("mouseup", onMouseUp);
    };
  }, []);

  function startSidebarResize(e: React.MouseEvent) {
    e.preventDefault();
    isDraggingRef.current = true;
    startXRef.current = e.clientX;
    startWidthRef.current = sidebarWidth;
    document.body.style.cursor = "col-resize";
    document.body.style.userSelect = "none";
  }

  // Track whether initial load has run to prevent re-fetching on searchParams reference changes
  const hasLoadedRef = React.useRef(false);

  const selectedAgent = React.useMemo(
    () => agents.find((a) => a.id === selectedAgentId) ?? null,
    [agents, selectedAgentId],
  );

  // Snapshot searchParams values once to avoid re-running effect on reference changes
  const initialConversationParam = React.useRef(searchParams.get("conversation"));
  const initialAgentParam = React.useRef(searchParams.get("agent"));

  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    if (hasLoadedRef.current) return;
    hasLoadedRef.current = true;
    setError(null);

    async function load() {
      const [a, c] = await Promise.all([listAgents(), listConversations()]);
      setAgents(a);
      setConversations(c);
      // Derive the @mention sub-agent list from the agents we just fetched
      // instead of issuing a second (expensive) GET /agents below.
      setMentionAgents(a.filter((ag) => ag.kind === "sub"));

      const requestedConversationId = initialConversationParam.current;
      if (requestedConversationId) {
        const convo = c.find((x) => x.id === requestedConversationId) ?? null;
        if (convo) {
          setSelectedAgentId(convo.agentId);
          setSelectedConversationId(convo.id);
          if (window.innerWidth < 768) {
            setSidebarVisible(false);
          }
          const msgs = await listMessages(convo.id);
          setMessages(msgs);
          setActivitiesMap(buildActivitiesMap(msgs));
          setArtifactsMap(buildArtifactsMap(msgs));
          return;
        }
      }

      const requestedAgentId = initialAgentParam.current;
      const requestedAgent = requestedAgentId ? a.find((x) => x.id === requestedAgentId) ?? null : null;
      const defaultAgent = requestedAgent ?? pickDefaultAgent(a);
      if (!defaultAgent) return;
      setSelectedAgentId(defaultAgent.id);

      // First try to find a web channel conversation for the default agent
      const webConvoForAgent = c.find((x) => x.agentId === defaultAgent.id && (x.channel ?? "web") === "web") ?? null;
      if (webConvoForAgent) {
        setSelectedConversationId(webConvoForAgent.id);
          if (window.innerWidth < 768) {
            setSidebarVisible(false);
          }
        const msgs = await listMessages(webConvoForAgent.id);
        setMessages(msgs);
        setActivitiesMap(buildActivitiesMap(msgs));
        setArtifactsMap(buildArtifactsMap(msgs));
        router.replace(`/chat?agent=${defaultAgent.id}&conversation=${webConvoForAgent.id}`);
        return;
      }

      // If no web conversation exists for the agent, create a new one
      const created = await createConversation({ agentId: defaultAgent.id, title: null });
      setConversations((prev) => [created, ...prev]);
      setSelectedConversationId(created.id);
          if (window.innerWidth < 768) {
            setSidebarVisible(false);
          }
      setMessages([]);
      router.replace(`/chat?agent=${defaultAgent.id}&conversation=${created.id}`);
    }

    load().catch((e) => setError(e instanceof Error ? e.message : "Failed to load"));
  }, [router, state.status]);

  // Throttled scroll — only scroll at most once per animation frame
  const scrollPendingRef = React.useRef(false);
  const scrollToBottom = React.useCallback(() => {
    if (scrollPendingRef.current) return;
    scrollPendingRef.current = true;
    requestAnimationFrame(() => {
      messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
      scrollPendingRef.current = false;
    });
  }, []);

  // Scroll when messages array changes (new messages added, not during streaming)
  React.useEffect(() => {
    scrollToBottom();
  }, [messages.length, scrollToBottom]);

  const updateScrollIndicators = React.useCallback(() => {
    const el = scrollContainerRef.current;
    if (!el) return;
    const { scrollTop, scrollHeight, clientHeight } = el;
    const threshold = 200;
    setShowScrollToTop(scrollTop > threshold);
    setShowScrollToBottom(scrollTop + clientHeight < scrollHeight - threshold);
  }, []);

  React.useEffect(() => {
    const el = scrollContainerRef.current;
    if (!el) return;
    el.addEventListener("scroll", updateScrollIndicators, { passive: true });
    return () => el.removeEventListener("scroll", updateScrollIndicators);
  }, [updateScrollIndicators]);

  React.useEffect(() => {
    requestAnimationFrame(updateScrollIndicators);
  }, [messages.length, updateScrollIndicators]);

  const scrollToTopOfChat = React.useCallback(() => {
    scrollContainerRef.current?.scrollTo({ top: 0, behavior: "smooth" });
  }, []);

  const scrollToEndOfChat = React.useCallback(() => {
    const el = scrollContainerRef.current;
    if (el) el.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
  }, []);

  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    Promise.all([listPages(), listWorkflows(), getMentionSuggestions()]).then(([p, w, s]) => {
      setPages(p);
      setWorkflows(w);
      setMentionSuggestions(s);
    }).catch(() => {/* silently ignore */});
  }, [state.status]);

  const { mentionItems, mentionHiddenCount } = React.useMemo(() => {
    const q = (mentionQuery ?? "").toLowerCase().trim();

    if (!q) {
      // No query — show the server-curated suggestions (pinned + recent, diversity-balanced).
      // Validate each suggestion still exists in the locally-loaded lists so stale IDs don't appear.
      const validPageIds = new Set(pages.map((p) => p.id));
      const validWfIds = new Set(workflows.map((w) => w.id));
      const validAgentIds = new Set(mentionAgents.map((a) => a.id));
      const visible = mentionSuggestions.filter((s) =>
        s.type === "page" ? validPageIds.has(s.id)
        : s.type === "workflow" ? validWfIds.has(s.id)
        : validAgentIds.has(s.id)
      );
      const totalAll = pages.length + workflows.length + mentionAgents.length;
      return { mentionItems: visible, mentionHiddenCount: Math.max(0, totalAll - visible.length) };
    }

    // Query typed — full type-ahead search across all items, no cap.
    const pageItems = pages
      .filter((p) => p.title.toLowerCase().includes(q))
      .map((p) => ({ type: "page" as const, id: p.id, name: p.title, pinned: false, recent: false }));
    const wfItems = workflows
      .filter((w) => w.name.toLowerCase().includes(q))
      .map((w) => ({ type: "workflow" as const, id: w.id, name: w.name, pinned: false, recent: false }));
    const agentItems = mentionAgents
      .filter((a) => a.name.toLowerCase().includes(q))
      .map((a) => ({ type: "agent" as const, id: a.id, name: a.name, pinned: false, recent: false }));
    const all = [...pageItems, ...wfItems, ...agentItems];
    return { mentionItems: all, mentionHiddenCount: 0 };
  }, [mentionQuery, pages, workflows, mentionAgents, mentionSuggestions]);

  React.useEffect(() => {
    setMentionIndex(mentionItems.length - 1);
  }, [mentionItems.length, mentionQuery]);

  function handleChatInput(e: React.ChangeEvent<HTMLTextAreaElement>) {
    const value = e.target.value;
    setDraft(value);
    const cursor = e.target.selectionStart ?? value.length;
    const before = value.slice(0, cursor);
    const match = before.match(/@([a-zA-Z0-9 _-]*)$/);
    if (match) {
      setMentionQuery(match[1]);
    } else {
      setMentionQuery(null);
    }
  }

  function selectMention(item: MentionItem) {
    const textarea = chatInputRef.current;
    const cursor = textarea?.selectionStart ?? draft.length;
    const before = draft.slice(0, cursor);
    const match = before.match(/@([a-zA-Z0-9 _-]*)$/);
    if (match) {
      const newBefore = before.slice(0, -match[0].length);
      const newDraft = newBefore + draft.slice(cursor);
      setDraft(newDraft);
    }
    setMentions((prev) => prev.some((m) => m.id === item.id) ? prev : [...prev, item]);
    setMentionQuery(null);
    setTimeout(() => chatInputRef.current?.focus(), 0);
  }

  function removeMention(id: string) {
    setMentions((prev) => prev.filter((m) => m.id !== id));
  }

  async function handleFiles(files: FileList | File[]) {
    const fileArr = Array.from(files);
    if (fileArr.length === 0) return;
    const remaining = 5 - pendingAttachments.length;
    const toUpload = fileArr.slice(0, remaining);
    if (toUpload.length === 0) return;

    setUploading(true);
    try {
      const results = await Promise.all(toUpload.map((f) => uploadFile(f)));
      setPendingAttachments((prev) => [...prev, ...results]);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to upload file");
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  }

  function handlePaste(e: React.ClipboardEvent) {
    const items = e.clipboardData?.items;
    if (!items) return;
    const imageFiles: File[] = [];
    for (const item of Array.from(items)) {
      if (item.type.startsWith("image/")) {
        const file = item.getAsFile();
        if (file) imageFiles.push(file);
      }
    }
    if (imageFiles.length > 0) {
      e.preventDefault();
      void handleFiles(imageFiles);
    }
  }

  function handleDrop(e: React.DragEvent) {
    e.preventDefault();
    e.stopPropagation();
    if (e.dataTransfer?.files?.length) {
      void handleFiles(e.dataTransfer.files);
    }
  }

  function handleDragOver(e: React.DragEvent) {
    e.preventDefault();
    e.stopPropagation();
  }

  function removeAttachment(id: string) {
    setPendingAttachments((prev) => prev.filter((a) => a.id !== id));
  }

  const isImageMime = (mime: string) => mime.startsWith("image/");

  const visibleConversations = React.useMemo(() => {
    if (selectedChannel === "all") return conversations;
    return conversations.filter((c) => (c.channel ?? "web") === selectedChannel);
  }, [conversations, selectedChannel]);

  const { groups: conversationGroups, ungrouped: ungroupedConversations } = React.useMemo(
    () => buildConversationGroups(visibleConversations),
    [visibleConversations],
  );

  const groupedConversations = React.useMemo(
    () => groupConversationsByDate(ungroupedConversations),
    [ungroupedConversations],
  );

  const activeReaderGroup = React.useMemo(
    () => (groupReaderMode && expandedGroup ? conversationGroups.find((g) => g.groupKey === expandedGroup) ?? null : null),
    [groupReaderMode, expandedGroup, conversationGroups],
  );

  React.useEffect(() => {
    if (!activeReaderGroup) {
      setGroupReaderData([]);
      return;
    }
    let cancelled = false;
    const runsToLoad = activeReaderGroup.conversations.slice(0, groupReaderCount);
    setGroupReaderLoading(true);
    Promise.all(
      runsToLoad.map(async (c) => {
        const msgs = await listMessages(c.id);
        return { conversation: c, messages: msgs };
      }),
    )
      .then((results) => {
        if (!cancelled) {
          setGroupReaderData(results);
          setGroupReaderLoading(false);
        }
      })
      .catch(() => {
        if (!cancelled) setGroupReaderLoading(false);
      });
    return () => { cancelled = true; };
  }, [activeReaderGroup, groupReaderCount]);

  async function onSelectConversation(conversationId: string) {
    setSelectedConversationId(conversationId);
    setError(null);
    try {
      const msgs = await listMessages(conversationId);
      setMessages(msgs);
      setActivitiesMap(buildActivitiesMap(msgs));
      setArtifactsMap(buildArtifactsMap(msgs));
      const convo = conversations.find((x) => x.id === conversationId) ?? null;
      if (convo) {
        setSelectedAgentId(convo.agentId);
        router.replace(`/chat?agent=${convo.agentId}&conversation=${convo.id}`);
      }
      setTimeout(() => {
        const el = scrollContainerRef.current;
        if (el) {
          el.scrollTop = el.scrollHeight;
          updateScrollIndicators();
        }
      }, 0);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load messages");
    }
  }

  async function onSend(overrideText?: string) {
    if (!selectedConversationId) return;
    const content = (overrideText ?? draft).trim();
    const sentMentions = overrideText ? [] : mentions;
    const sentAttachments = overrideText ? [] : pendingAttachments;
    if (!content && sentMentions.length === 0 && sentAttachments.length === 0) return;

    setDraft("");
    setMentions([]);
    setPendingAttachments([]);
    setMentionQuery(null);
    setError(null);

    const mentionPrefix = sentMentions.length > 0
      ? sentMentions.map((m) => `<@${m.type}:${m.name}>`).join(" ") + " "
      : "";
    const displayContent = (mentionPrefix + content).trim();

    const tempUser: MessagePublic = {
      id: `temp-user-${Date.now()}`,
      role: "user",
      content: displayContent,
      attachments: sentAttachments.length > 0 ? sentAttachments : undefined,
      createdAt: new Date().toISOString(),
    };

    setMessages((prev) => [...prev, tempUser]);
    setRunningConversationId(selectedConversationId);
    setStreamContent("");
    setStreamActivities([]);
    setStreamArtifacts([]);
    streamAccRef.current = "";

    // Flush streaming content to React state via rAF batching
    const scheduleFlush = () => {
      if (rafRef.current !== null) return;
      rafRef.current = requestAnimationFrame(() => {
        rafRef.current = null;
        setStreamContent(streamAccRef.current);
        scrollToBottom();
      });
    };

    try {
      for await (const ev of runTurnStream({ conversationId: selectedConversationId, content: displayContent || " ", mentions: sentMentions, attachments: sentAttachments })) {
        if (ev.type === "token") {
          streamAccRef.current += ev.value;
          scheduleFlush();
        } else if (ev.type === "replace") {
          streamAccRef.current = ev.value;
          scheduleFlush();
        } else if (ev.type === "title") {
          const newTitle = ev.value;
          setConversations((prev) =>
            prev.map((c) => (c.id === selectedConversationId ? { ...c, title: newTitle } : c)),
          );
        } else if (ev.type === "tool_start") {
          setStreamActivities((prev) => [...prev, { kind: "tool_start", tool: ev.tool, ts: Date.now() }]);
        } else if (ev.type === "tool_end") {
          setStreamActivities((prev) => [...prev, { kind: "tool_end", tool: ev.tool, ts: Date.now() }]);
        } else if (ev.type === "delegate_start") {
          setStreamActivities((prev) => [...prev, { kind: "delegate_start", agent: ev.agent, task: ev.task, ts: Date.now() }]);
        } else if (ev.type === "delegate_end") {
          setStreamActivities((prev) => [...prev, { kind: "delegate_end", agent: ev.agent, ts: Date.now() }]);
        } else if (ev.type === "artifact") {
          setStreamArtifacts((prev) => [...prev, ev.artifact]);
          if (ev.artifact.type === "workflow_created" || ev.artifact.type === "workflow_updated") {
            void listWorkflows().then((w) => setWorkflows(w)).catch(() => {});
          }
        } else if (ev.type === "browser_panel") {
          setBrowserViewerUrl(ev.viewer_url);
        } else if (ev.type === "browser_panel_close") {
          setBrowserViewerUrl(null);
        }
      }

      // Cancel any pending rAF
      if (rafRef.current !== null) {
        cancelAnimationFrame(rafRef.current);
        rafRef.current = null;
      }

      // Stream done — fetch final persisted messages from server
      const freshMessages = await listMessages(selectedConversationId);
      setMessages(freshMessages);
      setActivitiesMap(buildActivitiesMap(freshMessages));
      setArtifactsMap(buildArtifactsMap(freshMessages));
      setStreamContent("");
      setStreamActivities([]);
      setStreamArtifacts([]);
      streamAccRef.current = "";
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to run turn");
      // On error, still show what we streamed so far as a message
      if (streamAccRef.current) {
        setMessages((prev) => [
          ...prev,
          {
            id: `error-assistant-${Date.now()}`,
            role: "assistant" as const,
            content: streamAccRef.current,
            createdAt: new Date().toISOString(),
          },
        ]);
      }
      setStreamContent("");
      setStreamActivities([]);
      setStreamArtifacts([]);
      streamAccRef.current = "";
    } finally {
      setRunningConversationId(null);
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

  function startRename(c: ConversationPublic) {
    setOpenMenuId(null);
    setRenamingId(c.id);
    setRenameValue(c.title ?? "");
    setTimeout(() => renameInputRef.current?.select(), 0);
  }

  async function commitRename(conversationId: string) {
    const title = renameValue.trim();
    setRenamingId(null);
    if (!title) return;
    try {
      const updated = await renameConversation(conversationId, title);
      setConversations((prev) => prev.map((c) => (c.id === conversationId ? { ...c, title: updated.title } : c)));
    } catch {
      // silently ignore — title stays as-is
    }
  }

  async function onDeleteConversation(conversationId: string) {
    setOpenMenuId(null);
    try {
      await deleteConversation(conversationId);
      setConversations((prev) => prev.filter((c) => c.id !== conversationId));
      if (selectedConversationId === conversationId) {
        const remaining = conversations.filter((c) => c.id !== conversationId && (selectedChannel === "all" || (c.channel ?? "web") === selectedChannel));
        if (remaining.length > 0) {
          void onSelectConversation(remaining[0].id);
        } else {
          setSelectedConversationId(null);
          setMessages([]);
          router.replace(selectedAgentId ? `/chat?agent=${selectedAgentId}` : "/chat");
        }
      }
    } catch {
      // silently ignore
    }
  }

  function handleKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Escape") {
      setMentionQuery(null);
      return;
    }

    if (mentionQuery !== null && mentionItems.length > 0) {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        setMentionIndex((prev) => (prev + 1) % mentionItems.length);
        return;
      }
      if (e.key === "ArrowUp") {
        e.preventDefault();
        setMentionIndex((prev) => (prev - 1 + mentionItems.length) % mentionItems.length);
        return;
      }
      if (e.key === "Tab" || (e.key === "Enter" && !e.shiftKey)) {
        e.preventDefault();
        selectMention(mentionItems[mentionIndex]);
        return;
      }
    }

    if (e.key === "Backspace" && draft === "" && mentions.length > 0) {
      e.preventDefault();
      removeMention(mentions[mentions.length - 1].id);
      return;
    }

    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void onSend();
    }
  }

  const [sidebarVisible, setSidebarVisible] = React.useState(false);
  
  return (
    <div className="flex h-full min-h-0">
      <MobileHeader 
        title="Chat" 
        actions={
          <Button 
            variant="ghost" 
            size="icon"
            onClick={() => setSidebarVisible(!sidebarVisible)}
            className="md:hidden"
          >
            <MessageSquare className="size-5" />
          </Button>
        }
      />
      {/* Conversation sidebar - toggleable on mobile */}
      <aside className={`absolute md:relative z-30 md:z-auto transition-transform duration-300 ease-in-out md:flex min-h-0 flex-col overflow-hidden border-r border-border bg-card md:w-[288px] w-full h-[calc(100%-4rem)] top-16 md:top-0 ${sidebarVisible ? 'translate-x-0' : '-translate-x-full md:translate-x-0'}`}>
        <div className="flex items-center justify-between border-b border-border p-4">
          <h2 className="text-sm font-semibold">Nexus Flow</h2>
          <Button
            size="sm"
            className="gap-1"
            onClick={() => void onNewChat()}
            disabled={!selectedAgentId}
          >
            <Plus className="size-4" />
            New Chat
          </Button>
        </div>

        {/* Channel filter pills */}
        <div className="flex flex-wrap gap-1.5 border-b border-border p-3">
          {([
            { key: "all" as const, label: "All", icon: null },
            { key: "web" as const, label: "Web", icon: Globe },
            { key: "telegram" as const, label: "Telegram", icon: MessageCircle },
            { key: "discord" as const, label: "Discord", icon: Bot },
            { key: "workflow" as const, label: "Workflow", icon: Workflow },
            { key: "cron" as const, label: "Cron", icon: Clock },
          ] as const).map(({ key, label, icon: Icon }) => (
            <button
              key={key}
              className={[
                "inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium transition-colors",
                selectedChannel === key
                  ? "bg-primary text-primary-foreground"
                  : "bg-muted text-muted-foreground hover:bg-accent hover:text-accent-foreground",
              ].join(" ")}
              onClick={() => { setSelectedChannel(key); setExpandedGroup(null); setGroupSearchQuery(""); setGroupReaderMode(false); setGroupReaderData([]); }}
            >
              {Icon && <Icon className="size-3" />}
              {label}
            </button>
          ))}
        </div>

        {/* Conversation list */}
        <div className="flex-1 overflow-y-auto">
          {expandedGroup && conversationGroups.find((g) => g.groupKey === expandedGroup) ? (
            (() => {
              const group = conversationGroups.find((g) => g.groupKey === expandedGroup)!;
              const q = groupSearchQuery.toLowerCase().trim();
              const filteredRuns = q
                ? group.conversations.filter(
                    (c) =>
                      (c.title ?? "").toLowerCase().includes(q) ||
                      formatRunTimestamp(c.createdAt).toLowerCase().includes(q),
                  )
                : group.conversations;
              return (
                <div className="flex flex-col h-full">
                  <div className="border-b border-border p-3">
                    <button
                      className="flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground transition-colors mb-2"
                      onClick={() => { setExpandedGroup(null); setGroupSearchQuery(""); setGroupReaderMode(false); setGroupReaderData([]); }}
                    >
                      <ArrowLeft className="size-3" />
                      Back
                    </button>
                    <div className="flex items-center gap-2.5">
                      {group.channel === "cron" ? (
                        <div className="flex size-8 items-center justify-center rounded-lg bg-blue-500/20">
                          <Clock className="size-4 text-blue-400" />
                        </div>
                      ) : (
                        <div className="flex size-8 items-center justify-center rounded-lg bg-orange-500/20">
                          <Workflow className="size-4 text-orange-400" />
                        </div>
                      )}
                      <div className="min-w-0">
                        <div className="text-sm font-semibold truncate">{group.label}</div>
                        <div className="text-[10px] text-muted-foreground">
                          {group.conversations.length} run{group.conversations.length !== 1 ? "s" : ""}
                          {" · "}
                          {group.channel === "cron" ? "Cron Job" : "Workflow"}
                        </div>
                      </div>
                    </div>
                  </div>

                  <div className="px-3 py-2 border-b border-border">
                    <div className="relative">
                      <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 size-3 text-muted-foreground" />
                      <input
                        type="text"
                        placeholder="Search across all runs..."
                        value={groupSearchQuery}
                        onChange={(e) => setGroupSearchQuery(e.target.value)}
                        className="w-full rounded-md border border-border bg-background pl-8 pr-3 py-1.5 text-xs placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-primary"
                      />
                    </div>
                  </div>

                  <div className="px-3 py-2 flex items-center justify-between">
                    <span className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                      Run History
                    </span>
                    <span className="text-[10px] text-muted-foreground">All Time</span>
                  </div>

                  <div className="flex-1 overflow-y-auto px-2 pb-2">
                    <button
                      className={[
                        "w-full rounded-lg px-3 py-2 mb-2 text-left text-xs font-medium transition-colors border",
                        groupReaderMode
                          ? "bg-primary/10 border-primary/30 text-primary"
                          : "bg-card border-border hover:bg-accent/50 text-muted-foreground",
                      ].join(" ")}
                      onClick={() => { setGroupReaderMode(true); setGroupReaderCount(5); setSelectedConversationId(null); setMessages([]); }}
                    >
                      Recent Runs Overview
                    </button>
                    {filteredRuns.map((c) => (
                      <button
                        key={c.id}
                        className={[
                          "w-full rounded-lg p-3 mb-1.5 text-left transition-colors border",
                          !groupReaderMode && selectedConversationId === c.id
                            ? "bg-accent border-primary/30"
                            : "bg-card border-border hover:bg-accent/50 hover:border-border",
                        ].join(" ")}
                        onClick={() => { setGroupReaderMode(false); void onSelectConversation(c.id); }}
                      >
                        <div className="text-[11px] font-semibold text-foreground/90 mb-1">
                          {formatRunTimestamp(c.createdAt)}
                        </div>
                        <div className="text-[11px] text-muted-foreground truncate">
                          {c.title ?? "Untitled"}
                        </div>
                      </button>
                    ))}
                    {filteredRuns.length === 0 && (
                      <div className="text-center text-xs text-muted-foreground py-6">
                        No runs found
                      </div>
                    )}
                  </div>
                </div>
              );
            })()
          ) : (
            <div className="p-2">
              {conversationGroups.length > 0 && (
                <div className="mb-3">
                  <div className="px-3 py-1.5 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                    Grouped Activities
                  </div>
                  {conversationGroups.map((group) => (
                    <button
                      key={group.groupKey}
                      className="group flex w-full items-center gap-2.5 rounded-lg px-3 py-2.5 text-sm transition-colors hover:bg-accent/50"
                      onClick={() => { setExpandedGroup(group.groupKey); setGroupSearchQuery(""); setGroupReaderMode(true); setGroupReaderCount(5); setSelectedConversationId(null); setMessages([]); }}
                    >
                      {group.channel === "cron" ? (
                        <Clock className="size-3.5 shrink-0 text-blue-400" />
                      ) : (
                        <Workflow className="size-3.5 shrink-0 text-orange-400" />
                      )}
                      <div className="flex-1 min-w-0 text-left">
                        <span className="block truncate text-xs font-medium text-foreground/90">
                          [{group.channel === "cron" ? "Cron" : "Workflow"}] {group.label} ({group.conversations.length} run{group.conversations.length !== 1 ? "s" : ""})
                        </span>
                      </div>
                      <ChevronRight className="size-3.5 shrink-0 text-muted-foreground" />
                    </button>
                  ))}
                </div>
              )}

              {groupedConversations.map((group) => (
                <div key={group.label} className="mb-3">
                  <div className="px-3 py-1.5 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                    {group.label}
                  </div>
                  {group.items.map((c) => (
                    <div
                      key={c.id}
                      className={[
                        "group relative flex items-center rounded-lg text-sm transition-colors",
                        selectedConversationId === c.id
                          ? "bg-accent text-accent-foreground"
                          : "text-foreground/80 hover:bg-accent/50",
                      ].join(" ")}
                    >
                      {renamingId === c.id ? (
                        <input
                          ref={renameInputRef}
                          className="flex-1 min-w-0 rounded-lg bg-background border border-border px-3 py-2 text-sm outline-none focus:ring-1 focus:ring-primary"
                          value={renameValue}
                          onChange={(e) => setRenameValue(e.target.value)}
                          onBlur={() => void commitRename(c.id)}
                          onKeyDown={(e) => {
                            if (e.key === "Enter") { e.preventDefault(); void commitRename(c.id); }
                            if (e.key === "Escape") { setRenamingId(null); }
                          }}
                          autoFocus
                        />
                      ) : (
                        <>
                          <button
                            className="flex-1 min-w-0 px-3 py-2 text-left"
                            onClick={() => void onSelectConversation(c.id)}
                          >
                            <span className="truncate block">{c.title ?? "Untitled"}</span>
                          </button>

                          <div className={[
                            "flex items-center pr-1 shrink-0",
                            openMenuId === c.id ? "opacity-100" : "opacity-0 group-hover:opacity-100",
                          ].join(" ")}>
                            <div className="relative">
                              <button
                                className="flex size-6 items-center justify-center rounded hover:bg-background/60"
                                onClick={(e) => { e.stopPropagation(); setOpenMenuId(openMenuId === c.id ? null : c.id); }}
                              >
                                <MoreHorizontal className="size-3.5" />
                              </button>

                              {openMenuId === c.id && (
                                <>
                                  <div className="fixed inset-0 z-10" onClick={() => setOpenMenuId(null)} />
                                  <div className="absolute right-0 top-7 z-20 w-36 rounded-lg border border-border bg-popover py-1 shadow-md">
                                    <button
                                      className="flex w-full items-center gap-2 px-3 py-1.5 text-xs hover:bg-accent"
                                      onClick={() => startRename(c)}
                                    >
                                      <Pencil className="size-3" />
                                      Rename
                                    </button>
                                    <button
                                      className="flex w-full items-center gap-2 px-3 py-1.5 text-xs text-destructive hover:bg-accent"
                                      onClick={() => void onDeleteConversation(c.id)}
                                    >
                                      <Trash2 className="size-3" />
                                      Delete
                                    </button>
                                  </div>
                                </>
                              )}
                            </div>
                          </div>
                        </>
                      )}
                    </div>
                  ))}
                </div>
              ))}
            </div>
          )}
        </div>
      </aside>

      {/* Resize handle */}
      <div
        onMouseDown={startSidebarResize}
        className="w-1 cursor-col-resize hover:bg-primary/30 active:bg-primary/50 transition-colors shrink-0"
      />

      {/* Chat area + optional live browser panel */}
      <div className="flex flex-1 min-h-0 overflow-hidden">
      <section className={`flex min-h-0 flex-col transition-all duration-300 ${browserViewerUrl ? "w-1/2" : "flex-1"} ${sidebarVisible ? 'md:flex hidden' : 'flex'}`}>
        {/* Header */}
        <header className="flex items-center justify-between border-b border-border px-6 py-3">
          {groupReaderMode && activeReaderGroup ? (
            <div className="flex items-center gap-3">
              {activeReaderGroup.channel === "cron" ? (
                <div className="flex size-8 items-center justify-center rounded-lg bg-blue-500/20">
                  <Clock className="size-4 text-blue-400" />
                </div>
              ) : (
                <div className="flex size-8 items-center justify-center rounded-lg bg-orange-500/20">
                  <Workflow className="size-4 text-orange-400" />
                </div>
              )}
              <div>
                <div className="text-sm font-semibold">{activeReaderGroup.label}</div>
                <div className="text-xs text-muted-foreground">
                  {activeReaderGroup.conversations.length} run{activeReaderGroup.conversations.length !== 1 ? "s" : ""}
                  {" · "}
                  {activeReaderGroup.channel === "cron" ? "Cron Job" : "Workflow"}
                </div>
              </div>
            </div>
          ) : (
            <div className="flex items-center gap-3">
              <div className="flex size-8 items-center justify-center rounded-lg bg-primary/20">
                <span className="text-sm font-semibold text-primary">
                  {selectedAgent?.name?.[0]?.toUpperCase() ?? "A"}
                </span>
              </div>
              <div>
                <div className="text-sm font-semibold">{selectedAgent?.name ?? "Select an agent"}</div>
                <div className="text-xs text-muted-foreground">
                  {selectedAgent ? `${selectedAgent.kind} agent` : ""}
                </div>
              </div>
            </div>
          )}
        </header>

        {groupReaderMode && activeReaderGroup ? (
          /* Reader mode: consolidated view of recent runs */
          <div className="flex-1 min-h-0 overflow-y-auto">
            <div className="mx-auto w-full max-w-3xl p-6 space-y-5">
              {groupReaderLoading && groupReaderData.length === 0 && (
                <div className="flex items-center justify-center py-16">
                  <Loader2 className="size-5 animate-spin text-muted-foreground" />
                  <span className="ml-2 text-sm text-muted-foreground">Loading recent runs…</span>
                </div>
              )}
              {groupReaderData.map(({ conversation, messages: runMessages }) => {
                const assistantMessages = runMessages.filter((m) => m.role === "assistant");
                return (
                  <div key={conversation.id} className="rounded-xl border border-primary/25 bg-card overflow-hidden shadow-sm shadow-primary/5">
                    <div className="flex items-center gap-2 border-b border-primary/20 bg-primary/5 px-4 py-3">
                      <div className="flex size-6 items-center justify-center rounded-md bg-primary/10">
                        <Clock className="size-3 text-primary" />
                      </div>
                      <div className="flex-1 min-w-0">
                        <div className="text-xs font-semibold text-foreground">
                          {formatRunTimestamp(conversation.createdAt)}
                        </div>
                        <div className="text-[10px] text-muted-foreground truncate">
                          {conversation.title ?? "Untitled"}
                        </div>
                      </div>
                      <button
                        className="shrink-0 rounded-md border border-primary/20 bg-primary/10 px-2.5 py-1 text-[10px] font-medium text-primary hover:bg-primary/20 transition-colors"
                        onClick={() => { setGroupReaderMode(false); void onSelectConversation(conversation.id); }}
                      >
                        View full
                      </button>
                    </div>
                    <div className="px-4 py-3">
                      {assistantMessages.length > 0 ? (
                        assistantMessages.map((m) => (
                          <div key={m.id} className="prose prose-sm dark:prose-invert max-w-none prose-pre:bg-[#0d1117] prose-pre:text-sm prose-code:before:content-none prose-code:after:content-none">
                            <ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={[rehypeHighlight]}>
                              {m.content}
                            </ReactMarkdown>
                          </div>
                        ))
                      ) : (
                        <p className="text-xs text-muted-foreground italic">No output for this run.</p>
                      )}
                    </div>
                  </div>
                );
              })}
              {activeReaderGroup && groupReaderCount < activeReaderGroup.conversations.length && (
                <div className="flex justify-center pt-2 pb-4">
                  <button
                    className="inline-flex items-center gap-2 rounded-lg border border-border bg-card px-4 py-2 text-xs font-medium text-muted-foreground hover:text-foreground hover:bg-accent transition-colors"
                    onClick={() => setGroupReaderCount((prev) => prev + 10)}
                    disabled={groupReaderLoading}
                  >
                    {groupReaderLoading ? (
                      <Loader2 className="size-3 animate-spin" />
                    ) : (
                      <ChevronDown className="size-3" />
                    )}
                    See more ({activeReaderGroup.conversations.length - groupReaderCount} remaining)
                  </button>
                </div>
              )}
              {!groupReaderLoading && groupReaderData.length > 0 && groupReaderCount >= (activeReaderGroup?.conversations.length ?? 0) && (
                <p className="text-center text-[10px] text-muted-foreground py-2">All runs loaded.</p>
              )}
            </div>
          </div>
        ) : (
          <>
          {/* Messages (always visible; wizard appends inline when active) */}
          <ScrollArea className="relative flex-1 min-h-0 h-full">
            <div ref={scrollContainerRef} className="absolute inset-0 overflow-y-auto">
            <div className="mx-auto flex w-full max-w-3xl flex-col gap-4 p-6">
              {messages.map((m, idx) => {
                const isLastAssistant =
                  m.role === "assistant" &&
                  !messages.slice(idx + 1).some((n) => n.role === "assistant");
                return (
                  <MessageBubble
                    key={m.id}
                    message={m}
                    activities={activitiesMap[m.id]}
                    artifacts={artifactsMap[m.id]}
                    onSendMessage={(text) => void onSend(text)}
                    isLastAssistant={isLastAssistant}
                  />
                );
              })}
              {runningConversationId === selectedConversationId && runningConversationId !== null && (
                <StreamingMessage
                  content={streamContent}
                  activities={streamActivities}
                  artifacts={streamArtifacts}
                  onSendMessage={(text) => void onSend(text)}
                />
              )}
              {error ? <p className="text-sm text-destructive">{error}</p> : null}

              <div ref={messagesEndRef} />
            </div>
            </div>

            {(showScrollToTop || showScrollToBottom) && (
              <div className="absolute bottom-3 left-1/2 -translate-x-1/2 z-10 flex items-center gap-1.5">
                {showScrollToTop && (
                  <button
                    onClick={scrollToTopOfChat}
                    className="flex size-8 items-center justify-center rounded-full border border-border bg-card/90 backdrop-blur-sm shadow-md hover:bg-accent transition-colors"
                    aria-label="Scroll to top"
                  >
                    <ArrowUp className="size-4 text-muted-foreground" />
                  </button>
                )}
                {showScrollToBottom && (
                  <button
                    onClick={scrollToEndOfChat}
                    className="flex size-8 items-center justify-center rounded-full border border-border bg-card/90 backdrop-blur-sm shadow-md hover:bg-accent transition-colors"
                    aria-label="Scroll to bottom"
                  >
                    <ArrowDown className="size-4 text-muted-foreground" />
                  </button>
                )}
              </div>
            )}
          </ScrollArea>
          </>
        )}

        {/* Input — hidden in reader mode */}
        {!groupReaderMode && <div className="border-t border-border p-4">
          <div className="mx-auto w-full max-w-3xl">
            <div className="relative flex items-end gap-2">
              <div className="relative flex-1">
                {/* @ mention dropdown */}
                {mentionQuery !== null && mentionItems.length > 0 && (
                  <div className="absolute bottom-full left-0 mb-1 w-72 overflow-hidden rounded-lg border border-border bg-popover shadow-lg z-50">
                    <div className="px-2 py-1.5 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground border-b border-border">
                      Pages, Workflows &amp; Agents
                    </div>
                    {mentionItems.map((item, i) => {
                      const active = i === mentionIndex;
                      const iconBg = active
                        ? item.type === "page" ? "bg-blue-500/20" : item.type === "workflow" ? "bg-orange-500/20" : "bg-purple-500/20"
                        : "bg-muted";
                      const iconColor = active
                        ? item.type === "page" ? "text-blue-400" : item.type === "workflow" ? "text-orange-400" : "text-purple-400"
                        : "text-muted-foreground";
                      return (
                        <button
                          key={item.id}
                          className={[
                            "flex w-full items-center gap-2 px-3 py-2.5 text-sm text-left transition-colors border-l-2",
                            active
                              ? "bg-primary/15 border-l-primary text-foreground font-medium"
                              : "border-l-transparent hover:bg-accent/60 text-muted-foreground",
                          ].join(" ")}
                          onMouseDown={(e) => { e.preventDefault(); selectMention(item); }}
                          onMouseEnter={() => setMentionIndex(i)}
                        >
                          <div className={`flex size-6 items-center justify-center rounded-md shrink-0 ${iconBg}`}>
                            {item.type === "page"
                              ? <FileText className={`size-3.5 ${iconColor}`} />
                              : item.type === "workflow"
                              ? <GitBranch className={`size-3.5 ${iconColor}`} />
                              : <Bot className={`size-3.5 ${iconColor}`} />
                            }
                          </div>
                          <span className="truncate flex-1">{item.name}</span>
                          <span className="flex items-center gap-1 shrink-0 ml-1">
                            {"pinned" in item && item.pinned && (
                              <span className="text-[9px] font-semibold uppercase tracking-wide text-amber-400">pinned</span>
                            )}
                            {"recent" in item && item.recent && !("pinned" in item && item.pinned) && (
                              <span className="text-[9px] font-semibold uppercase tracking-wide text-emerald-400">recent</span>
                            )}
                            <span className={`text-[10px] ${active ? "text-primary" : "text-muted-foreground"}`}>{item.type}</span>
                          </span>
                        </button>
                      );
                    })}
                    {mentionHiddenCount > 0 && (
                      <div className="px-3 py-1.5 text-[10px] text-muted-foreground border-t border-border bg-muted/30 flex items-center gap-1">
                        <Search className="size-3 shrink-0" />
                        {mentionHiddenCount} more — type to search
                      </div>
                    )}
                  </div>
                )}
                <input
                  ref={fileInputRef}
                  type="file"
                  multiple
                  accept="image/*,.txt,.md,.csv,.json,.xml,.yaml,.yml,.log,.html,.pdf"
                  className="hidden"
                  onChange={(e) => { if (e.target.files) void handleFiles(e.target.files); }}
                />
                <div
                  className="flex w-full flex-col rounded-xl border border-input bg-card ring-offset-background focus-within:ring-2 focus-within:ring-ring focus-within:ring-offset-2 min-h-[48px] overflow-hidden"
                  onClick={() => chatInputRef.current?.focus()}
                  onDrop={handleDrop}
                  onDragOver={handleDragOver}
                >
                  {/* Attachment preview strip */}
                  {pendingAttachments.length > 0 && (
                    <div className="flex gap-2 px-3 pt-2 pb-1 flex-wrap">
                      {pendingAttachments.map((att) => (
                        <div key={att.id} className="relative group">
                          {isImageMime(att.mimeType) ? (
                            <img
                              src={getUploadUrl(att.id)}
                              alt={att.filename}
                              className="size-14 rounded-lg object-cover border border-border"
                            />
                          ) : (
                            <div className="flex items-center gap-1.5 rounded-lg border border-border bg-muted/50 px-2.5 py-1.5 text-xs text-muted-foreground">
                              <FileIcon className="size-3.5 shrink-0" />
                              <span className="max-w-[100px] truncate">{att.filename}</span>
                            </div>
                          )}
                          <button
                            onClick={(e) => { e.stopPropagation(); removeAttachment(att.id); }}
                            className="absolute -top-1.5 -right-1.5 flex size-4 items-center justify-center rounded-full bg-destructive text-destructive-foreground opacity-0 group-hover:opacity-100 transition-opacity"
                          >
                            <X className="size-2.5" />
                          </button>
                        </div>
                      ))}
                      {uploading && (
                        <div className="flex size-14 items-center justify-center rounded-lg border border-dashed border-border">
                          <Loader2 className="size-4 animate-spin text-muted-foreground" />
                        </div>
                      )}
                    </div>
                  )}
                  <div className="flex items-center gap-1.5 px-3 max-h-40 overflow-y-auto">
                    {/* Mention pills inline with text */}
                    {mentions.map((m) => (
                      <span
                        key={m.id}
                        className={[
                          "inline-flex items-center gap-1 rounded-full border px-2 py-1 text-xs select-none whitespace-nowrap shrink-0",
                          m.type === "agent"
                            ? "border-purple-500/30 bg-purple-500/10 text-purple-400"
                            : "border-primary/30 bg-primary/10 text-primary",
                        ].join(" ")}
                      >
                        {m.type === "page" ? <FileText className="size-3" /> : m.type === "workflow" ? <GitBranch className="size-3" /> : <Bot className="size-3" />}
                        {m.name}
                        <button
                          onClick={(e) => { e.stopPropagation(); removeMention(m.id); }}
                          className="hover:text-destructive"
                        >
                          <X className="size-3" />
                        </button>
                      </span>
                    ))}
                    <textarea
                      ref={chatInputRef}
                      value={draft}
                      onChange={handleChatInput}
                      onKeyDown={handleKeyDown}
                      onPaste={handlePaste}
                      placeholder={mentions.length > 0 || pendingAttachments.length > 0 ? "Type your message…" : `Send a message to ${selectedAgent?.name ?? "agent"}… (@ to mention)`}
                      disabled={runningConversationId === selectedConversationId || !selectedConversationId}
                      rows={1}
                      className="flex-1 min-w-0 bg-transparent py-3 pr-16 text-sm placeholder:text-muted-foreground focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-50 resize-none border-0"
                      style={{ height: "48px", lineHeight: "1.5" }}
                      onInput={(e) => {
                        const t = e.currentTarget;
                        t.style.height = "48px";
                        t.style.height = Math.min(t.scrollHeight, 160) + "px";
                      }}
                    />
                  </div>
                </div>
                <div className="absolute right-2 bottom-1.5 flex items-center gap-1">
                  <button
                    className="flex size-8 items-center justify-center rounded-lg text-muted-foreground hover:text-foreground disabled:opacity-50"
                    onClick={() => fileInputRef.current?.click()}
                    disabled={runningConversationId === selectedConversationId || !selectedConversationId || uploading}
                    title="Attach files or images"
                  >
                    <Paperclip className="size-4" />
                  </button>
                  <button className="flex size-8 items-center justify-center rounded-lg text-muted-foreground hover:text-foreground">
                    <Mic className="size-4" />
                  </button>
                  <Button
                    size="icon"
                    className="size-8 rounded-lg"
                    onClick={() => void onSend()}
                    disabled={runningConversationId === selectedConversationId || (!draft.trim() && mentions.length === 0 && pendingAttachments.length === 0)}
                  >
                    <Send className="size-4" />
                  </Button>
                </div>
              </div>
            </div>
          </div>
          <p className="mx-auto mt-2 max-w-3xl text-center text-[10px] text-muted-foreground">
            AI can make mistakes. Please verify important information.
          </p>
        </div>}
      </section>

      {/* Live browser panel — shown when a browser tool is active */}
      {browserViewerUrl && (
        <div className="flex w-1/2 min-h-0 flex-col border-l border-border bg-background">
          <div className="flex shrink-0 items-center justify-between border-b border-border px-4 py-2">
            <span className="flex items-center gap-2 text-sm font-medium text-muted-foreground">
              <span className="inline-flex size-2 rounded-full bg-green-500 animate-pulse" />
              <Monitor className="size-3.5" />
              Live Browser
            </span>
            <button
              className="flex size-6 items-center justify-center rounded hover:bg-accent"
              onClick={() => setBrowserViewerUrl(null)}
            >
              <X className="size-3.5" />
            </button>
          </div>
          <iframe
            src={browserViewerUrl}
            className="flex-1 w-full border-0"
            sandbox="allow-same-origin allow-scripts"
            title="Live browser session"
          />
        </div>
      )}

      </div>{/* end chat+panel flex row */}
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
