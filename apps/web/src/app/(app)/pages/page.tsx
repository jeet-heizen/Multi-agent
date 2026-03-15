"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { Plus, Loader2, LayoutDashboard, Heart, Clock } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { ScrollArea } from "@/components/ui/scroll-area";
import { createPage, listPages } from "@/features/pages/api/pages-api";
import type { PagePublic } from "@/features/pages/types/pages-types";

function formatUpdatedAt(iso: string): string {
  const d = new Date(iso);
  const now = new Date();
  const diffMs = now.getTime() - d.getTime();
  const diffMin = Math.floor(diffMs / 60000);
  if (diffMin < 1) return "Updated just now";
  if (diffMin < 60) return `Updated ${diffMin}m ago`;
  const diffHrs = Math.floor(diffMin / 60);
  if (diffHrs < 24) return `Updated ${diffHrs}h ago`;
  const diffDays = Math.floor(diffHrs / 24);
  if (diffDays === 1) return "Updated yesterday";
  if (diffDays < 7) return `Updated ${diffDays}d ago`;
  return `Updated ${d.toLocaleDateString("en-US", { month: "short", day: "numeric" })}`;
}

export default function PagesPage(): React.JSX.Element {
  const router = useRouter();
  const [pages, setPages] = React.useState<PagePublic[]>([]);
  const [isLoading, setIsLoading] = React.useState(true);
  const [dialogOpen, setDialogOpen] = React.useState(false);
  const [title, setTitle] = React.useState("");
  const [description, setDescription] = React.useState("");
  const [isGenerating, setIsGenerating] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [favoritePageIds, setFavoritePageIds] = React.useState<Set<string>>(new Set());

  React.useEffect(() => {
    const stored = localStorage.getItem("favorite-page-ids");
    if (stored) {
      try { setFavoritePageIds(new Set(JSON.parse(stored) as string[])); } catch { /* ignore */ }
    }
  }, []);

  React.useEffect(() => {
    listPages()
      .then(setPages)
      .catch((e) => setError(String(e)))
      .finally(() => setIsLoading(false));
  }, []);

  function toggleFavorite(pageId: string, e: React.MouseEvent) {
    e.stopPropagation();
    setFavoritePageIds((prev) => {
      const next = new Set(prev);
      if (next.has(pageId)) { next.delete(pageId); } else { next.add(pageId); }
      localStorage.setItem("favorite-page-ids", JSON.stringify([...next]));
      return next;
    });
  }

  const sortedPages = React.useMemo(() => {
    return [...pages].sort((a, b) => {
      const aFav = favoritePageIds.has(a.id);
      const bFav = favoritePageIds.has(b.id);
      if (aFav && !bFav) return -1;
      if (!aFav && bFav) return 1;
      return 0;
    });
  }, [pages, favoritePageIds]);

  async function handleCreate() {
    if (!title.trim() || isGenerating) return;
    setIsGenerating(true);
    setError(null);
    try {
      const page = await createPage({
        title: title.trim(),
        description: description.trim() || undefined,
      });
      setDialogOpen(false);
      setTitle("");
      setDescription("");
      router.push(`/pages/${page.id}`);
    } catch (e) {
      setError(String(e));
    } finally {
      setIsGenerating(false);
    }
  }

  return (
    <div className="flex h-full flex-col">
      {/* Header */}
      <div className="flex items-center justify-between border-b border-border px-6 py-4">
        <div>
          <h1 className="text-lg font-semibold">Pages</h1>
          <p className="text-sm text-muted-foreground">
            AI-generated dashboards, websites, and kanban boards
          </p>
        </div>
        <Button onClick={() => setDialogOpen(true)} size="sm">
          <Plus className="mr-2 size-4" />
          New Page
        </Button>
      </div>

      {/* Content */}
      <ScrollArea className="flex-1 p-6">
        {isLoading ? (
          <div className="flex h-40 items-center justify-center">
            <Loader2 className="size-6 animate-spin text-muted-foreground" />
          </div>
        ) : pages.length === 0 ? (
          <div className="flex h-60 flex-col items-center justify-center gap-3 text-center">
            <LayoutDashboard className="size-10 text-muted-foreground/40" />
            <p className="text-sm font-medium">No pages yet</p>
            <p className="max-w-xs text-xs text-muted-foreground">
              Create a dashboard, kanban board, or website using AI. You can also ask the main
              agent in Chat to build one for you.
            </p>
            <Button onClick={() => setDialogOpen(true)} variant="outline" size="sm">
              <Plus className="mr-2 size-4" />
              Create your first page
            </Button>
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {sortedPages.map((page) => {
              const isFav = favoritePageIds.has(page.id);
              return (
                <div
                  key={page.id}
                  className="group relative cursor-pointer rounded-xl border border-border bg-card p-4 transition-all duration-200 ease-out hover:shadow-md hover:border-primary/20 hover:bg-accent/20"
                  onClick={() => router.push(`/pages/${page.id}`)}
                >
                  {/* Favorite button – top right */}
                  <button
                    type="button"
                    className="absolute right-3 top-3 rounded-md p-1.5 text-muted-foreground transition-colors hover:bg-accent/50 hover:text-foreground"
                    onClick={(e) => toggleFavorite(page.id, e)}
                    aria-label={isFav ? "Unfavorite" : "Favorite"}
                  >
                    <Heart
                      className={isFav ? "size-4 fill-pink-500 text-pink-500" : "size-4"}
                    />
                  </button>

                  {/* Title */}
                  <div className="mb-1 pr-8">
                    <p className="truncate text-sm font-semibold leading-tight">{page.title}</p>
                  </div>

                  {/* Description */}
                  {page.description ? (
                    <p className="mb-3 line-clamp-2 text-xs text-muted-foreground italic">
                      {page.description}
                    </p>
                  ) : (
                    <div className="mb-3" />
                  )}

                  {/* Bottom left: last updated */}
                  <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
                    <Clock className="size-3 shrink-0" />
                    {formatUpdatedAt(page.updatedAt)}
                  </div>
                </div>
              );
            })}
          </div>
        )}
        {error && (
          <p className="mt-4 text-center text-sm text-destructive">{error}</p>
        )}
      </ScrollArea>

      {/* Create dialog */}
      <Dialog open={dialogOpen} onOpenChange={(o) => { if (!isGenerating) setDialogOpen(o); }}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Create a new page</DialogTitle>
          </DialogHeader>
          <div className="space-y-4 py-2">
            <div className="space-y-1.5">
              <Label htmlFor="page-title">Title</Label>
              <Input
                id="page-title"
                placeholder="Agent Dashboard"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                disabled={isGenerating}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="page-desc">Description</Label>
              <Textarea
                id="page-desc"
                placeholder="A dark dashboard showing my agents in a card grid, with a bar chart of workflow run statuses and a kanban board for tasks..."
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                disabled={isGenerating}
                rows={4}
              />
              <p className="text-xs text-muted-foreground">
                Describe the layout, data, and style. The more detail, the better the result.
              </p>
            </div>
            {error && <p className="text-sm text-destructive">{error}</p>}
          </div>
          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => setDialogOpen(false)}
              disabled={isGenerating}
            >
              Cancel
            </Button>
            <Button
              onClick={() => void handleCreate()}
              disabled={!title.trim() || isGenerating}
            >
              {isGenerating ? (
                <>
                  <Loader2 className="mr-2 size-4 animate-spin" />
                  Generating… (10–20s)
                </>
              ) : (
                "Generate Page"
              )}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
