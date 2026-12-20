import axios from "axios";
import { useQuery, useMutation, useQueryClient, keepPreviousData } from "@tanstack/react-query";
import { useState } from "react";
import type { Job, ParsedJobData, ParsedDescriptionResult, ToggleAppliedResponse, ToggleExpiredResponse, DownloadResumeResponse, GapAnalysisData, ExperienceFitData } from "@/types";
import { BASE_URL, ENDPOINTS } from "./constants";

export const api = axios.create({
  baseURL: BASE_URL,
  headers: {
    "Content-Type": "application/json",
  },
});

export type { Job, ParsedJobData, ParsedDescriptionResult, ToggleAppliedResponse, ToggleExpiredResponse, DownloadResumeResponse };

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
  baselineMatchScore: number | null;
  baselineSelectionProbability: number | null;
  shortlistingChances: string | null;
  resumeMatchSummary: string | null;
  resumeOptimizationAttempts: number | null;
  dimensionScores: Record<string, number> | null;
  experienceFit: ExperienceFitData | null;
  matchedKeywords: string[];
  partialMatches: string[];
  missingKeywords: string[];
  missingMandatory: string[];
  criticalBlockers: string[];
  appliedCaps: string[];
  gapAnalysis: GapAnalysisData | null;
  rejectionReasons: string[];
  resumeImprovements: string[];
  unverifiedClaims: string[];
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
  const baselineMatchScore =
    typeof data?.baseline_match_score === "number" && Number.isFinite(data.baseline_match_score)
      ? data.baseline_match_score
      : null;
  const baselineSelectionProbability =
    typeof data?.baseline_selection_probability === "number" && Number.isFinite(data.baseline_selection_probability)
      ? data.baseline_selection_probability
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
  const experienceFit =
    data?.experience_fit && typeof data.experience_fit === "object"
      ? data.experience_fit
      : null;
  const matchedKeywords = cleanStringList(data?.matched_keywords);
  const partialMatches = cleanStringList(data?.partial_matches);
  const missingKeywords = cleanStringList(data?.missing_keywords);
  const missingMandatory = cleanStringList(data?.missing_mandatory);
  const criticalBlockers = cleanStringList(data?.critical_blockers);
  const appliedCaps = cleanStringList(data?.applied_caps);
  const gapAnalysis =
    data?.gap_analysis && typeof data.gap_analysis === "object"
      ? data.gap_analysis
      : null;
  const rejectionReasons = cleanStringList(data?.rejection_reasons);
  const resumeImprovements = cleanStringList(data?.resume_improvements);
  const unverifiedClaims = cleanStringList(data?.unverified_claims);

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
    baselineMatchScore,
    baselineSelectionProbability,
    shortlistingChances,
    resumeMatchSummary,
    resumeOptimizationAttempts,
    dimensionScores,
    experienceFit,
    matchedKeywords,
    partialMatches,
    missingKeywords,
    missingMandatory,
    criticalBlockers,
    appliedCaps,
    gapAnalysis,
    rejectionReasons,
    resumeImprovements,
    unverifiedClaims,
  };
}

export function getSourceShortName(source: string | null): string {
  if (!source) return "LinkedIn";
  const upper = source.toUpperCase();
  if (upper.includes("LINKEDIN")) return "LinkedIn";
  if (upper.includes("INDEED")) return "Indeed";
  if (upper.includes("GLASSDOOR")) return "Glassdoor";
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

export interface PendingJob {
  messageId: string;
  dbId: string;
  role: string;
  companyName: string;
  sourceName: string;
  link?: string;
  portalLink?: string;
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

export async function toggleJobApplied(jobId: string, isApplied: boolean): Promise<ToggleAppliedResponse> {
  const response = await api.post<ToggleAppliedResponse>(ENDPOINTS.JOBS_APPLY, { jobId, isApplied });
  return response.data;
}

export async function toggleJobExpired(jobId: string, isExpired: boolean): Promise<ToggleExpiredResponse> {
  const response = await api.post<ToggleExpiredResponse>(ENDPOINTS.JOBS_EXPIRED, { jobId, isExpired });
  return response.data;
}

export async function downloadResume(jobId: string): Promise<DownloadResumeResponse> {
  try {
    const response = await api.post<DownloadResumeResponse>(ENDPOINTS.JOB_RESUME_DOWNLOAD(jobId));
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
  summary: { totalJobs: number; pendingAiJobs: number; notEligibleJobs: number; eligibleJobs: number; appliedJobs: number; autoAppliedJobs: number; manualAppliedJobs: number; };
  timeSeries: { date: string; totalJobs: number; eligibleJobs: number; appliedJobs: number; }[];
  actionableJobsBySource: { name: string; toApply: number; autoApplied: number; manualApplied: number }[];
  jobsBySource: { name: string; count: number }[];
  topCompanies: { name: string; count: number }[];
  statusBreakdown: { name: string; value: number }[];
  jobsList: any[];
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

export function useJobs() {
  const queryClient = useQueryClient();

  const jobsQuery = useQuery<Job[] | null>({
    queryKey: ["eligibleJobs"],
    queryFn: fetchEligibleJobs,
    enabled: false,
  });

  const toggleAppliedMutation = useMutation({
    mutationFn: ({ jobId, targetState }: { jobId: string; targetState: boolean }) =>
      toggleJobApplied(jobId, targetState),
    onSuccess: (data) => {
      queryClient.setQueryData<Job[] | null>(["eligibleJobs"], (old) => {
        if (!old) return old;
        return old.map((j) => (j.id === data.jobId ? { ...j, isApplied: data.isApplied } : j));
      });
    },
  });

  const toggleExpiredMutation = useMutation({
    mutationFn: ({ jobId, targetState }: { jobId: string; targetState: boolean }) =>
      toggleJobExpired(jobId, targetState),
    onSuccess: (data) => {
      queryClient.setQueryData<Job[] | null>(["eligibleJobs"], (old) => {
        if (!old) return old;
        return old.map((j) => (j.id === data.jobId ? { ...j, isExpired: data.isExpired } : j));
      });
    },
  });

  return {
    jobs: jobsQuery.data,
    isFetching: jobsQuery.isFetching,
    error: jobsQuery.error,
    refetchJobs: jobsQuery.refetch,
    toggleApplied: toggleAppliedMutation.mutate,
    toggleVariables: toggleAppliedMutation.variables,
    isToggling: toggleAppliedMutation.isPending,
    toggleExpired: toggleExpiredMutation.mutate,
    toggleExpiredVariables: toggleExpiredMutation.variables,
    isTogglingExpired: toggleExpiredMutation.isPending,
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

export function useAutomationStatus() {
  const queryClient = useQueryClient();
  const wasRunning = React.useRef(false);
  const [showStoppedUI, setShowStoppedUI] = useState(false);
  const [stoppedStats, setStoppedStats] = useState({ scraped: 0, applied: 0 });

  const {
    data: fetchedStatus,
    isLoading,
    isError,
  } = useQuery({
    queryKey: ["automationStatus"],
    queryFn: fetchAutomationStatus,
    refetchInterval: (query) => (!query.state.error && query.state.data?.isRunning ? 3000 : false),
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
    },
  });

  const stopAutomationMutation = useMutation({
    mutationFn: stopAutomation,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["automationStatus"] });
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

export function usePendingJobs() {
  const queryClient = useQueryClient();

  const { data: jobs, isLoading, isError, refetch } = useQuery<PendingJob[]>({
    queryKey: ["pendingJobs"],
    queryFn: fetchPendingJobs,
    refetchInterval: 3000,
    placeholderData: keepPreviousData,
  });

  const removeMutation = useMutation({
    mutationFn: ({ messageId, dbId }: { messageId: string; dbId: string }) => removePendingJob(messageId, dbId),
  });

  const applyMutation = useMutation({
    mutationFn: ({ messageId, dbId }: { messageId: string; dbId: string }) => markPendingJobApplied(messageId, dbId),
  });

  const undoMutation = useMutation({
    mutationFn: ({ dbId }: { dbId: string }) => undoPendingJob(dbId),
  });

  const clearAllMutation = useMutation({
    mutationFn: clearAllPendingJobs,
    onSuccess: () => {
      queryClient.setQueryData<PendingJob[]>(["pendingJobs"], []);
    },
  });

  return {
    jobs: jobs || [],
    isLoading,
    isError,
    refetch,
    removeJob: removeMutation.mutate,
    isRemoving: removeMutation.isPending,
    removingId: removeMutation.variables?.messageId,
    applyJob: applyMutation.mutate,
    isApplying: applyMutation.isPending,
    applyingId: applyMutation.variables?.messageId,
    undoJob: undoMutation.mutateAsync,
    isUndoing: undoMutation.isPending,
    undoingDbId: undoMutation.variables?.dbId,
    clearAll: clearAllMutation.mutate,
    isClearingAll: clearAllMutation.isPending,
  };
}
