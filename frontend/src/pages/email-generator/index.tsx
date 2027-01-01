import { useMemo, useRef, useState } from "react";
import { Mail } from "lucide-react";
import { Skeleton } from "@/components/ui/skeleton";
import { ListPanelSkeleton } from "@/components/LoadingState";
import { PageContainer, PageHeader } from "@/components/PageLayout";
import { ErrorBanner } from "@/components/FeedbackStates";
import { getApiErrorMessage } from "@/lib/utils";
import { useEmailGenerations } from "@/api/emailGenerator";
import type { EmailGeneration } from "@/types";
import { EmailComposer } from "./components/EmailComposer";
import { EmailHistoryList } from "./components/EmailHistoryList";
import { EmailOutput } from "./components/EmailOutput";

const NEW_DRAFT_KEY = "__new__";

export function EmailGenerator() {
  const {
    emails,
    isLoading,
    error: listError,
    refetch: refetchEmails,
    generateEmail,
    isCreatingSession,
    generateError,
    resetGenerateError,
    retryEmail,
    isRetrying,
    retryingId,
    deleteEmail,
    isDeleting,
    deletingId,
    deleteAllEmails,
    isDeletingAll,
  } = useEmailGenerations();

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [draftMode, setDraftMode] = useState(false);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [retryErrors, setRetryErrors] = useState<Record<string, string>>({});

  // Synchronous locks to prevent duplicate submissions from rapid double-clicks.
  const submittingRef = useRef(false);
  const retryingIdsRef = useRef<Set<string>>(new Set());
  // Tracks manual navigation so an in-flight create never steals focus if the user switched sessions.
  const viewTokenRef = useRef(0);

  const activeEmail = useMemo<EmailGeneration | null>(() => {
    if (draftMode) return null;
    if (selectedId) {
      return emails.find((item) => item.id === selectedId) ?? null;
    }
    return emails[0] ?? null;
  }, [draftMode, emails, selectedId]);

  const activeKey = activeEmail ? activeEmail.id : NEW_DRAFT_KEY;
  const currentInput =
    activeKey in drafts
      ? drafts[activeKey]
      : activeEmail
        ? activeEmail.extraDetails || activeEmail.jdText || ""
        : "";

  const handleChangeInput = (nextValue: string) => {
    setDrafts((prev) => ({ ...prev, [activeKey]: nextValue }));
    if (generateError) resetGenerateError();
  };

  const handleSelectEmail = (email: EmailGeneration) => {
    viewTokenRef.current += 1;
    setDraftMode(false);
    setSelectedId(email.id);
    resetGenerateError();
  };

  const handleNewEmail = () => {
    viewTokenRef.current += 1;
    setDraftMode(true);
    setSelectedId(null);
    resetGenerateError();
  };

  const handleClear = () => {
    setDrafts((prev) => ({ ...prev, [activeKey]: "" }));
    resetGenerateError();
  };

  const handleGenerate = async () => {
    if (submittingRef.current) return;
    submittingRef.current = true;
    resetGenerateError();

    const submittedText = currentInput.trim();
    const tokenAtSubmit = viewTokenRef.current;
    const sourceKey = activeKey;
    const clientRequestId =
      typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
        ? crypto.randomUUID()
        : undefined;
    const tempId = clientRequestId ? `pending-${clientRequestId}` : null;

    if (tempId) {
      setDraftMode(false);
      setSelectedId(tempId);
    }
    if (sourceKey === NEW_DRAFT_KEY) {
      setDrafts((prev) => {
        if (!(NEW_DRAFT_KEY in prev)) return prev;
        const next = { ...prev };
        delete next[NEW_DRAFT_KEY];
        return next;
      });
    }

    try {
      const created = await generateEmail({
        rawInput: submittedText || undefined,
        clientRequestId,
      });

      setDrafts((prev) => {
        const next = { ...prev };
        next[created.id] = created.extraDetails || created.jdText || submittedText;
        return next;
      });

      // Only auto-switch if the user hasn't navigated away while the session was being created.
      if (viewTokenRef.current === tokenAtSubmit) {
        setDraftMode(false);
        setSelectedId(created.id);
      }
    } catch {
      // Restore draft text and return to draft view if user hasn't navigated away.
      if (sourceKey === NEW_DRAFT_KEY && submittedText) {
        setDrafts((prev) => (prev[NEW_DRAFT_KEY] ? prev : { ...prev, [NEW_DRAFT_KEY]: submittedText }));
      }
      if (viewTokenRef.current === tokenAtSubmit && tempId) {
        setDraftMode(sourceKey === NEW_DRAFT_KEY);
        setSelectedId(sourceKey === NEW_DRAFT_KEY ? null : sourceKey);
      }
    } finally {
      submittingRef.current = false;
    }
  };

  const handleRetry = async () => {
    if (!activeEmail) return;
    const targetId = activeEmail.id;
    if (retryingIdsRef.current.has(targetId)) return;

    retryingIdsRef.current.add(targetId);
    resetGenerateError();
    setRetryErrors((prev) => {
      if (!(targetId in prev)) return prev;
      const next = { ...prev };
      delete next[targetId];
      return next;
    });
    try {
      await retryEmail({
        id: targetId,
        rawInput: currentInput.trim(),
      });
    } catch (err) {
      setRetryErrors((prev) => ({
        ...prev,
        [targetId]: getApiErrorMessage(err, "Failed to retry email generation."),
      }));
    } finally {
      retryingIdsRef.current.delete(targetId);
    }
  };

  const handleDeleteEmail = async (id: string) => {
    await deleteEmail(id);
    setDrafts((prev) => {
      if (!(id in prev)) return prev;
      const next = { ...prev };
      delete next[id];
      return next;
    });
    setRetryErrors((prev) => {
      if (!(id in prev)) return prev;
      const next = { ...prev };
      delete next[id];
      return next;
    });
    if (selectedId === id) {
      setSelectedId(null);
    }
  };

  const handleDeleteAllEmails = async () => {
    await deleteAllEmails();
    viewTokenRef.current += 1;
    setSelectedId(null);
    setDraftMode(false);
    setDrafts({});
    setRetryErrors({});
    resetGenerateError();
  };

  const errorMessage = generateError
    ? getApiErrorMessage(generateError, "Failed to create email session.")
    : null;

  const isSessionGenerating = activeEmail?.status === "generating";

  return (
    <PageContainer className="space-y-5">
      <PageHeader
        title="Outreach Emails"
        description="Paste any job or recruiter details to draft a concise outreach email with a suggested resume."
        icon={Mail}
      />

      {listError && (
        <ErrorBanner
          message={`Failed to load email sessions: ${getApiErrorMessage(listError)}`}
          onRetry={() => void refetchEmails()}
        />
      )}

      {/* Main Split Layout */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        <div className="lg:col-span-4 lg:sticky lg:top-6 lg:h-[calc(100vh-195px)] lg:min-h-[500px]">
          {isLoading ? (
            <ListPanelSkeleton rows={5} hasAction />
          ) : (
            <EmailHistoryList
              emails={emails}
              selectedId={activeEmail?.id ?? null}
              onSelect={handleSelectEmail}
              onNewEmail={handleNewEmail}
              onDelete={handleDeleteEmail}
              onDeleteAll={handleDeleteAllEmails}
              isDeleting={isDeleting}
              deletingId={deletingId}
              isDeletingAll={isDeletingAll}
              isRetrying={isRetrying}
              retryingId={retryingId}
            />
          )}
        </div>

        <div className="lg:col-span-8 space-y-5">
          <EmailComposer
            value={currentInput}
            onChange={handleChangeInput}
            onSubmit={() => void handleGenerate()}
            onClear={handleClear}
            isSubmitting={isCreatingSession}
            isSessionGenerating={isSessionGenerating}
            error={errorMessage}
          />

          {isLoading && emails.length === 0 ? (
            <div
              role="status"
              aria-label="Loading email output"
              className="bg-card border border-border rounded-xl shadow-sm p-5 space-y-4"
            >
              <div className="flex items-center justify-between gap-2">
                <Skeleton className="h-4 w-24" />
                <Skeleton className="h-7 w-24 rounded-lg" />
              </div>
              <Skeleton className="h-10 w-full rounded-lg" />
              <div className="space-y-2.5 pt-2">
                <Skeleton className="h-4 w-36" />
                <Skeleton className="h-3.5 w-full" />
                <Skeleton className="h-3.5 w-11/12" />
                <Skeleton className="h-3.5 w-3/4" />
              </div>
              <span className="sr-only">Loading email...</span>
            </div>
          ) : (
            <EmailOutput
              email={activeEmail}
              onRetry={() => void handleRetry()}
              isRetrying={isRetrying && retryingId === activeEmail?.id}
              retryError={activeEmail ? retryErrors[activeEmail.id] ?? null : null}
            />
          )}
        </div>
      </div>
    </PageContainer>
  );
}
