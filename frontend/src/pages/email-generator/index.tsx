import { useMemo, useRef, useState } from "react";
import { AlertCircle, Mail, RotateCcw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ListPanelSkeleton } from "@/components/LoadingState";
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
  } = useEmailGenerations();

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [draftMode, setDraftMode] = useState(false);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [retryErrors, setRetryErrors] = useState<Record<string, string>>({});

  // Synchronous locks to prevent duplicate submissions from rapid double-clicks.
  const submittingRef = useRef(false);
  const retryingIdsRef = useRef<Set<string>>(new Set());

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
    setDraftMode(false);
    setSelectedId(email.id);
    resetGenerateError();
  };

  const handleNewEmail = () => {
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
    const clientRequestId =
      typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
        ? crypto.randomUUID()
        : undefined;

    try {
      const created = await generateEmail({
        rawInput: submittedText || undefined,
        clientRequestId,
      });

      // Immediately switch to the newly created persisted session and preserve its submitted text.
      setDraftMode(false);
      setSelectedId(created.id);
      setDrafts((prev) => {
        const next = { ...prev };
        delete next[NEW_DRAFT_KEY];
        next[created.id] = created.extraDetails || created.jdText || submittedText;
        return next;
      });
    } catch {
      // Error displayed in composer; user's draft text stays intact.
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
      const axiosLike = err as { response?: { data?: { error?: string } }; message?: string };
      const msg =
        axiosLike?.response?.data?.error ||
        (err instanceof Error ? err.message : "Failed to retry email generation.");
      setRetryErrors((prev) => ({ ...prev, [targetId]: msg }));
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
    if (selectedId === id) {
      setSelectedId(null);
    }
  };

  const errorMessage = generateError
    ? ((generateError as { response?: { data?: { error?: string } } })?.response?.data?.error ||
        generateError.message)
    : null;

  const isSessionGenerating = activeEmail?.status === "generating";

  return (
    <div className="p-4 md:p-8 max-w-7xl mx-auto space-y-5 animate-in fade-in duration-500">
      {/* Page Header */}
      <div className="space-y-1">
        <h1 className="text-3xl md:text-4xl font-black tracking-tight text-foreground flex items-center gap-2.5">
          <Mail className="w-8 h-8 text-indigo-500" />
          Email Generator
        </h1>
        <p className="text-sm md:text-base text-muted-foreground">
          Paste any job details in one box to extract info and generate a short, professional email.
        </p>
      </div>

      {listError && (
        <div className="p-3.5 rounded-xl border border-destructive/30 bg-destructive/10 text-destructive text-xs flex items-center justify-between gap-3">
          <div className="flex items-center gap-2 min-w-0">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span className="truncate">Failed to load email sessions: {listError.message}</span>
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => void refetchEmails()}
            className="h-7 px-2.5 text-xs border-destructive/30 text-destructive hover:bg-destructive/10 shrink-0"
          >
            <RotateCcw className="w-3 h-3 mr-1" />
            Retry
          </Button>
        </div>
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
              isDeleting={isDeleting}
              deletingId={deletingId}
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
    </div>
  );
}
