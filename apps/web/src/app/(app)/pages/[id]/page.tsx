"use client";

import * as React from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { ArrowLeft, Check, Loader2, Pencil, PenLine, Send, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ScrollArea } from "@/components/ui/scroll-area";
import { getPage, streamPageEdit, updatePage } from "@/features/pages/api/pages-api";
import { getAccessToken } from "@/features/auth/utils/token-storage";
import type { PageDetailPublic } from "@/features/pages/types/pages-types";
import { runtimeEnv } from "@/lib/runtime-env";

const API_BASE = runtimeEnv("NEXT_PUBLIC_API_URL", "http://localhost:8000");

function injectToken(html: string, token: string): string {
  const script = `<script>window.__AUTH_TOKEN__=${JSON.stringify(token)};window.__API_BASE__=${JSON.stringify(API_BASE)};</script>`;
  if (html.includes("<head>")) {
    return html.replace("<head>", `<head>${script}`);
  }
  return script + html;
}

type ChatMessage = { role: "user" | "assistant"; content: string };

export default function PageViewerPage(): React.JSX.Element {
  const params = useParams<{ id: string }>();
  const pageId = params.id;

  const [page, setPage] = React.useState<PageDetailPublic | null>(null);
  const [currentHtml, setCurrentHtml] = React.useState("");
  const [streamingHtml, setStreamingHtml] = React.useState<string | null>(null);
  const [isLoading, setIsLoading] = React.useState(true);
  const [isEditing, setIsEditing] = React.useState(false);
  const [instruction, setInstruction] = React.useState("");
  const [chatMessages, setChatMessages] = React.useState<ChatMessage[]>([]);
  const [error, setError] = React.useState<string | null>(null);
  const [isTitleEditing, setIsTitleEditing] = React.useState(false);
  const [titleValue, setTitleValue] = React.useState("");
  const [isSavingTitle, setIsSavingTitle] = React.useState(false);
  const titleInputRef = React.useRef<HTMLInputElement>(null);
  const chatEndRef = React.useRef<HTMLDivElement>(null);

  React.useEffect(() => {
    if (!pageId) return;
    getPage(pageId)
      .then((p) => {
        setPage(p);
        setCurrentHtml(p.htmlContent);
      })
      .catch((e) => setError(String(e)))
      .finally(() => setIsLoading(false));
  }, [pageId]);

  React.useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [chatMessages, isEditing]);

  const iframeSrcdoc = React.useMemo(() => {
    const html = streamingHtml ?? currentHtml;
    if (!html) return "";
    const token = getAccessToken() ?? "";
    return injectToken(html, token);
  }, [currentHtml, streamingHtml]);

  async function handleEdit() {
    if (!instruction.trim() || isEditing || !pageId) return;
    const userInstruction = instruction.trim();
    setInstruction("");
    setIsEditing(true);
    setError(null);
    setChatMessages((prev) => [...prev, { role: "user", content: userInstruction }]);

    let accumulated = "";
    try {
      for await (const event of streamPageEdit(pageId, userInstruction)) {
        if (event.type === "token") {
          accumulated += event.value;
          setStreamingHtml(accumulated);
        } else if (event.type === "done") {
          const final = accumulated.trim();
          setCurrentHtml(final);
          setStreamingHtml(null);
          setChatMessages((prev) => [
            ...prev,
            { role: "assistant", content: "Page updated successfully." },
          ]);
        } else if (event.type === "error") {
          setError(event.message);
          setStreamingHtml(null);
        }
      }
    } catch (e) {
      setError(String(e));
      setStreamingHtml(null);
    } finally {
      setIsEditing(false);
    }
  }

  function startTitleEdit() {
    if (!page) return;
    setTitleValue(page.title);
    setIsTitleEditing(true);
    setTimeout(() => titleInputRef.current?.select(), 0);
  }

  function cancelTitleEdit() {
    setIsTitleEditing(false);
    setTitleValue("");
  }

  async function saveTitleEdit() {
    const newTitle = titleValue.trim();
    if (!newTitle || !pageId || !page) return;
    if (newTitle === page.title) {
      cancelTitleEdit();
      return;
    }
    setIsSavingTitle(true);
    try {
      const updated = await updatePage(pageId, { title: newTitle });
      setPage((prev) => (prev ? { ...prev, title: updated.title } : prev));
      setIsTitleEditing(false);
    } catch {
      // keep the edit open on failure
    } finally {
      setIsSavingTitle(false);
    }
  }

  if (isLoading) {
    return (
      <div className="flex h-full items-center justify-center">
        <Loader2 className="size-6 animate-spin text-muted-foreground" />
      </div>
    );
  }

  if (!page && !isLoading) {
    return (
      <div className="flex h-full items-center justify-center">
        <p className="text-muted-foreground">{error ?? "Page not found."}</p>
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col">
      {/* Top bar */}
      <div className="flex items-center gap-3 border-b border-border px-4 py-3">
        <Link href="/pages">
          <Button variant="ghost" size="icon">
            <ArrowLeft className="size-4" />
          </Button>
        </Link>
        <div className="min-w-0 flex-1">
          {isTitleEditing ? (
            <div className="flex items-center gap-1.5">
              <Input
                ref={titleInputRef}
                value={titleValue}
                onChange={(e) => setTitleValue(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") void saveTitleEdit();
                  if (e.key === "Escape") cancelTitleEdit();
                }}
                disabled={isSavingTitle}
                className="h-7 text-sm font-medium"
              />
              <Button
                size="icon"
                variant="ghost"
                className="size-7 shrink-0"
                onClick={() => void saveTitleEdit()}
                disabled={isSavingTitle || !titleValue.trim()}
              >
                {isSavingTitle ? (
                  <Loader2 className="size-3.5 animate-spin" />
                ) : (
                  <Check className="size-3.5" />
                )}
              </Button>
              <Button
                size="icon"
                variant="ghost"
                className="size-7 shrink-0"
                onClick={cancelTitleEdit}
                disabled={isSavingTitle}
              >
                <X className="size-3.5" />
              </Button>
            </div>
          ) : (
            <button
              type="button"
              onClick={startTitleEdit}
              className="group flex w-full items-center gap-1.5 text-left"
            >
              <p className="truncate font-medium">{page?.title}</p>
              <Pencil className="size-3.5 shrink-0 text-muted-foreground opacity-0 transition-opacity group-hover:opacity-100" />
            </button>
          )}
          {page?.description && !isTitleEditing && (
            <p className="truncate text-xs text-muted-foreground">{page.description}</p>
          )}
        </div>
        {isEditing && (
          <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <Loader2 className="size-3 animate-spin" />
            Rewriting…
          </span>
        )}
      </div>

      {/* Split view: iframe (left) + chat (right) */}
      <div className="flex flex-1 overflow-hidden">
        {/* Iframe preview */}
        <div className="relative flex-1 overflow-hidden bg-slate-950">
          {iframeSrcdoc ? (
            <iframe
              key={currentHtml}
              srcDoc={iframeSrcdoc}
              className="h-full w-full border-0"
              sandbox="allow-scripts allow-same-origin allow-forms"
              title={page?.title ?? "Page"}
            />
          ) : (
            <div className="flex h-full flex-col items-center justify-center gap-3 text-muted-foreground">
              <PenLine className="size-8" />
              <p className="text-sm">No content yet. Use the chat to generate.</p>
            </div>
          )}
        </div>

        {/* Chat panel */}
        <div className="flex w-80 shrink-0 flex-col border-l border-border">
          <div className="border-b border-border px-4 py-3">
            <p className="text-sm font-medium">Edit with AI</p>
            <p className="text-xs text-muted-foreground">
              Describe changes and the page updates live
            </p>
          </div>

          <ScrollArea className="flex-1 p-4">
            {chatMessages.length === 0 && (
              <p className="pt-4 text-center text-xs text-muted-foreground">
                Describe an edit, e.g. &quot;Add a table of agents below the charts&quot;
              </p>
            )}
            {chatMessages.map((msg, i) => (
              <div
                key={i}
                className={`mb-3 flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}
              >
                <div
                  className={`max-w-[85%] rounded-lg px-3 py-2 text-sm ${
                    msg.role === "user"
                      ? "bg-primary text-primary-foreground"
                      : "bg-muted text-foreground"
                  }`}
                >
                  {msg.content}
                </div>
              </div>
            ))}
            {isEditing && (
              <div className="mb-3 flex justify-start">
                <div className="flex items-center gap-2 rounded-lg bg-muted px-3 py-2 text-sm text-muted-foreground">
                  <Loader2 className="size-3 animate-spin" />
                  Rewriting page…
                </div>
              </div>
            )}
            {error && (
              <p className="mt-2 text-center text-xs text-destructive">{error}</p>
            )}
            <div ref={chatEndRef} />
          </ScrollArea>

          <div className="border-t border-border p-3">
            <div className="flex gap-2">
              <Input
                placeholder="Make the header blue…"
                value={instruction}
                onChange={(e) => setInstruction(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    void handleEdit();
                  }
                }}
                disabled={isEditing}
                className="flex-1"
              />
              <Button
                size="icon"
                onClick={() => void handleEdit()}
                disabled={isEditing || !instruction.trim()}
              >
                <Send className="size-4" />
              </Button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
