"use client";

import * as React from "react";
import {
  Folder,
  FileText,
  FileCode,
  FileJson,
  Image,
  File,
  Trash2,
  Download,
  Upload,
  RefreshCw,
  ChevronRight,
  FolderOpen,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { useAuth } from "@/features/auth/hooks/auth-context";
import {
  listWorkspaceFiles,
  getFileContent,
  deleteWorkspaceFile,
  getDownloadUrl,
  uploadToWorkspace,
  type WorkspaceFile,
} from "@/features/workspace/api/workspace-api";

const TEXT_EXTENSIONS = new Set([
  "py", "js", "ts", "tsx", "jsx", "json", "md", "txt", "csv",
  "sh", "bash", "yaml", "yml", "toml", "ini", "cfg", "env",
  "html", "css", "xml", "sql", "log", "mjs", "cjs",
]);

const IMAGE_EXTENSIONS = new Set(["png", "jpg", "jpeg", "gif", "webp", "svg"]);

function fileExtension(path: string): string {
  const parts = path.split(".");
  return parts.length > 1 ? parts[parts.length - 1].toLowerCase() : "";
}

function FileIcon({ path, isDir }: { path: string; isDir: boolean }) {
  if (isDir) return <Folder className="size-4 text-yellow-500 shrink-0" />;
  const ext = fileExtension(path);
  if (["py", "js", "ts", "tsx", "jsx", "sh", "bash"].includes(ext))
    return <FileCode className="size-4 text-blue-400 shrink-0" />;
  if (ext === "json") return <FileJson className="size-4 text-green-400 shrink-0" />;
  if (IMAGE_EXTENSIONS.has(ext)) return <Image className="size-4 text-purple-400 shrink-0" />;
  if (["txt", "md", "csv", "log"].includes(ext))
    return <FileText className="size-4 text-muted-foreground shrink-0" />;
  return <File className="size-4 text-muted-foreground shrink-0" />;
}

function formatSize(bytes: number): string {
  if (bytes === 0) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatDate(iso: string): string {
  try {
    return new Date(iso).toLocaleDateString(undefined, {
      month: "short", day: "numeric", year: "numeric",
    });
  } catch {
    return iso;
  }
}

export default function WorkspacePage() {
  const { state } = useAuth();
  const [files, setFiles] = React.useState<WorkspaceFile[]>([]);
  const [loading, setLoading] = React.useState(false);
  const [selected, setSelected] = React.useState<WorkspaceFile | null>(null);
  const [content, setContent] = React.useState<string | null>(null);
  const [previewLoading, setPreviewLoading] = React.useState(false);
  const [deleting, setDeleting] = React.useState<string | null>(null);
  const [uploading, setUploading] = React.useState(false);
  const fileInputRef = React.useRef<HTMLInputElement>(null);

  const fetchFiles = React.useCallback(async () => {
    setLoading(true);
    try {
      const list = await listWorkspaceFiles();
      setFiles(list);
    } catch {
      setFiles([]);
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    void fetchFiles();
  }, [state.status, fetchFiles]);

  const handleSelect = React.useCallback(async (f: WorkspaceFile) => {
    if (f.isDir) return;
    setSelected(f);
    setContent(null);
    const ext = fileExtension(f.path);
    if (TEXT_EXTENSIONS.has(ext)) {
      setPreviewLoading(true);
      try {
        const text = await getFileContent(f.path);
        setContent(text);
      } catch {
        setContent("(Unable to preview this file)");
      } finally {
        setPreviewLoading(false);
      }
    } else if (IMAGE_EXTENSIONS.has(ext)) {
      setContent("__image__");
    } else {
      setContent("__download__");
    }
  }, []);

  const handleDelete = React.useCallback(
    async (f: WorkspaceFile, e: React.MouseEvent) => {
      e.stopPropagation();
      if (!confirm(`Delete "${f.path}"?`)) return;
      setDeleting(f.path);
      try {
        await deleteWorkspaceFile(f.path);
        setFiles((prev) => prev.filter((x) => x.path !== f.path));
        if (selected?.path === f.path) {
          setSelected(null);
          setContent(null);
        }
      } catch {
        alert("Failed to delete file.");
      } finally {
        setDeleting(null);
      }
    },
    [selected],
  );

  const handleUpload = React.useCallback(
    async (e: React.ChangeEvent<HTMLInputElement>) => {
      const file = e.target.files?.[0];
      if (!file) return;
      setUploading(true);
      try {
        await uploadToWorkspace(file);
        await fetchFiles();
      } catch {
        alert("Upload failed.");
      } finally {
        setUploading(false);
        e.target.value = "";
      }
    },
    [fetchFiles],
  );

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-background">
      {/* Header */}
      <div className="flex items-center justify-between border-b border-border px-6 py-4 shrink-0">
        <div className="flex items-center gap-2">
          <FolderOpen className="size-5 text-muted-foreground" />
          <h1 className="text-lg font-semibold">Workspace</h1>
          <span className="text-sm text-muted-foreground">
            {files.filter((f) => !f.isDir).length} files
          </span>
        </div>
        <div className="flex items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => void fetchFiles()}
            disabled={loading}
          >
            <RefreshCw className={["size-4", loading ? "animate-spin" : ""].join(" ")} />
          </Button>
          <input
            ref={fileInputRef}
            type="file"
            className="hidden"
            onChange={handleUpload}
          />
          <Button
            size="sm"
            onClick={() => fileInputRef.current?.click()}
            disabled={uploading}
          >
            <Upload className="size-4 mr-1.5" />
            {uploading ? "Uploading…" : "Upload"}
          </Button>
        </div>
      </div>

      {/* Body */}
      <div className="flex flex-1 overflow-hidden">
        {/* File list */}
        <div className="w-80 shrink-0 border-r border-border flex flex-col">
          <ScrollArea className="flex-1">
            {loading && files.length === 0 ? (
              <div className="p-6 text-center text-sm text-muted-foreground">Loading…</div>
            ) : files.length === 0 ? (
              <div className="p-6 text-center text-sm text-muted-foreground">
                No files yet. Ask an agent to create files in <code>/workspace</code>.
              </div>
            ) : (
              <div className="py-2">
                {files.map((f) => (
                  <button
                    key={f.path}
                    onClick={() => void handleSelect(f)}
                    className={[
                      "w-full flex items-center gap-2 px-4 py-2 text-sm text-left transition-colors group/row",
                      selected?.path === f.path
                        ? "bg-accent text-accent-foreground"
                        : "hover:bg-accent/50 text-foreground",
                    ].join(" ")}
                  >
                    <FileIcon path={f.path} isDir={f.isDir} />
                    <span className="flex-1 truncate font-mono text-xs">
                      {f.path.replace(/\/$/, "").split("/").pop()}
                    </span>
                    {!f.isDir && (
                      <span className="text-[10px] text-muted-foreground shrink-0 hidden group-hover/row:block">
                        {formatSize(f.size)}
                      </span>
                    )}
                    {!f.isDir && (
                      <div className="hidden group-hover/row:flex items-center gap-1 shrink-0">
                        <a
                          href={getDownloadUrl(f.path)}
                          download
                          onClick={(e) => e.stopPropagation()}
                          className="flex size-6 items-center justify-center rounded hover:bg-accent text-muted-foreground hover:text-foreground"
                        >
                          <Download className="size-3.5" />
                        </a>
                        <button
                          onClick={(e) => void handleDelete(f, e)}
                          disabled={deleting === f.path}
                          className="flex size-6 items-center justify-center rounded hover:bg-destructive/10 text-muted-foreground hover:text-destructive"
                        >
                          <Trash2 className="size-3.5" />
                        </button>
                      </div>
                    )}
                  </button>
                ))}
              </div>
            )}
          </ScrollArea>
        </div>

        {/* Preview pane */}
        <div className="flex-1 flex flex-col overflow-hidden">
          {!selected ? (
            <div className="flex-1 flex items-center justify-center text-sm text-muted-foreground">
              <div className="text-center space-y-2">
                <FileText className="size-10 mx-auto text-muted-foreground/30" />
                <p>Select a file to preview</p>
              </div>
            </div>
          ) : (
            <>
              {/* Preview header */}
              <div className="flex items-center gap-2 border-b border-border px-4 py-3 shrink-0">
                <FileIcon path={selected.path} isDir={false} />
                <span className="font-mono text-sm font-medium text-foreground flex items-center gap-1">
                  {selected.path.split("/").filter(Boolean).map((part, i, arr) => (
                    <React.Fragment key={i}>
                      {i > 0 && <ChevronRight className="size-3 text-muted-foreground" />}
                      <span className={i === arr.length - 1 ? "text-foreground" : "text-muted-foreground"}>
                        {part}
                      </span>
                    </React.Fragment>
                  ))}
                </span>
                <span className="ml-auto text-xs text-muted-foreground">
                  {formatSize(selected.size)} · {formatDate(selected.modified)}
                </span>
                <a
                  href={getDownloadUrl(selected.path)}
                  download
                  className="ml-2"
                >
                  <Button variant="outline" size="sm">
                    <Download className="size-3.5 mr-1.5" />
                    Download
                  </Button>
                </a>
              </div>

              {/* Preview content */}
              <ScrollArea className="flex-1">
                {previewLoading ? (
                  <div className="p-6 text-sm text-muted-foreground">Loading…</div>
                ) : content === "__image__" ? (
                  <div className="p-6">
                    <img
                      src={getDownloadUrl(selected.path)}
                      alt={selected.path}
                      className="max-w-full rounded-lg border border-border"
                    />
                  </div>
                ) : content === "__download__" ? (
                  <div className="p-6 text-sm text-muted-foreground">
                    This file type cannot be previewed. Use the Download button to open it.
                  </div>
                ) : content !== null ? (
                  <pre className="p-4 text-xs font-mono whitespace-pre-wrap break-all leading-relaxed text-foreground">
                    {content}
                  </pre>
                ) : null}
              </ScrollArea>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
