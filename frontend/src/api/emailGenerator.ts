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

function upsertEmail(
  list: EmailGeneration[] | undefined,
  incoming: EmailGeneration
): EmailGeneration[] {
  const existing = list || [];
  const exists = existing.some((item) => item.id === incoming.id);
  if (!exists) {
    return [incoming, ...existing];
  }
  return existing.map((item) => (item.id === incoming.id ? incoming : item));
}

export function useEmailGenerations() {
  const queryClient = useQueryClient();

  const query = useQuery<EmailGeneration[], Error>({
    queryKey: EMAIL_GENERATIONS_QUERY_KEY,
    queryFn: fetchEmailGenerations,
    refetchInterval: (q) =>
      (q.state.data || []).some((item) => item.status === "generating") ? 1500 : false,
    refetchIntervalInBackground: false,
  });

  const generateMutation = useMutation({
    mutationFn: generateEmailRequest,
    onSuccess: (created) => {
      queryClient.setQueryData<EmailGeneration[]>(EMAIL_GENERATIONS_QUERY_KEY, (old) =>
        upsertEmail(old, created)
      );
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
