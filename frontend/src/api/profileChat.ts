import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./queries";
import { ENDPOINTS } from "./constants";

export type ProfileChatMessageRole = "user" | "assistant";

export type ProfileChatProposalStatus =
  | "answered"
  | "pending_confirmation"
  | "applied"
  | "cancelled"
  | "failed";

export interface ProfileChatChangeItem {
  file: string;
  location: string;
  action: string;
  before: unknown;
  after: unknown;
  reason: string;
  sensitivity: "normal" | "sensitive" | "destructive";
  auto_synced?: boolean;
}

export interface ProfileChatImpactedRef {
  location: string;
  file?: string | null;
  snippet: string;
  note: string;
  severity: "info" | "warning";
}

export interface ProfileChatVerification {
  ok: boolean;
  readback_verified: boolean;
  readback_checks: number;
  readback_failures: string[];
  validation_ok: boolean;
  validation_errors: string[];
  new_validation_errors: string[];
  warnings: string[];
  rolled_back: boolean;
  summary_regenerated: boolean;
  profile_hash_before?: string | null;
  profile_hash_after?: string | null;
}

export interface ProfileChatMessageMetadata {
  intent?: string;
  status?: ProfileChatProposalStatus;
  changeSummary?: string;
  operations?: Array<Record<string, unknown>>;
  changes?: ProfileChatChangeItem[];
  impactedReferences?: ProfileChatImpactedRef[];
  modifiedFiles?: string[];
  deletedResumePaths?: string[];
  verification?: ProfileChatVerification | null;
  confirmationReasons?: string[];
  warnings?: string[];
  error?: string | null;
  resolvedPendingMessageId?: string | null;
}

export interface ProfileChatSession {
  id: string;
  title: string;
  messageCount: number;
  pendingCount: number;
  lastMessagePreview: string | null;
  lastMessageRole: ProfileChatMessageRole | null;
  createdAt: string | null;
  updatedAt: string | null;
}

export interface ProfileChatMessage {
  id: string;
  sessionId: string;
  role: ProfileChatMessageRole;
  content: string;
  provider: string | null;
  model: string | null;
  profileHashBefore: string | null;
  profileHashAfter: string | null;
  metadata: ProfileChatMessageMetadata | null;
  createdAt: string | null;
}

export interface ProfileChatSessionDetail extends ProfileChatSession {
  messages: ProfileChatMessage[];
}

export const PROFILE_CHAT_SESSIONS_KEY = ["profile", "chat", "sessions"] as const;
export const profileChatDetailKey = (sessionId: string | null) =>
  ["profile", "chat", "detail", sessionId] as const;

export function invalidateAllProfileQueries(queryClient: ReturnType<typeof useQueryClient>) {
  void queryClient.invalidateQueries({ queryKey: ["profile", "manage", "overview"] });
  void queryClient.invalidateQueries({ queryKey: ["profile", "manage", "file"] });
  void queryClient.invalidateQueries({ queryKey: ["profile", "manage", "resumes"] });
  void queryClient.invalidateQueries({ queryKey: ["profile", "public"] });
  void queryClient.invalidateQueries({ queryKey: ["profile", "tracks"] });
  void queryClient.invalidateQueries({ queryKey: ["profile", "health"] });
}

export async function fetchProfileChatSessions(): Promise<ProfileChatSession[]> {
  const { data } = await api.get<{ sessions: ProfileChatSession[] }>(ENDPOINTS.PROFILE_CHAT_SESSIONS);
  return data.sessions ?? [];
}

export async function fetchProfileChatSession(sessionId: string): Promise<ProfileChatSessionDetail> {
  const { data } = await api.get<{ session: ProfileChatSessionDetail }>(ENDPOINTS.PROFILE_CHAT_SESSION(sessionId));
  return data.session;
}

export async function createProfileChatSession(payload?: {
  title?: string;
  firstMessage?: string;
}): Promise<ProfileChatSessionDetail> {
  const { data } = await api.post<{ session: ProfileChatSessionDetail }>(
    ENDPOINTS.PROFILE_CHAT_SESSIONS,
    payload ?? {}
  );
  return data.session;
}

export async function renameProfileChatSession(payload: {
  sessionId: string;
  title: string;
}): Promise<ProfileChatSession> {
  const { data } = await api.patch<{ session: ProfileChatSession }>(
    ENDPOINTS.PROFILE_CHAT_SESSION(payload.sessionId),
    { title: payload.title }
  );
  return data.session;
}

export async function deleteProfileChatSession(sessionId: string): Promise<void> {
  await api.delete(ENDPOINTS.PROFILE_CHAT_SESSION(sessionId));
}

export async function deleteAllProfileChatSessions(): Promise<{ deletedCount: number }> {
  const { data } = await api.delete<{ deletedCount: number }>(ENDPOINTS.PROFILE_CHAT_SESSIONS);
  return data;
}

export async function sendProfileChatMessage(payload: {
  sessionId: string;
  message: string;
  alwaysConfirm?: boolean;
}): Promise<{
  session: ProfileChatSessionDetail;
  userMessage: ProfileChatMessage;
  assistantMessage: ProfileChatMessage | null;
  profileUpdated: boolean;
  profileHash: string | null;
}> {
  const { data } = await api.post(ENDPOINTS.PROFILE_CHAT_MESSAGES(payload.sessionId), {
    message: payload.message,
    alwaysConfirm: Boolean(payload.alwaysConfirm),
  });
  return data;
}

export async function confirmProfileChatProposal(payload: {
  sessionId: string;
  messageId: string;
}): Promise<{
  session: ProfileChatSessionDetail;
  profileUpdated: boolean;
  profileHash: string | null;
  status: ProfileChatProposalStatus;
}> {
  const { data } = await api.post(
    ENDPOINTS.PROFILE_CHAT_CONFIRM(payload.sessionId, payload.messageId)
  );
  return data;
}

export async function cancelProfileChatProposal(payload: {
  sessionId: string;
  messageId: string;
}): Promise<{ session: ProfileChatSessionDetail; status: ProfileChatProposalStatus }> {
  const { data } = await api.post(
    ENDPOINTS.PROFILE_CHAT_CANCEL(payload.sessionId, payload.messageId)
  );
  return data;
}

export async function clearProfileChatMessages(sessionId: string): Promise<ProfileChatSession> {
  const { data } = await api.delete<{ session: ProfileChatSession }>(
    ENDPOINTS.PROFILE_CHAT_MESSAGES(sessionId)
  );
  return data.session;
}

export async function deleteProfileChatMessage(payload: {
  sessionId: string;
  messageId: string;
}): Promise<void> {
  await api.delete(ENDPOINTS.PROFILE_CHAT_MESSAGE(payload.sessionId, payload.messageId));
}

function upsertSession(list: ProfileChatSession[] | undefined, incoming: ProfileChatSession): ProfileChatSession[] {
  const summary: ProfileChatSession = {
    id: incoming.id,
    title: incoming.title,
    messageCount: incoming.messageCount,
    pendingCount: incoming.pendingCount,
    lastMessagePreview: incoming.lastMessagePreview,
    lastMessageRole: incoming.lastMessageRole,
    createdAt: incoming.createdAt,
    updatedAt: incoming.updatedAt,
  };
  const rest = (list ?? []).filter((s) => s.id !== summary.id);
  return [summary, ...rest];
}

export function useProfileChatSessions() {
  const queryClient = useQueryClient();

  const query = useQuery<ProfileChatSession[], Error>({
    queryKey: PROFILE_CHAT_SESSIONS_KEY,
    queryFn: fetchProfileChatSessions,
    staleTime: 10_000,
  });

  const createMutation = useMutation({
    mutationFn: createProfileChatSession,
    onSuccess: (created) => {
      queryClient.setQueryData<ProfileChatSession[]>(PROFILE_CHAT_SESSIONS_KEY, (old) =>
        upsertSession(old, created)
      );
      queryClient.setQueryData<ProfileChatSessionDetail>(profileChatDetailKey(created.id), created);
    },
  });

  const renameMutation = useMutation({
    mutationFn: renameProfileChatSession,
    onSuccess: (updated) => {
      queryClient.setQueryData<ProfileChatSession[]>(PROFILE_CHAT_SESSIONS_KEY, (old) =>
        upsertSession(old, updated)
      );
      queryClient.setQueryData<ProfileChatSessionDetail | undefined>(
        profileChatDetailKey(updated.id),
        (old) => (old ? { ...old, ...updated } : undefined)
      );
    },
  });

  const deleteMutation = useMutation({
    mutationFn: deleteProfileChatSession,
    onSuccess: (_void, sessionId) => {
      queryClient.setQueryData<ProfileChatSession[]>(PROFILE_CHAT_SESSIONS_KEY, (old) =>
        (old ?? []).filter((s) => s.id !== sessionId)
      );
      queryClient.removeQueries({ queryKey: profileChatDetailKey(sessionId) });
    },
  });

  const deleteAllMutation = useMutation({
    mutationFn: deleteAllProfileChatSessions,
    onSuccess: () => {
      queryClient.setQueryData<ProfileChatSession[]>(PROFILE_CHAT_SESSIONS_KEY, []);
      queryClient.removeQueries({ queryKey: ["profile", "chat", "detail"] });
    },
  });

  return {
    sessions: query.data ?? [],
    isLoading: query.isLoading,
    error: query.error,
    refetch: query.refetch,
    createSession: createMutation.mutateAsync,
    isCreating: createMutation.isPending,
    renameSession: renameMutation.mutateAsync,
    isRenaming: renameMutation.isPending,
    deleteSession: deleteMutation.mutateAsync,
    isDeleting: deleteMutation.isPending,
    deletingSessionId: deleteMutation.variables,
    deleteAllSessions: deleteAllMutation.mutateAsync,
    isDeletingAll: deleteAllMutation.isPending,
  };
}

export function useProfileChatSessionDetail(sessionId: string | null) {
  const queryClient = useQueryClient();

  const query = useQuery<ProfileChatSessionDetail, Error>({
    queryKey: profileChatDetailKey(sessionId),
    queryFn: () => fetchProfileChatSession(sessionId!),
    enabled: Boolean(sessionId),
    staleTime: 10_000,
  });

  const sendMutation = useMutation({
    mutationFn: sendProfileChatMessage,
    onSuccess: (res) => {
      queryClient.setQueryData<ProfileChatSession[]>(PROFILE_CHAT_SESSIONS_KEY, (old) =>
        upsertSession(old, res.session)
      );
      queryClient.setQueryData<ProfileChatSessionDetail>(profileChatDetailKey(res.session.id), res.session);
      if (res.profileUpdated) {
        invalidateAllProfileQueries(queryClient);
      }
    },
  });

  const confirmMutation = useMutation({
    mutationFn: confirmProfileChatProposal,
    onSuccess: (res) => {
      queryClient.setQueryData<ProfileChatSession[]>(PROFILE_CHAT_SESSIONS_KEY, (old) =>
        upsertSession(old, res.session)
      );
      queryClient.setQueryData<ProfileChatSessionDetail>(profileChatDetailKey(res.session.id), res.session);
      if (res.profileUpdated) {
        invalidateAllProfileQueries(queryClient);
      }
    },
  });

  const cancelMutation = useMutation({
    mutationFn: cancelProfileChatProposal,
    onSuccess: (res) => {
      queryClient.setQueryData<ProfileChatSession[]>(PROFILE_CHAT_SESSIONS_KEY, (old) =>
        upsertSession(old, res.session)
      );
      queryClient.setQueryData<ProfileChatSessionDetail>(profileChatDetailKey(res.session.id), res.session);
    },
  });

  const clearMutation = useMutation({
    mutationFn: clearProfileChatMessages,
    onSuccess: (updated) => {
      queryClient.setQueryData<ProfileChatSession[]>(PROFILE_CHAT_SESSIONS_KEY, (old) =>
        upsertSession(old, updated)
      );
      queryClient.setQueryData<ProfileChatSessionDetail | undefined>(
        profileChatDetailKey(updated.id),
        (old) => (old ? { ...old, ...updated, messages: [] } : { ...updated, messages: [] })
      );
    },
  });

  return {
    session: query.data ?? null,
    isLoading: query.isLoading,
    error: query.error,
    refetch: query.refetch,
    sendMessage: sendMutation.mutateAsync,
    confirmProposal: confirmMutation.mutateAsync,
    isConfirming: confirmMutation.isPending,
    confirmingMessageId: confirmMutation.variables?.messageId,
    cancelProposal: cancelMutation.mutateAsync,
    isCancelling: cancelMutation.isPending,
    cancellingMessageId: cancelMutation.variables?.messageId,
    clearMessages: clearMutation.mutateAsync,
    isClearing: clearMutation.isPending,
  };
}
