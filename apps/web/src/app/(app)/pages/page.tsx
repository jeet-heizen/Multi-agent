"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { Plus, Trash2, Loader2, LayoutDashboard } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { ScrollArea } from "@/components/ui/scroll-area";
import { createPage, deletePage, listPages } from "@/features/pages/api/pages-api";
import type { PagePublic } from "@/features/pages/types/pages-types";

export default function PagesPage(): React.JSX.Element {
  const router = useRouter();
  const [pages, setPages] = React.useState<PagePublic[]>([]);
  const [isLoading, setIsLoading] = React.useState(true);
  const [dialogOpen, setDialogOpen] = React.useState(false);
  const [title, setTitle] = React.useState("");
  const [description, setDescription] = React.useState("");
  const [isGenerating, setIsGenerating] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  React.useEffect(() => {
    listPages()
      .then(setPages)
      .catch((e) => setError(String(e)))
      .finally(() => setIsLoading(false));
  }, []);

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

  async function handleDelete(pageId: string, e: React.MouseEvent) {
    e.stopPropagation();
    setPages((prev) => prev.filter((p) => p.id !== pageId));
    try {
      await deletePage(pageId);
    } catch {
      // Re-fetch on failure
      listPages().then(setPages).catch(() => null);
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
            {pages.map((page) => (
              <Card
                key={page.id}
                className="cursor-pointer transition-all duration-200 ease-out hover:-translate-y-0.5 hover:shadow-md hover:border-primary/20 hover:bg-muted/50"
                onClick={() => router.push(`/pages/${page.id}`)}
              >
                <CardContent className="flex items-start justify-between p-4">
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-medium">{page.title}</p>
                    {page.description && (
                      <p className="mt-1 line-clamp-2 text-xs text-muted-foreground">
                        {page.description}
                      </p>
                    )}
                    <p className="mt-2 text-xs text-muted-foreground">
                      {new Date(page.updatedAt).toLocaleDateString()}
                    </p>
                  </div>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="ml-2 shrink-0 text-muted-foreground hover:text-destructive"
                    onClick={(e) => void handleDelete(page.id, e)}
                  >
                    <Trash2 className="size-4" />
                  </Button>
                </CardContent>
              </Card>
            ))}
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
