"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  FileText,
  FileUp,
  Loader2,
  RefreshCw,
  RotateCcw,
  Search,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import { toast } from "sonner";
import { ConfirmDialog } from "@/components/common/confirm-dialog";
import { EmptyState } from "@/components/common/empty-state";
import { ErrorState } from "@/components/common/error-state";
import { TableSkeleton } from "@/components/common/loading-skeletons";
import { PageHeader } from "@/components/common/page-header";
import {
  DocumentStatusBadge,
  RoleBadge,
} from "@/components/common/status-badge";
import { useAuth } from "@/components/providers/auth-context";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  ApiClientError,
  deleteKnowledgeDocument,
  fetchDocuments,
  uploadKnowledgeDocument,
} from "@/lib/api";
import { ALL_ROLES, ROLE_DEFINITIONS } from "@/lib/roles";
import type { DocumentRecord, UserRole } from "@/types/domain";
import { cn } from "@/lib/utils";

const ALLOWED_EXTENSIONS = [".pdf", ".docx", ".txt"];
const MAX_UPLOAD_BYTES = 10 * 1024 * 1024;

const FILE_TYPE_LABELS: Record<string, string> = {
  all: "All types",
  pdf: "PDF",
  docx: "DOCX",
  txt: "TXT",
};

const STATUS_LABELS: Record<string, string> = {
  all: "All statuses",
  indexed: "Indexed",
  processing: "Indexing",
  failed: "Failed",
  deleting: "Deleting",
  delete_failed: "Delete Failed",
};

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function formatDate(iso: string): string {
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
  return parsed.toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export default function KnowledgeBasePage() {
  const { refreshSession } = useAuth();
  const [documents, setDocuments] = useState<DocumentRecord[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [refreshTick, setRefreshTick] = useState(0);

  // Filters
  const [searchInput, setSearchInput] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [fileTypeFilter, setFileTypeFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");

  // Upload dialog state
  const [uploadOpen, setUploadOpen] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [docTitle, setDocTitle] = useState("");
  const [allowedRoles, setAllowedRoles] = useState<UserRole[]>([
    "employee",
    "support_agent",
    "manager",
    "admin",
  ]);
  const [fileError, setFileError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  // Delete confirmation state
  const [deleteTarget, setDeleteTarget] = useState<DocumentRecord | null>(null);
  const [deleting, setDeleting] = useState(false);

  const hasActiveFilters =
    searchInput.trim() !== "" ||
    searchQuery.trim() !== "" ||
    fileTypeFilter !== "all" ||
    statusFilter !== "all";

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setSearchQuery(searchInput.trim());
    }, 250);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  const triggerRefresh = useCallback(() => {
    setLoading(true);
    setLoadError(null);
    setRefreshTick((n) => n + 1);
  }, []);

  useEffect(() => {
    let active = true;
    async function load() {
      try {
        const res = await fetchDocuments({
          q: searchQuery,
          file_type: fileTypeFilter,
          status: statusFilter,
        });
        if (!active) return;
        setDocuments(res.items);
        setTotal(res.total);
        setLoadError(null);
      } catch (err) {
        if (!active) return;
        if (err instanceof ApiClientError && err.status === 401) {
          toast.error("Your session expired. Please sign in again.");
          await refreshSession();
          return;
        }
        setLoadError(
          err instanceof ApiClientError
            ? err.message
            : "Failed to load Knowledge Base documents."
        );
      } finally {
        if (active) setLoading(false);
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, [searchQuery, fileTypeFilter, statusFilter, refreshTick, refreshSession]);

  function resetFilters() {
    setSearchInput("");
    setSearchQuery("");
    setFileTypeFilter("all");
    setStatusFilter("all");
  }

  function resetUploadForm() {
    setSelectedFile(null);
    setDocTitle("");
    setFileError(null);
    setAllowedRoles(["employee", "support_agent", "manager", "admin"]);
    if (fileInputRef.current) fileInputRef.current.value = "";
  }

  function handleFileSelected(file: File | null) {
    setFileError(null);
    if (!file) {
      setSelectedFile(null);
      return;
    }

    const lower = file.name.toLowerCase();
    const validExt = ALLOWED_EXTENSIONS.some((ext) => lower.endsWith(ext));
    if (!validExt) {
      setSelectedFile(null);
      setFileError("Unsupported file type. Upload a PDF, DOCX, or TXT file.");
      return;
    }

    if (file.size === 0) {
      setSelectedFile(null);
      setFileError("The selected file is empty.");
      return;
    }

    if (file.size > MAX_UPLOAD_BYTES) {
      setSelectedFile(null);
      setFileError("File exceeds the 10 MB maximum upload size.");
      return;
    }

    setSelectedFile(file);
    if (!docTitle.trim()) {
      setDocTitle(file.name.replace(/\.[^/.]+$/, ""));
    }
  }

  function toggleRole(role: UserRole) {
    if (role === "admin") return;
    setAllowedRoles((prev) =>
      prev.includes(role) ? prev.filter((r) => r !== role) : [...prev, role]
    );
  }

  async function handleUploadSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedFile) {
      setFileError("Select a PDF, DOCX, or TXT file before uploading.");
      return;
    }
    if (!docTitle.trim()) {
      setFileError("Provide a document title.");
      return;
    }

    setFileError(null);
    setUploading(true);
    try {
      const formData = new FormData();
      formData.append("file", selectedFile);
      formData.append("title", docTitle.trim());
      formData.append("allowed_roles", JSON.stringify(allowedRoles));

      const created = await uploadKnowledgeDocument(formData);
      if (created.status === "indexed") {
        toast.success(`Indexed "${created.title}" (${created.chunk_count} chunks)`);
      } else {
        toast.warning(`Uploaded "${created.title}" with status: ${created.status}`, {
          description: created.error_message ?? undefined,
        });
      }
      setUploadOpen(false);
      resetUploadForm();
      triggerRefresh();
    } catch (err) {
      const message =
        err instanceof ApiClientError
          ? err.message
          : "Upload failed due to a network or server error.";
      setFileError(message);
    } finally {
      setUploading(false);
    }
  }

  async function handleConfirmDelete() {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await deleteKnowledgeDocument(deleteTarget.id);
      toast.success(`Deleted "${deleteTarget.title}" and cleaned up vectors`);
      setDeleteTarget(null);
      triggerRefresh();
    } catch (err) {
      const message =
        err instanceof ApiClientError
          ? err.message
          : "Document deletion failed. You can retry deletion safely.";
      toast.error(message);
      setDeleteTarget(null);
      triggerRefresh();
    } finally {
      setDeleting(false);
    }
  }

  return (
    <div className="flex flex-1 flex-col">
      <PageHeader
        title="Knowledge Base"
        description="Upload company documents, configure role-based visibility, and monitor vector indexing status."
        badge={
          <span className="rounded-md border border-indigo-200 bg-indigo-50 px-2 py-0.5 font-mono text-[11px] font-medium text-indigo-700">
            Admin Only · {total} {total === 1 ? "doc" : "docs"}
          </span>
        }
        actions={
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={triggerRefresh}
              disabled={loading}
              className="gap-1.5"
            >
              <RefreshCw
                className={cn("size-3.5", loading && "animate-spin")}
                aria-hidden="true"
              />
              Refresh
            </Button>
            <Button
              type="button"
              size="sm"
              onClick={() => setUploadOpen(true)}
              className="gap-1.5 bg-[#4F46E5] text-white hover:bg-[#4338CA]"
            >
              <Upload className="size-3.5" aria-hidden="true" />
              Upload Document
            </Button>
          </div>
        }
      />

      <div className="mx-auto w-full max-w-6xl space-y-5 p-4 sm:p-6">
        {/* Filter Toolbar */}
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="relative flex-1 sm:max-w-sm">
            <Search
              className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground"
              aria-hidden="true"
            />
            <Input
              type="search"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search documents by title or filename..."
              aria-label="Search documents"
              className="h-9 bg-card pl-9"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Select
              value={fileTypeFilter}
              onValueChange={(v) => setFileTypeFilter(v ?? "all")}
            >
              <SelectTrigger
                aria-label="Filter by file type"
                className="h-9 flex-1 bg-card sm:w-[136px] sm:flex-none"
              >
                <SelectValue>{FILE_TYPE_LABELS[fileTypeFilter]}</SelectValue>
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All types</SelectItem>
                <SelectItem value="pdf">PDF</SelectItem>
                <SelectItem value="docx">DOCX</SelectItem>
                <SelectItem value="txt">TXT</SelectItem>
              </SelectContent>
            </Select>

            <Select
              value={statusFilter}
              onValueChange={(v) => setStatusFilter(v ?? "all")}
            >
              <SelectTrigger
                aria-label="Filter by indexing status"
                className="h-9 flex-1 bg-card sm:w-[156px] sm:flex-none"
              >
                <SelectValue>{STATUS_LABELS[statusFilter]}</SelectValue>
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All statuses</SelectItem>
                <SelectItem value="indexed">Indexed</SelectItem>
                <SelectItem value="processing">Indexing</SelectItem>
                <SelectItem value="failed">Failed</SelectItem>
                <SelectItem value="deleting">Deleting</SelectItem>
                <SelectItem value="delete_failed">Delete Failed</SelectItem>
              </SelectContent>
            </Select>

            {hasActiveFilters && (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={resetFilters}
                className="gap-1.5 text-muted-foreground"
              >
                <RotateCcw className="size-3.5" aria-hidden="true" />
                Reset
              </Button>
            )}
          </div>
        </div>

        {loadError && (
          <ErrorState
            title="Could not load Knowledge Base"
            message={loadError}
            onRetry={triggerRefresh}
          />
        )}

        {loading && !loadError && <TableSkeleton rows={4} />}

        {/* Document Table */}
        {!loading && !loadError && (
          <div className="overflow-hidden rounded-lg border border-border bg-card">
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow className="bg-background/70 hover:bg-background/70">
                    <TableHead>Document</TableHead>
                    <TableHead>Type</TableHead>
                    <TableHead>Allowed Roles</TableHead>
                    <TableHead>Chunks</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Uploaded</TableHead>
                    <TableHead className="text-right">Actions</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {documents.length === 0 ? (
                    <TableRow className="hover:bg-transparent">
                      <TableCell colSpan={7} className="p-0 whitespace-normal">
                        <EmptyState
                          icon={FileText}
                          title={
                            hasActiveFilters
                              ? "No documents match your filters"
                              : "No documents indexed yet"
                          }
                          description={
                            hasActiveFilters
                              ? "Try clearing your search or status filter to view all indexed documents."
                              : "Upload a PDF, DOCX, or TXT policy document so authorized team members can ask questions and receive cited answers."
                          }
                          action={
                            hasActiveFilters ? (
                              <Button
                                type="button"
                                variant="outline"
                                onClick={resetFilters}
                              >
                                Clear filters
                              </Button>
                            ) : (
                              <Button
                                type="button"
                                onClick={() => setUploadOpen(true)}
                                className="gap-1.5 bg-[#4F46E5] text-white hover:bg-[#4338CA]"
                              >
                                <Upload className="size-4" aria-hidden="true" />
                                Upload Document
                              </Button>
                            )
                          }
                          className="rounded-none border-0 py-14"
                        />
                      </TableCell>
                    </TableRow>
                  ) : (
                    documents.map((doc) => (
                      <TableRow key={doc.id}>
                        <TableCell className="max-w-[280px] whitespace-normal">
                          <div className="space-y-0.5">
                            <p className="font-medium text-foreground">
                              {doc.title}
                            </p>
                            <p className="truncate font-mono text-[11px] text-muted-foreground">
                              {doc.original_filename} ·{" "}
                              {formatBytes(doc.file_size_bytes)}
                            </p>
                            {doc.error_message && (
                              <p className="flex items-center gap-1 pt-0.5 text-[11px] text-destructive">
                                <AlertCircle
                                  className="size-3 shrink-0"
                                  aria-hidden="true"
                                />
                                <span>{doc.error_message}</span>
                              </p>
                            )}
                          </div>
                        </TableCell>
                        <TableCell>
                          <span className="rounded border border-border bg-background px-1.5 py-0.5 font-mono text-[11px] font-medium uppercase">
                            {doc.file_type}
                          </span>
                        </TableCell>
                        <TableCell className="max-w-[220px] whitespace-normal">
                          <div className="flex flex-wrap gap-1">
                            {doc.allowed_roles.map((role) => (
                              <RoleBadge key={role} role={role} />
                            ))}
                          </div>
                        </TableCell>
                        <TableCell className="font-mono text-xs text-muted-foreground">
                          {doc.chunk_count}
                        </TableCell>
                        <TableCell>
                          <DocumentStatusBadge status={doc.status} />
                        </TableCell>
                        <TableCell className="font-mono text-xs text-muted-foreground">
                          {formatDate(doc.created_at)}
                        </TableCell>
                        <TableCell className="text-right">
                          {doc.status === "delete_failed" ? (
                            <Button
                              type="button"
                              variant="destructive"
                              size="sm"
                              onClick={() => setDeleteTarget(doc)}
                              className="gap-1.5"
                            >
                              <RotateCcw className="size-3.5" aria-hidden="true" />
                              Retry Delete
                            </Button>
                          ) : (
                            <Button
                              type="button"
                              variant="ghost"
                              size="icon-sm"
                              onClick={() => setDeleteTarget(doc)}
                              aria-label={`Delete ${doc.title}`}
                              className="text-muted-foreground hover:text-destructive"
                            >
                              <Trash2 className="size-4" aria-hidden="true" />
                            </Button>
                          )}
                        </TableCell>
                      </TableRow>
                    ))
                  )}
                </TableBody>
              </Table>
            </div>
          </div>
        )}
      </div>

      {/* Upload Document Modal */}
      <Dialog
        open={uploadOpen}
        onOpenChange={(open) => {
          if (uploading) return;
          setUploadOpen(open);
          if (!open) resetUploadForm();
        }}
      >
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>Upload Knowledge Document</DialogTitle>
            <DialogDescription>
              Accepted formats: PDF, DOCX, or TXT up to 10 MB. Uploaded files are
              validated and automatically indexed for authorized role search.
            </DialogDescription>
          </DialogHeader>

          <form onSubmit={handleUploadSubmit} className="space-y-4">
            {/* File Dropzone / Picker */}
            <div className="space-y-1.5">
              <Label htmlFor="kb-file-input">Document File</Label>
              <div
                onClick={() => !uploading && fileInputRef.current?.click()}
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault();
                  if (uploading) return;
                  const dropped = e.dataTransfer.files?.[0] ?? null;
                  handleFileSelected(dropped);
                }}
                role="button"
                tabIndex={0}
                onKeyDown={(e) => {
                  if (!uploading && (e.key === "Enter" || e.key === " ")) {
                    e.preventDefault();
                    fileInputRef.current?.click();
                  }
                }}
                className={cn(
                  "flex cursor-pointer flex-col items-center justify-center rounded-lg border border-dashed border-border bg-background px-4 py-6 text-center transition-colors hover:border-[#4F46E5]/50 hover:bg-[#EEF2FF]/25 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
                  fileError && "border-destructive/60 bg-red-50/40",
                  uploading && "pointer-events-none opacity-60"
                )}
              >
                <FileUp
                  className="size-6 text-muted-foreground"
                  aria-hidden="true"
                />
                {selectedFile ? (
                  <div className="mt-2 flex items-center gap-2 text-sm">
                    <span className="max-w-[240px] truncate font-medium text-foreground">
                      {selectedFile.name}
                    </span>
                    <span className="font-mono text-xs text-muted-foreground">
                      ({formatBytes(selectedFile.size)})
                    </span>
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        handleFileSelected(null);
                        if (fileInputRef.current) fileInputRef.current.value = "";
                      }}
                      aria-label="Remove selected file"
                      className="rounded p-0.5 text-muted-foreground hover:bg-muted hover:text-foreground"
                    >
                      <X className="size-3.5" aria-hidden="true" />
                    </button>
                  </div>
                ) : (
                  <>
                    <p className="mt-2 text-sm font-medium text-foreground">
                      Click to choose a file or drag and drop
                    </p>
                    <p className="mt-0.5 font-mono text-xs text-muted-foreground">
                      .pdf, .docx, .txt · Max 10 MB
                    </p>
                  </>
                )}
                <input
                  ref={fileInputRef}
                  id="kb-file-input"
                  type="file"
                  accept=".pdf,.docx,.txt,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain"
                  className="sr-only"
                  onChange={(e) => handleFileSelected(e.target.files?.[0] ?? null)}
                />
              </div>
              {fileError && (
                <p role="alert" className="text-xs text-destructive">
                  {fileError}
                </p>
              )}
            </div>

            {/* Title */}
            <div className="space-y-1.5">
              <Label htmlFor="kb-doc-title">Document Title</Label>
              <Input
                id="kb-doc-title"
                value={docTitle}
                disabled={uploading}
                onChange={(e) => setDocTitle(e.target.value)}
                placeholder="e.g., Employee Leave & Attendance Policy 2026"
                className="h-9"
              />
            </div>

            {/* Role Visibility */}
            <div className="space-y-2">
              <Label>Authorized Roles</Label>
              <p className="text-xs text-muted-foreground">
                Select which roles can retrieve passages from this document in
                ChromaDB. Administrators always retain access.
              </p>
              <div className="flex flex-wrap gap-2 pt-0.5">
                {ALL_ROLES.map((roleKey) => {
                  const selected = allowedRoles.includes(roleKey);
                  const locked = roleKey === "admin";
                  return (
                    <button
                      key={roleKey}
                      type="button"
                      disabled={locked || uploading}
                      onClick={() => toggleRole(roleKey)}
                      aria-pressed={selected}
                      className={cn(
                        "inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-colors focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
                        selected
                          ? "border-[#4F46E5] bg-[#EEF2FF] text-[#3730A3]"
                          : "border-border bg-card text-muted-foreground hover:bg-muted",
                        (locked || uploading) && "cursor-not-allowed opacity-85"
                      )}
                    >
                      <span>{ROLE_DEFINITIONS[roleKey].label}</span>
                      {locked && (
                        <span className="font-mono text-[10px]">(Required)</span>
                      )}
                    </button>
                  );
                })}
              </div>
            </div>

            <DialogFooter>
              <Button
                type="button"
                variant="outline"
                disabled={uploading}
                onClick={() => {
                  setUploadOpen(false);
                  resetUploadForm();
                }}
              >
                Cancel
              </Button>
              <Button
                type="submit"
                disabled={uploading}
                className="gap-1.5 bg-[#4F46E5] text-white hover:bg-[#4338CA]"
              >
                {uploading ? (
                  <>
                    <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                    Indexing...
                  </>
                ) : (
                  "Upload & Index"
                )}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Safe Deletion Confirmation Modal */}
      <ConfirmDialog
        open={deleteTarget !== null}
        onOpenChange={(open) => !open && !deleting && setDeleteTarget(null)}
        title={
          deleteTarget?.status === "delete_failed"
            ? "Retry document deletion?"
            : "Delete knowledge document?"
        }
        description={
          deleteTarget
            ? `This will remove all indexed ChromaDB vectors, the stored file, and metadata for "${deleteTarget.title}". If cleanup fails partway, the document will remain marked as Delete Failed so you can retry safely.`
            : ""
        }
        confirmLabel={
          deleteTarget?.status === "delete_failed"
            ? "Retry Delete"
            : "Delete Document"
        }
        destructive
        pending={deleting}
        onConfirm={handleConfirmDelete}
      />
    </div>
  );
}
