import { useEffect, useId, useRef, useState } from "react";
import {
  AlertCircle,
  Briefcase,
  Building2,
  Check,
  ChevronDown,
  ChevronUp,
  Copy,
  FileText,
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
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { LoadingBar, ThinkingDots } from "@/components/LoadingState";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { DeleteAllButton } from "@/components/DeleteAllButton";
import { ErrorBanner } from "@/components/FeedbackStates";
import { cn, getApiErrorMessage } from "@/lib/utils";
import type { QAMessage, QASession, QASessionDetail } from "@/types";

const DRAFT_SESSION_KEY = "__draft__";

interface SessionWorkspaceProps {
  session: QASessionDetail | null;
  activeSessionId: string | null;
  isLoadingSession: boolean;
  sessionError?: Error | null;
  onRetrySession?: () => void;
  onPendingSessionsChange?: (sessionIds: string[]) => void;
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
            <Spinner size="sm" label="Deleting answer" />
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
    </div>
  );
}

export function SessionWorkspace({
  session,
  activeSessionId,
  isLoadingSession,
  sessionError,
  onRetrySession,
  onPendingSessionsChange,
  onAsk,
  onCreateAndAsk,
  onSubmitJD,
  onUpdateSession,
  isUpdatingSession,
  onDeleteMessage,
  isDeletingMessage,
  deletingMessageId,
  onClearMessages,
  isClearingMessages,
}: SessionWorkspaceProps) {
  const activeKey = activeSessionId ?? DRAFT_SESSION_KEY;

  // Scope composer drafts, JD drafts, in-flight questions, JD submissions, and errors per session
  // so activity or unsaved edits in one session never get lost or bleed into other sessions.
  const [questionBySession, setQuestionBySession] = useState<Record<string, string>>({});
  const [pendingBySession, setPendingBySession] = useState<Record<string, string>>({});
  const [jdDraftByKey, setJdDraftByKey] = useState<Record<string, string>>({});
  const [roleDraftByKey, setRoleDraftByKey] = useState<Record<string, string>>({});
  const [companyDraftByKey, setCompanyDraftByKey] = useState<Record<string, string>>({});
  const [jdSubmittingByKey, setJdSubmittingByKey] = useState<Record<string, boolean>>({});
  const [jdClearingByKey, setJdClearingByKey] = useState<Record<string, boolean>>({});
  const [jdErrorByKey, setJdErrorByKey] = useState<Record<string, string>>({});
  const [errorBySession, setErrorBySession] = useState<Record<string, string>>({});
  const [isSavingTitle, setIsSavingTitle] = useState(false);

  const askingKeysRef = useRef<Set<string>>(new Set());
  const submittingJdKeysRef = useRef<Set<string>>(new Set());
  const clearingJdKeysRef = useRef<Set<string>>(new Set());
  const savingTitleRef = useRef(false);
  const deletingMessageIdsRef = useRef<Set<string>>(new Set());
  const jdPanelId = useId();
  const activeKeyRef = useRef(activeKey);
  useEffect(() => {
    activeKeyRef.current = activeKey;
  }, [activeKey]);

  // Report in-flight session IDs so the sidebar list shows live generating badges.
  useEffect(() => {
    if (!onPendingSessionsChange) return;
    const activeIds = Object.keys(pendingBySession).filter(
      (k) => k !== DRAFT_SESSION_KEY && Boolean(pendingBySession[k])
    );
    onPendingSessionsChange(activeIds);
  }, [pendingBySession, onPendingSessionsChange]);

  const question = questionBySession[activeKey] ?? "";
  const pendingQuestion = pendingBySession[activeKey] ?? null;
  const activeError = errorBySession[activeKey] ?? null;
  const jdError = jdErrorByKey[activeKey] ?? null;
  const isAskingActive = Boolean(pendingQuestion);
  const isSubmittingJD = Boolean(jdSubmittingByKey[activeKey]);
  const isClearingJd = Boolean(jdClearingByKey[activeKey]);

  const jdDraft =
    activeKey in jdDraftByKey ? jdDraftByKey[activeKey] : session?.jdText || "";
  const roleDraft =
    activeKey in roleDraftByKey ? roleDraftByKey[activeKey] : session?.role || "";
  const companyDraft =
    activeKey in companyDraftByKey ? companyDraftByKey[activeKey] : session?.company || "";

  const setJdErrorForKey = (key: string, value: string | null) => {
    setJdErrorByKey((prev) => {
      if (!value) {
        if (!(key in prev)) return prev;
        const next = { ...prev };
        delete next[key];
        return next;
      }
      return { ...prev, [key]: value };
    });
  };

  const setJdDraftForKey = (key: string, value: string) => {
    setJdDraftByKey((prev) => ({ ...prev, [key]: value }));
    setJdErrorForKey(key, null);
  };
  const setRoleDraftForKey = (key: string, value: string) => {
    setRoleDraftByKey((prev) => ({ ...prev, [key]: value }));
    setJdErrorForKey(key, null);
  };
  const setCompanyDraftForKey = (key: string, value: string) => {
    setCompanyDraftByKey((prev) => ({ ...prev, [key]: value }));
    setJdErrorForKey(key, null);
  };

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

  const [editingTitle, setEditingTitle] = useState(false);
  const [titleDraft, setTitleDraft] = useState("");
  const [clearAllOpen, setClearAllOpen] = useState(false);

  const historyEndRef = useRef<HTMLDivElement | null>(null);
  const prevSessionIdRef = useRef<string | null>(null);
  const prevMsgCountRef = useRef<number>(0);

  // Sync non-draft UI state when switching sessions
  useEffect(() => {
    if (isLoadingSession && !session) return;
    const nextId = session?.id ?? null;
    if (nextId !== prevSessionIdRef.current) {
      prevSessionIdRef.current = nextId;
      setTitleDraft(session?.title || "");
      setEditingTitle(false);
      setJdExpanded(!session && !submittingJdKeysRef.current.has(DRAFT_SESSION_KEY));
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

  const handleSubmitOrUpdateJD = async () => {
    const cleanJd = jdDraft.trim();
    const targetKey = activeKey;
    if (!cleanJd || submittingJdKeysRef.current.has(targetKey)) return;

    submittingJdKeysRef.current.add(targetKey);
    setJdSubmittingByKey((prev) => ({ ...prev, [targetKey]: true }));
    setJdErrorForKey(targetKey, null);
    setJdExpanded(false);
    try {
      const saved = await onSubmitJD({
        sessionId: session?.id ?? null,
        jdText: cleanJd,
        role: roleDraft.trim() || null,
        company: companyDraft.trim() || null,
      });
      // Remove any saved draft override for both the source key and the persisted session id
      // so the session displays the server-processed JD, role, and company cleanly.
      setJdDraftByKey((prev) => {
        const next = { ...prev };
        delete next[targetKey];
        delete next[saved.id];
        return next;
      });
      setRoleDraftByKey((prev) => {
        const next = { ...prev };
        delete next[targetKey];
        delete next[saved.id];
        return next;
      });
      setCompanyDraftByKey((prev) => {
        const next = { ...prev };
        delete next[targetKey];
        delete next[saved.id];
        return next;
      });
      setJdErrorForKey(targetKey, null);
      setJdErrorForKey(saved.id, null);
      if (activeKeyRef.current === targetKey || activeKeyRef.current === saved.id) {
        setTitleDraft(saved.title || "");
        prevSessionIdRef.current = saved.id;
      }
    } catch (err) {
      setJdErrorForKey(
        targetKey,
        getApiErrorMessage(err, "Failed to process job description.")
      );
    } finally {
      submittingJdKeysRef.current.delete(targetKey);
      setJdSubmittingByKey((prev) => {
        if (!(targetKey in prev)) return prev;
        const next = { ...prev };
        delete next[targetKey];
        return next;
      });
    }
  };

  const handleClearJd = async () => {
    const targetKey = session?.id ?? activeKey;
    if (clearingJdKeysRef.current.has(targetKey) || isSubmittingJD) return;
    if (!session) {
      setJdDraftForKey(activeKey, "");
      setJdErrorForKey(activeKey, null);
      return;
    }
    clearingJdKeysRef.current.add(targetKey);
    setJdClearingByKey((prev) => ({ ...prev, [targetKey]: true }));
    setJdErrorForKey(targetKey, null);
    try {
      await onUpdateSession({
        sessionId: targetKey,
        jdText: "",
      });
      setJdDraftByKey((prev) => {
        if (!(targetKey in prev)) return prev;
        const next = { ...prev };
        delete next[targetKey];
        return next;
      });
      setJdErrorForKey(targetKey, null);
    } catch (err) {
      setJdErrorForKey(
        targetKey,
        getApiErrorMessage(err, "Failed to clear job description.")
      );
    } finally {
      clearingJdKeysRef.current.delete(targetKey);
      setJdClearingByKey((prev) => {
        if (!(targetKey in prev)) return prev;
        const next = { ...prev };
        delete next[targetKey];
        return next;
      });
    }
  };

  const handleSaveTitle = async () => {
    if (!session || savingTitleRef.current) return;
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
    savingTitleRef.current = true;
    setIsSavingTitle(true);
    try {
      await onUpdateSession({ sessionId: targetKey, title: clean });
      setEditingTitle(false);
    } catch (err) {
      setErrorForKey(
        targetKey,
        getApiErrorMessage(err, "Failed to rename session.")
      );
    } finally {
      savingTitleRef.current = false;
      setIsSavingTitle(false);
    }
  };

  const handleSubmit = async (e?: React.FormEvent) => {
    e?.preventDefault();
    const cleanQuestion = question.trim();
    const initialKey = activeKey;
    if (!cleanQuestion || askingKeysRef.current.has(initialKey) || pendingBySession[initialKey]) {
      return;
    }

    let targetKey = initialKey;
    askingKeysRef.current.add(initialKey);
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
              askingKeysRef.current.delete(initialKey);
              askingKeysRef.current.add(createdId);
              setPendingBySession((prev) => {
                const next = { ...prev };
                delete next[initialKey];
                next[createdId] = cleanQuestion;
                return next;
              });
              // Preserve any unsaved JD/role/company draft across draft -> persisted session transition.
              setJdDraftByKey((prev) => {
                if (!(initialKey in prev)) return prev;
                const next = { ...prev, [createdId]: prev[initialKey] };
                delete next[initialKey];
                return next;
              });
              setRoleDraftByKey((prev) => {
                if (!(initialKey in prev)) return prev;
                const next = { ...prev, [createdId]: prev[initialKey] };
                delete next[initialKey];
                return next;
              });
              setCompanyDraftByKey((prev) => {
                if (!(initialKey in prev)) return prev;
                const next = { ...prev, [createdId]: prev[initialKey] };
                delete next[initialKey];
                return next;
              });
            },
          }
        );
      }
    } catch (err) {
      setQuestionForKey(targetKey, cleanQuestion);
      setErrorForKey(
        targetKey,
        getApiErrorMessage(err, "Failed to generate answer.")
      );
    } finally {
      askingKeysRef.current.delete(initialKey);
      askingKeysRef.current.delete(targetKey);
      setPendingForKey(initialKey, null);
      setPendingForKey(targetKey, null);
    }
  };

  if (isLoadingSession && !session) {
    return (
      <div
        role="status"
        aria-label="Loading session workspace"
        className="bg-card border border-border rounded-xl shadow-sm flex flex-col h-full min-h-[420px] overflow-hidden"
      >
        <div className="p-4 border-b border-border/60 flex items-center justify-between gap-3 shrink-0">
          <div className="space-y-1.5 flex-1">
            <Skeleton className="h-5 w-48" />
            <Skeleton className="h-3 w-64 max-w-full" />
          </div>
          <Skeleton className="h-8 w-28 rounded-lg shrink-0" />
        </div>

        <div className="flex-1 p-4 space-y-4 overflow-hidden">
          {[1, 2].map((i) => (
            <div key={i} className="rounded-xl border border-border/70 bg-background/60 p-4 space-y-3">
              <Skeleton className="h-4 w-2/3" />
              <div className="rounded-lg bg-muted/40 border border-border/50 p-3.5 space-y-2">
                <Skeleton className="h-3.5 w-full" />
                <Skeleton className="h-3.5 w-11/12" />
                <Skeleton className="h-3.5 w-3/4" />
              </div>
            </div>
          ))}
        </div>

        <div className="p-3.5 border-t border-border/60 bg-background/50 flex items-end gap-2 shrink-0">
          <Skeleton className="h-12 flex-1 rounded-lg" />
          <Skeleton className="h-12 w-24 rounded-lg shrink-0" />
        </div>
        <span className="sr-only">Loading session...</span>
      </div>
    );
  }

  if (sessionError && !session && activeSessionId) {
    return (
      <ErrorBanner
        variant="panel"
        title="Failed to load session"
        message={getApiErrorMessage(sessionError, "Failed to load session.")}
        onRetry={onRetrySession}
        className="h-full min-h-[420px]"
      />
    );
  }

  const jdButtonDisabled =
    isSubmittingJD ||
    !jdDraft.trim() ||
    (hasSubmittedJd && Boolean(processedJd) && !hasUnsavedJdChanges);

  const processedSummaryDetail = processedJd
    ? [
        processedJd.domain,
        processedJd.experience,
        processedJd.requiredSkills.length > 0
          ? `${processedJd.requiredSkills.length} ${processedJd.requiredSkills.length === 1 ? "skill" : "skills"}`
          : "",
      ]
        .filter(Boolean)
        .join(" · ") || "Ready for tailored answers"
    : "";

  const jdStatus = (() => {
    if (isSubmittingJD) {
      return {
        label: "Processing...",
        detail: "Cleaning and extracting key requirements...",
        actionLabel: jdExpanded ? "Hide" : "View",
        boxClass: "border-indigo-500/35 bg-indigo-500/5",
        headerHoverClass: "hover:bg-indigo-500/10",
        badgeClass:
          "border-indigo-500/30 bg-indigo-500/10 text-indigo-700 dark:text-indigo-300",
        icon: <Spinner size="xs" className="size-2.5" label="Processing JD" />,
      };
    }
    if (isClearingJd) {
      return {
        label: "Clearing...",
        detail: "Removing job description...",
        actionLabel: jdExpanded ? "Hide" : "View",
        boxClass: "border-border/80 bg-muted/30",
        headerHoverClass: "hover:bg-muted/50",
        badgeClass: "border-border bg-background text-muted-foreground",
        icon: <Spinner size="xs" className="size-2.5" label="Clearing JD" />,
      };
    }
    if (jdError) {
      return {
        label: "JD Failed",
        detail: hasSubmittedJd
          ? "Update failed · Previous JD still active"
          : "Processing failed · Open to retry",
        actionLabel: jdExpanded ? "Hide" : "Retry",
        boxClass: "border-red-500/35 bg-red-500/5",
        headerHoverClass: "hover:bg-red-500/10",
        badgeClass: "border-red-500/30 bg-red-500/10 text-red-700 dark:text-red-300",
        icon: <AlertCircle className="w-3 h-3" />,
      };
    }
    if (hasSubmittedJd && hasUnsavedJdChanges) {
      return {
        label: "Unsaved updates",
        detail: "Saved JD active · Submit to apply edits",
        actionLabel: jdExpanded ? "Hide" : "Edit JD",
        boxClass: "border-amber-500/35 bg-amber-500/5",
        headerHoverClass: "hover:bg-amber-500/10",
        badgeClass:
          "border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300",
        icon: <AlertCircle className="w-3 h-3" />,
      };
    }
    if (!hasSubmittedJd && jdDraft.trim().length > 0) {
      return {
        label: "Not submitted",
        detail: `${jdDraft.trim().length.toLocaleString()} chars · Submit to process & save`,
        actionLabel: jdExpanded ? "Hide" : "Submit JD",
        boxClass: "border-amber-500/35 bg-amber-500/5",
        headerHoverClass: "hover:bg-amber-500/10",
        badgeClass:
          "border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300",
        icon: <FileText className="w-3 h-3" />,
      };
    }
    if (hasSubmittedJd && processedJd) {
      return {
        label: "JD Processed",
        detail: processedSummaryDetail,
        actionLabel: jdExpanded ? "Hide" : "Edit JD",
        boxClass: "border-emerald-500/30 bg-emerald-500/5",
        headerHoverClass: "hover:bg-emerald-500/10",
        badgeClass:
          "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300",
        icon: <Sparkles className="w-3 h-3" />,
      };
    }
    if (hasSubmittedJd) {
      return {
        label: "JD Available",
        detail: "Saved (not processed) · Update to process",
        actionLabel: jdExpanded ? "Hide" : "Edit JD",
        boxClass: "border-blue-500/30 bg-blue-500/5",
        headerHoverClass: "hover:bg-blue-500/10",
        badgeClass:
          "border-blue-500/30 bg-blue-500/10 text-blue-700 dark:text-blue-300",
        icon: <Check className="w-3 h-3" />,
      };
    }
    return {
      label: "Not available",
      detail: "Optional · Using profile only",
      actionLabel: jdExpanded ? "Hide" : "Add JD",
      boxClass: "border-border/80 bg-muted/25",
      headerHoverClass: "hover:bg-muted/50",
      badgeClass:
        "border-slate-500/25 bg-slate-500/10 text-slate-600 dark:text-slate-400",
      icon: <FileText className="w-3 h-3" />,
    };
  })();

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
                    disabled={isSavingTitle}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") void handleSaveTitle();
                      if (e.key === "Escape" && !isSavingTitle) {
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
                    disabled={isSavingTitle}
                    onClick={() => void handleSaveTitle()}
                    className="h-8 w-8 p-0 cursor-pointer"
                  >
                    {isSavingTitle ? (
                      <Spinner size="sm" className="text-indigo-500" label="Saving title" />
                    ) : (
                      <Check className="w-4 h-4 text-emerald-600" />
                    )}
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    disabled={isSavingTitle}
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
              <DeleteAllButton
                count={session.messages.length}
                isLoading={isClearingMessages}
                disabled={isClearingMessages || isAskingActive}
                title="Delete all messages in this session"
                onClick={() => setClearAllOpen(true)}
              />
            )}
          </div>
        </div>

        {/* JD Status Box & Collapsible Editor */}
        <div
          className={cn(
            "relative rounded-lg border overflow-hidden transition-colors",
            jdStatus.boxClass
          )}
        >
          {(isSubmittingJD || isClearingJd) && (
            <LoadingBar className="absolute top-0 left-0 right-0 rounded-none" />
          )}

          <button
            type="button"
            onClick={() => setJdExpanded((prev) => !prev)}
            aria-expanded={jdExpanded}
            aria-controls={jdPanelId}
            className={cn(
              "w-full flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-left transition-colors cursor-pointer",
              jdStatus.headerHoverClass
            )}
          >
            <div className="flex flex-wrap items-center gap-2 min-w-0 flex-1">
              <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-foreground shrink-0">
                <FileText className="w-3.5 h-3.5 text-indigo-500" />
                Job Description
              </span>
              <Badge
                variant="outline"
                aria-live="polite"
                className={cn(
                  "text-[10px] h-5 px-2 font-semibold gap-1 shrink-0",
                  jdStatus.badgeClass
                )}
              >
                {jdStatus.icon}
                {jdStatus.label}
              </Badge>
              <span
                className="text-[11px] text-muted-foreground truncate min-w-0"
                title={jdStatus.detail}
              >
                {jdStatus.detail}
              </span>
            </div>

            <span className="inline-flex items-center gap-1 text-[11px] font-medium text-muted-foreground shrink-0">
              {jdStatus.actionLabel}
              {jdExpanded ? (
                <ChevronUp className="w-3.5 h-3.5" />
              ) : (
                <ChevronDown className="w-3.5 h-3.5" />
              )}
            </span>
          </button>

          {jdError && !isSubmittingJD && (
            <div className="px-3 py-2 border-t border-red-500/20">
              <ErrorBanner variant="inline" message={jdError} />
            </div>
          )}

          {jdExpanded && (
            <div
              id={jdPanelId}
              className="border-t border-border/60 p-3 space-y-2.5 bg-background/40"
            >
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <div className="relative">
                  <Briefcase className="w-3.5 h-3.5 text-muted-foreground absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                  <Input
                    value={roleDraft}
                    onChange={(e) => setRoleDraftForKey(activeKey, e.target.value)}
                    placeholder="Role title (auto-extracted if empty)"
                    className="pl-8 h-8 text-xs bg-background"
                    disabled={isSubmittingJD || isClearingJd}
                  />
                </div>
                <div className="relative">
                  <Building2 className="w-3.5 h-3.5 text-muted-foreground absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                  <Input
                    value={companyDraft}
                    onChange={(e) => setCompanyDraftForKey(activeKey, e.target.value)}
                    placeholder="Company name (auto-extracted if empty)"
                    className="pl-8 h-8 text-xs bg-background"
                    disabled={isSubmittingJD || isClearingJd}
                  />
                </div>
              </div>

              <Textarea
                value={jdDraft}
                onChange={(e) => setJdDraftForKey(activeKey, e.target.value)}
                placeholder="Paste the Job Description here, then click Submit JD to clean, process, and save it for all questions in this session."
                className="min-h-[110px] max-h-[240px] resize-y text-xs leading-relaxed bg-background"
                disabled={isSubmittingJD || isClearingJd}
              />

              {isSubmittingJD && (
                <p className="text-[11px] text-indigo-600 dark:text-indigo-400 flex items-center gap-1.5 font-medium">
                  <Spinner size="xs" label="Processing job description" />
                  <span>Cleaning and extracting key requirements from the job description...</span>
                </p>
              )}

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
                      disabled={isUpdatingSession || isSubmittingJD || isClearingJd}
                      className="h-7 px-2.5 text-xs text-muted-foreground hover:text-destructive cursor-pointer"
                    >
                      {isClearingJd ? (
                        <>
                          <Spinner size="xs" className="mr-1" label="Clearing JD" />
                          Clearing...
                        </>
                      ) : (
                        "Clear JD"
                      )}
                    </Button>
                  )}

                  <Button
                    type="button"
                    size="sm"
                    onClick={() => void handleSubmitOrUpdateJD()}
                    disabled={jdButtonDisabled || isClearingJd}
                    className="h-7 px-3 text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white cursor-pointer"
                  >
                    {isSubmittingJD ? (
                      <>
                        <Spinner size="xs" className="mr-1" label="Processing JD" />
                        {hasSubmittedJd ? "Updating JD..." : "Processing JD..."}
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
                  if (!session || deletingMessageIdsRef.current.has(msg.id)) return;
                  const targetKey = session.id;
                  deletingMessageIdsRef.current.add(msg.id);
                  setErrorForKey(targetKey, null);
                  void onDeleteMessage({ sessionId: targetKey, messageId: msg.id })
                    .catch((err) => {
                      const axiosLike = err as { response?: { data?: { error?: string } }; message?: string };
                      setErrorForKey(
                        targetKey,
                        axiosLike?.response?.data?.error ||
                          (err instanceof Error ? err.message : "Failed to delete Q&A.")
                      );
                    })
                    .finally(() => {
                      deletingMessageIdsRef.current.delete(msg.id);
                    });
                }}
              />
            ))}

            {pendingQuestion && (
              <div
                role="status"
                aria-label="Writing answer"
                className="relative rounded-xl border border-indigo-500/25 bg-indigo-500/5 p-4 space-y-3 overflow-hidden"
              >
                <LoadingBar className="absolute top-0 left-0 right-0 rounded-none" />
                <p className="text-sm font-semibold text-foreground leading-snug whitespace-pre-wrap">
                  {pendingQuestion}
                </p>
                <div className="rounded-lg bg-background/70 border border-indigo-500/15 p-3.5 space-y-2.5">
                  <div className="flex items-center gap-2 text-xs font-medium text-indigo-600 dark:text-indigo-400">
                    <ThinkingDots />
                    <span>Writing answer...</span>
                  </div>
                  <div className="space-y-2">
                    <Skeleton className="h-3 w-full" />
                    <Skeleton className="h-3 w-11/12" />
                    <Skeleton className="h-3 w-2/3" />
                  </div>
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
        {activeError && <ErrorBanner variant="inline" message={activeError} />}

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
              <>
                <Spinner size="md" className="mr-1.5" label="Sending question" />
                Sending...
              </>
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
            {isSubmittingJD
              ? "Profile + Processing JD..."
              : jdError
                ? hasSubmittedJd
                  ? "Profile + Saved JD (update failed)"
                  : "Profile only (JD failed)"
                : hasSubmittedJd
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
