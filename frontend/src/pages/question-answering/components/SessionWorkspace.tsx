import { useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  Briefcase,
  Building2,
  Check,
  ChevronDown,
  ChevronUp,
  Copy,
  FileText,
  Loader2,
  Pencil,
  RefreshCw,
  Send,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import type { QAMessage, QASession, QASessionDetail } from "@/types";

const DRAFT_SESSION_KEY = "__draft__";

interface SessionWorkspaceProps {
  session: QASessionDetail | null;
  activeSessionId: string | null;
  isLoadingSession: boolean;
  onAsk: (payload: { sessionId: string; question: string }) => Promise<unknown>;
  onCreateAndAsk: (
    payload: {
      question: string;
      company?: string;
      role?: string;
    },
    options?: {
      onSessionCreated?: (sessionId: string) => void;
    }
  ) => Promise<unknown>;
  onSubmitJD: (payload: {
    sessionId: string | null;
    jdText: string;
    company?: string | null;
    role?: string | null;
  }) => Promise<QASession>;
  isSubmittingJD: boolean;
  onUpdateSession: (payload: {
    sessionId: string;
    title?: string;
    company?: string | null;
    role?: string | null;
    jdText?: string;
  }) => Promise<unknown>;
  isUpdatingSession: boolean;
  onDeleteMessage: (payload: { sessionId: string; messageId: string }) => Promise<unknown>;
  isDeletingMessage: boolean;
  deletingMessageId?: string;
  onClearMessages: (sessionId: string) => Promise<unknown>;
  isClearingMessages: boolean;
}

function AnswerCard({
  message,
  onDelete,
  isDeleting,
}: {
  message: QAMessage;
  onDelete: () => void;
  isDeleting: boolean;
}) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(message.answer);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // Clipboard unavailable
    }
  };

  return (
    <div className="rounded-xl border border-border bg-background/70 p-4 space-y-3">
      <div className="flex items-start justify-between gap-3">
        <p className="text-sm font-semibold text-foreground leading-snug whitespace-pre-wrap">
          {message.question}
        </p>
        <button
          type="button"
          onClick={onDelete}
          disabled={isDeleting}
          title="Delete Q&A"
          className="p-1 rounded-md text-muted-foreground/60 hover:text-destructive hover:bg-destructive/10 transition-colors cursor-pointer shrink-0 disabled:opacity-45"
        >
          {isDeleting ? (
            <Loader2 className="w-3.5 h-3.5 animate-spin" />
          ) : (
            <Trash2 className="w-3.5 h-3.5" />
          )}
        </button>
      </div>

      <div className="rounded-lg bg-muted/40 border border-border/60 p-3.5 space-y-2.5">
        <p className="text-sm text-foreground leading-relaxed whitespace-pre-wrap select-text">
          {message.answer}
        </p>

        <div className="flex items-center justify-end">
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => void handleCopy()}
            className="h-7 px-2.5 text-xs font-medium text-muted-foreground hover:text-foreground cursor-pointer"
          >
            {copied ? (
              <>
                <Check className="w-3.5 h-3.5 mr-1 text-emerald-600 dark:text-emerald-400" />
                Copied
              </>
            ) : (
              <>
                <Copy className="w-3.5 h-3.5 mr-1" />
                Copy
              </>
            )}
          </Button>
        </div>
      </div>
      <ConfirmDialog
        open={clearAllOpen}
        onOpenChange={setClearAllOpen}
        variant="destructive"
        title="Delete all messages?"
        description="This will permanently delete all questions and answers in this session. Your session and submitted job description will be kept."
        details={
          session && (
            <div className="space-y-1">
              <p className="font-semibold text-foreground break-words">
                {session.title}
              </p>
              <p className="text-[11px] text-muted-foreground">
                {session.messages.length}{" "}
                {session.messages.length === 1 ? "Q&A pair" : "Q&A pairs"} will be removed
              </p>
            </div>
          )
        }
        confirmLabel="Delete All Messages"
        loadingLabel="Deleting..."
        isLoading={isClearingMessages}
        onConfirm={() => {
          if (!session) return;
          const targetKey = session.id;
          setErrorForKey(targetKey, null);
          return onClearMessages(targetKey).catch((err) => {
            const axiosLike = err as { response?: { data?: { error?: string } }; message?: string };
            setErrorForKey(
              targetKey,
              axiosLike?.response?.data?.error ||
                (err instanceof Error ? err.message : "Failed to delete all messages.")
            );
            throw err;
          });
        }}
      />
    </div>
  );
}

export function SessionWorkspace({
  session,
  activeSessionId,
  isLoadingSession,
  onAsk,
  onCreateAndAsk,
  onSubmitJD,
  isSubmittingJD,
  onUpdateSession,
  isUpdatingSession,
  onDeleteMessage,
  isDeletingMessage,
  deletingMessageId,
  onClearMessages,
  isClearingMessages,
}: SessionWorkspaceProps) {
  const activeKey = activeSessionId ?? DRAFT_SESSION_KEY;

  // Scope composer drafts, in-flight questions, and errors per session so asking in one
  // session never bleeds into other sessions when switching tabs.
  const [questionBySession, setQuestionBySession] = useState<Record<string, string>>({});
  const [pendingBySession, setPendingBySession] = useState<Record<string, string>>({});
  const [errorBySession, setErrorBySession] = useState<Record<string, string>>({});

  const question = questionBySession[activeKey] ?? "";
  const pendingQuestion = pendingBySession[activeKey] ?? null;
  const activeError = errorBySession[activeKey] ?? null;
  const isAskingActive = Boolean(pendingQuestion);

  const setQuestionForKey = (key: string, value: string) => {
    setQuestionBySession((prev) => {
      if (!value) {
        if (!(key in prev)) return prev;
        const next = { ...prev };
        delete next[key];
        return next;
      }
      return { ...prev, [key]: value };
    });
  };

  const setPendingForKey = (key: string, value: string | null) => {
    setPendingBySession((prev) => {
      if (value === null) {
        if (!(key in prev)) return prev;
        const next = { ...prev };
        delete next[key];
        return next;
      }
      return { ...prev, [key]: value };
    });
  };

  const setErrorForKey = (key: string, value: string | null) => {
    setErrorBySession((prev) => {
      if (!value) {
        if (!(key in prev)) return prev;
        const next = { ...prev };
        delete next[key];
        return next;
      }
      return { ...prev, [key]: value };
    });
  };

  const [jdExpanded, setJdExpanded] = useState(false);
  const [jdDraft, setJdDraft] = useState("");
  const [roleDraft, setRoleDraft] = useState("");
  const [companyDraft, setCompanyDraft] = useState("");
  const [jdFlashLabel, setJdFlashLabel] = useState<string | null>(null);

  const [editingTitle, setEditingTitle] = useState(false);
  const [titleDraft, setTitleDraft] = useState("");
  const [clearAllOpen, setClearAllOpen] = useState(false);

  const historyEndRef = useRef<HTMLDivElement | null>(null);
  const prevSessionIdRef = useRef<string | null>(null);
  const prevMsgCountRef = useRef<number>(0);

  // Sync drafts when switching sessions
  useEffect(() => {
    if (isLoadingSession && !session) return;
    const nextId = session?.id ?? null;
    if (nextId !== prevSessionIdRef.current) {
      prevSessionIdRef.current = nextId;
      setJdDraft(session?.jdText || "");
      setRoleDraft(session?.role || "");
      setCompanyDraft(session?.company || "");
      setTitleDraft(session?.title || "");
      setEditingTitle(false);
      setJdExpanded(!session);
      setJdFlashLabel(null);
      prevMsgCountRef.current = session?.messages.length ?? 0;
    }
  }, [session, isLoadingSession]);

  // Auto-scroll when a new answer arrives in the active session
  useEffect(() => {
    const count = session?.messages.length ?? 0;
    if (count > prevMsgCountRef.current || pendingQuestion) {
      historyEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
    }
    prevMsgCountRef.current = count;
  }, [session?.messages.length, pendingQuestion]);

  const hasSubmittedJd = Boolean(session?.hasJd && session.jdText.trim().length > 0);
  const processedJd = hasSubmittedJd ? session?.processedJd ?? null : null;

  const hasUnsavedJdChanges = hasSubmittedJd
    ? jdDraft.trim() !== (session?.jdText || "").trim() ||
      roleDraft.trim() !== (session?.role || "").trim() ||
      companyDraft.trim() !== (session?.company || "").trim()
    : jdDraft.trim().length > 0;

  const showFlash = (label: string) => {
    setJdFlashLabel(label);
    setTimeout(() => {
      setJdFlashLabel((cur) => (cur === label ? null : cur));
    }, 2200);
  };

  const handleSubmitOrUpdateJD = async () => {
    const cleanJd = jdDraft.trim();
    if (!cleanJd || isSubmittingJD) return;

    const targetKey = activeKey;
    const wasUpdate = hasSubmittedJd;
    setErrorForKey(targetKey, null);
    try {
      const saved = await onSubmitJD({
        sessionId: session?.id ?? null,
        jdText: cleanJd,
        role: roleDraft.trim() || null,
        company: companyDraft.trim() || null,
      });
      // Sync local inputs to the cleaned JD and extracted metadata.
      setJdDraft(saved.jdText || "");
      setRoleDraft(saved.role || "");
      setCompanyDraft(saved.company || "");
      setTitleDraft(saved.title || "");
      prevSessionIdRef.current = saved.id;
      showFlash(wasUpdate ? "JD Updated" : "JD Submitted");
    } catch (err) {
      const axiosLike = err as { response?: { data?: { error?: string } }; message?: string };
      const msg =
        axiosLike?.response?.data?.error ||
        (err instanceof Error ? err.message : "Failed to process job description.");
      setErrorForKey(targetKey, msg);
    }
  };

  const handleClearJd = async () => {
    setJdDraft("");
    setJdFlashLabel(null);
    if (!session) return;
    const targetKey = session.id;
    setErrorForKey(targetKey, null);
    try {
      await onUpdateSession({
        sessionId: targetKey,
        jdText: "",
      });
    } catch (err) {
      setErrorForKey(
        targetKey,
        err instanceof Error ? err.message : "Failed to clear job description."
      );
    }
  };

  const handleSaveTitle = async () => {
    if (!session) return;
    const targetKey = session.id;
    const clean = titleDraft.trim();
    if (!clean) {
      setTitleDraft(session.title);
      setEditingTitle(false);
      return;
    }
    if (clean === session.title) {
      setEditingTitle(false);
      return;
    }
    try {
      await onUpdateSession({ sessionId: targetKey, title: clean });
      setEditingTitle(false);
    } catch (err) {
      setErrorForKey(
        targetKey,
        err instanceof Error ? err.message : "Failed to rename session."
      );
    }
  };

  const handleSubmit = async (e?: React.FormEvent) => {
    e?.preventDefault();
    const cleanQuestion = question.trim();
    const initialKey = activeKey;
    if (!cleanQuestion || pendingBySession[initialKey]) return;

    let targetKey = initialKey;
    setErrorForKey(initialKey, null);
    setPendingForKey(initialKey, cleanQuestion);
    setQuestionForKey(initialKey, "");

    try {
      if (session) {
        targetKey = session.id;
        await onAsk({
          sessionId: targetKey,
          question: cleanQuestion,
        });
      } else {
        await onCreateAndAsk(
          {
            question: cleanQuestion,
            role: roleDraft.trim() || undefined,
            company: companyDraft.trim() || undefined,
          },
          {
            onSessionCreated: (createdId) => {
              targetKey = createdId;
              setPendingBySession((prev) => {
                const next = { ...prev };
                delete next[initialKey];
                next[createdId] = cleanQuestion;
                return next;
              });
            },
          }
        );
      }
    } catch (err) {
      setQuestionForKey(targetKey, cleanQuestion);
      const axiosLike = err as { response?: { data?: { error?: string } }; message?: string };
      const msg =
        axiosLike?.response?.data?.error ||
        (err instanceof Error ? err.message : "Failed to generate answer.");
      setErrorForKey(targetKey, msg);
    } finally {
      setPendingForKey(targetKey, null);
    }
  };

  if (isLoadingSession && !session) {
    return (
      <div className="bg-card border border-border rounded-xl shadow-sm h-full min-h-[420px] flex items-center justify-center">
        <Loader2 className="w-6 h-6 animate-spin text-indigo-500" />
      </div>
    );
  }

  const jdButtonDisabled =
    isSubmittingJD ||
    !jdDraft.trim() ||
    (hasSubmittedJd && !hasUnsavedJdChanges && !jdFlashLabel);

  return (
    <div className="bg-card border border-border rounded-xl shadow-sm flex flex-col h-full min-h-[420px] overflow-hidden">
      {/* Top Session Header */}
      <div className="p-4 border-b border-border/60 shrink-0 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0 flex-1">
            {session ? (
              editingTitle ? (
                <div className="flex items-center gap-1.5 flex-1 max-w-md">
                  <Input
                    value={titleDraft}
                    onChange={(e) => setTitleDraft(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") void handleSaveTitle();
                      if (e.key === "Escape") {
                        setTitleDraft(session.title);
                        setEditingTitle(false);
                      }
                    }}
                    className="h-8 text-sm font-semibold"
                    autoFocus
                  />
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    onClick={() => void handleSaveTitle()}
                    className="h-8 w-8 p-0 cursor-pointer"
                  >
                    <Check className="w-4 h-4 text-emerald-600" />
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    onClick={() => {
                      setTitleDraft(session.title);
                      setEditingTitle(false);
                    }}
                    className="h-8 w-8 p-0 cursor-pointer"
                  >
                    <X className="w-4 h-4" />
                  </Button>
                </div>
              ) : (
                <div className="flex items-center gap-2 min-w-0">
                  <h2 className="text-base font-bold text-foreground truncate">
                    {session.title}
                  </h2>
                  <button
                    type="button"
                    onClick={() => {
                      setTitleDraft(session.title);
                      setEditingTitle(true);
                    }}
                    title="Rename session"
                    className="p-1 rounded-md text-muted-foreground hover:text-foreground hover:bg-muted cursor-pointer shrink-0"
                  >
                    <Pencil className="w-3.5 h-3.5" />
                  </button>
                </div>
              )
            ) : (
              <div>
                <h2 className="text-base font-bold text-foreground">New Session</h2>
                <p className="text-xs text-muted-foreground">
                  Paste and submit a JD for tailored answers, or jump straight to your question.
                </p>
              </div>
            )}
          </div>

          <div className="flex items-center gap-2 shrink-0">
            {session && session.messages.length > 0 && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setClearAllOpen(true)}
                disabled={isClearingMessages || isAskingActive}
                title="Delete all messages in this session"
                className="h-8 px-2.5 text-xs font-semibold text-muted-foreground hover:text-destructive hover:border-destructive/40 hover:bg-destructive/10 cursor-pointer shrink-0"
              >
                {isClearingMessages ? (
                  <Loader2 className="w-3.5 h-3.5 mr-1.5 animate-spin" />
                ) : (
                  <Trash2 className="w-3.5 h-3.5 mr-1.5" />
                )}
                Delete All
              </Button>
            )}

            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setJdExpanded((prev) => !prev)}
              className="h-8 px-3 text-xs font-semibold cursor-pointer shrink-0"
            >
              <FileText className="w-3.5 h-3.5 mr-1.5 text-indigo-500" />
              {hasSubmittedJd ? "Job Description" : "Add JD (Optional)"}
              {hasSubmittedJd && (
                <span className="ml-1.5 h-1.5 w-1.5 rounded-full bg-emerald-500" />
              )}
              {jdExpanded ? (
                <ChevronUp className="w-3.5 h-3.5 ml-1" />
              ) : (
                <ChevronDown className="w-3.5 h-3.5 ml-1" />
              )}
            </Button>
          </div>
        </div>

        {/* Collapsible Optional JD Editor */}
        {jdExpanded && (
          <div className="rounded-lg border border-border/80 bg-muted/25 p-3 space-y-2.5">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <div className="relative">
                <Briefcase className="w-3.5 h-3.5 text-muted-foreground absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                <Input
                  value={roleDraft}
                  onChange={(e) => setRoleDraft(e.target.value)}
                  placeholder="Role title (auto-extracted if empty)"
                  className="pl-8 h-8 text-xs bg-background"
                  disabled={isSubmittingJD}
                />
              </div>
              <div className="relative">
                <Building2 className="w-3.5 h-3.5 text-muted-foreground absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                <Input
                  value={companyDraft}
                  onChange={(e) => setCompanyDraft(e.target.value)}
                  placeholder="Company name (auto-extracted if empty)"
                  className="pl-8 h-8 text-xs bg-background"
                  disabled={isSubmittingJD}
                />
              </div>
            </div>

            <Textarea
              value={jdDraft}
              onChange={(e) => {
                setJdDraft(e.target.value);
                if (jdFlashLabel) setJdFlashLabel(null);
              }}
              placeholder="Paste the Job Description here, then click Submit JD to clean, process, and save it for all questions in this session."
              className="min-h-[110px] max-h-[240px] resize-y text-xs leading-relaxed bg-background"
              disabled={isSubmittingJD}
            />

            {hasUnsavedJdChanges && jdDraft.trim().length > 0 && !isSubmittingJD && (
              <p className="text-[11px] text-amber-600 dark:text-amber-400">
                {hasSubmittedJd
                  ? "Unsaved JD changes. Click Update JD to process and apply them to future answers."
                  : "Click Submit JD to process and save this JD for reuse across all questions in this session."}
              </p>
            )}

            {/* Processed JD Metadata Summary */}
            {processedJd && (
              <div className="rounded-md border border-emerald-500/25 bg-emerald-500/5 p-2.5 space-y-1.5">
                <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                  <span className="inline-flex items-center gap-1 font-semibold text-emerald-700 dark:text-emerald-300">
                    <Sparkles className="w-3 h-3" />
                    JD Processed
                  </span>
                  {processedJd.domain && (
                    <Badge variant="outline" className="text-[10px] h-4.5 px-1.5 bg-background">
                      {processedJd.domain}
                    </Badge>
                  )}
                  {processedJd.experience && (
                    <Badge variant="outline" className="text-[10px] h-4.5 px-1.5 bg-background">
                      {processedJd.experience}
                    </Badge>
                  )}
                </div>
                {processedJd.requiredSkills.length > 0 && (
                  <div className="flex flex-wrap gap-1">
                    {processedJd.requiredSkills.slice(0, 12).map((skill) => (
                      <Badge
                        key={skill}
                        variant="secondary"
                        className="text-[10px] font-medium h-4.5 px-1.5"
                      >
                        {skill}
                      </Badge>
                    ))}
                    {processedJd.requiredSkills.length > 12 && (
                      <span className="text-[10px] text-muted-foreground self-center">
                        +{processedJd.requiredSkills.length - 12} more
                      </span>
                    )}
                  </div>
                )}
              </div>
            )}

            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] text-muted-foreground tabular-nums">
                {jdDraft.trim().length > 0
                  ? `${jdDraft.trim().length.toLocaleString()} chars`
                  : "No JD added (using profile only)"}
              </span>

              <div className="flex items-center gap-2">
                {(jdDraft.trim().length > 0 || hasSubmittedJd) && (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    onClick={() => void handleClearJd()}
                    disabled={isUpdatingSession || isSubmittingJD}
                    className="h-7 px-2.5 text-xs text-muted-foreground hover:text-destructive cursor-pointer"
                  >
                    Clear JD
                  </Button>
                )}

                <Button
                  type="button"
                  size="sm"
                  onClick={() => void handleSubmitOrUpdateJD()}
                  disabled={jdButtonDisabled}
                  className="h-7 px-3 text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white cursor-pointer"
                >
                  {isSubmittingJD ? (
                    <>
                      <Loader2 className="w-3 h-3 mr-1 animate-spin" />
                      {hasSubmittedJd ? "Updating JD..." : "Processing JD..."}
                    </>
                  ) : jdFlashLabel ? (
                    <>
                      <Check className="w-3 h-3 mr-1" />
                      {jdFlashLabel}
                    </>
                  ) : hasSubmittedJd ? (
                    <>
                      <RefreshCw className="w-3 h-3 mr-1" />
                      Update JD
                    </>
                  ) : (
                    <>
                      <Check className="w-3 h-3 mr-1" />
                      Submit JD
                    </>
                  )}
                </Button>
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Scrollable Q&A History */}
      <div className="flex-1 overflow-y-auto p-4 space-y-3.5">
        {(!session || session.messages.length === 0) && !pendingQuestion ? (
          <div className="h-full min-h-[180px] flex flex-col items-center justify-center text-center text-muted-foreground space-y-2 py-8">
            <p className="text-sm font-medium text-foreground/80">
              Ask any job application question below
            </p>
            <p className="text-xs max-w-md">
              Answers are short, direct, written in plain English from your profile
              {hasSubmittedJd ? " and the submitted JD above." : "."}
            </p>
          </div>
        ) : (
          <>
            {session?.messages.map((msg) => (
              <AnswerCard
                key={msg.id}
                message={msg}
                isDeleting={isDeletingMessage && deletingMessageId === msg.id}
                onDelete={() => {
                  if (!session) return;
                  void onDeleteMessage({ sessionId: session.id, messageId: msg.id });
                }}
              />
            ))}

            {pendingQuestion && (
              <div className="rounded-xl border border-indigo-500/25 bg-indigo-500/5 p-4 space-y-3">
                <p className="text-sm font-semibold text-foreground leading-snug whitespace-pre-wrap">
                  {pendingQuestion}
                </p>
                <div className="flex items-center gap-2 text-xs text-muted-foreground">
                  <Loader2 className="w-3.5 h-3.5 animate-spin text-indigo-500" />
                  <span>Writing answer...</span>
                </div>
              </div>
            )}
          </>
        )}
        <div ref={historyEndRef} />
      </div>

      {/* Question Composer */}
      <form
        onSubmit={(e) => void handleSubmit(e)}
        className="p-3.5 border-t border-border/60 bg-background/50 shrink-0 space-y-2"
      >
        {activeError && (
          <div className="p-2.5 rounded-lg border border-destructive/30 bg-destructive/10 text-destructive text-xs flex items-center gap-2">
            <AlertCircle className="w-3.5 h-3.5 shrink-0" />
            <span className="break-words">{activeError}</span>
          </div>
        )}

        <div className="flex items-end gap-2">
          <Textarea
            value={question}
            onChange={(e) => {
              setQuestionForKey(activeKey, e.target.value);
              if (activeError) setErrorForKey(activeKey, null);
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                void handleSubmit();
              }
            }}
            placeholder="Ask a question (e.g. 'Tell me about a relevant project' or 'What are your key skills?')..."
            className="min-h-[48px] max-h-[140px] resize-y text-sm bg-background flex-1"
            disabled={isAskingActive}
          />
          <Button
            type="submit"
            disabled={!question.trim() || isAskingActive}
            className="h-12 px-5 font-semibold bg-indigo-600 hover:bg-indigo-500 text-white cursor-pointer shrink-0"
          >
            {isAskingActive ? (
              <Loader2 className="w-4 h-4 animate-spin" />
            ) : (
              <>
                <Send className="w-4 h-4 mr-1.5" />
                Ask
              </>
            )}
          </Button>
        </div>

        <div className="flex items-center justify-between text-[11px] text-muted-foreground">
          <span>Enter to send · Shift+Enter for new line</span>
          <Badge
            variant="outline"
            className="text-[10px] font-medium h-5 px-2"
          >
            {hasSubmittedJd
              ? hasUnsavedJdChanges
                ? "Profile + Saved JD (updates pending)"
                : "Profile + JD"
              : "Profile only"}
          </Badge>
        </div>
      </form>
      <ConfirmDialog
        open={clearAllOpen}
        onOpenChange={setClearAllOpen}
        variant="destructive"
        title="Delete all messages?"
        description="This will permanently delete all questions and answers in this session. Your session and submitted job description will be kept."
        details={
          session && (
            <div className="space-y-1">
              <p className="font-semibold text-foreground break-words">
                {session.title}
              </p>
              <p className="text-[11px] text-muted-foreground">
                {session.messages.length}{" "}
                {session.messages.length === 1 ? "Q&A pair" : "Q&A pairs"} will be removed
              </p>
            </div>
          )
        }
        confirmLabel="Delete All Messages"
        loadingLabel="Deleting..."
        isLoading={isClearingMessages}
        onConfirm={() => {
          if (!session) return;
          const targetKey = session.id;
          setErrorForKey(targetKey, null);
          return onClearMessages(targetKey).catch((err) => {
            const axiosLike = err as { response?: { data?: { error?: string } }; message?: string };
            setErrorForKey(
              targetKey,
              axiosLike?.response?.data?.error ||
                (err instanceof Error ? err.message : "Failed to delete all messages.")
            );
            throw err;
          });
        }}
      />
    </div>
  );
}
