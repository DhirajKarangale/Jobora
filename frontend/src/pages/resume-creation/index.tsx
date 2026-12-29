import { useEffect, useMemo, useState } from "react";
import { AlertCircle, FilePlus2, RotateCcw, Wifi, WifiOff } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ListPanelSkeleton } from "@/components/LoadingState";
import { useResumeCreationWorkflows } from "@/api/resumeCreation";
import { WorkflowComposer } from "./components/WorkflowComposer";
import { WorkflowList } from "./components/WorkflowList";
import { WorkflowDetail } from "./components/WorkflowDetail";
import { isOngoingStatus } from "./utils";

function WorkflowDetailSkeleton() {
  return (
    <div
      role="status"
      aria-label="Loading workflow details"
      className="rounded-xl border border-border bg-card shadow-sm p-6 space-y-5"
    >
      <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
        <div className="space-y-2.5 flex-1">
          <div className="flex gap-2">
            <Skeleton className="h-5 w-24 rounded-full" />
            <Skeleton className="h-5 w-20 rounded-full" />
          </div>
          <Skeleton className="h-6 w-2/3" />
          <Skeleton className="h-3.5 w-1/2" />
        </div>
        <div className="flex gap-2 shrink-0">
          <Skeleton className="h-8 w-36 rounded-lg" />
          <Skeleton className="h-8 w-20 rounded-lg" />
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3.5">
        {[1, 2, 3].map((i) => (
          <div key={i} className="p-4 rounded-xl border border-border/60 bg-muted/20 space-y-2">
            <Skeleton className="h-3 w-24" />
            <Skeleton className="h-7 w-20" />
            <Skeleton className="h-3 w-32" />
          </div>
        ))}
      </div>

      <div className="space-y-3">
        <Skeleton className="h-2 w-full rounded-full" />
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-2.5">
          {[1, 2, 3, 4, 5, 6].map((i) => (
            <Skeleton key={i} className="h-14 rounded-xl" />
          ))}
        </div>
      </div>
      <span className="sr-only">Loading workflow details...</span>
    </div>
  );
}

export function ResumeCreation() {
  const {
    workflows,
    isLoading,
    error,
    refetch,
    sseConnected,
    createWorkflow,
    isCreating,
    submitDecision,
    isDeciding,
    decidingWorkflowId,
    decidingDecision,
    deleteWorkflow,
    isDeleting,
    deletingWorkflowId,
    deleteWorkflowsByCategory,
    isDeletingCategory,
    updateJobStatus,
    isUpdatingJobStatus,
    updatingJobStatusWorkflowId,
  } = useResumeCreationWorkflows();

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [nowMs, setNowMs] = useState<number>(() => Date.now());

  const hasActive = useMemo(
    () => workflows.some((w) => isOngoingStatus(w.status)),
    [workflows]
  );

  // Live 500ms tick for ongoing workflow duration timers
  useEffect(() => {
    if (!hasActive) return;
    const timer = setInterval(() => setNowMs(Date.now()), 500);
    return () => clearInterval(timer);
  }, [hasActive]);

  const effectiveSelectedId = useMemo(() => {
    if (selectedId && workflows.some((w) => w.id === selectedId)) {
      return selectedId;
    }
    return workflows[0]?.id ?? null;
  }, [selectedId, workflows]);

  const selectedWorkflow = useMemo(
    () => workflows.find((w) => w.id === effectiveSelectedId) ?? null,
    [workflows, effectiveSelectedId]
  );

  const counts = useMemo(() => {
    return {
      total: workflows.length,
      ongoing: workflows.filter((w) => isOngoingStatus(w.status)).length,
      approval: workflows.filter((w) => w.status === "awaiting_approval").length,
      completed: workflows.filter((w) => w.status === "completed").length,
    };
  }, [workflows]);

  const handleCreate = async (payload: { jdText: string; company?: string; role?: string }) => {
    const created = await createWorkflow(payload);
    setSelectedId(created.id);
  };

  return (
    <div className="p-4 md:p-8 max-w-7xl mx-auto space-y-6 animate-in fade-in duration-500">
      {/* Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="space-y-1">
          <h1 className="text-3xl md:text-4xl font-black tracking-tight text-foreground flex items-center gap-2.5">
            <FilePlus2 className="w-8 h-8 text-indigo-500" />
            Resume Creation
          </h1>
          <p className="text-sm md:text-base text-muted-foreground">
            Create tailored 1-page resumes for external job opportunities using Jobora&apos;s multi-agent evaluation & optimization pipeline.
          </p>
        </div>

        <div
          className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-semibold border self-start sm:self-auto ${
            sseConnected
              ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/25"
              : "bg-amber-500/10 text-amber-700 dark:text-amber-300 border-amber-500/25"
          }`}
        >
          {sseConnected ? <Wifi className="w-3.5 h-3.5" /> : <WifiOff className="w-3.5 h-3.5" />}
          {sseConnected ? "Live Updates Connected" : "Reconnecting..."}
        </div>
      </div>

      {/* Summary Stats */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 md:gap-4">
        <div className="bg-card p-4 rounded-2xl border border-border shadow-sm">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground block">
            Total Workflows
          </span>
          {isLoading ? (
            <Skeleton className="h-7 w-12 mt-1.5" />
          ) : (
            <span className="text-2xl font-black tabular-nums">{counts.total}</span>
          )}
        </div>
        <div className="bg-card p-4 rounded-2xl border border-border shadow-sm">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground block">
            Ongoing
          </span>
          {isLoading ? (
            <Skeleton className="h-7 w-12 mt-1.5" />
          ) : (
            <span className="text-2xl font-black text-indigo-600 dark:text-indigo-400 tabular-nums">
              {counts.ongoing}
            </span>
          )}
        </div>
        <div className="bg-card p-4 rounded-2xl border border-border shadow-sm">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground block">
            Needs Approval
          </span>
          {isLoading ? (
            <Skeleton className="h-7 w-12 mt-1.5" />
          ) : (
            <span className="text-2xl font-black text-amber-500 tabular-nums">{counts.approval}</span>
          )}
        </div>
        <div className="bg-card p-4 rounded-2xl border border-border shadow-sm">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground block">
            Completed
          </span>
          {isLoading ? (
            <Skeleton className="h-7 w-12 mt-1.5" />
          ) : (
            <span className="text-2xl font-black text-emerald-600 dark:text-emerald-400 tabular-nums">
              {counts.completed}
            </span>
          )}
        </div>
      </div>

      {/* Top Balanced Workspace Row: Composer (7 cols) + Workflows List (5 cols) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-stretch">
        <div className="lg:col-span-7">
          <WorkflowComposer onCreate={handleCreate} isCreating={isCreating} />
        </div>
        <div className="lg:col-span-5">
          {isLoading ? (
            <ListPanelSkeleton rows={4} hasAction hasTabs className="min-h-[320px] max-h-[420px]" />
          ) : (
            <WorkflowList
              workflows={workflows}
              selectedId={effectiveSelectedId}
              onSelect={setSelectedId}
              onDeleteOne={deleteWorkflow}
              deletingWorkflowId={deletingWorkflowId}
              isDeleting={isDeleting}
              onDeleteCategory={deleteWorkflowsByCategory}
              isDeletingCategory={isDeletingCategory}
              nowMs={nowMs}
            />
          )}
        </div>
      </div>

      {error && (
        <div className="p-4 rounded-xl border border-destructive/30 bg-destructive/10 text-destructive text-xs flex items-center justify-between gap-3">
          <div className="flex items-center gap-2 min-w-0">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span className="truncate">Failed to load workflows: {error.message}</span>
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => void refetch()}
            className="h-7 px-2.5 text-xs border-destructive/30 text-destructive hover:bg-destructive/10 shrink-0"
          >
            <RotateCcw className="w-3 h-3 mr-1" />
            Retry
          </Button>
        </div>
      )}

      {/* Full-Width Selected Workflow Inspector */}
      {isLoading ? (
        <WorkflowDetailSkeleton />
      ) : (
        <WorkflowDetail
          key={selectedWorkflow?.id || "empty"}
          workflow={selectedWorkflow}
          nowMs={nowMs}
          onDecision={submitDecision}
          isDeciding={isDeciding && decidingWorkflowId === selectedWorkflow?.id}
          decidingDecision={
            decidingWorkflowId === selectedWorkflow?.id ? decidingDecision : undefined
          }
          onDelete={deleteWorkflow}
          isDeleting={isDeleting && deletingWorkflowId === selectedWorkflow?.id}
          onSaveJobStatus={updateJobStatus}
          isSavingJobStatus={
            isUpdatingJobStatus && updatingJobStatusWorkflowId === selectedWorkflow?.id
          }
        />
      )}
    </div>
  );
}
