import { useEffect, useMemo, useRef, useState } from "react";
import { AlertCircle, MessageSquareText, RotateCcw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ListPanelSkeleton } from "@/components/LoadingState";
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
  } = useQASessions();

  // `null` explicitly means "starting a new unsaved session" when user clicked New Session.
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [draftMode, setDraftMode] = useState(false);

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
    const created = await createSession({
      company: payload.company,
      role: payload.role,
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

  return (
    <div className="p-4 md:p-8 max-w-7xl mx-auto space-y-5 animate-in fade-in duration-500">
      {/* Page Header */}
      <div className="space-y-1">
        <h1 className="text-3xl md:text-4xl font-black tracking-tight text-foreground flex items-center gap-2.5">
          <MessageSquareText className="w-8 h-8 text-indigo-500" />
          Question Answering
        </h1>
        <p className="text-sm md:text-base text-muted-foreground">
          Submit a job description once to reuse it across every question, or ask directly using your profile.
        </p>
      </div>

      {sessionsError && (
        <div className="p-3.5 rounded-xl border border-destructive/30 bg-destructive/10 text-destructive text-xs flex items-center justify-between gap-3">
          <div className="flex items-center gap-2 min-w-0">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span className="truncate">Failed to load sessions: {sessionsError.message}</span>
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => void refetchSessions()}
            className="h-7 px-2.5 text-xs border-destructive/30 text-destructive hover:bg-destructive/10 shrink-0"
          >
            <RotateCcw className="w-3 h-3 mr-1" />
            Retry
          </Button>
        </div>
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
              onSelect={handleSelectSession}
              onNewSession={handleStartNewSession}
              isCreating={false}
              onDelete={handleDeleteSession}
              isDeleting={isDeleting}
              deletingSessionId={deletingSessionId}
            />
          )}
        </div>

        <div className="lg:col-span-8 h-full min-h-0">
          <SessionWorkspace
            session={activeSession}
            activeSessionId={effectiveSelectedId}
            isLoadingSession={isLoadingDetail || (isLoadingSessions && !draftMode)}
            sessionError={detailError}
            onRetrySession={() => void refetchDetail()}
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
    </div>
  );
}
