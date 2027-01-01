import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./queries";
import { ENDPOINTS, getApiUrl } from "./constants";
import type { DownloadResumeResponse, JobStatus, ResumeCreationWorkflow } from "@/types";

export const RESUME_WORKFLOWS_QUERY_KEY = ["resumeCreationWorkflows"] as const;

export async function fetchResumeWorkflows(): Promise<ResumeCreationWorkflow[]> {
  const response = await api.get<{ workflows: ResumeCreationWorkflow[] }>(
    ENDPOINTS.RESUME_CREATION_WORKFLOWS
  );
  return response.data.workflows || [];
}

export interface CreateResumeWorkflowInput {
  jdText: string;
  company?: string;
  role?: string;
  jobUrl?: string;
  externalJobId?: string;
  clientRequestId?: string;
  skipValidation?: boolean;
}

export async function createResumeWorkflowRequest(
  payload: CreateResumeWorkflowInput
): Promise<ResumeCreationWorkflow> {
  const response = await api.post<{ workflow: ResumeCreationWorkflow }>(
    ENDPOINTS.RESUME_CREATION_WORKFLOWS,
    payload
  );
  return response.data.workflow;
}

export async function submitResumeDecisionRequest(payload: {
  workflowId: string;
  decision: "proceed" | "cancel";
  profileName?: string;
  jobUrl?: string;
  externalJobId?: string;
}): Promise<ResumeCreationWorkflow> {
  const response = await api.post<{ workflow: ResumeCreationWorkflow }>(
    ENDPOINTS.RESUME_CREATION_DECISION(payload.workflowId),
    {
      decision: payload.decision,
      profileName: payload.profileName,
      jobUrl: payload.jobUrl,
      externalJobId: payload.externalJobId,
    }
  );
  return response.data.workflow;
}

export type WorkflowFilterCategory = "all" | "ongoing" | "approval" | "completed" | "stopped";

export async function deleteResumeWorkflowRequest(workflowId: string): Promise<void> {
  await api.delete(ENDPOINTS.RESUME_CREATION_WORKFLOW(workflowId));
}

export async function deleteWorkflowsByCategoryRequest(
  category: WorkflowFilterCategory
): Promise<{ deletedIds: string[]; deletedCount: number }> {
  const response = await api.delete<{ deletedIds: string[]; deletedCount: number }>(
    ENDPOINTS.RESUME_CREATION_WORKFLOWS,
    { params: { category } }
  );
  return response.data;
}

export async function updateWorkflowJobStatusRequest(payload: {
  workflowId: string;
  status: JobStatus;
  jobUrl?: string;
  externalJobId?: string;
}): Promise<ResumeCreationWorkflow> {
  const response = await api.patch<{ workflow: ResumeCreationWorkflow }>(
    ENDPOINTS.RESUME_CREATION_JOB_STATUS(payload.workflowId),
    {
      status: payload.status,
      jobUrl: payload.jobUrl,
      externalJobId: payload.externalJobId,
    }
  );
  return response.data.workflow;
}

export function getWorkflowResumeDownloadUrl(workflowId: string, inline = false): string {
  const base = getApiUrl(ENDPOINTS.RESUME_CREATION_DOWNLOAD(workflowId));
  return inline ? `${base}?inline=1` : base;
}

export async function downloadWorkflowResume(workflowId: string): Promise<DownloadResumeResponse> {
  try {
    const response = await api.post<DownloadResumeResponse>(
      ENDPOINTS.RESUME_CREATION_DOWNLOAD(workflowId)
    );
    return response.data;
  } catch (err: unknown) {
    const axiosErr = err as { response?: { status?: number; data?: { error?: string } } };
    const message =
      axiosErr?.response?.status === 404
        ? "Resume not available"
        : axiosErr?.response?.data?.error || "Resume not available";
    throw new Error(message);
  }
}

function deriveOptimisticWorkflowTitle(input: CreateResumeWorkflowInput): string {
  const cleanCompany = input.company?.trim();
  const cleanRole = input.role?.trim();
  if (cleanRole && cleanCompany) return `${cleanRole} — ${cleanCompany}`;
  if (cleanRole) return cleanRole;
  if (cleanCompany) return `Role at ${cleanCompany}`;
  return "Analyzing Job Description...";
}

function buildOptimisticWorkflow(
  input: CreateResumeWorkflowInput,
  tempId: string
): ResumeCreationWorkflow {
  const nowIso = new Date().toISOString();
  return {
    id: tempId,
    title: deriveOptimisticWorkflowTitle(input),
    company: input.company?.trim() || null,
    role: input.role?.trim() || null,
    jdText: input.jdText.trim(),
    status: "queued",
    currentStage: "queued",
    currentAgent: "coordinator",
    currentActivity: "Creating session...",
    progressPercent: 2,
    progressEvents: [
      {
        timestamp: nowIso,
        stage: "queued",
        agent: "coordinator",
        message: "Creating workflow session...",
        kind: "stage",
      },
    ],
    isEligible: null,
    eligibilityReasoning: null,
    matchTier: null,
    roleCategory: null,
    selectedProfile: null,
    secondaryProfile: null,
    selectionReasoning: null,
    suitableResumeFound: null,
    requiresApproval: false,
    approvalReason: null,
    userApproved: null,
    resumePath: null,
    matchedRole: null,
    baselineMatchScore: null,
    baselineSelectionProbability: null,
    finalMatchScore: null,
    finalSelectionProbability: null,
    shortlistingChances: null,
    optimizationAttempts: 0,
    bestAttempt: 0,
    pageCount: 0,
    attemptHistory: [],
    evaluationSummary: null,
    matchedKeywords: [],
    missingKeywords: [],
    gapAnalysis: null,
    jobStatus: null,
    jobUrl: input.jobUrl?.trim() || null,
    externalJobId: input.externalJobId?.trim() || null,
    jobRecordId: null,
    clientRequestId: input.clientRequestId ?? null,
    errorMessage: null,
    createdAt: nowIso,
    startedAt: null,
    pausedAt: null,
    resumedAt: null,
    completedAt: null,
    activeProcessingMs: 0,
    queueTimeMs: 0,
    approvalWaitMs: 0,
    totalDurationMs: 0,
    updatedAt: nowIso,
  };
}

function upsertWorkflow(
  list: ResumeCreationWorkflow[] | undefined,
  incoming: ResumeCreationWorkflow,
  tempId?: string
): ResumeCreationWorkflow[] {
  const current = list ? [...list] : [];
  const idx = current.findIndex(
    (w) =>
      w.id === incoming.id ||
      (Boolean(tempId) && w.id === tempId) ||
      (Boolean(incoming.clientRequestId) && w.clientRequestId === incoming.clientRequestId)
  );
  if (idx >= 0) {
    current[idx] = incoming;
    return current;
  }
  return [incoming, ...current];
}

export function useResumeCreationWorkflows() {
  const queryClient = useQueryClient();
  const [sseConnected, setSseConnected] = useState(false);

  const query = useQuery<ResumeCreationWorkflow[], Error>({
    queryKey: RESUME_WORKFLOWS_QUERY_KEY,
    queryFn: async () => {
      const serverWorkflows = await fetchResumeWorkflows();
      const cached =
        queryClient.getQueryData<ResumeCreationWorkflow[]>(RESUME_WORKFLOWS_QUERY_KEY) || [];
      const pendingOnly = cached.filter(
        (item) =>
          item.id.startsWith("pending-") &&
          !serverWorkflows.some(
            (s) => Boolean(item.clientRequestId) && s.clientRequestId === item.clientRequestId
          )
      );
      return pendingOnly.length > 0 ? [...pendingOnly, ...serverWorkflows] : serverWorkflows;
    },
    refetchInterval: (q) => {
      if (sseConnected) return false;
      const hasOngoing = (q.state.data || []).some(
        (w) => w.status === "queued" || w.status === "running"
      );
      return hasOngoing ? 2500 : false;
    },
  });

  useEffect(() => {
    const streamUrl = getApiUrl(ENDPOINTS.RESUME_CREATION_STREAM);
    let source: EventSource | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let disposed = false;

    const connect = () => {
      if (disposed) return;
      source = new EventSource(streamUrl);

      source.onopen = () => {
        if (!disposed) {
          setSseConnected(true);
        }
      };

      source.onmessage = (evt) => {
        try {
          const payload = JSON.parse(evt.data) as {
            event?: string;
            workflow?: ResumeCreationWorkflow;
            workflowId?: string;
            deletedIds?: string[];
          };

          if (
            (payload.event === "workflow_created" ||
              payload.event === "workflow_progress" ||
              payload.event === "workflow_updated") &&
            payload.workflow
          ) {
            const wf = payload.workflow;
            queryClient.setQueryData<ResumeCreationWorkflow[]>(
              RESUME_WORKFLOWS_QUERY_KEY,
              (old) => upsertWorkflow(old, wf)
            );
          } else if (payload.event === "workflow_deleted" && payload.workflowId) {
            const deletedId = payload.workflowId;
            queryClient.setQueryData<ResumeCreationWorkflow[]>(
              RESUME_WORKFLOWS_QUERY_KEY,
              (old) => (old ? old.filter((w) => w.id !== deletedId) : [])
            );
          } else if (
            payload.event === "workflows_deleted_bulk" &&
            Array.isArray(payload.deletedIds)
          ) {
            const deletedSet = new Set(payload.deletedIds);
            queryClient.setQueryData<ResumeCreationWorkflow[]>(
              RESUME_WORKFLOWS_QUERY_KEY,
              (old) => (old ? old.filter((w) => !deletedSet.has(w.id)) : [])
            );
          }
        } catch {
          // Ignore non-JSON heartbeat/comment payloads.
        }
      };

      source.onerror = () => {
        setSseConnected(false);
        source?.close();
        source = null;
        if (!disposed) {
          reconnectTimer = setTimeout(connect, 3000);
        }
      };
    };

    connect();

    return () => {
      disposed = true;
      setSseConnected(false);
      if (reconnectTimer) clearTimeout(reconnectTimer);
      source?.close();
    };
  }, [queryClient]);

  const createMutation = useMutation({
    mutationFn: createResumeWorkflowRequest,
    onMutate: (variables) => {
      void queryClient.cancelQueries({ queryKey: RESUME_WORKFLOWS_QUERY_KEY });
      const tempId = variables.clientRequestId
        ? `pending-${variables.clientRequestId}`
        : `pending-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
      const optimistic = buildOptimisticWorkflow(variables, tempId);
      queryClient.setQueryData<ResumeCreationWorkflow[]>(
        RESUME_WORKFLOWS_QUERY_KEY,
        (old) => upsertWorkflow(old, optimistic)
      );
      return { tempId };
    },
    onSuccess: (created, _variables, context) => {
      queryClient.setQueryData<ResumeCreationWorkflow[]>(
        RESUME_WORKFLOWS_QUERY_KEY,
        (old) => upsertWorkflow(old, created, context?.tempId)
      );
    },
    onError: (_err, variables, context) => {
      queryClient.setQueryData<ResumeCreationWorkflow[]>(
        RESUME_WORKFLOWS_QUERY_KEY,
        (old) => {
          if (!old) return [];
          return old.filter(
            (w) =>
              w.id !== context?.tempId &&
              !(variables.clientRequestId && w.clientRequestId === variables.clientRequestId)
          );
        }
      );
    },
  });

  const decisionMutation = useMutation({
    mutationFn: submitResumeDecisionRequest,
    onSuccess: (updated) => {
      queryClient.setQueryData<ResumeCreationWorkflow[]>(
        RESUME_WORKFLOWS_QUERY_KEY,
        (old) => upsertWorkflow(old, updated)
      );
    },
  });

  const deleteMutation = useMutation({
    mutationFn: deleteResumeWorkflowRequest,
    onSuccess: (_void, workflowId) => {
      queryClient.setQueryData<ResumeCreationWorkflow[]>(
        RESUME_WORKFLOWS_QUERY_KEY,
        (old) => (old ? old.filter((w) => w.id !== workflowId) : [])
      );
    },
  });

  const deleteCategoryMutation = useMutation({
    mutationFn: deleteWorkflowsByCategoryRequest,
    onSuccess: (res) => {
      const deletedSet = new Set(res.deletedIds || []);
      if (deletedSet.size === 0) return;
      queryClient.setQueryData<ResumeCreationWorkflow[]>(
        RESUME_WORKFLOWS_QUERY_KEY,
        (old) => (old ? old.filter((w) => !deletedSet.has(w.id)) : [])
      );
    },
  });

  const jobStatusMutation = useMutation({
    mutationFn: updateWorkflowJobStatusRequest,
    onSuccess: (updated) => {
      queryClient.setQueryData<ResumeCreationWorkflow[]>(
        RESUME_WORKFLOWS_QUERY_KEY,
        (old) => upsertWorkflow(old, updated)
      );
      queryClient.invalidateQueries({ queryKey: ["eligibleJobs"] });
      queryClient.invalidateQueries({ queryKey: ["analytics"] });
    },
  });

  return {
    workflows: query.data || [],
    isLoading: query.isLoading,
    error: query.error,
    refetch: query.refetch,
    sseConnected,
    createWorkflow: createMutation.mutateAsync,
    isCreating: createMutation.isPending,
    submitDecision: decisionMutation.mutateAsync,
    isDeciding: decisionMutation.isPending,
    decidingWorkflowId: decisionMutation.variables?.workflowId,
    decidingDecision: decisionMutation.variables?.decision,
    deleteWorkflow: deleteMutation.mutateAsync,
    isDeleting: deleteMutation.isPending,
    deletingWorkflowId: deleteMutation.variables,
    deleteWorkflowsByCategory: deleteCategoryMutation.mutateAsync,
    isDeletingCategory: deleteCategoryMutation.isPending,
    updateJobStatus: jobStatusMutation.mutateAsync,
    isUpdatingJobStatus: jobStatusMutation.isPending,
    updatingJobStatusWorkflowId: jobStatusMutation.variables?.workflowId,
  };
}
