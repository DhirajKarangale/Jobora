import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./queries";
import { ENDPOINTS } from "./constants";
import type { EmailGeneration } from "@/types";

export const EMAIL_GENERATIONS_QUERY_KEY = ["emailGenerations"] as const;

export interface GenerateEmailInput {
  rawInput?: string;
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

export async function deleteEmailGenerationRequest(id: string): Promise<void> {
  await api.delete(ENDPOINTS.EMAIL_GENERATION(id));
}

export function useEmailGenerations() {
  const queryClient = useQueryClient();

  const query = useQuery<EmailGeneration[], Error>({
    queryKey: EMAIL_GENERATIONS_QUERY_KEY,
    queryFn: fetchEmailGenerations,
  });

  const generateMutation = useMutation({
    mutationFn: generateEmailRequest,
    onSuccess: (created) => {
      queryClient.setQueryData<EmailGeneration[]>(EMAIL_GENERATIONS_QUERY_KEY, (old) => [
        created,
        ...(old || []).filter((item) => item.id !== created.id),
      ]);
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

  return {
    emails: query.data || [],
    isLoading: query.isLoading,
    error: query.error,
    generateEmail: generateMutation.mutateAsync,
    isGenerating: generateMutation.isPending,
    generateError: generateMutation.error,
    resetGenerateError: generateMutation.reset,
    deleteEmail: deleteMutation.mutateAsync,
    isDeleting: deleteMutation.isPending,
    deletingId: deleteMutation.variables,
  };
}
