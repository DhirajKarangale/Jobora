import React, { useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  useAutomationStatus,
  useAiWorkerStatus,
  useEmbeddingWorkerStatus,
  useEmbeddingIndexStatus,
  usePendingJobs,
  getSourceShortName,
  type PendingJob,
} from "@/api/queries";
import {
  Play,
  CheckCircle2,
  Trash2,
  ShieldAlert,
  CheckSquare,
  ExternalLink,
  Eye,
  ChevronLeft,
  ChevronRight,
  Globe,
  RotateCcw,
  AlertCircle,
  Database,
  Bot,
  Layers,
  Cpu,
} from "lucide-react";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { TableSkeleton } from "@/components/LoadingState";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { DeleteAllButton } from "@/components/DeleteAllButton";
import { PageContainer, PageHeader } from "@/components/PageLayout";
import { EmptyState, ErrorBanner } from "@/components/FeedbackStates";
import { JobDetailModal } from "@/components/JobDetailModal";
import { SubTabBar, type SubTabOption } from "@/components/SubTabBar";

type AutomationTab = "workers" | "indexing";

const VALID_TABS: AutomationTab[] = ["workers", "indexing"];

export function Automation() {
  const [searchParams, setSearchParams] = useSearchParams();
  const rawTab = searchParams.get("tab") as AutomationTab | null;
  const activeTab: AutomationTab = rawTab && VALID_TABS.includes(rawTab) ? rawTab : "workers";

  const handleTabChange = (next: AutomationTab) => {
    setSearchParams(next === "workers" ? {} : { tab: next }, { replace: true });
  };

  const {
    status,
    isLoading,
    showStoppedUI,
    startAutomation,
    isStarting,
    stopAutomation,
    isStopping,
  } = useAutomationStatus();

  const {
    status: aiWorkerStatus,
    isLoading: isAiWorkerLoading,
    isError: isAiWorkerStatusError,
    showStoppedUI: showAiWorkerStoppedUI,
    actionError: aiWorkerError,
    startAiWorker,
    isStarting: isAiWorkerStarting,
    stopAiWorker,
    isStopping: isAiWorkerStopping,
  } = useAiWorkerStatus(status.isRunning || isStarting);

  const {
    status: embeddingWorkerStatus,
    isLoading: isEmbeddingWorkerLoading,
    isError: isEmbeddingWorkerError,
    actionError: embeddingWorkerError,
    configNotice: embeddingConfigNotice,
    startEmbeddingWorker,
    isStarting: isEmbeddingWorkerStarting,
    stopEmbeddingWorker,
    isStopping: isEmbeddingWorkerStopping,
    updateMaxWorkers,
    isUpdatingConfig: isUpdatingEmbeddingConfig,
  } = useEmbeddingWorkerStatus(aiWorkerStatus.isRunning);

  const {
    status: embeddingStatus,
    isLoading: isEmbeddingLoading,
    removeQueueItemAsync,
    clearQueueAsync,
    isClearingQueue,
  } = useEmbeddingIndexStatus(
    aiWorkerStatus.processingWorkers > 0 ||
      embeddingWorkerStatus.isRunning ||
      embeddingWorkerStatus.processingWorkers > 0
  );

  const [maxEmbWorkersInput, setMaxEmbWorkersInput] = useState<string | null>(null);
  const [confirmClearEmbeddingOpen, setConfirmClearEmbeddingOpen] = useState(false);
  const [embeddingQueueActionError, setEmbeddingQueueActionError] = useState<string | null>(null);
  const [removingEmbeddingIds, setRemovingEmbeddingIds] = useState<Record<string, boolean>>({});
  const effectiveMaxEmbWorkers =
    maxEmbWorkersInput !== null ? maxEmbWorkersInput : String(embeddingWorkerStatus.maxWorkers || 1);

  const {
    jobs,
    isLoading: isPendingJobsLoading,
    removeJobAsync,
    applyJobAsync,
    undoJob,
    clearAllAsync,
    isClearingAll,
  } = usePendingJobs();

  const [actionStates, setActionStates] = useState<Record<string, "applied" | "removed">>({});
  const [actedJobsMap, setActedJobsMap] = useState<Record<string, PendingJob>>({});
  const [busyActionByDbId, setBusyActionByDbId] = useState<
    Record<string, "apply" | "remove" | "undo">
  >({});
  const [actionError, setActionError] = useState<string | null>(null);
  const [confirmClearAllOpen, setConfirmClearAllOpen] = useState(false);
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null);
  const busyIdsRef = useRef<Set<string>>(new Set());

  const uniqueLiveJobs = React.useMemo(() => {
    const byDbId = new Map<string, PendingJob>();
    for (const j of jobs || []) {
      const existing = byDbId.get(j.dbId);
      if (existing && (existing.inProgress || !j.inProgress)) continue;
      byDbId.set(j.dbId, j);
    }
    return Array.from(byDbId.values());
  }, [jobs]);

  const isStaleActedState = React.useCallback(
    (job: PendingJob) => {
      const acted = actionStates[job.dbId];
      if (!acted) return false;
      const actedJob = actedJobsMap[job.dbId];
      return Boolean(actedJob && actedJob.messageId !== job.messageId);
    },
    [actionStates, actedJobsMap]
  );

  const livePendingJobs = React.useMemo(
    () =>
      uniqueLiveJobs.filter(
        (j) => !actionStates[j.dbId] || isStaleActedState(j)
      ),
    [uniqueLiveJobs, actionStates, isStaleActedState]
  );

  const pendingCount = livePendingJobs.length;
  const processingInQueueCount = livePendingJobs.filter((j) => j.inProgress).length;
  const waitingInQueueCount = pendingCount - processingInQueueCount;
  const autoAppliedInQueueCount = livePendingJobs.filter((j) => j.status === "applied").length;

  const displayJobs = React.useMemo(() => {
    const merged = new Map<string, PendingJob>();
    for (const [dbId, job] of Object.entries(actedJobsMap)) {
      if (actionStates[dbId]) {
        merged.set(dbId, job);
      }
    }
    for (const j of uniqueLiveJobs) {
      merged.set(j.dbId, j);
    }
    return Array.from(merged.values());
  }, [uniqueLiveJobs, actionStates, actedJobsMap]);

  const actedRowCount = displayJobs.length - pendingCount;

  const [currentPage, setCurrentPage] = useState(1);
  const itemsPerPage = 10;

  const totalPages = Math.ceil(displayJobs.length / itemsPerPage);
  const safeCurrentPage = totalPages > 0 ? Math.min(currentPage, totalPages) : 1;
  const currentJobs = displayJobs.slice(
    (safeCurrentPage - 1) * itemsPerPage,
    safeCurrentPage * itemsPerPage
  );

  const isRunning = status.isRunning;
  const isAiWorkerRunning = aiWorkerStatus.isRunning;
  const isEmbeddingWorkerRunning = embeddingWorkerStatus.isRunning;

  const handleStartEmbeddingWorker = () => {
    if (
      !isEmbeddingWorkerRunning &&
      !isEmbeddingWorkerStarting &&
      !isEmbeddingWorkerStopping &&
      !isEmbeddingWorkerLoading
    ) {
      const parsed = Number(effectiveMaxEmbWorkers);
      const validMax =
        Number.isInteger(parsed) && parsed >= 1 && parsed <= 8
          ? parsed
          : embeddingWorkerStatus.maxWorkers;
      startEmbeddingWorker(validMax);
    }
  };

  const handleSaveMaxEmbWorkers = () => {
    const parsed = Number(effectiveMaxEmbWorkers);
    if (!Number.isInteger(parsed) || parsed < 1 || parsed > 8 || isUpdatingEmbeddingConfig) return;
    updateMaxWorkers(parsed);
    setMaxEmbWorkersInput(null);
  };

  const handleClearEmbeddingQueue = () => {
    if (embeddingStatus.pendingCount === 0 || isClearingQueue) return;
    setConfirmClearEmbeddingOpen(true);
  };

  const confirmClearEmbeddingQueue = async () => {
    setEmbeddingQueueActionError(null);
    await clearQueueAsync();
    setRemovingEmbeddingIds({});
  };

  const handleRemoveEmbeddingItem = async (messageId: string) => {
    if (isClearingQueue || removingEmbeddingIds[messageId]) return;
    setEmbeddingQueueActionError(null);
    setRemovingEmbeddingIds((prev) => ({ ...prev, [messageId]: true }));
    try {
      await removeQueueItemAsync(messageId);
    } catch (err) {
      setEmbeddingQueueActionError(
        err instanceof Error ? err.message : "Failed to remove item from embedding queue"
      );
    } finally {
      setRemovingEmbeddingIds((prev) => {
        const next = { ...prev };
        delete next[messageId];
        return next;
      });
    }
  };

  const handleStart = () => {
    if (!isRunning && !isStarting && !isLoading) {
      startAutomation();
    }
  };

  const handleStartAiWorker = () => {
    if (!isAiWorkerRunning && !isAiWorkerStarting && !isAiWorkerStopping && !isAiWorkerLoading) {
      startAiWorker();
    }
  };

  const handleRemoveAll = () => {
    if (pendingCount === 0 || isClearingAll) return;
    setConfirmClearAllOpen(true);
  };

  const confirmRemoveAll = async () => {
    setActionError(null);
    await clearAllAsync();
    setActionStates({});
    setActedJobsMap({});
  };

  const setJobBusy = (dbId: string, kind: "apply" | "remove" | "undo" | null) => {
    if (kind === null) {
      busyIdsRef.current.delete(dbId);
      setBusyActionByDbId((prev) => {
        if (!(dbId in prev)) return prev;
        const next = { ...prev };
        delete next[dbId];
        return next;
      });
    } else {
      busyIdsRef.current.add(dbId);
      setBusyActionByDbId((prev) => ({ ...prev, [dbId]: kind }));
    }
  };

  const handleApplyClick = async (job: PendingJob) => {
    if (busyIdsRef.current.has(job.dbId)) return;
    setActionError(null);
    const currentState = actionStates[job.dbId];
    if (currentState === "applied") {
      setJobBusy(job.dbId, "undo");
      try {
        const res = await undoJob({ dbId: job.dbId });
        if (res?.messageId) {
          setActedJobsMap((prev) => ({
            ...prev,
            [job.dbId]: { ...job, messageId: res.messageId },
          }));
        }
        setActionStates((prev) => {
          const next = { ...prev };
          delete next[job.dbId];
          return next;
        });
      } catch (err) {
        console.error("Failed to undo apply:", err);
        setActionError("Failed to undo applied status. Please try again.");
      } finally {
        setJobBusy(job.dbId, null);
      }
    } else {
      setJobBusy(job.dbId, "apply");
      try {
        await applyJobAsync({ messageId: job.messageId, dbId: job.dbId });
        setActedJobsMap((prev) => ({ ...prev, [job.dbId]: job }));
        setActionStates((prev) => ({ ...prev, [job.dbId]: "applied" }));
      } catch (err) {
        console.error("Failed to mark job applied:", err);
        setActionError("Failed to mark job as applied. Please try again.");
      } finally {
        setJobBusy(job.dbId, null);
      }
    }
  };

  const handleRemoveClick = async (job: PendingJob) => {
    if (busyIdsRef.current.has(job.dbId)) return;
    setActionError(null);
    const currentState = actionStates[job.dbId];
    if (currentState === "removed") {
      setJobBusy(job.dbId, "undo");
      try {
        const res = await undoJob({ dbId: job.dbId });
        if (res?.messageId) {
          setActedJobsMap((prev) => ({
            ...prev,
            [job.dbId]: { ...job, messageId: res.messageId },
          }));
        }
        setActionStates((prev) => {
          const next = { ...prev };
          delete next[job.dbId];
          return next;
        });
      } catch (err) {
        console.error("Failed to undo remove:", err);
        setActionError("Failed to restore removed job. Please try again.");
      } finally {
        setJobBusy(job.dbId, null);
      }
    } else {
      setJobBusy(job.dbId, "remove");
      try {
        await removeJobAsync({ messageId: job.messageId, dbId: job.dbId });
        setActedJobsMap((prev) => ({ ...prev, [job.dbId]: job }));
        setActionStates((prev) => ({ ...prev, [job.dbId]: "removed" }));
      } catch (err) {
        console.error("Failed to remove pending job:", err);
        setActionError("Failed to remove pending job. Please try again.");
      } finally {
        setJobBusy(job.dbId, null);
      }
    }
  };

  const tabs: SubTabOption<AutomationTab>[] = [
    {
      id: "workers",
      label: "Scraper & AI Worker",
      description: "Start or stop job scraping and AI evaluation workers, monitor run totals, and triage the pending check queue.",
      icon: Cpu,
      badge: pendingCount > 0 ? pendingCount : null,
    },
    {
      id: "indexing",
      label: "Resume Indexing",
      description: "Manage the pgvector embedding worker, worker concurrency, and pending resume index queue.",
      icon: Layers,
      badge: embeddingStatus.pendingCount > 0 ? embeddingStatus.pendingCount : null,
    },
  ];

  return (
    <PageContainer>
      <PageHeader
        title="Automation"
        description="Control job scraping, AI evaluation workers, pending queue triage, and resume vector indexing."
        icon={Bot}
      />

      <SubTabBar tabs={tabs} value={activeTab} onChange={handleTabChange} />

      {activeTab === "workers" && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 md:gap-6">
            {/* Automation Engine Card */}
            <div className="bg-card p-6 rounded-2xl border border-border shadow-sm flex flex-col sm:flex-row lg:flex-col xl:flex-row sm:items-center lg:items-stretch xl:items-center justify-between gap-5">
              <div className="space-y-3 min-w-0">
                <h2 className="text-xl font-bold">Job Scraper Engine</h2>
                <div className="flex items-center gap-3">
                  <div className="flex h-3 w-3 relative shrink-0">
                    {(isRunning || isStarting) && (
                      <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75"></span>
                    )}
                    <span
                      className={`relative inline-flex rounded-full h-3 w-3 ${
                        isRunning || isStarting ? "bg-emerald-500" : "bg-muted-foreground"
                      }`}
                    ></span>
                  </div>
                  <span className="text-sm font-semibold text-muted-foreground">
                    {isLoading
                      ? "Checking engine status..."
                      : isStarting
                        ? "Starting up engine..."
                        : isStopping
                          ? "Stopping engine..."
                          : isRunning
                            ? "Engine is currently running"
                            : showStoppedUI
                              ? "Engine was recently stopped"
                              : "Engine is currently stopped"}
                  </span>
                </div>
              </div>

              {isRunning ? (
                <button
                  onClick={() => {
                    if (!isStopping && !isLoading) stopAutomation();
                  }}
                  disabled={isStopping || isLoading}
                  className="flex items-center justify-center gap-2 px-6 py-3.5 rounded-xl font-bold whitespace-nowrap transition-all shadow-md bg-red-600 hover:bg-red-700 text-white shadow-red-500/25 hover:shadow-red-500/40 relative overflow-hidden shrink-0 disabled:opacity-80 disabled:cursor-not-allowed cursor-pointer"
                >
                  <span className="absolute inset-0 w-full h-full bg-red-500/20 animate-pulse rounded-xl"></span>
                  {isStopping ? (
                    <>
                      <Spinner size="lg" className="relative z-10" label="Stopping engine" />
                      <span className="relative z-10">Stopping...</span>
                    </>
                  ) : (
                    <>
                      <div className="relative flex h-3 w-3 mr-1 z-10">
                        <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-red-200 opacity-75"></span>
                        <span className="relative inline-flex rounded-full h-3 w-3 bg-white"></span>
                      </div>
                      <span className="relative z-10">Stop Finding Jobs</span>
                    </>
                  )}
                </button>
              ) : (
                <button
                  onClick={handleStart}
                  disabled={isStarting || isLoading}
                  className={`flex items-center justify-center gap-2 px-6 py-3.5 rounded-xl font-bold whitespace-nowrap transition-all shadow-md shrink-0 ${
                    !isStarting && !isLoading
                      ? "bg-indigo-600 hover:bg-indigo-700 text-white shadow-indigo-500/25 hover:shadow-indigo-500/40 cursor-pointer"
                      : "bg-muted text-muted-foreground cursor-not-allowed border border-border"
                  }`}
                >
                  {isLoading ? (
                    <>
                      <Spinner size="lg" label="Checking engine status" />
                      Checking...
                    </>
                  ) : isStarting ? (
                    <>
                      <Spinner size="lg" label="Starting engine" />
                      Starting...
                    </>
                  ) : showStoppedUI ? (
                    <>
                      <CheckCircle2 className="w-5 h-5" />
                      Start Again
                    </>
                  ) : (
                    <>
                      <Play className="w-5 h-5" />
                      Start Finding Jobs
                    </>
                  )}
                </button>
              )}
            </div>

            {/* AI Worker Card */}
            <div className="bg-card p-6 rounded-2xl border border-border shadow-sm flex flex-col justify-between gap-5">
              <div className="flex flex-col sm:flex-row lg:flex-col xl:flex-row xl:items-center justify-between gap-5">
                <div className="space-y-3 min-w-0">
                  <h2 className="text-xl font-bold">AI Evaluation Worker</h2>
                  <div className="space-y-1.5">
                    <div className="flex items-center gap-3">
                      <div className="flex h-3 w-3 relative shrink-0">
                        {(isAiWorkerRunning || isAiWorkerStarting || isAiWorkerStopping) && (
                          <span
                            className={`animate-ping absolute inline-flex h-full w-full rounded-full opacity-75 ${
                              isAiWorkerStopping ? "bg-amber-400" : "bg-emerald-400"
                            }`}
                          ></span>
                        )}
                        <span
                          className={`relative inline-flex rounded-full h-3 w-3 ${
                            isAiWorkerStopping
                              ? "bg-amber-500"
                              : isAiWorkerRunning || isAiWorkerStarting
                                ? "bg-emerald-500"
                                : aiWorkerError
                                  ? "bg-destructive"
                                  : "bg-muted-foreground"
                          }`}
                        ></span>
                      </div>
                      <span className="text-sm font-semibold text-muted-foreground">
                        {isAiWorkerLoading
                          ? "Checking worker status..."
                          : isAiWorkerStarting
                            ? "Starting AI worker..."
                            : isAiWorkerStopping
                              ? "Stopping AI worker..."
                              : isAiWorkerRunning
                                ? "Worker is currently running"
                                : isAiWorkerStatusError
                                  ? "Worker status unavailable"
                                  : aiWorkerError
                                    ? "Worker stopped with an error"
                                    : showAiWorkerStoppedUI
                                      ? "Worker was recently stopped"
                                      : "Worker is currently stopped"}
                      </span>
                    </div>
                    {aiWorkerError && !isAiWorkerRunning && !isAiWorkerStopping && (
                      <p className="text-xs text-destructive flex items-start gap-1.5 break-words">
                        <AlertCircle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                        <span>{aiWorkerError}</span>
                      </p>
                    )}
                  </div>
                </div>

                {isAiWorkerRunning || isAiWorkerStopping ? (
                  <button
                    onClick={() => {
                      if (!isAiWorkerStopping && !isAiWorkerLoading) stopAiWorker();
                    }}
                    disabled={isAiWorkerStopping || isAiWorkerLoading}
                    className="flex items-center justify-center gap-2 px-6 py-3.5 rounded-xl font-bold whitespace-nowrap transition-all shadow-md bg-red-600 hover:bg-red-700 text-white shadow-red-500/25 hover:shadow-red-500/40 relative overflow-hidden shrink-0 disabled:opacity-80 disabled:cursor-not-allowed cursor-pointer"
                  >
                    <span className="absolute inset-0 w-full h-full bg-red-500/20 animate-pulse rounded-xl"></span>
                    {isAiWorkerStopping ? (
                      <>
                        <Spinner size="lg" className="relative z-10" label="Stopping AI worker" />
                        <span className="relative z-10">Stopping...</span>
                      </>
                    ) : (
                      <>
                        <div className="relative flex h-3 w-3 mr-1 z-10">
                          <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-red-200 opacity-75"></span>
                          <span className="relative inline-flex rounded-full h-3 w-3 bg-white"></span>
                        </div>
                        <span className="relative z-10">Stop AI Worker</span>
                      </>
                    )}
                  </button>
                ) : (
                  <button
                    onClick={handleStartAiWorker}
                    disabled={isAiWorkerStarting || isAiWorkerLoading}
                    className={`flex items-center justify-center gap-2 px-6 py-3.5 rounded-xl font-bold whitespace-nowrap transition-all shadow-md shrink-0 ${
                      !isAiWorkerStarting && !isAiWorkerLoading
                        ? "bg-indigo-600 hover:bg-indigo-700 text-white shadow-indigo-500/25 hover:shadow-indigo-500/40 cursor-pointer"
                        : "bg-muted text-muted-foreground cursor-not-allowed border border-border"
                    }`}
                  >
                    {isAiWorkerLoading ? (
                      <>
                        <Spinner size="lg" label="Checking AI worker" />
                        Checking...
                      </>
                    ) : isAiWorkerStarting ? (
                      <>
                        <Spinner size="lg" label="Starting AI worker" />
                        Starting...
                      </>
                    ) : showAiWorkerStoppedUI && !aiWorkerError ? (
                      <>
                        <CheckCircle2 className="w-5 h-5" />
                        Start Again
                      </>
                    ) : (
                      <>
                        <Play className="w-5 h-5" />
                        Start AI Worker
                      </>
                    )}
                  </button>
                )}
              </div>

              <div className="grid grid-cols-3 gap-3 pt-4 border-t border-border/50 select-none cursor-default">
                <div className="flex flex-col">
                  <span className="text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">
                    Total
                  </span>
                  {isAiWorkerLoading ? (
                    <Skeleton className="h-6 w-10 mt-1" />
                  ) : (
                    <span className="text-xl font-black text-foreground tabular-nums">
                      {aiWorkerStatus.totalWorkers}
                    </span>
                  )}
                </div>
                <div className="flex flex-col">
                  <span className="text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">
                    Idle
                  </span>
                  {isAiWorkerLoading ? (
                    <Skeleton className="h-6 w-10 mt-1" />
                  ) : (
                    <span className="text-xl font-black text-emerald-600 dark:text-emerald-400 tabular-nums">
                      {aiWorkerStatus.idleWorkers}
                    </span>
                  )}
                </div>
                <div className="flex flex-col">
                  <span className="text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">
                    Processing
                  </span>
                  {isAiWorkerLoading ? (
                    <Skeleton className="h-6 w-10 mt-1" />
                  ) : (
                    <span className="text-xl font-black text-amber-500 tabular-nums">
                      {aiWorkerStatus.processingWorkers}
                    </span>
                  )}
                </div>
              </div>
            </div>
          </div>

          {/* Current Run Summary Stats */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 md:gap-6">
            <div className="bg-card p-5 rounded-2xl border border-border shadow-sm flex flex-col gap-1 select-none cursor-default">
              <span className="text-xs font-semibold text-muted-foreground uppercase tracking-wider">
                Total Jobs Found (Run)
              </span>
              {isLoading ? (
                <Skeleton className="h-8 w-16 mt-1" />
              ) : (
                <span className="text-3xl font-black tabular-nums">{status.jobsScraped}</span>
              )}
            </div>
            <div className="bg-card p-5 rounded-2xl border border-border shadow-sm flex flex-col gap-1 select-none cursor-default">
              <span className="text-xs font-semibold text-muted-foreground uppercase tracking-wider">
                Auto Applied (Run)
              </span>
              {isLoading ? (
                <Skeleton className="h-8 w-16 mt-1" />
              ) : (
                <span className="text-3xl font-black text-indigo-600 dark:text-indigo-400 tabular-nums">
                  {status.jobsAutoApplied}
                </span>
              )}
            </div>
            <div className="bg-card p-5 rounded-2xl border border-border shadow-sm flex flex-col gap-1 select-none cursor-default">
              <span className="text-xs font-semibold text-muted-foreground uppercase tracking-wider">
                Pending AI Check
              </span>
              {isPendingJobsLoading ? (
                <Skeleton className="h-8 w-16 mt-1" />
              ) : (
                <>
                  <span className="text-3xl font-black text-amber-500 tabular-nums">
                    {pendingCount}
                  </span>
                  {pendingCount > 0 && (
                    <span className="text-[11px] font-medium text-muted-foreground tabular-nums">
                      {processingInQueueCount} processing · {waitingInQueueCount} waiting
                      {autoAppliedInQueueCount > 0 ? ` · ${autoAppliedInQueueCount} auto-applied` : ""}
                    </span>
                  )}
                </>
              )}
            </div>
          </div>

          {/* Pending Check Queue */}
          <div className="bg-card rounded-2xl border border-border shadow-sm overflow-hidden flex flex-col">
            <div className="p-5 md:p-6 border-b border-border/50 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
              <div>
                <h3 className="text-lg font-bold flex items-center gap-2">
                  <ShieldAlert className="w-5 h-5 text-amber-500" />
                  Jobs Pending AI Check
                </h3>
                <p className="text-xs text-muted-foreground mt-1">
                  Jobs waiting in Redis for AI evaluation or JD analysis. Mark review-pending jobs applied manually or remove them before evaluation.
                </p>
              </div>
              <DeleteAllButton
                count={pendingCount}
                isLoading={isClearingAll}
                loadingLabel="Removing..."
                disabled={pendingCount === 0 || isClearingAll}
                title={
                  pendingCount === 0
                    ? "No pending jobs to remove"
                    : `Remove all ${pendingCount} pending job(s) from the queue`
                }
                onClick={handleRemoveAll}
              />
            </div>

            {actionError && (
              <ErrorBanner variant="inline" message={actionError} className="mx-5 md:mx-6 mt-4" />
            )}

            <div className="overflow-x-auto min-h-[300px] flex flex-col">
              {displayJobs.length > 0 ? (
                <>
                  <table className="w-full text-sm text-left">
                    <thead className="text-xs text-muted-foreground uppercase bg-muted/30">
                      <tr>
                        <th className="px-6 py-4 font-semibold">Role</th>
                        <th className="px-6 py-4 font-semibold">Company</th>
                        <th className="px-6 py-4 font-semibold">Portal</th>
                        <th className="px-6 py-4 font-semibold text-right">Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border/50">
                      {currentJobs.map((job) => {
                        const rawState = actionStates[job.dbId];
                        const state = rawState && !isStaleActedState(job) ? rawState : undefined;
                        const busyKind = busyActionByDbId[job.dbId];
                        const isBusy = Boolean(busyKind);
                        const isAppliedInQueue = job.status === "applied" && !state;

                        return (
                          <tr
                            key={job.messageId || job.dbId}
                            tabIndex={0}
                            onClick={() => setSelectedJobId(job.dbId)}
                            onKeyDown={(e) => {
                              if (e.target === e.currentTarget && (e.key === "Enter" || e.key === " ")) {
                                e.preventDefault();
                                setSelectedJobId(job.dbId);
                              }
                            }}
                            className={`transition-colors cursor-pointer focus-visible:outline-none focus-visible:bg-muted/40 ${
                              state === "applied"
                                ? "bg-emerald-500/5 hover:bg-emerald-500/10"
                                : state === "removed"
                                  ? "bg-destructive/5 opacity-60 hover:bg-destructive/10"
                                  : "hover:bg-muted/20"
                            }`}
                          >
                            <td
                              className={`px-6 py-4 font-medium ${
                                state === "removed" ? "line-through text-muted-foreground" : ""
                              }`}
                            >
                              <div className="flex flex-wrap items-center gap-2">
                                <span>{job.role}</span>
                                {!state && job.inProgress && (
                                  <span className="px-2 py-0.5 bg-amber-500/15 text-amber-700 dark:text-amber-300 text-[10px] font-bold uppercase tracking-wider rounded-full border border-amber-500/30">
                                    Processing
                                  </span>
                                )}
                                {isAppliedInQueue && (
                                  <span className="px-2 py-0.5 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 text-[10px] font-bold uppercase tracking-wider rounded-full border border-emerald-500/25">
                                    {job.isAutoApply ? "Auto Applied" : "Applied"}
                                  </span>
                                )}
                              </div>
                            </td>
                            <td className="px-6 py-4 text-muted-foreground">{job.companyName}</td>
                            <td className="px-6 py-4">
                              <span className="px-2.5 py-1 bg-indigo-500/10 text-indigo-600 dark:text-indigo-400 text-xs font-semibold rounded-md border border-indigo-500/20">
                                {getSourceShortName(job.sourceName)}
                              </span>
                            </td>
                            <td className="px-6 py-4 text-right" onClick={(e) => e.stopPropagation()}>
                              <div className="flex justify-end items-center gap-1.5">
                                <button
                                  type="button"
                                  onClick={() => setSelectedJobId(job.dbId)}
                                  className="p-2 text-muted-foreground hover:text-indigo-500 hover:bg-indigo-500/10 rounded-lg transition-colors cursor-pointer"
                                  title="View Job Details"
                                >
                                  <Eye className="w-4 h-4" />
                                </button>
                                {job.portalLink && (
                                  <a
                                    href={job.portalLink}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    className="p-2 text-indigo-600 hover:text-indigo-500 hover:bg-indigo-500/10 rounded-lg transition-colors flex items-center justify-center"
                                    title="View on Job Portal"
                                  >
                                    <Globe className="w-4 h-4" />
                                  </a>
                                )}
                                {job.link && (
                                  <a
                                    href={job.link}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    className="p-2 text-emerald-600 hover:text-emerald-500 hover:bg-emerald-500/10 rounded-lg transition-colors flex items-center justify-center"
                                    title="Direct Apply Link"
                                  >
                                    <ExternalLink className="w-4 h-4" />
                                  </a>
                                )}

                                {state === "applied" ? (
                                  <button
                                    onClick={() => handleApplyClick(job)}
                                    disabled={isBusy}
                                    className="flex items-center gap-1.5 px-3 py-1.5 bg-emerald-500/15 hover:bg-emerald-500/25 text-emerald-600 dark:text-emerald-400 text-xs font-bold rounded-lg border border-emerald-500/30 transition-all cursor-pointer disabled:opacity-50"
                                    title="Applied! Click again to Undo"
                                  >
                                    {busyKind === "undo" ? (
                                      <Spinner size="sm" label="Undoing" />
                                    ) : (
                                      <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500" />
                                    )}
                                    <span>{busyKind === "undo" ? "Undoing..." : "Applied (Undo)"}</span>
                                  </button>
                                ) : state === "removed" ? (
                                  <button
                                    onClick={() => handleRemoveClick(job)}
                                    disabled={isBusy}
                                    className="flex items-center gap-1.5 px-3 py-1.5 bg-destructive/15 hover:bg-destructive/25 text-destructive text-xs font-bold rounded-lg border border-destructive/30 transition-all cursor-pointer disabled:opacity-50"
                                    title="Removed! Click again to Undo"
                                  >
                                    {busyKind === "undo" ? (
                                      <Spinner size="sm" label="Undoing" />
                                    ) : (
                                      <RotateCcw className="w-3.5 h-3.5" />
                                    )}
                                    <span>{busyKind === "undo" ? "Undoing..." : "Removed (Undo)"}</span>
                                  </button>
                                ) : isAppliedInQueue ? null : (
                                  <>
                                    <button
                                      onClick={() => handleApplyClick(job)}
                                      disabled={isBusy}
                                      className="p-2 text-muted-foreground hover:text-emerald-500 hover:bg-emerald-500/10 rounded-lg transition-colors cursor-pointer disabled:opacity-50"
                                      title="Mark as Applied"
                                    >
                                      {busyKind === "apply" ? (
                                        <Spinner size="md" label="Marking applied" />
                                      ) : (
                                        <CheckSquare className="w-4 h-4" />
                                      )}
                                    </button>
                                    <button
                                      onClick={() => handleRemoveClick(job)}
                                      disabled={isBusy}
                                      className="p-2 text-muted-foreground hover:text-destructive hover:bg-destructive/10 rounded-lg transition-colors cursor-pointer disabled:opacity-50"
                                      title="Remove from queue & mark as not eligible"
                                    >
                                      {busyKind === "remove" ? (
                                        <Spinner size="md" label="Removing job" />
                                      ) : (
                                        <Trash2 className="w-4 h-4" />
                                      )}
                                    </button>
                                  </>
                                )}
                              </div>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>

                  {totalPages > 1 && (
                    <div className="flex items-center justify-between px-6 py-4 border-t border-border/50 bg-muted/10 mt-auto">
                      <div className="text-xs sm:text-sm text-muted-foreground">
                        Showing{" "}
                        <span className="font-medium text-foreground">
                          {(safeCurrentPage - 1) * itemsPerPage + 1}
                        </span>{" "}
                        to{" "}
                        <span className="font-medium text-foreground">
                          {Math.min(safeCurrentPage * itemsPerPage, displayJobs.length)}
                        </span>{" "}
                        of{" "}
                        <span className="font-medium text-foreground">{displayJobs.length}</span>{" "}
                        entries
                        {actedRowCount > 0 ? ` (${pendingCount} pending, ${actedRowCount} acted)` : ""}
                      </div>
                      <div className="flex items-center gap-2">
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
                          disabled={safeCurrentPage === 1}
                        >
                          <ChevronLeft className="w-4 h-4 mr-1" /> Previous
                        </Button>
                        <span className="text-xs sm:text-sm text-muted-foreground px-1">
                          Page {safeCurrentPage} of {totalPages}
                        </span>
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() => setCurrentPage((p) => Math.min(totalPages, p + 1))}
                          disabled={safeCurrentPage === totalPages}
                        >
                          Next <ChevronRight className="w-4 h-4 ml-1" />
                        </Button>
                      </div>
                    </div>
                  )}
                </>
              ) : isPendingJobsLoading ? (
                <TableSkeleton rows={5} columns={4} />
              ) : (
                <EmptyState
                  icon={CheckCircle2}
                  title="No pending jobs in the queue"
                  description="Start the job scraper to populate this queue."
                  iconClassName="w-10 h-10 text-emerald-500/30"
                  className="flex-1 min-h-[300px]"
                />
              )}
            </div>
          </div>
        </div>
      )}

      {activeTab === "indexing" && (
        <div className="bg-card p-6 rounded-2xl border border-border shadow-sm flex flex-col gap-5">
          <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-5">
            <div className="space-y-2 min-w-0">
              <h2 className="text-xl font-bold flex items-center gap-2">
                <Layers className="w-5 h-5 text-indigo-500" />
                Resume Embedding Worker
              </h2>
              <p className="text-xs text-muted-foreground">
                Queues newly generated resumes into Redis and builds pgvector embeddings automatically after automation and all AI work finish.
              </p>
              <div className="flex items-center gap-3 pt-1">
                <div className="flex h-3 w-3 relative shrink-0">
                  {(isEmbeddingWorkerRunning ||
                    isEmbeddingWorkerStarting ||
                    isEmbeddingWorkerStopping) && (
                    <span
                      className={`animate-ping absolute inline-flex h-full w-full rounded-full opacity-75 ${
                        isEmbeddingWorkerStopping ? "bg-amber-400" : "bg-emerald-400"
                      }`}
                    ></span>
                  )}
                  <span
                    className={`relative inline-flex rounded-full h-3 w-3 ${
                      isEmbeddingWorkerStopping
                        ? "bg-amber-500"
                        : isEmbeddingWorkerRunning || isEmbeddingWorkerStarting
                          ? "bg-emerald-500"
                          : embeddingWorkerError
                            ? "bg-destructive"
                            : "bg-muted-foreground"
                    }`}
                  ></span>
                </div>
                <span className="text-sm font-semibold text-muted-foreground">
                  {isEmbeddingWorkerLoading
                    ? "Checking embedding worker..."
                    : isEmbeddingWorkerStarting
                      ? "Starting embedding worker..."
                      : isEmbeddingWorkerStopping
                        ? "Stopping embedding worker..."
                        : isEmbeddingWorkerRunning
                          ? "Embedding worker is running"
                          : isEmbeddingWorkerError
                            ? "Embedding worker status unavailable"
                            : embeddingWorkerError
                              ? "Embedding worker stopped with an error"
                              : "Embedding worker is stopped"}
                </span>
              </div>
              {embeddingWorkerError && !isEmbeddingWorkerRunning && !isEmbeddingWorkerStopping && (
                <p className="text-xs text-destructive flex items-start gap-1.5 break-words">
                  <AlertCircle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                  <span>{embeddingWorkerError}</span>
                </p>
              )}
              {embeddingConfigNotice && (
                <p className="text-xs text-emerald-600 dark:text-emerald-400 font-medium">
                  {embeddingConfigNotice}
                </p>
              )}
            </div>

            <div className="flex flex-col sm:flex-row sm:items-center gap-3 shrink-0">
              <div className="flex items-center gap-2 bg-muted/40 border border-border rounded-xl px-3 py-2">
                <label
                  htmlFor="embedding-max-workers"
                  className="text-xs font-semibold text-muted-foreground whitespace-nowrap"
                >
                  Max Workers
                </label>
                <Select
                  value={effectiveMaxEmbWorkers}
                  onValueChange={(value) => {
                    if (value !== null) setMaxEmbWorkersInput(value);
                  }}
                  disabled={isUpdatingEmbeddingConfig}
                  modal={false}
                >
                  <SelectTrigger
                    id="embedding-max-workers"
                    aria-label="Maximum parallel embedding workers"
                    className="min-w-[68px] h-8 font-bold tabular-nums bg-background"
                  >
                    <SelectValue>{() => effectiveMaxEmbWorkers}</SelectValue>
                  </SelectTrigger>
                  <SelectContent align="start" className="min-w-[88px]">
                    {[1, 2, 3, 4, 5, 6, 7, 8].map((n) => (
                      <SelectItem key={n} value={String(n)} className="font-semibold tabular-nums">
                        {n}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={handleSaveMaxEmbWorkers}
                  disabled={
                    isUpdatingEmbeddingConfig ||
                    Number(effectiveMaxEmbWorkers) === embeddingWorkerStatus.maxWorkers
                  }
                >
                  {isUpdatingEmbeddingConfig ? "Saving..." : "Apply"}
                </Button>
              </div>

              {isEmbeddingWorkerRunning || isEmbeddingWorkerStopping ? (
                <button
                  onClick={() => {
                    if (!isEmbeddingWorkerStopping && !isEmbeddingWorkerLoading)
                      stopEmbeddingWorker();
                  }}
                  disabled={isEmbeddingWorkerStopping || isEmbeddingWorkerLoading}
                  className="flex items-center justify-center gap-2 px-6 py-3.5 rounded-xl font-bold whitespace-nowrap transition-all shadow-md bg-red-600 hover:bg-red-700 text-white shadow-red-500/25 hover:shadow-red-500/40 relative overflow-hidden shrink-0 disabled:opacity-80 disabled:cursor-not-allowed cursor-pointer"
                >
                  <span className="absolute inset-0 w-full h-full bg-red-500/20 animate-pulse rounded-xl"></span>
                  {isEmbeddingWorkerStopping ? (
                    <>
                      <Spinner size="lg" className="relative z-10" label="Stopping embedding worker" />
                      <span className="relative z-10">Stopping...</span>
                    </>
                  ) : (
                    <>
                      <div className="relative flex h-3 w-3 mr-1 z-10">
                        <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-red-200 opacity-75"></span>
                        <span className="relative inline-flex rounded-full h-3 w-3 bg-white"></span>
                      </div>
                      <span className="relative z-10">Stop Embedding</span>
                    </>
                  )}
                </button>
              ) : (
                <button
                  onClick={handleStartEmbeddingWorker}
                  disabled={isEmbeddingWorkerStarting || isEmbeddingWorkerLoading}
                  className={`flex items-center justify-center gap-2 px-6 py-3.5 rounded-xl font-bold whitespace-nowrap transition-all shadow-md shrink-0 ${
                    !isEmbeddingWorkerStarting && !isEmbeddingWorkerLoading
                      ? "bg-indigo-600 hover:bg-indigo-700 text-white shadow-indigo-500/25 hover:shadow-indigo-500/40 cursor-pointer"
                      : "bg-muted text-muted-foreground cursor-not-allowed border border-border"
                  }`}
                >
                  {isEmbeddingWorkerLoading ? (
                    <>
                      <Spinner size="lg" label="Checking embedding worker" />
                      Checking...
                    </>
                  ) : isEmbeddingWorkerStarting ? (
                    <>
                      <Spinner size="lg" label="Starting embedding worker" />
                      Starting...
                    </>
                  ) : (
                    <>
                      <Play className="w-5 h-5" />
                      Start Embedding
                    </>
                  )}
                </button>
              )}
            </div>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 pt-4 border-t border-border/50 select-none cursor-default">
            <div className="flex flex-col">
              <span className="text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">
                Workers
              </span>
              <span className="text-xl font-black text-foreground tabular-nums">
                {embeddingWorkerStatus.totalWorkers}
                <span className="text-xs font-semibold text-muted-foreground ml-1">
                  / {embeddingWorkerStatus.maxWorkers} max
                </span>
              </span>
            </div>
            <div className="flex flex-col">
              <span className="text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">
                Idle
              </span>
              <span className="text-xl font-black text-emerald-600 dark:text-emerald-400 tabular-nums">
                {embeddingWorkerStatus.idleWorkers}
              </span>
            </div>
            <div className="flex flex-col">
              <span className="text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">
                Processing
              </span>
              <span className="text-xl font-black text-indigo-600 dark:text-indigo-400 tabular-nums">
                {embeddingWorkerStatus.processingWorkers}
              </span>
            </div>
            <div className="flex flex-col">
              <span className="text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">
                Pending Queue
              </span>
              {isEmbeddingLoading ? (
                <Skeleton className="h-6 w-10 mt-1" />
              ) : (
                <span className="text-xl font-black text-amber-500 tabular-nums">
                  {embeddingStatus.pendingCount}
                </span>
              )}
            </div>
            <div className="flex flex-col">
              <span className="text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">
                Indexed Total
              </span>
              {isEmbeddingLoading ? (
                <Skeleton className="h-6 w-12 mt-1" />
              ) : (
                <span className="text-xl font-black text-foreground tabular-nums">
                  {embeddingStatus.totalIndexed}
                  {embeddingStatus.dlqCount > 0 && (
                    <span className="text-xs font-semibold text-destructive ml-1.5">
                      ({embeddingStatus.dlqCount} failed)
                    </span>
                  )}
                </span>
              )}
            </div>
          </div>

          {/* Vector Index Health Status (single source of truth) */}
          <div
            className="flex flex-wrap items-center justify-between gap-2 pt-3 border-t border-border/50 text-xs"
            title={
              embeddingStatus.lastError
                ? `Last indexing error: ${embeddingStatus.lastError}`
                : embeddingStatus.lastIndexedFile
                  ? `Last indexed: ${embeddingStatus.lastIndexedFile}${
                      embeddingStatus.lastDurationMs !== null
                        ? ` (${embeddingStatus.lastDurationMs}ms)`
                        : ""
                    }`
                  : "Local pgvector resume index"
            }
          >
            <div className="flex items-center gap-2 min-w-0">
              <Database className="w-3.5 h-3.5 text-muted-foreground shrink-0" />
              <span className="font-semibold text-muted-foreground uppercase tracking-wider text-[11px]">
                Vector Index
              </span>
              {embeddingStatus.status === "indexing" ? (
                <span className="inline-flex items-center gap-1.5 font-semibold text-indigo-600 dark:text-indigo-400 min-w-0">
                  <Spinner size="xs" label="Indexing resumes" />
                  <span className="truncate max-w-[260px]">
                    Indexing
                    {embeddingStatus.activeCount > 1 ? ` (${embeddingStatus.activeCount})` : ""}
                    {embeddingStatus.activeFiles[0] ? `: ${embeddingStatus.activeFiles[0]}` : "..."}
                  </span>
                </span>
              ) : embeddingStatus.status === "error" ? (
                <span className="inline-flex items-center gap-1 font-semibold text-amber-600 dark:text-amber-400">
                  <AlertCircle className="w-3 h-3" />
                  Last index failed
                </span>
              ) : !isEmbeddingLoading && embeddingStatus.available ? (
                <span className="inline-flex items-center gap-1.5 font-semibold text-emerald-600 dark:text-emerald-400">
                  <span className="h-2 w-2 rounded-full bg-emerald-500" />
                  Idle
                </span>
              ) : (
                <span className="inline-flex items-center gap-1.5 font-medium text-muted-foreground">
                  {isEmbeddingLoading ? (
                    <>
                      <Spinner size="xs" label="Checking vector index" />
                      Checking...
                    </>
                  ) : (
                    "Unavailable"
                  )}
                </span>
              )}
            </div>
            <div className="flex items-center gap-2 text-[11px] text-muted-foreground tabular-nums">
              {embeddingStatus.model && (
                <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-muted">
                  {embeddingStatus.model}
                </span>
              )}
              {embeddingStatus.lastDurationMs !== null && embeddingStatus.status !== "indexing" && (
                <span>({(embeddingStatus.lastDurationMs / 1000).toFixed(1)}s last)</span>
              )}
              {embeddingStatus.lastIndexedAt && (
                <span>
                  ·{" "}
                  {new Date(embeddingStatus.lastIndexedAt).toLocaleTimeString([], {
                    hour: "2-digit",
                    minute: "2-digit",
                  })}
                </span>
              )}
            </div>
          </div>

          {(embeddingStatus.pendingCount > 0 || embeddingStatus.pendingJobs.length > 0) && (
            <div className="pt-4 border-t border-border/50 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 min-w-0">
                  <span className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                    Pending Resumes for Embedding ({embeddingStatus.pendingCount})
                  </span>
                  {embeddingStatus.streamName && (
                    <span className="text-[11px] font-mono text-muted-foreground hidden sm:inline">
                      {embeddingStatus.streamName}
                    </span>
                  )}
                </div>
                <DeleteAllButton
                  label="Clear Queue"
                  count={embeddingStatus.pendingCount}
                  isLoading={isClearingQueue}
                  loadingLabel="Clearing..."
                  disabled={embeddingStatus.pendingCount === 0 || isClearingQueue}
                  title={
                    embeddingStatus.pendingCount === 0
                      ? "No pending resumes to clear"
                      : `Remove all ${embeddingStatus.pendingCount} pending resume(s) from the embedding queue`
                  }
                  onClick={handleClearEmbeddingQueue}
                />
              </div>
              {embeddingQueueActionError && (
                <ErrorBanner variant="inline" message={embeddingQueueActionError} />
              )}
              {embeddingStatus.pendingJobs.length > 0 && (
                <div className="max-h-64 overflow-y-auto rounded-xl border border-border/60 divide-y divide-border/50">
                  {embeddingStatus.pendingJobs.map((item) => {
                    const isRemovingThis = Boolean(removingEmbeddingIds[item.messageId]);
                    return (
                      <div
                        key={item.messageId}
                        role={item.jobId ? "button" : undefined}
                        tabIndex={item.jobId ? 0 : undefined}
                        onClick={() => {
                          if (item.jobId) setSelectedJobId(item.jobId);
                        }}
                        onKeyDown={(e) => {
                          if (item.jobId && (e.key === "Enter" || e.key === " ")) {
                            e.preventDefault();
                            setSelectedJobId(item.jobId);
                          }
                        }}
                        className={`px-3.5 py-2.5 flex items-center justify-between gap-3 text-xs hover:bg-muted/20 ${
                          item.jobId ? "cursor-pointer focus-visible:outline-none focus-visible:bg-muted/40" : ""
                        }`}
                        title={item.jobId ? "Click to view linked job details" : item.resumePath}
                      >
                        <div className="min-w-0 flex items-center gap-2">
                          <span className="font-medium text-foreground truncate">{item.filename}</span>
                          {item.profileName && (
                            <span className="px-2 py-0.5 rounded bg-indigo-500/10 text-indigo-600 dark:text-indigo-400 text-[10px] font-semibold border border-indigo-500/20 shrink-0">
                              {item.profileName}
                            </span>
                          )}
                        </div>
                        <div className="flex items-center gap-2 shrink-0">
                          <span className="text-[11px] text-muted-foreground tabular-nums">
                            {item.queuedAt
                              ? new Date(item.queuedAt).toLocaleTimeString([], {
                                  hour: "2-digit",
                                  minute: "2-digit",
                                })
                              : "Queued"}
                          </span>
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              void handleRemoveEmbeddingItem(item.messageId);
                            }}
                            disabled={isRemovingThis || isClearingQueue}
                            aria-label={`Remove ${item.filename} from embedding queue`}
                            title="Remove from embedding queue"
                            className="p-1.5 text-muted-foreground hover:text-destructive hover:bg-destructive/10 rounded-lg transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
                          >
                            {isRemovingThis ? (
                              <Spinner size="xs" label="Removing item" />
                            ) : (
                              <Trash2 className="w-3.5 h-3.5" />
                            )}
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
              {embeddingStatus.pendingCount > embeddingStatus.pendingJobs.length && (
                <p className="text-[11px] text-muted-foreground">
                  Showing first {embeddingStatus.pendingJobs.length} of{" "}
                  {embeddingStatus.pendingCount} pending resumes.
                </p>
              )}
            </div>
          )}
        </div>
      )}

      <ConfirmDialog
        open={confirmClearAllOpen}
        onOpenChange={setConfirmClearAllOpen}
        variant="destructive"
        title="Remove all pending jobs?"
        description="All pending jobs in the queue will be removed. Review-pending jobs will be marked as not eligible; already-applied jobs keep their applied status. This action cannot be undone."
        details={
          <p className="font-semibold text-foreground">
            {pendingCount}{" "}
            {pendingCount === 1 ? "pending job" : "pending jobs"} in the queue
          </p>
        }
        confirmLabel="Remove All"
        loadingLabel="Removing..."
        isLoading={isClearingAll}
        onConfirm={confirmRemoveAll}
      />

      <ConfirmDialog
        open={confirmClearEmbeddingOpen}
        onOpenChange={setConfirmClearEmbeddingOpen}
        variant="destructive"
        title="Clear embedding queue?"
        description="All pending resumes waiting in the Redis embedding queue will be removed. Already-indexed resumes in pgvector will not be affected. This action cannot be undone."
        details={
          <p className="font-semibold text-foreground">
            {embeddingStatus.pendingCount}{" "}
            {embeddingStatus.pendingCount === 1 ? "pending resume" : "pending resumes"} in the queue
          </p>
        }
        confirmLabel="Clear Queue"
        loadingLabel="Clearing..."
        isLoading={isClearingQueue}
        onConfirm={confirmClearEmbeddingQueue}
      />

      <JobDetailModal
        jobId={selectedJobId}
        open={Boolean(selectedJobId)}
        onOpenChange={(open) => {
          if (!open) setSelectedJobId(null);
        }}
      />
    </PageContainer>
  );
}
