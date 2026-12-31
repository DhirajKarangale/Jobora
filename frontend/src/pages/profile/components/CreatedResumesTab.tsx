import * as React from "react";
import { Download, Eye, FileText, FolderDown, RefreshCw, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from "@/components/ui/dialog";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { EmptyState, ErrorBanner } from "@/components/FeedbackStates";
import { JobDetailModal } from "@/components/JobDetailModal";
import { Skeleton } from "@/components/ui/skeleton";
import {
  deleteCreatedResume,
  getCreatedResumeFileUrl,
  saveCreatedResumeToDownloads,
  useCreatedResumes,
  type CreatedResumeItem,
} from "@/api/profileManagement";
import { cn, getApiErrorMessage } from "@/lib/utils";
import { SectionCard } from "./FieldPrimitives";

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function CreatedResumesTab({ onCountChanged }: { onCountChanged?: () => void }) {
  const { data, isLoading, error, refetch, isFetching } = useCreatedResumes(true);
  const [categoryFilter, setCategoryFilter] = React.useState<"all" | "pipeline" | "external">("all");
  const [search, setSearch] = React.useState("");
  const [previewItem, setPreviewItem] = React.useState<CreatedResumeItem | null>(null);
  const [selectedJobId, setSelectedJobId] = React.useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = React.useState<CreatedResumeItem | null>(null);
  const [toast, setToast] = React.useState<{ type: "success" | "error"; message: string } | null>(null);

  const resumes = data?.resumes ?? [];
  const filtered = resumes.filter((r) => {
    if (categoryFilter !== "all" && r.category !== categoryFilter) return false;
    if (!search.trim()) return true;
    const q = search.toLowerCase();
    return (
      r.fileName.toLowerCase().includes(q) ||
      (r.linkedJob?.company ?? "").toLowerCase().includes(q) ||
      (r.linkedJob?.role ?? "").toLowerCase().includes(q) ||
      (r.linkedJob?.fitResume ?? "").toLowerCase().includes(q) ||
      (r.linkedWorkflow?.company ?? "").toLowerCase().includes(q) ||
      (r.linkedWorkflow?.role ?? "").toLowerCase().includes(q) ||
      (r.linkedWorkflow?.selectedProfile ?? "").toLowerCase().includes(q)
    );
  });

  const pipelineCount = resumes.filter((r) => r.category === "pipeline").length;
  const externalCount = resumes.filter((r) => r.category === "external").length;

  const handleSaveToDownloads = async (item: CreatedResumeItem) => {
    setToast(null);
    try {
      const res = await saveCreatedResumeToDownloads(item.relativePath);
      setToast({ type: "success", message: `Saved to Downloads as ${res.fileName}` });
    } catch (err) {
      setToast({ type: "error", message: getApiErrorMessage(err, "Failed to save resume.") });
    }
  };

  const handleDelete = async () => {
    if (!deleteTarget) return;
    await deleteCreatedResume(deleteTarget.relativePath, deleteTarget.isReferenced);
    setToast({ type: "success", message: `Deleted ${deleteTarget.fileName}` });
    await refetch();
    onCountChanged?.();
  };

  if (isLoading) {
    return (
      <div className="space-y-2.5">
        <Skeleton className="h-20 w-full rounded-xl" />
        <Skeleton className="h-20 w-full rounded-xl" />
        <Skeleton className="h-20 w-full rounded-xl" />
      </div>
    );
  }

  if (error) {
    return (
      <ErrorBanner
        variant="panel"
        title="Failed to load created resumes"
        message={getApiErrorMessage(error, "Unable to read ai/resumes/ directory.")}
        onRetry={() => void refetch()}
      />
    );
  }

  return (
    <div className="space-y-4">
      <SectionCard
        title={`Created Resumes (${resumes.length})`}
        description="Dynamically scanned from ai/resumes/ and ai/resumes/external/, enriched with linked job and workflow records."
        actions={
          <Button type="button" size="xs" variant="outline" onClick={() => void refetch()} disabled={isFetching}>
            <RefreshCw className={cn("w-3 h-3 mr-1", isFetching && "animate-spin")} />
            Refresh
          </Button>
        }
      >
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex gap-1">
            {(
              [
                ["all", `All (${resumes.length})`],
                ["pipeline", `Pipeline (${pipelineCount})`],
                ["external", `External (${externalCount})`],
              ] as const
            ).map(([id, label]) => (
              <button
                key={id}
                type="button"
                onClick={() => setCategoryFilter(id)}
                className={cn(
                  "px-2.5 py-1 rounded-lg text-xs font-semibold border cursor-pointer",
                  categoryFilter === id
                    ? "bg-indigo-500/10 text-indigo-600 dark:text-indigo-400 border-indigo-500/30"
                    : "bg-background text-muted-foreground border-border/60 hover:text-foreground"
                )}
              >
                {label}
              </button>
            ))}
          </div>
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by filename, company, role, track..."
            className="h-8 text-xs flex-1 min-w-[200px]"
          />
        </div>

        {toast && (
          <div
            className={cn(
              "rounded-lg border px-3 py-2 text-xs",
              toast.type === "success"
                ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                : "border-destructive/30 bg-destructive/10 text-destructive"
            )}
          >
            {toast.message}
          </div>
        )}

        {filtered.length === 0 ? (
          <EmptyState
            icon={FileText}
            title="No resumes found"
            description="Generated PDFs saved under ai/resumes/ will appear here automatically."
            variant="dashed"
          />
        ) : (
          <div className="space-y-2.5">
            {filtered.map((item) => {
              const company = item.linkedJob?.company || item.linkedWorkflow?.company;
              const role = item.linkedJob?.role || item.linkedWorkflow?.role || item.linkedWorkflow?.title;
              const track = item.linkedWorkflow?.selectedProfile || item.linkedJob?.fitResume;
              const score = item.linkedWorkflow?.finalMatchScore;
              const prob = item.linkedWorkflow?.finalSelectionProbability ?? item.linkedJob?.selectionProbability;
              const status = item.linkedJob?.status || item.linkedWorkflow?.jobStatus || item.linkedWorkflow?.status;
              const linkedJobId = item.linkedJob?.id || item.linkedWorkflow?.jobRecordId || null;

              return (
                <div
                  key={item.id}
                  className="rounded-xl border border-border/60 bg-background/60 p-3.5 flex flex-col lg:flex-row lg:items-center justify-between gap-3"
                >
                  <div
                    role={linkedJobId ? "button" : undefined}
                    tabIndex={linkedJobId ? 0 : undefined}
                    onClick={() => {
                      if (linkedJobId) setSelectedJobId(linkedJobId);
                    }}
                    onKeyDown={(e) => {
                      if (linkedJobId && (e.key === "Enter" || e.key === " ")) {
                        e.preventDefault();
                        setSelectedJobId(linkedJobId);
                      }
                    }}
                    title={linkedJobId ? "Click to view job details" : undefined}
                    className={cn(
                      "min-w-0 space-y-1 flex-1",
                      linkedJobId && "cursor-pointer group rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500/50"
                    )}
                  >
                    <div className="flex items-center gap-2 flex-wrap">
                      <FileText className="w-4 h-4 text-indigo-500 shrink-0" />
                      <span
                        className={cn(
                          "text-sm font-bold text-foreground truncate",
                          linkedJobId && "group-hover:text-indigo-600 dark:group-hover:text-indigo-400 transition-colors"
                        )}
                      >
                        {company || role ? `${company ?? "Unknown Company"} — ${role ?? "Role"}` : item.fileName}
                      </span>
                      <Badge variant="outline" className="text-[10px] uppercase">
                        {item.category}
                      </Badge>
                      {track && (
                        <Badge variant="secondary" className="text-[10px]">
                          {track}
                        </Badge>
                      )}
                      {status && (
                        <Badge variant="outline" className="text-[10px]">
                          {status}
                        </Badge>
                      )}
                      {typeof score === "number" && (
                        <Badge className="text-[10px] bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30">
                          Match: {score.toFixed(1)}%
                        </Badge>
                      )}
                      {typeof prob === "number" && (
                        <Badge variant="outline" className="text-[10px]">
                          Prob: {prob.toFixed(1)}%
                        </Badge>
                      )}
                    </div>
                    <div className="text-[11px] font-mono text-muted-foreground break-all">
                      {item.relativePath} • {formatBytes(item.sizeBytes)} • Updated{" "}
                      {new Date(item.updatedAt).toLocaleString()}
                      {item.linkedWorkflow?.pageCount ? ` • ${item.linkedWorkflow.pageCount}p` : ""}
                    </div>
                  </div>

                  <div className="flex items-center gap-1.5 flex-wrap shrink-0">
                    <Button type="button" size="xs" variant="outline" onClick={() => setPreviewItem(item)}>
                      <Eye className="w-3.5 h-3.5 mr-1" /> Preview
                    </Button>
                    <a
                      href={getCreatedResumeFileUrl(item.relativePath, false)}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center justify-center h-6 px-2 rounded-md border border-border bg-background hover:bg-muted text-xs font-medium"
                    >
                      <Download className="w-3.5 h-3.5 mr-1" /> PDF
                    </a>
                    <Button
                      type="button"
                      size="xs"
                      variant="outline"
                      onClick={() => void handleSaveToDownloads(item)}
                    >
                      <FolderDown className="w-3.5 h-3.5 mr-1" /> Save to Downloads
                    </Button>
                    <Button
                      type="button"
                      size="xs"
                      variant="destructive"
                      onClick={() => setDeleteTarget(item)}
                    >
                      <Trash2 className="w-3.5 h-3.5 mr-1" /> Delete
                    </Button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </SectionCard>

      <Dialog open={previewItem !== null} onOpenChange={(open) => !open && setPreviewItem(null)}>
        <DialogContent className="max-w-5xl h-[88vh] flex flex-col p-4">
          <DialogHeader>
            <DialogTitle className="text-sm font-bold truncate">{previewItem?.fileName}</DialogTitle>
            <DialogDescription className="text-xs font-mono truncate">
              {previewItem?.relativePath}
            </DialogDescription>
          </DialogHeader>
          {previewItem && (
            <iframe
              src={getCreatedResumeFileUrl(previewItem.relativePath, true)}
              title={previewItem.fileName}
              className="w-full flex-1 rounded-lg border border-border bg-white"
            />
          )}
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={deleteTarget !== null}
        onOpenChange={(open) => !open && setDeleteTarget(null)}
        variant="destructive"
        title="Delete Created Resume?"
        description={
          deleteTarget?.isReferenced
            ? `Warning: '${deleteTarget.fileName}' is linked to an existing job or workflow record. Deleting it will remove the PDF from disk.`
            : `Delete '${deleteTarget?.fileName ?? ""}' permanently from ai/resumes/?`
        }
        confirmLabel={deleteTarget?.isReferenced ? "Force Delete PDF" : "Delete PDF"}
        onConfirm={handleDelete}
      />

      <JobDetailModal
        jobId={selectedJobId}
        open={Boolean(selectedJobId)}
        onOpenChange={(open) => {
          if (!open) setSelectedJobId(null);
        }}
      />
    </div>
  );
}
