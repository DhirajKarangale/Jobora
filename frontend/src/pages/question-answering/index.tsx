import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { MessageSquareText } from "lucide-react";
import { ListPanelSkeleton } from "@/components/LoadingState";
import { PageContainer, PageHeader } from "@/components/PageLayout";
import { ErrorBanner } from "@/components/FeedbackStates";
import { getApiErrorMessage } from "@/lib/utils";
import { useQASessionDetail, useQASessions } from "@/api/questionAnswering";
import { SessionList } from "./components/SessionList";
import { SessionWorkspace } from "./components/SessionWorkspace";

export function QuestionAnswering() {
  const {
    sessions,
    isLoading: isLoadingSessions,
    error: sessionsError,
    refetch: refetchSessions,
    createSession,
    submitSessionJD,
    updateSession,
    isUpdating,
    deleteSession,
    isDeleting,
    deletingSessionId,
    deleteAllSessions,
    isDeletingAll,
  } = useQASessions();

  // `null` explicitly means "starting a new unsaved session" when user clicked New Session.
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [draftMode, setDraftMode] = useState(false);
  const [pendingSessionIds, setPendingSessionIds] = useState<string[]>([]);
  const [workspaceResetToken, setWorkspaceResetToken] = useState(0);

  const effectiveSelectedId = useMemo(() => {
    if (draftMode) return null;
    if (selectedId && sessions.some((s) => s.id === selectedId)) {
      return selectedId;
    }
    return sessions[0]?.id ?? null;
  }, [draftMode, selectedId, sessions]);

  const activeSessionIdRef = useRef<string | null>(effectiveSelectedId);
  useEffect(() => {
    activeSessionIdRef.current = effectiveSelectedId;
  }, [effectiveSelectedId]);

  const {
    session: activeSession,
    isLoading: isLoadingDetail,
    error: detailError,
    refetch: refetchDetail,
    askQuestion,
    deleteMessage,
    isDeletingMessage,
    deletingMessageId,
    clearMessages,
    isClearingMessages,
  } = useQASessionDetail(effectiveSelectedId);

  const handleSelectSession = (id: string) => {
    setDraftMode(false);
    setSelectedId(id);
  };

  const handleStartNewSession = () => {
    setDraftMode(true);
    setSelectedId(null);
  };

  const handleSubmitJD = async (payload: {
    sessionId: string | null;
    jdText: string;
    company?: string | null;
    role?: string | null;
  }) => {
    if (payload.sessionId) {
      return submitSessionJD({
        sessionId: payload.sessionId,
        jdText: payload.jdText,
        company: payload.company,
        role: payload.role,
      });
    }
    // Draft session: create + clean/process/save JD atomically in one request.
    const created = await createSession({
      jdText: payload.jdText,
      company: payload.company || undefined,
      role: payload.role || undefined,
      processJd: true,
    });
    if (activeSessionIdRef.current === null) {
      setDraftMode(false);
      setSelectedId(created.id);
    }
    return created;
  };

  const handleCreateAndAsk = async (
    payload: {
      question: string;
      company?: string;
      role?: string;
    },
    options?: {
      onSessionCreated?: (sessionId: string) => void;
    }
  ) => {
    // Immediately persist the session with a title derived from the user's question
    // so it appears right away in the sidebar with a generating indicator.
    const created = await createSession({
      company: payload.company,
      role: payload.role,
      question: payload.question,
      processJd: false,
    });
    options?.onSessionCreated?.(created.id);
    // Only navigate to the newly created session if the user is still on the draft view.
    if (activeSessionIdRef.current === null) {
      setDraftMode(false);
      setSelectedId(created.id);
    }
    await askQuestion({
      sessionId: created.id,
      question: payload.question,
    });
  };

  const handleDeleteSession = async (sessionId: string) => {
    await deleteSession(sessionId);
    if (selectedId === sessionId) {
      setSelectedId(null);
    }
  };

  const handleDeleteAllSessions = async () => {
    await deleteAllSessions();
    setSelectedId(null);
    setDraftMode(false);
    setPendingSessionIds([]);
    setWorkspaceResetToken((v) => v + 1);
  };

  const handlePendingChange = useCallback((ids: string[]) => {
    setPendingSessionIds(ids);
  }, []);

  return (
    <PageContainer className="space-y-5">
      <PageHeader
        title="Application Q&A"
        description="Draft tailored answers to job application and recruiter questions using your profile and an optional JD."
        icon={MessageSquareText}
      />

      {sessionsError && (
        <ErrorBanner
          message={`Failed to load sessions: ${getApiErrorMessage(sessionsError)}`}
          onRetry={() => void refetchSessions()}
        />
      )}

      {/* Main Split Workspace */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-stretch lg:h-[calc(100vh-195px)] lg:min-h-[520px]">
        <div className="lg:col-span-4 h-full min-h-0">
          {isLoadingSessions ? (
            <ListPanelSkeleton rows={5} hasAction />
          ) : (
            <SessionList
              sessions={sessions}
              selectedId={effectiveSelectedId}
              pendingSessionIds={pendingSessionIds}
              onSelect={handleSelectSession}
              onNewSession={handleStartNewSession}
              isCreating={false}
              onDelete={handleDeleteSession}
              onDeleteAll={handleDeleteAllSessions}
              isDeleting={isDeleting}
              deletingSessionId={deletingSessionId}
              isDeletingAll={isDeletingAll}
            />
          )}
        </div>

        <div className="lg:col-span-8 h-full min-h-0">
          <SessionWorkspace
            key={workspaceResetToken}
            session={activeSession}
            activeSessionId={effectiveSelectedId}
            isLoadingSession={isLoadingDetail || (isLoadingSessions && !draftMode)}
            sessionError={detailError}
            onRetrySession={() => void refetchDetail()}
            onPendingSessionsChange={handlePendingChange}
            onAsk={askQuestion}
            onCreateAndAsk={handleCreateAndAsk}
            onSubmitJD={handleSubmitJD}
            onUpdateSession={updateSession}
            isUpdatingSession={isUpdating}
            onDeleteMessage={deleteMessage}
            isDeletingMessage={isDeletingMessage}
            deletingMessageId={deletingMessageId}
            onClearMessages={clearMessages}
            isClearingMessages={isClearingMessages}
          />
        </div>
      </div>
    </PageContainer>
  );
}
