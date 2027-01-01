import axios from "axios";
import { useQuery, useMutation, useQueryClient, keepPreviousData } from "@tanstack/react-query";
import { useState } from "react";
import type { Job, JobStatus, ParsedJobData, ParsedDescriptionResult, UpdateJobStatusResponse } from "@/types";
import { BASE_URL, ENDPOINTS, getApiUrl } from "./constants";

export const api = axios.create({
  baseURL: BASE_URL,
  headers: {
    "Content-Type": "application/json",
  },
});

export type { Job, JobStatus, ParsedJobData, ParsedDescriptionResult, UpdateJobStatusResponse };

export function parseJobDescription(description: string | null): ParsedDescriptionResult {
  if (!description) return { isJson: false, data: null, raw: "", title: "" };
  try {
    const trimmed = description.trim();
    if (trimmed.startsWith("{") && trimmed.endsWith("}")) {
      const parsed = JSON.parse(trimmed) as ParsedJobData;
      return { isJson: true, data: parsed, raw: description, title: parsed.title || parsed.role || "" };
    }
  } catch { }
  return { isJson: false, data: null, raw: description, title: "" };
}

export interface StructuredJobSections {
  coreSkills: string[];
  preferredSkills: string[];
  secondarySkills: string[];
  legacySkills: string[];
  responsibilities: string[];
  extra: string[];
  domain: string | null;
  matchTier: "HIGH" | "STRETCH" | "NO" | null;
  secondaryResume: string | null;
  eligibilityReason: string | null;
  matchedRole: string | null;
  resumeMatchScore: number | null;
  selectionProbability: number | null;
  shortlistingChances: string | null;
  resumeMatchSummary: string | null;
  resumeOptimizationAttempts: number | null;
  dimensionScores: Record<string, number> | null;
  scoreExplanation: ParsedJobData["score_explanation"] | null;
}

function cleanStringList(items: unknown): string[] {
  if (!Array.isArray(items)) return [];
  const seen = new Set<string>();
  const result: string[] = [];
  for (const item of items) {
    if (typeof item !== "string") continue;
    const trimmed = item.trim();
    const key = trimmed.toLowerCase();
    if (trimmed && !seen.has(key)) {
      seen.add(key);
      result.push(trimmed);
    }
  }
  return result;
}

export function getStructuredJobSections(data: ParsedJobData | null): StructuredJobSections {
  const requiredCore = cleanStringList(data?.required_core_skills);
  const coreSkills = requiredCore.length > 0 ? requiredCore : cleanStringList(data?.core_skills);
  const coreKeySet = new Set(coreSkills.map((s) => s.toLowerCase()));
  const preferredSkills = cleanStringList(data?.preferred_skills).filter(
    (s) => !coreKeySet.has(s.toLowerCase())
  );
  const preferredKeySet = new Set(preferredSkills.map((s) => s.toLowerCase()));
  const secondarySkills = cleanStringList(data?.secondary_skills).filter(
    (s) => !coreKeySet.has(s.toLowerCase()) && !preferredKeySet.has(s.toLowerCase())
  );
  const legacySkills =
    coreSkills.length === 0 && preferredSkills.length === 0 && secondarySkills.length === 0
      ? cleanStringList(data?.skills)
      : [];
  const responsibilities = cleanStringList(data?.responsibilities);
  const extra = cleanStringList(data?.extra);
  const rawDomain = typeof data?.domain === "string" ? data.domain.trim() : "";
  const domain = rawDomain && rawDomain.toLowerCase() !== "not provided" ? rawDomain : null;

  const rawTier = typeof data?.match_tier === "string" ? data.match_tier.trim().toUpperCase() : "";
  const matchTier: "HIGH" | "STRETCH" | "NO" | null =
    rawTier === "HIGH" || rawTier === "STRETCH" || rawTier === "NO" ? rawTier : null;
  const secondaryResume =
    typeof data?.secondary_resume === "string" && data.secondary_resume.trim()
      ? data.secondary_resume.trim()
      : null;
  const eligibilityReason =
    typeof data?.eligibility_reason === "string" && data.eligibility_reason.trim()
      ? data.eligibility_reason.trim()
      : null;
  const matchedRole =
    typeof data?.matched_role === "string" && data.matched_role.trim()
      ? data.matched_role.trim()
      : null;
  const resumeMatchScore =
    typeof data?.resume_match_score === "number" && Number.isFinite(data.resume_match_score)
      ? data.resume_match_score
      : null;
  const selectionProbability =
    typeof data?.selection_probability === "number" && Number.isFinite(data.selection_probability)
      ? data.selection_probability
      : null;
  const shortlistingChances =
    typeof data?.shortlisting_chances === "string" && data.shortlisting_chances.trim()
      ? data.shortlisting_chances.trim().toUpperCase()
      : null;
  const resumeMatchSummary =
    typeof data?.resume_match_summary === "string" && data.resume_match_summary.trim()
      ? data.resume_match_summary.trim()
      : null;
  const resumeOptimizationAttempts =
    typeof data?.resume_optimization_attempts === "number" && Number.isFinite(data.resume_optimization_attempts)
      ? data.resume_optimization_attempts
      : null;
  const dimensionScores =
    data?.dimension_scores && typeof data.dimension_scores === "object"
      ? data.dimension_scores
      : null;
  const scoreExplanation =
    data?.score_explanation && typeof data.score_explanation === "object"
      ? data.score_explanation
      : null;

  return {
    coreSkills,
    preferredSkills,
    secondarySkills,
    legacySkills,
    responsibilities,
    extra,
    domain,
    matchTier,
    secondaryResume,
    eligibilityReason,
    matchedRole,
    resumeMatchScore,
    selectionProbability,
    shortlistingChances,
    resumeMatchSummary,
    resumeOptimizationAttempts,
    dimensionScores,
    scoreExplanation,
  };
}

export function getSourceShortName(
  source: string | null,
  knownPortals?: Array<{ key: string; display_name: string }>,
): string {
  if (!source) return "Unknown Portal";
  const upper = source.toUpperCase();
  if (knownPortals && knownPortals.length > 0) {
    const match = knownPortals.find(
      (p) => upper.includes(p.key.toUpperCase()) || upper.includes(p.display_name.toUpperCase()),
    );
    if (match) return match.display_name;
  }
  return source;
}

export interface AutomationStatus {
  jobsScraped: number;
  jobsAutoApplied: number;
  isRunning: boolean;
}

export async function fetchAutomationStatus(): Promise<AutomationStatus> {
  const response = await api.get<AutomationStatus>(`${ENDPOINTS.AUTOMATION_STATUS}?t=${Date.now()}`);
  return response.data;
}

export async function startAutomation(): Promise<{ success: boolean; message: string }> {
  const response = await api.post<{ success: boolean; message: string }>(ENDPOINTS.AUTOMATION_START);
  return response.data;
}

export async function stopAutomation(): Promise<{ success: boolean; message: string }> {
  const response = await api.post<{ success: boolean; message: string }>(ENDPOINTS.AUTOMATION_STOP);
  return response.data;
}

export interface AiWorkerStatus {
  isRunning: boolean;
  isStopping: boolean;
  pid: number | null;
  startedAt: string | null;
  lastExitCode: number | null;
  lastError: string | null;
  totalWorkers: number;
  idleWorkers: number;
  processingWorkers: number;
}

export type AiWorkerActionResponse = AiWorkerStatus & {
  success: boolean;
  message: string;
};

function getApiErrorMessage(err: unknown, fallback: string): string {
  if (axios.isAxiosError(err)) {
    const data = err.response?.data as { message?: string; error?: string } | undefined;
    if (typeof data?.message === "string" && data.message.trim()) return data.message;
    if (typeof data?.error === "string" && data.error.trim()) return data.error;
  }
  return err instanceof Error && err.message ? err.message : fallback;
}

export async function fetchAiWorkerStatus(): Promise<AiWorkerStatus> {
  const response = await api.get<AiWorkerStatus>(`${ENDPOINTS.AI_WORKER_STATUS}?t=${Date.now()}`);
  return response.data;
}

export async function startAiWorker(): Promise<AiWorkerActionResponse> {
  const response = await api.post<AiWorkerActionResponse>(ENDPOINTS.AI_WORKER_START);
  return response.data;
}

export async function stopAiWorker(): Promise<AiWorkerActionResponse> {
  const response = await api.post<AiWorkerActionResponse>(ENDPOINTS.AI_WORKER_STOP);
  return response.data;
}

export interface EmbeddingWorkerStatus {
  isRunning: boolean;
  isStopping: boolean;
  pid: number | null;
  startedAt: string | null;
  lastExitCode: number | null;
  lastError: string | null;
  totalWorkers: number;
  idleWorkers: number;
  processingWorkers: number;
  maxWorkers: number;
}

export type EmbeddingWorkerActionResponse = EmbeddingWorkerStatus & {
  success: boolean;
  message: string;
  requiresRestart?: boolean;
};

export interface PendingEmbeddingJob {
  messageId: string;
  resumePath: string;
  filename: string;
  profileName: string | null;
  headline: string | null;
  jobId: string | null;
  queuedAt: string | null;
}

export interface EmbeddingIndexStatus {
  available: boolean;
  status: "indexing" | "error" | "idle" | "unavailable";
  totalIndexed: number;
  model: string | null;
  activeCount: number;
  activeFiles: string[];
  lastIndexedFile: string | null;
  lastIndexedAt: string | null;
  lastDurationMs: number | null;
  lastError: string | null;
  streamName?: string;
  pendingCount: number;
  dlqCount: number;
  pendingJobs: PendingEmbeddingJob[];
  worker?: EmbeddingWorkerStatus;
}

export async function fetchEmbeddingIndexStatus(): Promise<EmbeddingIndexStatus> {
  const response = await api.get<EmbeddingIndexStatus>(`${ENDPOINTS.EMBEDDING_INDEX_STATUS}?t=${Date.now()}`);
  return response.data;
}

export async function fetchEmbeddingWorkerStatus(): Promise<EmbeddingWorkerStatus> {
  const response = await api.get<EmbeddingWorkerStatus>(`${ENDPOINTS.EMBEDDING_WORKER_STATUS}?t=${Date.now()}`);
  return response.data;
}

export async function startEmbeddingWorker(maxWorkers?: number): Promise<EmbeddingWorkerActionResponse> {
  const response = await api.post<EmbeddingWorkerActionResponse>(
    ENDPOINTS.EMBEDDING_WORKER_START,
    maxWorkers !== undefined ? { maxWorkers } : {}
  );
  return response.data;
}

export async function stopEmbeddingWorker(): Promise<EmbeddingWorkerActionResponse> {
  const response = await api.post<EmbeddingWorkerActionResponse>(ENDPOINTS.EMBEDDING_WORKER_STOP);
  return response.data;
}

export async function updateEmbeddingWorkerConfig(maxWorkers: number): Promise<EmbeddingWorkerActionResponse> {
  const response = await api.put<EmbeddingWorkerActionResponse>(ENDPOINTS.EMBEDDING_WORKER_CONFIG, { maxWorkers });
  return response.data;
}

export async function removeEmbeddingQueueItem(
  messageId: string
): Promise<{ success: boolean; messageId: string; removed: boolean }> {
  const response = await api.delete<{ success: boolean; messageId: string; removed: boolean }>(
    ENDPOINTS.EMBEDDING_QUEUE_ITEM(messageId)
  );
  return response.data;
}

export async function clearEmbeddingQueue(): Promise<{ success: boolean; clearedCount: number }> {
  const response = await api.delete<{ success: boolean; clearedCount: number }>(
    ENDPOINTS.EMBEDDING_QUEUE_CLEAR
  );
  return response.data;
}

export interface PendingJob {
  messageId: string;
  dbId: string;
  role: string;
  companyName: string;
  sourceName: string;
  link?: string | null;
  portalLink?: string | null;
  status?: JobStatus;
  isAutoApply?: boolean;
  inProgress?: boolean;
}

export async function fetchPendingJobs(): Promise<PendingJob[]> {
  const response = await api.get<PendingJob[]>(ENDPOINTS.PENDING_JOBS);
  return response.data;
}

export async function removePendingJob(messageId: string, dbId: string): Promise<{ success: boolean; messageId: string }> {
  const response = await api.delete(`${ENDPOINTS.PENDING_JOBS}/${messageId}`, { data: { dbId } });
  return response.data;
}

export async function markPendingJobApplied(messageId: string, dbId: string): Promise<{ success: boolean; messageId: string }> {
  const response = await api.post(`${ENDPOINTS.PENDING_JOBS}/${messageId}/apply`, { dbId });
  return response.data;
}

export async function clearAllPendingJobs(): Promise<{ success: boolean }> {
  const response = await api.delete(ENDPOINTS.CLEAR_PENDING_JOBS);
  return response.data;
}

export async function undoPendingJob(dbId: string): Promise<{ success: boolean; messageId: string; dbId: string }> {
  const response = await api.post<{ success: boolean; messageId: string; dbId: string }>(ENDPOINTS.PENDING_JOBS_UNDO, { dbId });
  return response.data;
}



export async function fetchEligibleJobs(): Promise<Job[] | null> {
  const response = await api.get<Job[] | null>(ENDPOINTS.JOBS_ELIGIBLE);
  return response.data;
}

export async function fetchJobById(jobId: string): Promise<Job> {
  const response = await api.get<Job>(ENDPOINTS.JOB_DETAIL(jobId));
  return response.data;
}

export function useJobDetail(jobId: string | null, enabled = true) {
  return useQuery<Job, Error>({
    queryKey: ["jobDetail", jobId],
    queryFn: () => fetchJobById(jobId!),
    enabled: Boolean(jobId) && enabled,
    staleTime: 15_000,
    retry: 1,
  });
}

export async function updateJobStatus(jobId: string, status: JobStatus): Promise<UpdateJobStatusResponse> {
  const response = await api.patch<UpdateJobStatusResponse>(ENDPOINTS.JOB_STATUS(jobId), { status });
  return response.data;
}

export async function downloadResume(jobId: string): Promise<import("@/types").DownloadResumeResponse> {
  try {
    const response = await api.post<import("@/types").DownloadResumeResponse>(ENDPOINTS.JOB_RESUME_DOWNLOAD(jobId));
    return response.data;
  } catch (err: any) {
    const message =
      err?.response?.status === 404
        ? "Resume not available"
        : err?.response?.data?.error || "Resume not available";
    throw new Error(message);
  }
}

export interface AnalyticsFilter {
  dateRange: string;
  sourceName?: string;
  companyName?: string;
  status?: string;
  page?: number;
  limit?: number;
}

export interface AnalyticsData {
  summary: { totalJobs: number; pendingAiJobs: number; notEligibleJobs: number; eligibleJobs: number; appliedJobs: number; expiredJobs: number; autoAppliedJobs: number; manualAppliedJobs: number; };
  timeSeries: { date: string; totalJobs: number; eligibleJobs: number; appliedJobs: number; }[];
  actionableJobsBySource: { name: string; toApply: number; autoApplied: number; manualApplied: number }[];
  jobsBySource: { name: string; count: number }[];
  topCompanies: { name: string; count: number }[];
  statusBreakdown: { name: string; value: number }[];
  jobsList: Job[];
  pagination: { total: number; page: number; limit: number; };
}

export async function fetchAnalytics(filters: AnalyticsFilter): Promise<AnalyticsData> {
  const params = new URLSearchParams();
  if (filters.dateRange) params.append('dateRange', filters.dateRange);
  if (filters.sourceName) params.append('sourceName', filters.sourceName);
  if (filters.companyName) params.append('companyName', filters.companyName);
  if (filters.status) params.append('status', filters.status);
  if (filters.page) params.append('page', filters.page.toString());
  if (filters.limit) params.append('limit', filters.limit.toString());

  const response = await api.get<AnalyticsData>(`${ENDPOINTS.ANALYTICS}?${params.toString()}`);
  return response.data;
}

export async function fetchFilterOptions(sourceName?: string, companyName?: string): Promise<{ sources: string[], companies: string[] }> {
  const params = new URLSearchParams();
  if (sourceName) params.append('sourceName', sourceName);
  if (companyName) params.append('companyName', companyName);

  const response = await api.get<{ sources: string[], companies: string[] }>(`${ENDPOINTS.ANALYTICS_FILTERS}?${params.toString()}`);
  return response.data;
}

// React Query Hooks

export function useUpdateJobStatus() {
  const queryClient = useQueryClient();
  const [updatingJobIds, setUpdatingJobIds] = useState<Record<string, boolean>>({});

  const mutation = useMutation({
    mutationFn: ({ jobId, status }: { jobId: string; status: JobStatus }) =>
      updateJobStatus(jobId, status),
    onMutate: async ({ jobId, status }) => {
      setUpdatingJobIds((prev) => ({ ...prev, [jobId]: true }));
      await Promise.all([
        queryClient.cancelQueries({ queryKey: ["eligibleJobs"] }),
        queryClient.cancelQueries({ queryKey: ["analytics"] }),
        queryClient.cancelQueries({ queryKey: ["jobDetail", jobId] }),
      ]);

      const previousEligible = queryClient.getQueryData<Job[] | null>(["eligibleJobs"]);
      const previousAnalytics = queryClient.getQueriesData<AnalyticsData>({ queryKey: ["analytics"] });
      const previousDetail = queryClient.getQueryData<Job>(["jobDetail", jobId]);

      const patchJob = (job: Job): Job => {
        if (job.id !== jobId) return job;
        return {
          ...job,
          status,
          appliedDate: status === "applied" ? (job.appliedDate ?? new Date().toISOString()) : null,
          isAutoApply: status === "applied" ? job.isAutoApply : undefined,
        };
      };

      queryClient.setQueryData<Job[] | null>(["eligibleJobs"], (old) =>
        old ? old.map(patchJob) : old
      );

      queryClient.setQueriesData<AnalyticsData>({ queryKey: ["analytics"] }, (old) =>
        old
          ? {
              ...old,
              jobsList: old.jobsList.map(patchJob),
            }
          : old
      );

      if (previousDetail) {
        queryClient.setQueryData<Job>(["jobDetail", jobId], patchJob(previousDetail));
      }

      return { previousEligible, previousAnalytics, previousDetail };
    },
    onError: (_err, vars, context) => {
      if (context?.previousEligible !== undefined) {
        queryClient.setQueryData(["eligibleJobs"], context.previousEligible);
      }
      if (context?.previousAnalytics) {
        for (const [key, data] of context.previousAnalytics) {
          queryClient.setQueryData(key, data);
        }
      }
      if (context?.previousDetail !== undefined) {
        queryClient.setQueryData(["jobDetail", vars.jobId], context.previousDetail);
      }
    },
    onSuccess: (data) => {
      const applyServerPatch = (job: Job): Job => {
        if (job.id !== data.jobId) return job;
        return {
          ...job,
          status: data.status,
          appliedDate: data.appliedDate ?? null,
          isAutoApply: data.status === "applied" ? job.isAutoApply : undefined,
        };
      };

      queryClient.setQueryData<Job[] | null>(["eligibleJobs"], (old) =>
        old ? old.map(applyServerPatch) : old
      );

      queryClient.setQueriesData<AnalyticsData>({ queryKey: ["analytics"] }, (old) =>
        old
          ? {
              ...old,
              jobsList: old.jobsList.map(applyServerPatch),
            }
          : old
      );

      queryClient.setQueryData<Job>(["jobDetail", data.jobId], (old) =>
        old ? applyServerPatch(old) : old
      );
    },
    onSettled: (_data, _err, vars) => {
      setUpdatingJobIds((prev) => {
        if (!(vars.jobId in prev)) return prev;
        const next = { ...prev };
        delete next[vars.jobId];
        return next;
      });
      queryClient.invalidateQueries({ queryKey: ["analytics"] });
      queryClient.invalidateQueries({ queryKey: ["jobDetail", vars.jobId] });
      queryClient.invalidateQueries({ queryKey: ["pendingJobs"] });
    },
  });

  return {
    updateStatus: mutation.mutate,
    updateStatusAsync: mutation.mutateAsync,
    updatingJobId: mutation.variables?.jobId,
    updatingJobIds,
    targetStatus: mutation.variables?.status,
    isUpdatingStatus: mutation.isPending,
  };
}

export function useJobs() {
  const jobsQuery = useQuery<Job[] | null>({
    queryKey: ["eligibleJobs"],
    queryFn: fetchEligibleJobs,
    enabled: false,
  });

  const statusMutation = useUpdateJobStatus();

  return {
    jobs: jobsQuery.data,
    isFetching: jobsQuery.isFetching,
    error: jobsQuery.error,
    refetchJobs: jobsQuery.refetch,
    ...statusMutation,
  };
}

export function useAnalytics(filters: AnalyticsFilter) {
  return useQuery<AnalyticsData, Error>({
    queryKey: ["analytics", filters],
    queryFn: () => fetchAnalytics(filters),
    placeholderData: keepPreviousData,
  });
}

import React from "react";

type AutomationStreamPayload =
  | { event: "connected"; timestamp?: string }
  | { event: "automation_status"; status: AutomationStatus }
  | { event: "ai_worker_status"; status: AiWorkerStatus }
  | { event: "embedding_worker_status"; status: EmbeddingWorkerStatus };

interface AutomationStreamSubscriber {
  onEvent: (payload: AutomationStreamPayload) => void;
  onConnectionChange: (connected: boolean) => void;
}

const automationStreamSubscribers = new Set<AutomationStreamSubscriber>();
let automationEventSource: EventSource | null = null;
let automationReconnectTimer: ReturnType<typeof setTimeout> | null = null;
let automationStreamConnected = false;

function notifyAutomationStreamConnection(connected: boolean) {
  automationStreamConnected = connected;
  for (const sub of automationStreamSubscribers) {
    sub.onConnectionChange(connected);
  }
}

function connectAutomationStream() {
  if (automationEventSource || automationStreamSubscribers.size === 0) return;

  const source = new EventSource(getApiUrl(ENDPOINTS.AUTOMATION_STREAM));
  automationEventSource = source;

  source.onopen = () => {
    notifyAutomationStreamConnection(true);
  };

  source.onmessage = (evt) => {
    try {
      const payload = JSON.parse(evt.data) as AutomationStreamPayload;
      for (const sub of automationStreamSubscribers) {
        sub.onEvent(payload);
      }
    } catch {
      // Ignore non-JSON keepalive/comment frames.
    }
  };

  source.onerror = () => {
    source.close();
    if (automationEventSource === source) {
      automationEventSource = null;
    }
    notifyAutomationStreamConnection(false);
    if (automationStreamSubscribers.size > 0 && !automationReconnectTimer) {
      automationReconnectTimer = setTimeout(() => {
        automationReconnectTimer = null;
        connectAutomationStream();
      }, 3000);
    }
  };
}

function subscribeAutomationStream(subscriber: AutomationStreamSubscriber): () => void {
  automationStreamSubscribers.add(subscriber);
  connectAutomationStream();

  return () => {
    automationStreamSubscribers.delete(subscriber);
    if (automationStreamSubscribers.size === 0) {
      if (automationReconnectTimer) {
        clearTimeout(automationReconnectTimer);
        automationReconnectTimer = null;
      }
      automationEventSource?.close();
      automationEventSource = null;
      automationStreamConnected = false;
    }
  };
}

function isAutomationStreamConnected(): boolean {
  return automationStreamConnected;
}

export function useAutomationStatus() {
  const queryClient = useQueryClient();
  const wasRunning = React.useRef(false);
  const [sseConnected, setSseConnected] = useState(isAutomationStreamConnected);
  const [showStoppedUI, setShowStoppedUI] = useState(false);
  const [stoppedStats, setStoppedStats] = useState({ scraped: 0, applied: 0 });

  React.useEffect(() => {
    return subscribeAutomationStream({
      onConnectionChange: setSseConnected,
      onEvent: (payload) => {
        if (payload.event === "automation_status" && payload.status) {
          queryClient.setQueryData<AutomationStatus>(["automationStatus"], payload.status);
        }
      },
    });
  }, [queryClient]);

  const {
    data: fetchedStatus,
    isLoading,
    isError,
  } = useQuery({
    queryKey: ["automationStatus"],
    queryFn: fetchAutomationStatus,
    refetchInterval: (query) =>
      !sseConnected && !query.state.error && query.state.data?.isRunning ? 3000 : false,
    retry: 1,
    placeholderData: keepPreviousData,
  });

  const status = isError
    ? { jobsScraped: 0, jobsAutoApplied: 0, isRunning: false }
    : (fetchedStatus || { jobsScraped: 0, jobsAutoApplied: 0, isRunning: false });

  React.useEffect(() => {
    if (status.isRunning) {
      wasRunning.current = true;
      setShowStoppedUI(false);
    } else if (wasRunning.current && status && !status.isRunning) {
      wasRunning.current = false;
      setShowStoppedUI(true);
      setStoppedStats({ scraped: status.jobsScraped, applied: status.jobsAutoApplied });
      const timer = setTimeout(() => setShowStoppedUI(false), 120000); // 2 mins
      return () => clearTimeout(timer);
    }
  }, [status?.isRunning, status?.jobsScraped, status?.jobsAutoApplied]);

  const startAutomationMutation = useMutation({
    mutationFn: startAutomation,
    onMutate: () => {
      setShowStoppedUI(false);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["automationStatus"] });
      queryClient.invalidateQueries({ queryKey: ["aiWorkerStatus"] });
    },
  });

  const stopAutomationMutation = useMutation({
    mutationFn: stopAutomation,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["automationStatus"] });
      queryClient.invalidateQueries({ queryKey: ["aiWorkerStatus"] });
    },
  });

  return {
    status: status || { jobsScraped: 0, jobsAutoApplied: 0, isRunning: false },
    isLoading,
    showStoppedUI,
    stoppedStats,
    startAutomation: startAutomationMutation.mutate,
    isStarting: startAutomationMutation.isPending,
    stopAutomation: stopAutomationMutation.mutate,
    isStopping: stopAutomationMutation.isPending,
  };
}

const DEFAULT_AI_WORKER_STATUS: AiWorkerStatus = {
  isRunning: false,
  isStopping: false,
  pid: null,
  startedAt: null,
  lastExitCode: null,
  lastError: null,
  totalWorkers: 0,
  idleWorkers: 0,
  processingWorkers: 0,
};

export function useAiWorkerStatus(keepPolling = false) {
  const queryClient = useQueryClient();
  const wasRunning = React.useRef(false);
  const [sseConnected, setSseConnected] = useState(isAutomationStreamConnected);
  const [showStoppedUI, setShowStoppedUI] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  React.useEffect(() => {
    return subscribeAutomationStream({
      onConnectionChange: setSseConnected,
      onEvent: (payload) => {
        if (payload.event === "ai_worker_status" && payload.status) {
          queryClient.setQueryData<AiWorkerStatus>(["aiWorkerStatus"], payload.status);
        }
      },
    });
  }, [queryClient]);

  const {
    data: fetchedStatus,
    isLoading,
    isError,
  } = useQuery({
    queryKey: ["aiWorkerStatus"],
    queryFn: fetchAiWorkerStatus,
    refetchInterval: (query) => {
      if (sseConnected || query.state.error) return false;
      const data = query.state.data;
      if (data?.isRunning && data.totalWorkers === 0) return 1000;
      if (keepPolling || data?.isRunning || data?.isStopping) return 3000;
      return false;
    },
    refetchIntervalInBackground: !sseConnected,
    refetchOnWindowFocus: true,
    retry: 1,
    placeholderData: keepPreviousData,
  });

  const status = isError ? DEFAULT_AI_WORKER_STATUS : (fetchedStatus || DEFAULT_AI_WORKER_STATUS);

  React.useEffect(() => {
    if (status.isRunning) {
      wasRunning.current = true;
      return;
    }

    if (wasRunning.current && !status.isRunning && !status.isStopping) {
      wasRunning.current = false;
      if (!status.lastError) {
        const showTimer = setTimeout(() => setShowStoppedUI(true), 0);
        const hideTimer = setTimeout(() => setShowStoppedUI(false), 120000);
        return () => {
          clearTimeout(showTimer);
          clearTimeout(hideTimer);
        };
      }
    }
  }, [status.isRunning, status.isStopping, status.lastError]);

  const startAiWorkerMutation = useMutation({
    mutationFn: startAiWorker,
    onMutate: () => {
      setShowStoppedUI(false);
      setActionError(null);
    },
    onSuccess: (data) => {
      queryClient.setQueryData<AiWorkerStatus>(["aiWorkerStatus"], {
        isRunning: data.isRunning,
        isStopping: data.isStopping,
        pid: data.pid,
        startedAt: data.startedAt,
        lastExitCode: data.lastExitCode,
        lastError: data.lastError,
        totalWorkers: data.totalWorkers,
        idleWorkers: data.idleWorkers,
        processingWorkers: data.processingWorkers,
      });
    },
    onError: (err) => {
      setActionError(getApiErrorMessage(err, "Failed to start AI worker"));
    },
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: ["aiWorkerStatus"] });
    },
  });

  const stopAiWorkerMutation = useMutation({
    mutationFn: stopAiWorker,
    onMutate: () => {
      setActionError(null);
    },
    onError: (err) => {
      setActionError(getApiErrorMessage(err, "Failed to stop AI worker"));
    },
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: ["aiWorkerStatus"] });
    },
  });

  return {
    status,
    isLoading,
    isError,
    showStoppedUI:
      showStoppedUI && !status.isRunning && !status.isStopping && !actionError && !status.lastError,
    actionError: actionError || status.lastError,
    startAiWorker: startAiWorkerMutation.mutate,
    isStarting: startAiWorkerMutation.isPending,
    stopAiWorker: stopAiWorkerMutation.mutate,
    isStopping: stopAiWorkerMutation.isPending || status.isStopping,
  };
}

const DEFAULT_EMBEDDING_WORKER_STATUS: EmbeddingWorkerStatus = {
  isRunning: false,
  isStopping: false,
  pid: null,
  startedAt: null,
  lastExitCode: null,
  lastError: null,
  totalWorkers: 0,
  idleWorkers: 0,
  processingWorkers: 0,
  maxWorkers: 1,
};

const DEFAULT_EMBEDDING_INDEX_STATUS: EmbeddingIndexStatus = {
  available: false,
  status: "unavailable",
  totalIndexed: 0,
  model: null,
  activeCount: 0,
  activeFiles: [],
  lastIndexedFile: null,
  lastIndexedAt: null,
  lastDurationMs: null,
  lastError: null,
  pendingCount: 0,
  dlqCount: 0,
  pendingJobs: [],
};

export function useEmbeddingWorkerStatus(keepPolling = false) {
  const queryClient = useQueryClient();
  const [sseConnected, setSseConnected] = useState(isAutomationStreamConnected);
  const [actionError, setActionError] = useState<string | null>(null);
  const [configNotice, setConfigNotice] = useState<string | null>(null);

  React.useEffect(() => {
    return subscribeAutomationStream({
      onConnectionChange: setSseConnected,
      onEvent: (payload) => {
        if (payload.event === "embedding_worker_status" && payload.status) {
          queryClient.setQueryData<EmbeddingWorkerStatus>(["embeddingWorkerStatus"], payload.status);
        }
      },
    });
  }, [queryClient]);

  const {
    data: fetchedStatus,
    isLoading,
    isError,
  } = useQuery({
    queryKey: ["embeddingWorkerStatus"],
    queryFn: fetchEmbeddingWorkerStatus,
    refetchInterval: (query) => {
      if (sseConnected || query.state.error) return false;
      const data = query.state.data;
      if (data?.isRunning && data.totalWorkers === 0) return 1000;
      if (keepPolling || data?.isRunning || data?.isStopping) return 3000;
      return false;
    },
    refetchIntervalInBackground: !sseConnected,
    refetchOnWindowFocus: true,
    retry: 1,
    placeholderData: keepPreviousData,
  });

  const status = isError ? DEFAULT_EMBEDDING_WORKER_STATUS : (fetchedStatus || DEFAULT_EMBEDDING_WORKER_STATUS);

  const startMutation = useMutation({
    mutationFn: (maxWorkers?: number) => startEmbeddingWorker(maxWorkers),
    onMutate: () => {
      setActionError(null);
      setConfigNotice(null);
    },
    onSuccess: (data) => {
      queryClient.setQueryData<EmbeddingWorkerStatus>(["embeddingWorkerStatus"], {
        isRunning: data.isRunning,
        isStopping: data.isStopping,
        pid: data.pid,
        startedAt: data.startedAt,
        lastExitCode: data.lastExitCode,
        lastError: data.lastError,
        totalWorkers: data.totalWorkers,
        idleWorkers: data.idleWorkers,
        processingWorkers: data.processingWorkers,
        maxWorkers: data.maxWorkers,
      });
    },
    onError: (err) => {
      setActionError(getApiErrorMessage(err, "Failed to start embedding worker"));
    },
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: ["embeddingWorkerStatus"] });
      queryClient.invalidateQueries({ queryKey: ["embeddingIndexStatus"] });
    },
  });

  const stopMutation = useMutation({
    mutationFn: stopEmbeddingWorker,
    onMutate: () => {
      setActionError(null);
      setConfigNotice(null);
    },
    onError: (err) => {
      setActionError(getApiErrorMessage(err, "Failed to stop embedding worker"));
    },
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: ["embeddingWorkerStatus"] });
      queryClient.invalidateQueries({ queryKey: ["embeddingIndexStatus"] });
    },
  });

  const updateConfigMutation = useMutation({
    mutationFn: (maxWorkers: number) => updateEmbeddingWorkerConfig(maxWorkers),
    onMutate: () => {
      setActionError(null);
      setConfigNotice(null);
    },
    onSuccess: (data) => {
      queryClient.setQueryData<EmbeddingWorkerStatus>(["embeddingWorkerStatus"], {
        isRunning: data.isRunning,
        isStopping: data.isStopping,
        pid: data.pid,
        startedAt: data.startedAt,
        lastExitCode: data.lastExitCode,
        lastError: data.lastError,
        totalWorkers: data.totalWorkers,
        idleWorkers: data.idleWorkers,
        processingWorkers: data.processingWorkers,
        maxWorkers: data.maxWorkers,
      });
      setConfigNotice(data.message);
    },
    onError: (err) => {
      setActionError(getApiErrorMessage(err, "Failed to update max embedding workers"));
    },
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: ["embeddingWorkerStatus"] });
      queryClient.invalidateQueries({ queryKey: ["embeddingIndexStatus"] });
    },
  });

  return {
    status,
    isLoading,
    isError,
    actionError: actionError || status.lastError,
    configNotice,
    startEmbeddingWorker: startMutation.mutate,
    isStarting: startMutation.isPending,
    stopEmbeddingWorker: stopMutation.mutate,
    isStopping: stopMutation.isPending || status.isStopping,
    updateMaxWorkers: updateConfigMutation.mutate,
    isUpdatingConfig: updateConfigMutation.isPending,
  };
}

export function useEmbeddingIndexStatus(fastPoll = false) {
  const queryClient = useQueryClient();
  const { data, isLoading, isError } = useQuery({
    queryKey: ["embeddingIndexStatus"],
    queryFn: fetchEmbeddingIndexStatus,
    refetchInterval: (query) => {
      if (query.state.error) return 15000;
      const current = query.state.data;
      if (current?.status === "indexing" || (current?.pendingCount ?? 0) > 0 || fastPoll) return 2000;
      return 5000;
    },
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: true,
    retry: 1,
    placeholderData: keepPreviousData,
  });

  const removeItemMutation = useMutation({
    mutationFn: (messageId: string) => removeEmbeddingQueueItem(messageId),
    onSuccess: (_res, messageId) => {
      queryClient.setQueryData<EmbeddingIndexStatus>(["embeddingIndexStatus"], (prev) => {
        if (!prev) return prev;
        const nextJobs = prev.pendingJobs.filter((item) => item.messageId !== messageId);
        const removedFromList = nextJobs.length < prev.pendingJobs.length;
        return {
          ...prev,
          pendingJobs: nextJobs,
          pendingCount: removedFromList ? Math.max(0, prev.pendingCount - 1) : prev.pendingCount,
        };
      });
    },
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: ["embeddingIndexStatus"] });
    },
  });

  const clearQueueMutation = useMutation({
    mutationFn: clearEmbeddingQueue,
    onSuccess: () => {
      queryClient.setQueryData<EmbeddingIndexStatus>(["embeddingIndexStatus"], (prev) =>
        prev
          ? {
              ...prev,
              pendingCount: 0,
              pendingJobs: [],
            }
          : prev
      );
    },
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: ["embeddingIndexStatus"] });
    },
  });

  return {
    status: isError ? DEFAULT_EMBEDDING_INDEX_STATUS : (data || DEFAULT_EMBEDDING_INDEX_STATUS),
    isLoading,
    isError,
    removeQueueItemAsync: removeItemMutation.mutateAsync,
    isRemovingQueueItem: removeItemMutation.isPending,
    removingQueueMessageId: removeItemMutation.isPending ? removeItemMutation.variables : undefined,
    clearQueueAsync: clearQueueMutation.mutateAsync,
    isClearingQueue: clearQueueMutation.isPending,
  };
}

export function usePendingJobs() {
  const queryClient = useQueryClient();

  const { data: jobs, isLoading, isError, refetch } = useQuery<PendingJob[]>({
    queryKey: ["pendingJobs"],
    queryFn: fetchPendingJobs,
    refetchInterval: 3000,
    placeholderData: keepPreviousData,
  });

  const invalidateJobMetrics = () => {
    queryClient.invalidateQueries({ queryKey: ["pendingJobs"] });
    queryClient.invalidateQueries({ queryKey: ["analytics"] });
    queryClient.invalidateQueries({ queryKey: ["eligibleJobs"] });
  };

  const removeMutation = useMutation({
    mutationFn: ({ messageId, dbId }: { messageId: string; dbId: string }) => removePendingJob(messageId, dbId),
    onSettled: invalidateJobMetrics,
  });

  const applyMutation = useMutation({
    mutationFn: ({ messageId, dbId }: { messageId: string; dbId: string }) => markPendingJobApplied(messageId, dbId),
    onSettled: invalidateJobMetrics,
  });

  const undoMutation = useMutation({
    mutationFn: ({ dbId }: { dbId: string }) => undoPendingJob(dbId),
    onSettled: invalidateJobMetrics,
  });

  const clearAllMutation = useMutation({
    mutationFn: clearAllPendingJobs,
    onSuccess: () => {
      queryClient.setQueryData<PendingJob[]>(["pendingJobs"], []);
    },
    onSettled: invalidateJobMetrics,
  });

  return {
    jobs: jobs || [],
    isLoading,
    isError,
    refetch,
    removeJob: removeMutation.mutate,
    removeJobAsync: removeMutation.mutateAsync,
    isRemoving: removeMutation.isPending,
    removingId: removeMutation.variables?.messageId,
    applyJob: applyMutation.mutate,
    applyJobAsync: applyMutation.mutateAsync,
    isApplying: applyMutation.isPending,
    applyingId: applyMutation.variables?.messageId,
    undoJob: undoMutation.mutateAsync,
    isUndoing: undoMutation.isPending,
    undoingDbId: undoMutation.variables?.dbId,
    clearAll: clearAllMutation.mutate,
    clearAllAsync: clearAllMutation.mutateAsync,
    isClearingAll: clearAllMutation.isPending,
  };
}
