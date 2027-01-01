import { useEffect, useMemo, useRef, useState } from "react";
import { FilePlus2 } from "lucide-react";
import { Skeleton } from "@/components/ui/skeleton";
import { ListPanelSkeleton } from "@/components/LoadingState";
import { PageContainer, PageHeader } from "@/components/PageLayout";
import { ErrorBanner } from "@/components/FeedbackStates";
import { getApiErrorMessage } from "@/lib/utils";
import {
  useResumeCreationWorkflows,
  type CreateResumeWorkflowInput,
} from "@/api/resumeCreation";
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

export function ResumeBuilderContent({
  onConnectionChange,
}: {
  onConnectionChange?: (connected: boolean) => void;
}) {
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

  useEffect(() => {
    onConnectionChange?.(sseConnected);
  }, [sseConnected, onConnectionChange]);

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const selectedIdRef = useRef<string | null>(null);
  const [nowMs, setNowMs] = useState<number>(() => Date.now());

  useEffect(() => {
    selectedIdRef.current = selectedId;
  }, [selectedId]);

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

  const handleCreate = async (
    payload: Omit<CreateResumeWorkflowInput, "clientRequestId">
  ) => {
    const clientRequestId =
      typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
        ? crypto.randomUUID()
        : undefined;
    const tempId = clientRequestId ? `pending-${clientRequestId}` : null;
    if (tempId) {
      selectedIdRef.current = tempId;
      setSelectedId(tempId);
    }

    try {
      const created = await createWorkflow({
        ...payload,
        clientRequestId,
      });
      if (!tempId || selectedIdRef.current === tempId) {
        selectedIdRef.current = created.id;
        setSelectedId(created.id);
      }
    } catch (err) {
      if (tempId && selectedIdRef.current === tempId) {
        selectedIdRef.current = null;
        setSelectedId(null);
      }
      throw err;
    }
  };

  return (
    <div className="space-y-6">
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
        <ErrorBanner
          message={`Failed to load workflows: ${getApiErrorMessage(error)}`}
          onRetry={() => void refetch()}
        />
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

export function ResumeCreation() {
  return (
    <PageContainer>
      <PageHeader
        title="Resume Builder"
        description="Create tailored resumes for external job opportunities using Jobora's multi-agent evaluation & optimization pipeline."
        icon={FilePlus2}
      />
      <ResumeBuilderContent />
    </PageContainer>
  );
}
