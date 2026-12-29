import { useMemo, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Sparkles,
  Trash2,
  XCircle,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { JOB_STATUS_CONFIG } from "@/components/jobStatusMeta";
import type { WorkflowFilterCategory } from "@/api/resumeCreation";
import type { ResumeCreationWorkflow } from "@/types";
import {
  computeLiveTotalMs,
  formatDurationMs,
  getWorkflowStatusMeta,
  isDeletableStatus,
  isOngoingStatus,
} from "../utils";

interface WorkflowListProps {
  workflows: ResumeCreationWorkflow[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  onDeleteOne: (workflowId: string) => Promise<unknown>;
  deletingWorkflowId?: string;
  isDeleting: boolean;
  onDeleteCategory: (category: WorkflowFilterCategory) => Promise<unknown>;
  isDeletingCategory: boolean;
  nowMs: number;
}

export function WorkflowList({
  workflows,
  selectedId,
  onSelect,
  onDeleteOne,
  deletingWorkflowId,
  isDeleting,
  onDeleteCategory,
  isDeletingCategory,
  nowMs,
}: WorkflowListProps) {
  const [filter, setFilter] = useState<WorkflowFilterCategory>("all");
  const [pendingDeleteWorkflow, setPendingDeleteWorkflow] =
    useState<ResumeCreationWorkflow | null>(null);
  const [deleteOneOpen, setDeleteOneOpen] = useState(false);
  const [deleteCategoryOpen, setDeleteCategoryOpen] = useState(false);

  const filtered = useMemo(() => {
    switch (filter) {
      case "ongoing":
        return workflows.filter((w) => isOngoingStatus(w.status));
      case "approval":
        return workflows.filter((w) => w.status === "awaiting_approval");
      case "completed":
        return workflows.filter((w) => w.status === "completed");
      case "stopped":
        return workflows.filter((w) => w.status === "cancelled" || w.status === "failed");
      default:
        return workflows;
    }
  }, [workflows, filter]);

  const deletableInCategory = useMemo(
    () => filtered.filter((w) => isDeletableStatus(w.status)),
    [filtered]
  );

  const tabs: { key: WorkflowFilterCategory; label: string; count: number }[] = [
    { key: "all", label: "All", count: workflows.length },
    {
      key: "ongoing",
      label: "Ongoing",
      count: workflows.filter((w) => isOngoingStatus(w.status)).length,
    },
    {
      key: "approval",
      label: "Approval",
      count: workflows.filter((w) => w.status === "awaiting_approval").length,
    },
    {
      key: "completed",
      label: "Completed",
      count: workflows.filter((w) => w.status === "completed").length,
    },
    {
      key: "stopped",
      label: "Stopped",
      count: workflows.filter((w) => w.status === "cancelled" || w.status === "failed").length,
    },
  ];

  const activeTabLabel = tabs.find((t) => t.key === filter)?.label || "All";

  const handleDeleteAllInCategory = () => {
    if (deletableInCategory.length === 0 || isDeletingCategory) return;
    setDeleteCategoryOpen(true);
  };

  return (
    <div className="bg-card border border-border rounded-xl shadow-sm overflow-hidden flex flex-col h-full min-h-[320px] max-h-[420px]">
      <div className="p-4 border-b border-border/60 space-y-2.5 shrink-0">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <h3 className="text-sm font-bold tracking-tight truncate">
              Ongoing & Previous Workflows
            </h3>
            <span className="text-[11px] text-muted-foreground font-medium shrink-0">
              ({filtered.length})
            </span>
          </div>

          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={deletableInCategory.length === 0 || isDeletingCategory}
            onClick={handleDeleteAllInCategory}
            title={
              deletableInCategory.length === 0
                ? "No deletable workflows in this category (running/queued workflows cannot be deleted)"
                : `Delete all ${deletableInCategory.length} workflow(s) in ${activeTabLabel}`
            }
            className="h-7 px-2.5 text-[11px] font-semibold text-destructive hover:bg-destructive/10 border-destructive/25 shrink-0 cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed"
          >
            {isDeletingCategory ? (
              <Spinner size="xs" className="mr-1" label="Deleting workflows" />
            ) : (
              <Trash2 className="w-3 h-3 mr-1" />
            )}
            Delete All{deletableInCategory.length > 0 ? ` (${deletableInCategory.length})` : ""}
          </Button>
        </div>

        <div className="flex flex-wrap gap-1.5">
          {tabs.map((tab) => (
            <button
              key={tab.key}
              type="button"
              onClick={() => setFilter(tab.key)}
              className={`px-2.5 py-1 rounded-full text-[11px] font-semibold transition-colors cursor-pointer ${
                filter === tab.key
                  ? "bg-indigo-600 text-white"
                  : "bg-muted/60 text-muted-foreground hover:bg-muted hover:text-foreground"
              }`}
            >
              {tab.label} ({tab.count})
            </button>
          ))}
        </div>
      </div>

      <div className="divide-y divide-border/50 flex-1 overflow-y-auto">
        {filtered.length === 0 ? (
          <div className="p-10 text-center text-muted-foreground space-y-2">
            <Sparkles className="w-8 h-8 mx-auto text-indigo-500/30" />
            <p className="text-sm font-medium">No workflows match this filter.</p>
            <p className="text-xs">Paste a job description to start a resume creation workflow.</p>
          </div>
        ) : (
          filtered.map((wf) => {
            const meta = getWorkflowStatusMeta(wf.status);
            const isSelected = wf.id === selectedId;
            const liveTotal = computeLiveTotalMs(wf, nowMs);
            const canDelete = isDeletableStatus(wf.status);
            const isRowDeleting = isDeleting && deletingWorkflowId === wf.id;

            return (
              <div
                key={wf.id}
                className={`flex items-stretch transition-all ${
                  isSelected
                    ? "bg-indigo-500/8 border-l-4 border-l-indigo-500"
                    : "hover:bg-muted/30 border-l-4 border-l-transparent"
                }`}
              >
                <button
                  type="button"
                  onClick={() => onSelect(wf.id)}
                  className="flex-1 min-w-0 text-left p-3.5 cursor-pointer space-y-2"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="text-sm font-bold text-foreground truncate" title={wf.title}>
                        {wf.title}
                      </p>
                      <p className="text-[11px] text-muted-foreground truncate mt-0.5">
                        {wf.currentActivity || wf.currentStage}
                      </p>
                    </div>
                    <Badge variant="outline" className={`text-[10px] shrink-0 ${meta.badgeClass}`}>
                      {(wf.status === "running" || wf.status === "queued") && (
                        <Spinner size="xs" className="mr-1 size-2.5" label={meta.label} />
                      )}
                      {wf.status === "awaiting_approval" && (
                        <AlertTriangle className="w-2.5 h-2.5 mr-1" />
                      )}
                      {wf.status === "completed" && <CheckCircle2 className="w-2.5 h-2.5 mr-1" />}
                      {(wf.status === "failed" || wf.status === "cancelled") && (
                        <XCircle className="w-2.5 h-2.5 mr-1" />
                      )}
                      {meta.label}
                    </Badge>
                  </div>

                  {(wf.status === "running" ||
                    wf.status === "queued" ||
                    wf.status === "awaiting_approval") && (
                    <div className="h-1.5 w-full bg-muted rounded-full overflow-hidden">
                      <div
                        className={`h-full transition-all duration-300 rounded-full ${
                          wf.status === "awaiting_approval" ? "bg-amber-500" : "bg-indigo-500"
                        }`}
                        style={{ width: `${Math.max(4, Math.min(100, wf.progressPercent))}%` }}
                      />
                    </div>
                  )}

                  <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-muted-foreground">
                    <div className="flex items-center gap-1.5 flex-wrap">
                      {wf.selectedProfile && (
                        <span className="px-1.5 py-0.5 rounded bg-muted font-semibold text-foreground/80">
                          {wf.selectedProfile}
                        </span>
                      )}
                      {wf.finalMatchScore !== null && (
                        <span className="px-1.5 py-0.5 rounded bg-teal-500/10 text-teal-700 dark:text-teal-300 font-semibold">
                          {wf.finalMatchScore.toFixed(1)}% Match
                        </span>
                      )}
                      {wf.finalSelectionProbability !== null && (
                        <span className="px-1.5 py-0.5 rounded bg-indigo-500/10 text-indigo-700 dark:text-indigo-300 font-semibold">
                          {wf.finalSelectionProbability.toFixed(1)}% Sel
                        </span>
                      )}
                      {wf.jobStatus && (
                        <span
                          className={`px-1.5 py-0.5 rounded border font-semibold ${JOB_STATUS_CONFIG[wf.jobStatus].badgeClass}`}
                        >
                          {JOB_STATUS_CONFIG[wf.jobStatus].label}
                        </span>
                      )}
                    </div>

                    <span className="inline-flex items-center gap-1 tabular-nums">
                      <Clock className="w-3 h-3" />
                      {formatDurationMs(liveTotal)}
                    </span>
                  </div>
                </button>

                {canDelete && (
                  <div className="flex items-center pr-2.5">
                    <button
                      type="button"
                      disabled={isRowDeleting || isDeletingCategory}
                      onClick={(e) => {
                        e.stopPropagation();
                        setPendingDeleteWorkflow(wf);
                        setDeleteOneOpen(true);
                      }}
                      title="Delete workflow"
                      className="p-2 rounded-lg text-muted-foreground hover:text-destructive hover:bg-destructive/10 transition-colors cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed"
                    >
                      {isRowDeleting ? (
                        <Spinner size="sm" label="Deleting workflow" />
                      ) : (
                        <Trash2 className="w-3.5 h-3.5" />
                      )}
                    </button>
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>

      <ConfirmDialog
        open={deleteOneOpen}
        onOpenChange={setDeleteOneOpen}
        variant="destructive"
        title="Delete workflow?"
        description="This will permanently delete this workflow record and its generated resume. This action cannot be undone."
        details={
          pendingDeleteWorkflow && (
            <div className="space-y-1">
              <p className="font-semibold text-foreground break-words">
                {pendingDeleteWorkflow.title}
              </p>
              <p className="text-[11px] text-muted-foreground">
                Status: {getWorkflowStatusMeta(pendingDeleteWorkflow.status).label}
                {pendingDeleteWorkflow.selectedProfile
                  ? ` · Resume: ${pendingDeleteWorkflow.selectedProfile}`
                  : ""}
              </p>
            </div>
          )
        }
        confirmLabel="Delete Workflow"
        loadingLabel="Deleting..."
        isLoading={
          isDeleting &&
          Boolean(pendingDeleteWorkflow) &&
          deletingWorkflowId === pendingDeleteWorkflow?.id
        }
        onConfirm={() => {
          if (!pendingDeleteWorkflow) return;
          return onDeleteOne(pendingDeleteWorkflow.id);
        }}
      />

      <ConfirmDialog
        open={deleteCategoryOpen}
        onOpenChange={setDeleteCategoryOpen}
        variant="destructive"
        title={
          filter === "all"
            ? "Delete all deletable workflows?"
            : `Delete all "${activeTabLabel}" workflows?`
        }
        description="This will permanently delete the selected workflow records and their generated resumes. This action cannot be undone."
        details={
          <div className="space-y-1">
            <p className="font-semibold text-foreground">
              {deletableInCategory.length}{" "}
              {deletableInCategory.length === 1 ? "workflow" : "workflows"} will be deleted
            </p>
            {filter === "all" ? (
              <p className="text-[11px] text-muted-foreground">
                Completed, paused, and stopped workflows will be removed. Running and queued workflows will be kept.
              </p>
            ) : (
              <p className="text-[11px] text-muted-foreground">
                Category: {activeTabLabel}
              </p>
            )}
          </div>
        }
        confirmLabel={`Delete All (${deletableInCategory.length})`}
        loadingLabel="Deleting..."
        isLoading={isDeletingCategory}
        onConfirm={() => onDeleteCategory(filter)}
      />
    </div>
  );
}
