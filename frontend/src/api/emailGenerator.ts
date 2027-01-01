import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./queries";
import { ENDPOINTS } from "./constants";
import type { EmailGeneration } from "@/types";

export const EMAIL_GENERATIONS_QUERY_KEY = ["emailGenerations"] as const;

export interface GenerateEmailInput {
  rawInput?: string;
  clientRequestId?: string;
}

export async function fetchEmailGenerations(): Promise<EmailGeneration[]> {
  const res = await api.get<{ emails: EmailGeneration[] }>(ENDPOINTS.EMAIL_GENERATIONS);
  return res.data.emails || [];
}

export async function generateEmailRequest(
  payload: GenerateEmailInput
): Promise<EmailGeneration> {
  const res = await api.post<{ email: EmailGeneration }>(
    ENDPOINTS.EMAIL_GENERATIONS,
    payload
  );
  return res.data.email;
}

export async function retryEmailGenerationRequest(payload: {
  id: string;
  rawInput?: string;
}): Promise<EmailGeneration> {
  const res = await api.post<{ email: EmailGeneration }>(
    ENDPOINTS.EMAIL_GENERATION_RETRY(payload.id),
    { rawInput: payload.rawInput }
  );
  return res.data.email;
}

export async function deleteEmailGenerationRequest(id: string): Promise<void> {
  await api.delete(ENDPOINTS.EMAIL_GENERATION(id));
}

export async function deleteAllEmailGenerationsRequest(): Promise<{ deletedCount: number }> {
  const res = await api.delete<{ deletedCount: number }>(ENDPOINTS.EMAIL_GENERATIONS);
  return res.data;
}

function deriveOptimisticEmailTitle(rawInput?: string): string {
  const clean = (rawInput || "").trim().replace(/\s+/g, " ");
  if (!clean) return "General Outreach Email";
  return clean.length > 52 ? `${clean.slice(0, 49).trimEnd()}...` : clean;
}

function buildOptimisticEmail(
  payload: GenerateEmailInput,
  tempId: string
): EmailGeneration {
  const nowIso = new Date().toISOString();
  const cleanRaw = (payload.rawInput || "").trim();
  return {
    id: tempId,
    title: deriveOptimisticEmailTitle(cleanRaw),
    company: null,
    role: null,
    recruiterName: null,
    extraDetails: cleanRaw,
    jdText: "",
    hasJd: false,
    subject: "",
    body: "",
    suggestedResume: null,
    status: "generating",
    errorMessage: null,
    provider: null,
    model: null,
    clientRequestId: payload.clientRequestId ?? null,
    createdAt: nowIso,
    updatedAt: nowIso,
  };
}

function upsertEmail(
  list: EmailGeneration[] | undefined,
  incoming: EmailGeneration,
  tempId?: string
): EmailGeneration[] {
  const existing = list ? [...list] : [];
  const idx = existing.findIndex(
    (item) =>
      item.id === incoming.id ||
      (Boolean(tempId) && item.id === tempId) ||
      (Boolean(incoming.clientRequestId) && item.clientRequestId === incoming.clientRequestId)
  );
  if (idx < 0) {
    return [incoming, ...existing];
  }
  existing[idx] = incoming;
  return existing;
}

export function useEmailGenerations() {
  const queryClient = useQueryClient();

  const query = useQuery<EmailGeneration[], Error>({
    queryKey: EMAIL_GENERATIONS_QUERY_KEY,
    queryFn: async () => {
      const serverEmails = await fetchEmailGenerations();
      const cached =
        queryClient.getQueryData<EmailGeneration[]>(EMAIL_GENERATIONS_QUERY_KEY) || [];
      const pendingOnly = cached.filter(
        (item) =>
          item.id.startsWith("pending-") &&
          !serverEmails.some(
            (s) => Boolean(item.clientRequestId) && s.clientRequestId === item.clientRequestId
          )
      );
      return pendingOnly.length > 0 ? [...pendingOnly, ...serverEmails] : serverEmails;
    },
    refetchInterval: (q) =>
      (q.state.data || []).some((item) => item.status === "generating") ? 1500 : false,
    refetchIntervalInBackground: false,
  });

  const generateMutation = useMutation({
    mutationFn: generateEmailRequest,
    onMutate: (variables) => {
      void queryClient.cancelQueries({ queryKey: EMAIL_GENERATIONS_QUERY_KEY });
      const tempId = variables.clientRequestId
        ? `pending-${variables.clientRequestId}`
        : `pending-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
      const optimistic = buildOptimisticEmail(variables, tempId);
      queryClient.setQueryData<EmailGeneration[]>(EMAIL_GENERATIONS_QUERY_KEY, (old) =>
        upsertEmail(old, optimistic)
      );
      return { tempId };
    },
    onSuccess: (created, _variables, context) => {
      queryClient.setQueryData<EmailGeneration[]>(EMAIL_GENERATIONS_QUERY_KEY, (old) =>
        upsertEmail(old, created, context?.tempId)
      );
    },
    onError: (_err, variables, context) => {
      queryClient.setQueryData<EmailGeneration[]>(EMAIL_GENERATIONS_QUERY_KEY, (old) => {
        if (!old) return [];
        return old.filter(
          (item) =>
            item.id !== context?.tempId &&
            !(variables.clientRequestId && item.clientRequestId === variables.clientRequestId)
        );
      });
    },
  });

  const retryMutation = useMutation({
    mutationFn: retryEmailGenerationRequest,
    onSuccess: (updated) => {
      queryClient.setQueryData<EmailGeneration[]>(EMAIL_GENERATIONS_QUERY_KEY, (old) =>
        upsertEmail(old, updated)
      );
    },
  });

  const deleteMutation = useMutation({
    mutationFn: deleteEmailGenerationRequest,
    onSuccess: (_void, id) => {
      queryClient.setQueryData<EmailGeneration[]>(EMAIL_GENERATIONS_QUERY_KEY, (old) =>
        old ? old.filter((item) => item.id !== id) : []
      );
    },
  });

  const deleteAllMutation = useMutation({
    mutationFn: deleteAllEmailGenerationsRequest,
    onSuccess: () => {
      queryClient.setQueryData<EmailGeneration[]>(EMAIL_GENERATIONS_QUERY_KEY, []);
    },
  });

  return {
    emails: query.data || [],
    isLoading: query.isLoading,
    error: query.error,
    refetch: query.refetch,
    generateEmail: generateMutation.mutateAsync,
    isCreatingSession: generateMutation.isPending,
    generateError: generateMutation.error,
    resetGenerateError: generateMutation.reset,
    retryEmail: retryMutation.mutateAsync,
    isRetrying: retryMutation.isPending,
    retryingId: retryMutation.variables?.id,
    deleteEmail: deleteMutation.mutateAsync,
    isDeleting: deleteMutation.isPending,
    deletingId: deleteMutation.variables,
    deleteAllEmails: deleteAllMutation.mutateAsync,
    isDeletingAll: deleteAllMutation.isPending,
  };
}
