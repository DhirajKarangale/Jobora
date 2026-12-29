import React, { useRef, useState } from "react";
import { useAutomationStatus, useAiWorkerStatus, useEmbeddingIndexStatus, usePendingJobs } from "@/api/queries";
import { Play, CheckCircle2, Trash2, ShieldAlert, CheckSquare, ExternalLink, ChevronLeft, ChevronRight, Globe, RotateCcw, AlertCircle, Database } from "lucide-react";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { TableSkeleton } from "@/components/LoadingState";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { getSourceShortName } from "@/api/queries";

export function JobFinder() {
  const {
    status,
    isLoading,
    showStoppedUI,
    stoppedStats,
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
    status: embeddingStatus,
    isLoading: isEmbeddingLoading,
  } = useEmbeddingIndexStatus(aiWorkerStatus.processingWorkers > 0);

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
  const [allJobsMap, setAllJobsMap] = useState<Record<string, any>>({});
  const [busyActionByDbId, setBusyActionByDbId] = useState<Record<string, "apply" | "remove" | "undo">>({});
  const [actionError, setActionError] = useState<string | null>(null);
  const [confirmClearAllOpen, setConfirmClearAllOpen] = useState(false);
  const busyIdsRef = useRef<Set<string>>(new Set());

  React.useEffect(() => {
    setAllJobsMap((prev) => {
      const next: Record<string, any> = {};
      // Retain items with user action states so undo remains accessible
      for (const dbId of Object.keys(actionStates)) {
        if (prev[dbId]) {
          next[dbId] = prev[dbId];
        }
      }
      // Add current active pending jobs from backend
      if (jobs) {
        for (const j of jobs) {
          next[j.dbId] = j;
        }
      }
      return next;
    });
  }, [jobs, actionStates]);

  const displayJobs = React.useMemo(() => {
    return Object.values(allJobsMap);
  }, [allJobsMap]);

  const pendingCount = (jobs || []).filter((j) => !actionStates[j.dbId]).length;

  const [currentPage, setCurrentPage] = useState(1);
  const itemsPerPage = 10;

  const totalPages = Math.ceil(displayJobs.length / itemsPerPage);
  if (currentPage > totalPages && totalPages > 0) {
    setCurrentPage(totalPages);
  }
  const currentJobs = displayJobs.slice((currentPage - 1) * itemsPerPage, currentPage * itemsPerPage);

  const isRunning = status.isRunning;
  const isAiWorkerRunning = aiWorkerStatus.isRunning;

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
    if (displayJobs.length === 0 || isClearingAll) return;
    setConfirmClearAllOpen(true);
  };

  const confirmRemoveAll = async () => {
    setActionError(null);
    await clearAllAsync();
    setActionStates({});
    setAllJobsMap({});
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

  const handleApplyClick = async (job: any) => {
    if (busyIdsRef.current.has(job.dbId)) return;
    setActionError(null);
    const currentState = actionStates[job.dbId];
    if (currentState === "applied") {
      setJobBusy(job.dbId, "undo");
      try {
        const res = await undoJob({ dbId: job.dbId });
        if (res?.messageId) {
          setAllJobsMap((prev) => ({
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
        setActionStates((prev) => ({ ...prev, [job.dbId]: "applied" }));
      } catch (err) {
        console.error("Failed to mark job applied:", err);
        setActionError("Failed to mark job as applied. Please try again.");
      } finally {
        setJobBusy(job.dbId, null);
      }
    }
  };

  const handleRemoveClick = async (job: any) => {
    if (busyIdsRef.current.has(job.dbId)) return;
    setActionError(null);
    const currentState = actionStates[job.dbId];
    if (currentState === "removed") {
      setJobBusy(job.dbId, "undo");
      try {
        const res = await undoJob({ dbId: job.dbId });
        if (res?.messageId) {
          setAllJobsMap((prev) => ({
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
        setActionStates((prev) => ({ ...prev, [job.dbId]: "removed" }));
      } catch (err) {
        console.error("Failed to remove pending job:", err);
        setActionError("Failed to remove pending job. Please try again.");
      } finally {
        setJobBusy(job.dbId, null);
      }
    }
  };

  return (
    <div className="p-4 md:p-8 max-w-7xl mx-auto space-y-6 md:space-y-8 animate-in fade-in duration-500">
      <div className="flex flex-col gap-2">
        <h1 className="text-3xl md:text-4xl font-black tracking-tight text-foreground">
          Job Finder
        </h1>
        <p className="text-sm md:text-base text-muted-foreground">
          Monitor your automation scraper, control the AI worker, and manage pending jobs waiting for AI check.
        </p>
      </div>

      {/* Engine & Worker Control Cards */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 md:gap-6">
        {/* Automation Engine Card */}
        <div className="bg-card p-6 rounded-2xl border border-border shadow-sm flex flex-col sm:flex-row lg:flex-col xl:flex-row sm:items-center lg:items-stretch xl:items-center justify-between gap-5">
          <div className="space-y-3 min-w-0">
            <h2 className="text-xl font-bold">Automation Engine</h2>
            <div className="flex items-center gap-3">
              <div className="flex h-3 w-3 relative shrink-0">
                {(isRunning || isStarting) && (
                  <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75"></span>
                )}
                <span className={`relative inline-flex rounded-full h-3 w-3 ${isRunning || isStarting ? 'bg-emerald-500' : 'bg-muted-foreground'}`}></span>
              </div>
              <span className="text-sm font-semibold text-muted-foreground">
                {isLoading ? "Checking engine status..."
                  : isStarting ? "Starting up engine..."
                    : isStopping ? "Stopping engine..."
                      : isRunning ? "Engine is currently running"
                        : showStoppedUI ? "Engine was recently stopped"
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
              className={`flex items-center justify-center gap-2 px-6 py-3.5 rounded-xl font-bold whitespace-nowrap transition-all shadow-md shrink-0 ${!isStarting && !isLoading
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
              <h2 className="text-xl font-bold">AI Worker</h2>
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
                    {isAiWorkerLoading ? "Checking worker status..."
                      : isAiWorkerStarting ? "Starting AI worker..."
                        : isAiWorkerStopping ? "Stopping AI worker..."
                          : isAiWorkerRunning
                            ? "Worker is currently running"
                            : isAiWorkerStatusError ? "Worker status unavailable"
                              : aiWorkerError ? "Worker stopped with an error"
                                : showAiWorkerStoppedUI ? "Worker was recently stopped"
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
                className={`flex items-center justify-center gap-2 px-6 py-3.5 rounded-xl font-bold whitespace-nowrap transition-all shadow-md shrink-0 ${!isAiWorkerStarting && !isAiWorkerLoading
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
              <span className="text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">Total</span>
              {isAiWorkerLoading ? (
                <Skeleton className="h-6 w-10 mt-1" />
              ) : (
                <span className="text-xl font-black text-foreground tabular-nums">{aiWorkerStatus.totalWorkers}</span>
              )}
            </div>
            <div className="flex flex-col">
              <span className="text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">Idle</span>
              {isAiWorkerLoading ? (
                <Skeleton className="h-6 w-10 mt-1" />
              ) : (
                <span className="text-xl font-black text-emerald-600 dark:text-emerald-400 tabular-nums">{aiWorkerStatus.idleWorkers}</span>
              )}
            </div>
            <div className="flex flex-col">
              <span className="text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">Processing</span>
              {isAiWorkerLoading ? (
                <Skeleton className="h-6 w-10 mt-1" />
              ) : (
                <span className="text-xl font-black text-amber-500 tabular-nums">{aiWorkerStatus.processingWorkers}</span>
              )}
            </div>
          </div>

          <div
            className="flex flex-wrap items-center justify-between gap-2 pt-3 border-t border-border/50 text-xs"
            title={
              embeddingStatus.lastError
                ? `Last indexing error: ${embeddingStatus.lastError}`
                : embeddingStatus.lastIndexedFile
                  ? `Last indexed: ${embeddingStatus.lastIndexedFile}${embeddingStatus.lastDurationMs !== null ? ` (${embeddingStatus.lastDurationMs}ms)` : ""}`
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
                  <span className="truncate max-w-[220px]">
                    Indexing{embeddingStatus.activeCount > 1 ? ` (${embeddingStatus.activeCount})` : ""}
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
              {embeddingStatus.available && (
                <span className="font-semibold text-foreground">
                  {embeddingStatus.totalIndexed} indexed
                </span>
              )}
              {embeddingStatus.lastDurationMs !== null && embeddingStatus.status !== "indexing" && (
                <span>({(embeddingStatus.lastDurationMs / 1000).toFixed(1)}s last)</span>
              )}
              {embeddingStatus.lastIndexedAt && (
                <span>
                  · {new Date(embeddingStatus.lastIndexedAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                </span>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* Summary Stats Cards */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 md:gap-6">
        <div className="bg-card p-5 rounded-2xl border border-border shadow-sm flex flex-col gap-1 select-none cursor-default">
          <span className="text-xs font-semibold text-muted-foreground uppercase tracking-wider">Total Jobs Found</span>
          {isLoading ? (
            <Skeleton className="h-8 w-16 mt-1" />
          ) : (
            <span className="text-3xl font-black tabular-nums">{status.jobsScraped}</span>
          )}
        </div>
        <div className="bg-card p-5 rounded-2xl border border-border shadow-sm flex flex-col gap-1 select-none cursor-default">
          <span className="text-xs font-semibold text-muted-foreground uppercase tracking-wider">Auto Applied</span>
          {isLoading ? (
            <Skeleton className="h-8 w-16 mt-1" />
          ) : (
            <span className="text-3xl font-black text-indigo-600 dark:text-indigo-400 tabular-nums">{status.jobsAutoApplied}</span>
          )}
        </div>
        <div className="bg-card p-5 rounded-2xl border border-border shadow-sm flex flex-col gap-1 select-none cursor-default">
          <span className="text-xs font-semibold text-muted-foreground uppercase tracking-wider">Pending AI Check</span>
          {isPendingJobsLoading ? (
            <Skeleton className="h-8 w-16 mt-1" />
          ) : (
            <span className="text-3xl font-black text-amber-500 tabular-nums">{pendingCount}</span>
          )}
        </div>
      </div>

      {/* Pending Jobs Table */}
      <div className="bg-card rounded-2xl border border-border shadow-sm overflow-hidden flex flex-col">
        <div className="p-5 md:p-6 border-b border-border/50 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
          <div>
            <h3 className="text-lg font-bold flex items-center gap-2">
              <ShieldAlert className="w-5 h-5 text-amber-500" />
              Jobs Pending AI Check
            </h3>
            <p className="text-xs text-muted-foreground mt-1">
              These jobs are waiting in the queue to be analyzed by AI.
            </p>
          </div>
          <button
            onClick={handleRemoveAll}
            disabled={displayJobs.length === 0 || isClearingAll}
            className="flex items-center gap-2 px-4 py-2 bg-destructive/10 hover:bg-destructive/20 text-destructive text-sm font-semibold rounded-lg transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {isClearingAll ? (
              <Spinner size="md" label="Removing pending jobs" />
            ) : (
              <Trash2 className="w-4 h-4" />
            )}
            Remove All Pending Jobs
          </button>
        </div>

        {actionError && (
          <div
            role="alert"
            className="mx-5 md:mx-6 mt-4 flex items-center gap-2 rounded-lg border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
          >
            <AlertCircle className="w-3.5 h-3.5 shrink-0" />
            <span>{actionError}</span>
          </div>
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
                    const state = actionStates[job.dbId];
                    const busyKind = busyActionByDbId[job.dbId];
                    const isBusy = Boolean(busyKind);

                    return (
                      <tr
                        key={job.messageId || job.dbId}
                        className={`transition-colors ${state === 'applied'
                          ? 'bg-emerald-500/5 hover:bg-emerald-500/10'
                          : state === 'removed'
                            ? 'bg-destructive/5 opacity-60 hover:bg-destructive/10'
                            : 'hover:bg-muted/20'
                          }`}
                      >
                        <td className={`px-6 py-4 font-medium ${state === 'removed' ? 'line-through text-muted-foreground' : ''}`}>
                          {job.role}
                        </td>
                        <td className="px-6 py-4 text-muted-foreground">{job.companyName}</td>
                        <td className="px-6 py-4">
                          <span className="px-2.5 py-1 bg-indigo-500/10 text-indigo-600 dark:text-indigo-400 text-xs font-semibold rounded-md border border-indigo-500/20">
                            {getSourceShortName(job.sourceName)}
                          </span>
                        </td>
                        <td className="px-6 py-4 text-right">
                          <div className="flex justify-end items-center gap-1.5">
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
                            ) : (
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
                  <div className="text-sm text-muted-foreground">
                    Showing <span className="font-medium text-foreground">{(currentPage - 1) * itemsPerPage + 1}</span> to <span className="font-medium text-foreground">{Math.min(currentPage * itemsPerPage, displayJobs.length)}</span> of <span className="font-medium text-foreground">{displayJobs.length}</span> entries
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => setCurrentPage(p => Math.max(1, p - 1))}
                      disabled={currentPage === 1}
                      className="p-1.5 rounded-md hover:bg-muted text-muted-foreground disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                    >
                      <ChevronLeft className="w-5 h-5" />
                    </button>
                    <span className="text-sm font-medium px-2">
                      Page {currentPage} of {totalPages}
                    </span>
                    <button
                      onClick={() => setCurrentPage(p => Math.min(totalPages, p + 1))}
                      disabled={currentPage === totalPages}
                      className="p-1.5 rounded-md hover:bg-muted text-muted-foreground disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                    >
                      <ChevronRight className="w-5 h-5" />
                    </button>
                  </div>
                </div>
              )}
            </>
          ) : isPendingJobsLoading ? (
            <TableSkeleton rows={5} columns={4} />
          ) : (
            <div className="flex-1 flex flex-col items-center justify-center text-muted-foreground min-h-[300px]">
              <CheckCircle2 className="w-12 h-12 text-emerald-500/20 mb-3" />
              <p className="font-medium">No pending jobs in the queue.</p>
              <p className="text-xs mt-1">Start finding jobs to populate this list.</p>
            </div>
          )}
        </div>
      </div>

      <ConfirmDialog
        open={confirmClearAllOpen}
        onOpenChange={setConfirmClearAllOpen}
        variant="destructive"
        title="Remove all pending jobs?"
        description="All pending jobs in the queue will be removed and marked as not eligible. This action cannot be undone."
        details={
          <p className="font-semibold text-foreground">
            {jobs?.length ?? displayJobs.length}{" "}
            {(jobs?.length ?? displayJobs.length) === 1 ? "pending job" : "pending jobs"} in the queue
          </p>
        }
        confirmLabel="Remove All"
        loadingLabel="Removing..."
        isLoading={isClearingAll}
        onConfirm={confirmRemoveAll}
      />
    </div>
  );
}
