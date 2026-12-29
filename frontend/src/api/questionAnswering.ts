import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./queries";
import { ENDPOINTS } from "./constants";
import type { QAMessage, QASession, QASessionDetail } from "@/types";

export const QA_SESSIONS_QUERY_KEY = ["qaSessions"] as const;
export const qaSessionDetailQueryKey = (sessionId: string | null) =>
  ["qaSessionDetail", sessionId] as const;

export async function fetchQASessions(): Promise<QASession[]> {
  const res = await api.get<{ sessions: QASession[] }>(ENDPOINTS.QA_SESSIONS);
  return res.data.sessions || [];
}

export async function fetchQASessionDetail(sessionId: string): Promise<QASessionDetail> {
  const res = await api.get<{ session: QASessionDetail }>(ENDPOINTS.QA_SESSION(sessionId));
  return res.data.session;
}

export async function createQASessionRequest(payload: {
  title?: string;
  company?: string;
  role?: string;
  question?: string;
  jdText?: string;
  processJd?: boolean;
}): Promise<QASessionDetail> {
  const res = await api.post<{ session: QASessionDetail }>(ENDPOINTS.QA_SESSIONS, payload);
  return res.data.session;
}

export async function submitSessionJDRequest(payload: {
  sessionId: string;
  jdText: string;
  company?: string | null;
  role?: string | null;
}): Promise<QASession> {
  const { sessionId, ...body } = payload;
  const res = await api.post<{ session: QASession }>(ENDPOINTS.QA_SUBMIT_JD(sessionId), body);
  return res.data.session;
}

export async function updateQASessionRequest(payload: {
  sessionId: string;
  title?: string;
  company?: string | null;
  role?: string | null;
  jdText?: string;
}): Promise<QASession> {
  const { sessionId, ...body } = payload;
  const res = await api.patch<{ session: QASession }>(ENDPOINTS.QA_SESSION(sessionId), body);
  return res.data.session;
}

export async function deleteQASessionRequest(sessionId: string): Promise<void> {
  await api.delete(ENDPOINTS.QA_SESSION(sessionId));
}

export async function deleteAllQASessionsRequest(): Promise<{ deletedCount: number }> {
  const res = await api.delete<{ deletedCount: number }>(ENDPOINTS.QA_SESSIONS);
  return res.data;
}

export async function askQuestionRequest(payload: {
  sessionId: string;
  question: string;
}): Promise<{ session: QASession; message: QAMessage }> {
  const res = await api.post<{ session: QASession; message: QAMessage }>(
    ENDPOINTS.QA_ASK(payload.sessionId),
    {
      question: payload.question,
    }
  );
  return res.data;
}

export async function deleteQAMessageRequest(payload: {
  sessionId: string;
  messageId: string;
}): Promise<void> {
  await api.delete(ENDPOINTS.QA_DELETE_MESSAGE(payload.sessionId, payload.messageId));
}

export async function clearQAMessagesRequest(sessionId: string): Promise<QASession> {
  const res = await api.delete<{ session: QASession }>(
    ENDPOINTS.QA_CLEAR_MESSAGES(sessionId)
  );
  return res.data.session;
}

function upsertSession(list: QASession[] | undefined, incoming: QASession): QASession[] {
  const rest = (list || []).filter((s) => s.id !== incoming.id);
  return [incoming, ...rest];
}

export function useQASessions() {
  const queryClient = useQueryClient();

  const query = useQuery<QASession[], Error>({
    queryKey: QA_SESSIONS_QUERY_KEY,
    queryFn: fetchQASessions,
  });

  const createMutation = useMutation({
    mutationFn: createQASessionRequest,
    onSuccess: (created) => {
      const summary: QASession = {
        id: created.id,
        title: created.title,
        company: created.company,
        role: created.role,
        jdText: created.jdText,
        processedJd: created.processedJd ?? null,
        hasJd: created.hasJd,
        messageCount: created.messageCount,
        lastQuestion: created.lastQuestion,
        createdAt: created.createdAt,
        updatedAt: created.updatedAt,
      };
      queryClient.setQueryData<QASession[]>(QA_SESSIONS_QUERY_KEY, (old) =>
        upsertSession(old, summary)
      );
      queryClient.setQueryData<QASessionDetail>(qaSessionDetailQueryKey(created.id), created);
    },
  });

  const submitJdMutation = useMutation({
    mutationFn: submitSessionJDRequest,
    onSuccess: (updated) => {
      queryClient.setQueryData<QASession[]>(QA_SESSIONS_QUERY_KEY, (old) =>
        upsertSession(old, updated)
      );
      queryClient.setQueryData<QASessionDetail | undefined>(
        qaSessionDetailQueryKey(updated.id),
        (old) => (old ? { ...old, ...updated } : undefined)
      );
    },
  });

  const updateMutation = useMutation({
    mutationFn: updateQASessionRequest,
    onSuccess: (updated) => {
      queryClient.setQueryData<QASession[]>(QA_SESSIONS_QUERY_KEY, (old) =>
        upsertSession(old, updated)
      );
      queryClient.setQueryData<QASessionDetail | undefined>(
        qaSessionDetailQueryKey(updated.id),
        (old) => (old ? { ...old, ...updated } : undefined)
      );
    },
  });

  const deleteMutation = useMutation({
    mutationFn: deleteQASessionRequest,
    onSuccess: (_void, sessionId) => {
      queryClient.setQueryData<QASession[]>(QA_SESSIONS_QUERY_KEY, (old) =>
        old ? old.filter((s) => s.id !== sessionId) : []
      );
      queryClient.removeQueries({ queryKey: qaSessionDetailQueryKey(sessionId) });
    },
  });

  const deleteAllMutation = useMutation({
    mutationFn: deleteAllQASessionsRequest,
    onSuccess: () => {
      queryClient.setQueryData<QASession[]>(QA_SESSIONS_QUERY_KEY, []);
      queryClient.removeQueries({ queryKey: ["qaSessionDetail"] });
    },
  });

  return {
    sessions: query.data || [],
    isLoading: query.isLoading,
    error: query.error,
    refetch: query.refetch,
    createSession: createMutation.mutateAsync,
    isCreating: createMutation.isPending,
    submitSessionJD: submitJdMutation.mutateAsync,
    isSubmittingJD: submitJdMutation.isPending,
    updateSession: updateMutation.mutateAsync,
    isUpdating: updateMutation.isPending,
    deleteSession: deleteMutation.mutateAsync,
    isDeleting: deleteMutation.isPending,
    deletingSessionId: deleteMutation.variables,
    deleteAllSessions: deleteAllMutation.mutateAsync,
    isDeletingAll: deleteAllMutation.isPending,
  };
}

export function useQASessionDetail(sessionId: string | null) {
  const queryClient = useQueryClient();

  const query = useQuery<QASessionDetail, Error>({
    queryKey: qaSessionDetailQueryKey(sessionId),
    queryFn: () => fetchQASessionDetail(sessionId!),
    enabled: Boolean(sessionId),
  });

  const askMutation = useMutation({
    mutationFn: askQuestionRequest,
    onSuccess: ({ session, message }) => {
      queryClient.setQueryData<QASession[]>(QA_SESSIONS_QUERY_KEY, (old) =>
        upsertSession(old, session)
      );
      const existingDetail = queryClient.getQueryData<QASessionDetail>(
        qaSessionDetailQueryKey(session.id)
      );
      if (existingDetail) {
        queryClient.setQueryData<QASessionDetail>(
          qaSessionDetailQueryKey(session.id),
          {
            ...existingDetail,
            ...session,
            messages: existingDetail.messages.some((m) => m.id === message.id)
              ? existingDetail.messages
              : [...existingDetail.messages, message],
          }
        );
      } else if (session.messageCount <= 1) {
        queryClient.setQueryData<QASessionDetail>(
          qaSessionDetailQueryKey(session.id),
          { ...session, messages: [message] }
        );
      } else {
        queryClient.invalidateQueries({
          queryKey: qaSessionDetailQueryKey(session.id),
        });
      }
    },
  });

  const deleteMessageMutation = useMutation({
    mutationFn: deleteQAMessageRequest,
    onSuccess: (_void, { sessionId: sid, messageId }) => {
      queryClient.setQueryData<QASessionDetail | undefined>(
        qaSessionDetailQueryKey(sid),
        (old) =>
          old
            ? {
                ...old,
                messageCount: Math.max(0, old.messageCount - 1),
                messages: old.messages.filter((m) => m.id !== messageId),
              }
            : undefined
      );
      queryClient.invalidateQueries({ queryKey: QA_SESSIONS_QUERY_KEY });
    },
  });

  const clearMessagesMutation = useMutation({
    mutationFn: clearQAMessagesRequest,
    onSuccess: (updatedSession) => {
      queryClient.setQueryData<QASession[]>(QA_SESSIONS_QUERY_KEY, (old) =>
        upsertSession(old, updatedSession)
      );
      queryClient.setQueryData<QASessionDetail | undefined>(
        qaSessionDetailQueryKey(updatedSession.id),
        (old) =>
          old
            ? {
                ...old,
                ...updatedSession,
                messages: [],
              }
            : { ...updatedSession, messages: [] }
      );
    },
  });

  return {
    session: query.data ?? null,
    isLoading: query.isLoading,
    error: query.error,
    refetch: query.refetch,
    askQuestion: askMutation.mutateAsync,
    isAsking: askMutation.isPending,
    askError: askMutation.error,
    resetAskError: askMutation.reset,
    deleteMessage: deleteMessageMutation.mutateAsync,
    isDeletingMessage: deleteMessageMutation.isPending,
    deletingMessageId: deleteMessageMutation.variables?.messageId,
    clearMessages: clearMessagesMutation.mutateAsync,
    isClearingMessages: clearMessagesMutation.isPending,
  };
}
