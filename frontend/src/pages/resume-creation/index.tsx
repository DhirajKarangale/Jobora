import { useEffect, useMemo, useState } from "react";
import { AlertCircle, FilePlus2, Wifi, WifiOff } from "lucide-react";
import { useResumeCreationWorkflows } from "@/api/resumeCreation";
import { WorkflowComposer } from "./components/WorkflowComposer";
import { WorkflowList } from "./components/WorkflowList";
import { WorkflowDetail } from "./components/WorkflowDetail";
import { isOngoingStatus } from "./utils";

export function ResumeCreation() {
  const {
    workflows,
    isLoading,
    error,
    sseConnected,
    createWorkflow,
    isCreating,
    submitDecision,
    isDeciding,
    deleteWorkflow,
    isDeleting,
    deletingWorkflowId,
    deleteWorkflowsByCategory,
    isDeletingCategory,
    updateJobStatus,
    isUpdatingJobStatus,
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
          <span className="text-2xl font-black tabular-nums">{counts.total}</span>
        </div>
        <div className="bg-card p-4 rounded-2xl border border-border shadow-sm">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground block">
            Ongoing
          </span>
          <span className="text-2xl font-black text-indigo-600 dark:text-indigo-400 tabular-nums">
            {counts.ongoing}
          </span>
        </div>
        <div className="bg-card p-4 rounded-2xl border border-border shadow-sm">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground block">
            Needs Approval
          </span>
          <span className="text-2xl font-black text-amber-500 tabular-nums">{counts.approval}</span>
        </div>
        <div className="bg-card p-4 rounded-2xl border border-border shadow-sm">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground block">
            Completed
          </span>
          <span className="text-2xl font-black text-emerald-600 dark:text-emerald-400 tabular-nums">
            {counts.completed}
          </span>
        </div>
      </div>

      {/* Top Balanced Workspace Row: Composer (7 cols) + Workflows List (5 cols) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-stretch">
        <div className="lg:col-span-7">
          <WorkflowComposer onCreate={handleCreate} isCreating={isCreating} />
        </div>
        <div className="lg:col-span-5">
          {isLoading ? (
            <div className="h-full min-h-[320px] rounded-xl border border-border bg-card animate-pulse" />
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
        <div className="p-4 rounded-xl border border-destructive/30 bg-destructive/10 text-destructive text-xs flex items-center gap-2">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>Failed to load workflows: {error.message}</span>
        </div>
      )}

      {/* Full-Width Selected Workflow Inspector */}
      {!isLoading && (
        <WorkflowDetail
          key={selectedWorkflow?.id || "empty"}
          workflow={selectedWorkflow}
          nowMs={nowMs}
          onDecision={submitDecision}
          isDeciding={isDeciding}
          onDelete={deleteWorkflow}
          isDeleting={isDeleting}
          onSaveJobStatus={updateJobStatus}
          isSavingJobStatus={isUpdatingJobStatus}
        />
      )}
    </div>
  );
}
