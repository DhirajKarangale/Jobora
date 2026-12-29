import { useMemo, useState } from "react";
import { AlertCircle, Mail } from "lucide-react";
import { useEmailGenerations } from "@/api/emailGenerator";
import type { EmailGeneration } from "@/types";
import { EmailComposer } from "./components/EmailComposer";
import { EmailHistoryList } from "./components/EmailHistoryList";
import { EmailOutput } from "./components/EmailOutput";

export function EmailGenerator() {
  const {
    emails,
    isLoading,
    error: listError,
    generateEmail,
    isGenerating,
    generateError,
    resetGenerateError,
    deleteEmail,
    isDeleting,
    deletingId,
  } = useEmailGenerations();

  const [rawInput, setRawInput] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [draftMode, setDraftMode] = useState(false);

  const activeEmail = useMemo<EmailGeneration | null>(() => {
    if (draftMode) return null;
    if (selectedId) {
      return emails.find((item) => item.id === selectedId) ?? null;
    }
    return emails[0] ?? null;
  }, [draftMode, emails, selectedId]);

  const handleChangeInput = (nextValue: string) => {
    setRawInput(nextValue);
    if (generateError) resetGenerateError();
  };

  const handleSelectEmail = (email: EmailGeneration) => {
    setDraftMode(false);
    setSelectedId(email.id);
    setRawInput(email.extraDetails || email.jdText || "");
    resetGenerateError();
  };

  const handleNewEmail = () => {
    setDraftMode(true);
    setSelectedId(null);
    setRawInput("");
    resetGenerateError();
  };

  const handleGenerate = async () => {
    resetGenerateError();
    try {
      const created = await generateEmail({
        rawInput: rawInput.trim() || undefined,
      });
      setDraftMode(false);
      setSelectedId(created.id);
    } catch {
      // Error displayed in composer
    }
  };

  const handleDeleteEmail = async (id: string) => {
    await deleteEmail(id);
    if (selectedId === id) {
      setSelectedId(null);
    }
  };

  const errorMessage = generateError
    ? ((generateError as { response?: { data?: { error?: string } } })?.response?.data?.error ||
        generateError.message)
    : null;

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
          <span>Failed to load email history: {listError.message}</span>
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
            value={rawInput}
            onChange={handleChangeInput}
            onSubmit={() => void handleGenerate()}
            onClear={() => {
              setRawInput("");
              resetGenerateError();
            }}
            isGenerating={isGenerating}
            error={errorMessage}
          />

          <EmailOutput email={activeEmail} isGenerating={isGenerating} />
        </div>
      </div>
    </div>
  );
}
