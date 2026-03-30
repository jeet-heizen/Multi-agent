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
  Database,
  Plus,
  ChevronDown,
  TableProperties,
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
import {
  listCollections,
  listRecords,
  createCollection,
  deleteCollection,
  type DbCollection,
  type DbRecord,
} from "@/features/workspace/api/user-db-api";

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

function sourceTypeBadge(t: string) {
  const colors: Record<string, string> = {
    page: "bg-blue-500/10 text-blue-400",
    workflow: "bg-purple-500/10 text-purple-400",
    manual: "bg-muted text-muted-foreground",
  };
  return (
    <span className={`text-[10px] px-1.5 py-0.5 rounded font-medium ${colors[t] ?? colors.manual}`}>
      {t}
    </span>
  );
}

function RecordTable({ schema, records }: { schema: Record<string, unknown>; records: DbRecord[] }) {
  // Derive columns from schema.properties, fall back to first record's keys
  const schemaProps = (schema?.properties ?? {}) as Record<string, unknown>;
  const columns = Object.keys(schemaProps).length > 0
    ? Object.keys(schemaProps)
    : records.length > 0 ? Object.keys(records[0].data) : [];

  if (records.length === 0) {
    return <p className="text-xs text-muted-foreground py-2">No records yet.</p>;
  }

  if (columns.length === 0) {
    return (
      <pre className="text-xs font-mono whitespace-pre-wrap break-all leading-relaxed text-foreground bg-muted/30 rounded p-2">
        {JSON.stringify(records, null, 2)}
      </pre>
    );
  }

  return (
    <div className="overflow-x-auto rounded border border-border">
      <table className="w-full text-xs">
        <thead>
          <tr className="border-b border-border bg-muted/40">
            {columns.map((col) => (
              <th key={col} className="px-3 py-1.5 text-left font-medium text-muted-foreground whitespace-nowrap">
                {col}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {records.map((r) => (
            <tr key={r.id} className="border-b border-border/50 last:border-0 hover:bg-accent/30">
              {columns.map((col) => (
                <td key={col} className="px-3 py-1.5 font-mono text-foreground max-w-[200px] truncate">
                  {r.data[col] === undefined ? "—" : String(r.data[col])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function WorkspacePage() {
  const { state } = useAuth();

  // ── Files tab state ──────────────────────────────────────────────────────
  const [files, setFiles] = React.useState<WorkspaceFile[]>([]);
  const [loading, setLoading] = React.useState(false);
  const [selected, setSelected] = React.useState<WorkspaceFile | null>(null);
  const [content, setContent] = React.useState<string | null>(null);
  const [previewLoading, setPreviewLoading] = React.useState(false);
  const [deleting, setDeleting] = React.useState<string | null>(null);
  const [uploading, setUploading] = React.useState(false);
  const fileInputRef = React.useRef<HTMLInputElement>(null);

  // ── Tab state ────────────────────────────────────────────────────────────
  const [activeTab, setActiveTab] = React.useState<"files" | "database">("files");

  // ── Database tab state ───────────────────────────────────────────────────
  const [collections, setCollections] = React.useState<DbCollection[]>([]);
  const [dbLoading, setDbLoading] = React.useState(false);
  const [expandedCollection, setExpandedCollection] = React.useState<string | null>(null);
  const [collectionRecords, setCollectionRecords] = React.useState<Record<string, DbRecord[]>>({});
  const [recordsLoading, setRecordsLoading] = React.useState<string | null>(null);
  const [deletingCol, setDeletingCol] = React.useState<string | null>(null);

  // New collection dialog
  const [showNewColDialog, setShowNewColDialog] = React.useState(false);
  const [newColId, setNewColId] = React.useState("");
  const [newColName, setNewColName] = React.useState("");
  const [creatingCol, setCreatingCol] = React.useState(false);
  const [newColError, setNewColError] = React.useState("");

  // ── Files fetch ──────────────────────────────────────────────────────────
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

  // ── Database fetch ───────────────────────────────────────────────────────
  const fetchCollections = React.useCallback(async () => {
    setDbLoading(true);
    try {
      setCollections(await listCollections());
    } catch {
      setCollections([]);
    } finally {
      setDbLoading(false);
    }
  }, []);

  React.useEffect(() => {
    if (state.status !== "authenticated" || activeTab !== "database") return;
    void fetchCollections();
  }, [state.status, activeTab, fetchCollections]);

  const handleExpandCollection = React.useCallback(
    async (collectionId: string) => {
      if (expandedCollection === collectionId) {
        setExpandedCollection(null);
        return;
      }
      setExpandedCollection(collectionId);
      if (collectionRecords[collectionId]) return;
      setRecordsLoading(collectionId);
      try {
        const recs = await listRecords(collectionId);
        setCollectionRecords((prev) => ({ ...prev, [collectionId]: recs }));
      } catch {
        setCollectionRecords((prev) => ({ ...prev, [collectionId]: [] }));
      } finally {
        setRecordsLoading(null);
      }
    },
    [expandedCollection, collectionRecords],
  );

  const handleDeleteCollection = React.useCallback(
    async (col: DbCollection, e: React.MouseEvent) => {
      e.stopPropagation();
      if (!confirm(`Delete collection "${col.collectionId}" and all its records?`)) return;
      setDeletingCol(col.collectionId);
      try {
        await deleteCollection(col.collectionId);
        setCollections((prev) => prev.filter((c) => c.collectionId !== col.collectionId));
        if (expandedCollection === col.collectionId) setExpandedCollection(null);
      } catch {
        alert("Failed to delete collection.");
      } finally {
        setDeletingCol(null);
      }
    },
    [expandedCollection],
  );

  const handleCreateCollection = React.useCallback(async () => {
    setNewColError("");
    if (!newColId.trim()) { setNewColError("Collection ID is required."); return; }
    if (!newColName.trim()) { setNewColError("Display name is required."); return; }
    setCreatingCol(true);
    try {
      await createCollection({ collectionId: newColId.trim(), name: newColName.trim() });
      setShowNewColDialog(false);
      setNewColId("");
      setNewColName("");
      await fetchCollections();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Failed to create collection.";
      setNewColError(msg);
    } finally {
      setCreatingCol(false);
    }
  }, [newColId, newColName, fetchCollections]);

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-background">
      {/* Header */}
      <div className="flex items-center justify-between border-b border-border px-6 py-4 shrink-0">
        <div className="flex items-center gap-4">
          <div className="flex items-center gap-2">
            <FolderOpen className="size-5 text-muted-foreground" />
            <h1 className="text-lg font-semibold">Files & DB</h1>
          </div>
          {/* Tab switcher */}
          <div className="flex items-center gap-1 rounded-md border border-border bg-muted/30 p-0.5">
            <button
              onClick={() => setActiveTab("files")}
              className={[
                "flex items-center gap-1.5 rounded px-3 py-1 text-sm font-medium transition-colors",
                activeTab === "files"
                  ? "bg-background text-foreground shadow-sm"
                  : "text-muted-foreground hover:text-foreground",
              ].join(" ")}
            >
              <FolderOpen className="size-3.5" />
              Files
              <span className="text-[10px] text-muted-foreground">
                {files.filter((f) => !f.isDir).length}
              </span>
            </button>
            <button
              onClick={() => setActiveTab("database")}
              className={[
                "flex items-center gap-1.5 rounded px-3 py-1 text-sm font-medium transition-colors",
                activeTab === "database"
                  ? "bg-background text-foreground shadow-sm"
                  : "text-muted-foreground hover:text-foreground",
              ].join(" ")}
            >
              <Database className="size-3.5" />
              Database
              {collections.length > 0 && (
                <span className="text-[10px] text-muted-foreground">{collections.length}</span>
              )}
            </button>
          </div>
        </div>

        {/* Contextual actions */}
        {activeTab === "files" ? (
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
        ) : (
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => void fetchCollections()}
              disabled={dbLoading}
            >
              <RefreshCw className={["size-4", dbLoading ? "animate-spin" : ""].join(" ")} />
            </Button>
            <Button size="sm" onClick={() => setShowNewColDialog(true)}>
              <Plus className="size-4 mr-1.5" />
              New Collection
            </Button>
          </div>
        )}
      </div>

      {/* Body */}
      {activeTab === "files" ? (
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
      ) : (
        /* ── Database tab ────────────────────────────────────────────────── */
        <div className="flex-1 overflow-hidden">
          <ScrollArea className="h-full">
            {dbLoading && collections.length === 0 ? (
              <div className="p-8 text-center text-sm text-muted-foreground">Loading…</div>
            ) : collections.length === 0 ? (
              <div className="p-8 text-center space-y-3">
                <TableProperties className="size-10 mx-auto text-muted-foreground/30" />
                <p className="text-sm text-muted-foreground">
                  No collections yet. Create one manually or let a page/workflow register its own.
                </p>
                <Button size="sm" variant="outline" onClick={() => setShowNewColDialog(true)}>
                  <Plus className="size-4 mr-1.5" />
                  New Collection
                </Button>
              </div>
            ) : (
              <div className="p-4 space-y-2">
                {collections.map((col) => {
                  const isExpanded = expandedCollection === col.collectionId;
                  const records = collectionRecords[col.collectionId];
                  return (
                    <div
                      key={col.collectionId}
                      className="rounded-lg border border-border overflow-hidden"
                    >
                      {/* Collection row */}
                      <button
                        onClick={() => void handleExpandCollection(col.collectionId)}
                        className="w-full flex items-center gap-3 px-4 py-3 text-left hover:bg-accent/40 transition-colors group/col"
                      >
                        {isExpanded
                          ? <ChevronDown className="size-4 text-muted-foreground shrink-0" />
                          : <ChevronRight className="size-4 text-muted-foreground shrink-0" />
                        }
                        <Database className="size-4 text-green-400 shrink-0" />
                        <span className="font-mono text-sm font-medium text-foreground flex-1 truncate">
                          {col.collectionId}
                        </span>
                        <span className="text-xs text-muted-foreground truncate max-w-[160px] hidden sm:block">
                          {col.name}
                        </span>
                        {sourceTypeBadge(col.sourceType)}
                        <span className="text-xs text-muted-foreground shrink-0">
                          {col.recordCount} record{col.recordCount !== 1 ? "s" : ""}
                        </span>
                        <span className="text-[10px] text-muted-foreground shrink-0 hidden group-hover/col:block">
                          {formatDate(col.createdAt)}
                        </span>
                        <button
                          onClick={(e) => void handleDeleteCollection(col, e)}
                          disabled={deletingCol === col.collectionId}
                          className="ml-1 flex size-6 items-center justify-center rounded opacity-0 group-hover/col:opacity-100 hover:bg-destructive/10 text-muted-foreground hover:text-destructive transition-all"
                        >
                          <Trash2 className="size-3.5" />
                        </button>
                      </button>

                      {/* Expanded content */}
                      {isExpanded && (
                        <div className="border-t border-border px-4 py-3 space-y-3 bg-muted/10">
                          {/* Schema */}
                          <div>
                            <p className="text-[10px] uppercase tracking-wide text-muted-foreground font-medium mb-1">
                              Schema
                            </p>
                            <pre className="text-xs font-mono whitespace-pre-wrap break-all leading-relaxed text-foreground bg-muted/30 rounded p-2 max-h-40 overflow-y-auto">
                              {JSON.stringify(col.schema, null, 2)}
                            </pre>
                          </div>

                          {/* Records */}
                          <div>
                            <p className="text-[10px] uppercase tracking-wide text-muted-foreground font-medium mb-1">
                              Records
                            </p>
                            {recordsLoading === col.collectionId ? (
                              <p className="text-xs text-muted-foreground">Loading…</p>
                            ) : (
                              <RecordTable
                                schema={col.schema}
                                records={records ?? []}
                              />
                            )}
                          </div>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </ScrollArea>
        </div>
      )}

      {/* New Collection Dialog */}
      {showNewColDialog && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50">
          <div className="bg-background border border-border rounded-lg p-6 w-96 space-y-4 shadow-xl">
            <h2 className="font-semibold text-base">New Collection</h2>
            <div className="space-y-3">
              <label className="block space-y-1">
                <span className="text-sm text-muted-foreground">Collection ID</span>
                <input
                  type="text"
                  value={newColId}
                  onChange={(e) => setNewColId(e.target.value)}
                  placeholder="e.g. page123xyz"
                  className="w-full rounded-md border border-border bg-muted/20 px-3 py-1.5 text-sm font-mono focus:outline-none focus:ring-2 focus:ring-ring"
                />
                <p className="text-[10px] text-muted-foreground">Letters, numbers, hyphens, underscores, colons only.</p>
              </label>
              <label className="block space-y-1">
                <span className="text-sm text-muted-foreground">Display Name</span>
                <input
                  type="text"
                  value={newColName}
                  onChange={(e) => setNewColName(e.target.value)}
                  placeholder="e.g. My Collection"
                  className="w-full rounded-md border border-border bg-muted/20 px-3 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
                />
              </label>
              {newColError && (
                <p className="text-xs text-destructive">{newColError}</p>
              )}
            </div>
            <div className="flex gap-2 justify-end">
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  setShowNewColDialog(false);
                  setNewColId("");
                  setNewColName("");
                  setNewColError("");
                }}
              >
                Cancel
              </Button>
              <Button size="sm" onClick={() => void handleCreateCollection()} disabled={creatingCol}>
                {creatingCol ? "Creating…" : "Create"}
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
