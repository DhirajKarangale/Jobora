import { useMemo, useRef, useState } from "react";
import { AlertCircle, Mail } from "lucide-react";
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

  // Synchronous lock to prevent duplicate session creation from rapid double-clicks.
  const submittingRef = useRef(false);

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
    resetGenerateError();
    try {
      await retryEmail({
        id: activeEmail.id,
        rawInput: currentInput.trim(),
      });
    } catch {
      // Error surfaced via query/session state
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
        <div className="p-3.5 rounded-xl border border-destructive/30 bg-destructive/10 text-destructive text-xs flex items-center gap-2">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>Failed to load email sessions: {listError.message}</span>
        </div>
      )}

      {/* Main Split Layout */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        <div className="lg:col-span-4 lg:sticky lg:top-6 lg:h-[calc(100vh-195px)] lg:min-h-[500px]">
          {isLoading ? (
            <div className="h-full min-h-[300px] rounded-xl border border-border bg-card animate-pulse" />
          ) : (
            <EmailHistoryList
              emails={emails}
              selectedId={activeEmail?.id ?? null}
              onSelect={handleSelectEmail}
              onNewEmail={handleNewEmail}
              onDelete={handleDeleteEmail}
              isDeleting={isDeleting}
              deletingId={deletingId}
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

          <EmailOutput
            email={activeEmail}
            onRetry={() => void handleRetry()}
            isRetrying={isRetrying && retryingId === activeEmail?.id}
          />
        </div>
      </div>
    </div>
  );
}
