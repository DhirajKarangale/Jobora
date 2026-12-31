import * as React from "react";
import {
  Bot,
  Check,
  Eraser,
  Pencil,
  Plus,
  Send,
  ShieldAlert,
  Sparkles,
  User,
  X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Spinner } from "@/components/ui/spinner";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { DeleteAllButton } from "@/components/DeleteAllButton";
import { EmptyState, ErrorBanner } from "@/components/FeedbackStates";
import { ListPanelSkeleton } from "@/components/LoadingState";
import {
  SessionDeleteButton,
  SessionPanel,
  SessionPanelHeader,
  SessionPanelList,
  SessionRow,
} from "@/components/SessionPanel";
import {
  useProfileChatSessionDetail,
  useProfileChatSessions,
  type ProfileChatSession,
} from "@/api/profileChat";
import { cn, formatRelativeTime, getApiErrorMessage } from "@/lib/utils";
import { MarkdownRenderer } from "./MarkdownRenderer";
import { ProfileChatChangeCard } from "./ProfileChatChangeCard";

const ACTIVE_SESSION_STORAGE_KEY = "jobora.profileChat.activeSessionId";
const ALWAYS_CONFIRM_STORAGE_KEY = "jobora.profileChat.alwaysConfirm";

const STARTER_PROMPTS = [
  "Summarize my profile health, key strengths, and any warnings.",
  "Show my current salary, notice period, and expected CTC.",
  "List my projects, achievements, and generated resumes.",
  "What are my current job preferences, tracks, and blacklisted companies?",
];

function readStoredString(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function writeStoredString(key: string, value: string | null): void {
  try {
    if (value === null) window.localStorage.removeItem(key);
    else window.localStorage.setItem(key, value);
  } catch {
    // Ignore storage quota/privacy errors
  }
}

interface ProfileChatTabProps {
  profileHash?: string | null;
  onProfileUpdated?: () => void;
}

export function ProfileChatTab({ profileHash, onProfileUpdated }: ProfileChatTabProps) {
  const {
    sessions,
    isLoading: isLoadingSessions,
    error: sessionsError,
    refetch: refetchSessions,
    createSession,
    renameSession,
    isRenaming,
    deleteSession,
    isDeleting,
    deletingSessionId,
    deleteAllSessions,
    isDeletingAll,
  } = useProfileChatSessions();

  const [selectedId, setSelectedId] = React.useState<string | null>(() =>
    readStoredString(ACTIVE_SESSION_STORAGE_KEY)
  );
  const [draftMode, setDraftMode] = React.useState(false);
  const [draftText, setDraftText] = React.useState("");
  const [alwaysConfirm, setAlwaysConfirm] = React.useState<boolean>(
    () => readStoredString(ALWAYS_CONFIRM_STORAGE_KEY) === "1"
  );
  const [pendingSessionIds, setPendingSessionIds] = React.useState<string[]>([]);
  const [optimisticDraftMessages, setOptimisticDraftMessages] = React.useState<Record<string, string>>({});
  const [actionError, setActionError] = React.useState<string | null>(null);

  const [editingTitle, setEditingTitle] = React.useState(false);
  const [titleDraft, setTitleDraft] = React.useState("");

  const [pendingDelete, setPendingDelete] = React.useState<ProfileChatSession | null>(null);
  const [deleteOpen, setDeleteOpen] = React.useState(false);
  const [deleteAllOpen, setDeleteAllOpen] = React.useState(false);
  const [clearOpen, setClearOpen] = React.useState(false);

  const scrollEndRef = React.useRef<HTMLDivElement | null>(null);
  const textareaRef = React.useRef<HTMLTextAreaElement | null>(null);

  const effectiveSelectedId = React.useMemo(() => {
    if (draftMode) return null;
    if (selectedId && sessions.some((s) => s.id === selectedId)) {
      return selectedId;
    }
    return sessions[0]?.id ?? null;
  }, [draftMode, selectedId, sessions]);

  const activeSessionIdRef = React.useRef<string | null>(effectiveSelectedId);
  React.useEffect(() => {
    activeSessionIdRef.current = effectiveSelectedId;
    writeStoredString(ACTIVE_SESSION_STORAGE_KEY, draftMode ? null : effectiveSelectedId);
  }, [effectiveSelectedId, draftMode]);

  React.useEffect(() => {
    writeStoredString(ALWAYS_CONFIRM_STORAGE_KEY, alwaysConfirm ? "1" : "0");
  }, [alwaysConfirm]);

  const {
    session: activeSession,
    isLoading: isLoadingDetail,
    error: detailError,
    refetch: refetchDetail,
    sendMessage,
    confirmProposal,
    isConfirming,
    confirmingMessageId,
    cancelProposal,
    isCancelling,
    cancellingMessageId,
    clearMessages,
    isClearing,
  } = useProfileChatSessionDetail(effectiveSelectedId);

  // Reset inline title editor when switching sessions
  React.useEffect(() => {
    setEditingTitle(false);
    setTitleDraft(activeSession?.title ?? "");
  }, [effectiveSelectedId, activeSession?.title]);

  const isActivePending = effectiveSelectedId ? pendingSessionIds.includes(effectiveSelectedId) : false;
  const optimisticUserMsg = effectiveSelectedId ? optimisticDraftMessages[effectiveSelectedId] : undefined;

  // Auto-scroll to bottom on new messages
  React.useEffect(() => {
    scrollEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [activeSession?.messages?.length, isActivePending, optimisticUserMsg]);

  const addPending = (id: string) =>
    setPendingSessionIds((prev) => (prev.includes(id) ? prev : [...prev, id]));
  const removePending = (id: string) =>
    setPendingSessionIds((prev) => prev.filter((x) => x !== id));

  const handleSelectSession = (id: string) => {
    setDraftMode(false);
    setSelectedId(id);
    setActionError(null);
  };

  const handleNewSession = () => {
    setDraftMode(true);
    setSelectedId(null);
    setActionError(null);
    setTimeout(() => textareaRef.current?.focus(), 20);
  };

  const handleSend = async (rawOverride?: string) => {
    const text = (rawOverride ?? draftText).trim();
    if (!text) return;
    if (isActivePending) return;

    setActionError(null);
    if (rawOverride === undefined) setDraftText("");

    let targetId = effectiveSelectedId;
    try {
      // Automatically create and persist a new session when conversation starts in draft mode
      if (!targetId) {
        const created = await createSession({ firstMessage: text });
        targetId = created.id;
        setDraftMode(false);
        setSelectedId(created.id);
      }

      addPending(targetId);
      setOptimisticDraftMessages((prev) => ({ ...prev, [targetId!]: text }));

      const res = await sendMessage({
        sessionId: targetId,
        message: text,
        alwaysConfirm,
      });

      if (res.profileUpdated) {
        onProfileUpdated?.();
      }
    } catch (err) {
      setActionError(getApiErrorMessage(err, "Failed to send message."));
      // If user is still on the same view, restore text so nothing is lost
      if (rawOverride === undefined) {
        setDraftText(text);
      }
    } finally {
      if (targetId) {
        removePending(targetId);
        setOptimisticDraftMessages((prev) => {
          const next = { ...prev };
          delete next[targetId!];
          return next;
        });
      }
    }
  };

  const handleConfirm = async (messageId: string) => {
    if (!effectiveSelectedId) return;
    setActionError(null);
    try {
      const res = await confirmProposal({ sessionId: effectiveSelectedId, messageId });
      if (res.profileUpdated) {
        onProfileUpdated?.();
      }
    } catch (err) {
      setActionError(getApiErrorMessage(err, "Failed to apply confirmed changes."));
    }
  };

  const handleCancel = async (messageId: string) => {
    if (!effectiveSelectedId) return;
    setActionError(null);
    try {
      await cancelProposal({ sessionId: effectiveSelectedId, messageId });
    } catch (err) {
      setActionError(getApiErrorMessage(err, "Failed to cancel proposal."));
    }
  };

  const handleSaveTitle = async () => {
    if (!effectiveSelectedId) return;
    const clean = titleDraft.trim();
    if (!clean) {
      setEditingTitle(false);
      setTitleDraft(activeSession?.title ?? "");
      return;
    }
    try {
      await renameSession({ sessionId: effectiveSelectedId, title: clean });
      setEditingTitle(false);
    } catch (err) {
      setActionError(getApiErrorMessage(err, "Failed to rename session."));
    }
  };

  const handleDeleteSession = async (sessionId: string) => {
    await deleteSession(sessionId);
    if (selectedId === sessionId) {
      setSelectedId(null);
      writeStoredString(ACTIVE_SESSION_STORAGE_KEY, null);
    }
  };

  const handleDeleteAllSessions = async () => {
    await deleteAllSessions();
    setSelectedId(null);
    setDraftMode(false);
    setPendingSessionIds([]);
    writeStoredString(ACTIVE_SESSION_STORAGE_KEY, null);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void handleSend();
    }
  };

  const messages = activeSession?.messages ?? [];
  const showEmptyDraft = draftMode || (!effectiveSelectedId && sessions.length === 0) || (messages.length === 0 && !isActivePending && !isLoadingDetail);
  const displayHash = profileHash || activeSession?.messages.slice().reverse().find((m) => m.profileHashAfter)?.profileHashAfter || null;

  return (
    <div className="space-y-3">
      {sessionsError && (
        <ErrorBanner
          message={`Failed to load profile chat sessions: ${getApiErrorMessage(sessionsError)}`}
          onRetry={() => void refetchSessions()}
        />
      )}

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-stretch xl:h-[calc(100vh-210px)] xl:min-h-[560px]">
        {/* Sessions Sidebar */}
        <div className="xl:col-span-4 h-full min-h-[260px]">
          {isLoadingSessions ? (
            <ListPanelSkeleton rows={5} hasAction />
          ) : (
            <SessionPanel>
              <SessionPanelHeader
                title="Chats"
                count={sessions.length}
                actions={
                  <>
                    <DeleteAllButton
                      count={sessions.length}
                      isLoading={isDeletingAll}
                      disabled={sessions.length === 0 || isDeletingAll || pendingSessionIds.length > 0}
                      title={
                        sessions.length === 0
                          ? "No chats to delete"
                          : pendingSessionIds.length > 0
                            ? "Wait for active replies to finish"
                            : `Delete all ${sessions.length} chat(s)`
                      }
                      onClick={() => setDeleteAllOpen(true)}
                    />
                    <Button
                      type="button"
                      size="sm"
                      onClick={handleNewSession}
                      disabled={isDeletingAll}
                      className="h-8 px-2.5 text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white cursor-pointer shrink-0"
                    >
                      <Plus className="w-3.5 h-3.5 mr-1" />
                      New Chat
                    </Button>
                  </>
                }
              />

              <SessionPanelList>
                {sessions.length === 0 ? (
                  <EmptyState
                    icon={Sparkles}
                    title="No chat sessions yet"
                    description="Ask a question or request a profile update to automatically start a persistent session."
                  />
                ) : (
                  sessions.map((session) => {
                    const isSelected = !draftMode && session.id === effectiveSelectedId;
                    const isRowDeleting = isDeleting && deletingSessionId === session.id;
                    const isRowPending = pendingSessionIds.includes(session.id);

                    return (
                      <SessionRow
                        key={session.id}
                        selected={isSelected}
                        onSelect={() => handleSelectSession(session.id)}
                        trailing={
                          <SessionDeleteButton
                            disabled={isDeletingAll}
                            isDeleting={isRowDeleting}
                            title="Delete chat session"
                            onClick={() => {
                              setPendingDelete(session);
                              setDeleteOpen(true);
                            }}
                          />
                        }
                      >
                        <div className="flex items-start justify-between gap-2">
                          <p className="text-xs font-semibold text-foreground truncate" title={session.title}>
                            {session.title}
                          </p>
                          <span className="text-[10px] text-muted-foreground shrink-0 pt-0.5 tabular-nums">
                            {formatRelativeTime(session.updatedAt)}
                          </span>
                        </div>

                        <p
                          className={cn(
                            "text-[11px] truncate",
                            isRowPending ? "text-indigo-600 dark:text-indigo-400 font-medium" : "text-muted-foreground"
                          )}
                        >
                          {isRowPending
                            ? "Thinking & checking profile..."
                            : session.lastMessagePreview || "No messages yet"}
                        </p>

                        <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                          {isRowPending && (
                            <Badge
                              variant="outline"
                              className="text-[10px] h-4.5 px-1.5 bg-indigo-500/10 text-indigo-700 dark:text-indigo-300 border-indigo-500/25"
                            >
                              <Spinner size="xs" className="mr-1 size-2.5" label="Working" />
                              Working
                            </Badge>
                          )}
                          {session.pendingCount > 0 && (
                            <Badge
                              variant="outline"
                              className="text-[10px] h-4.5 px-1.5 bg-amber-500/10 text-amber-800 dark:text-amber-300 border-amber-500/30"
                            >
                              <ShieldAlert className="w-2.5 h-2.5 mr-0.5" />
                              {session.pendingCount} pending
                            </Badge>
                          )}
                          <span className="text-[10px] text-muted-foreground tabular-nums">
                            {session.messageCount} {session.messageCount === 1 ? "msg" : "msgs"}
                          </span>
                        </div>
                      </SessionRow>
                    );
                  })
                )}
              </SessionPanelList>
            </SessionPanel>
          )}
        </div>

        {/* Chat Workspace */}
        <div className="xl:col-span-8 h-full min-h-[500px] bg-card border border-border rounded-xl shadow-sm flex flex-col overflow-hidden">
          {/* Header */}
          <div className="px-4 py-3 border-b border-border/60 flex items-center justify-between gap-2 shrink-0 bg-muted/20">
            <div className="flex items-center gap-2 min-w-0 flex-1">
              <div className="w-7 h-7 rounded-lg bg-indigo-500/10 border border-indigo-500/20 flex items-center justify-center shrink-0">
                <Sparkles className="w-3.5 h-3.5 text-indigo-600 dark:text-indigo-400" />
              </div>

              {activeSession && !draftMode ? (
                editingTitle ? (
                  <div className="flex items-center gap-1.5 flex-1 min-w-0">
                    <Input
                      value={titleDraft}
                      onChange={(e) => setTitleDraft(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") void handleSaveTitle();
                        if (e.key === "Escape") {
                          setEditingTitle(false);
                          setTitleDraft(activeSession.title);
                        }
                      }}
                      className="h-7 text-xs max-w-xs"
                      autoFocus
                    />
                    <Button
                      type="button"
                      size="sm"
                      variant="ghost"
                      disabled={isRenaming}
                      onClick={() => void handleSaveTitle()}
                      className="h-7 w-7 p-0 cursor-pointer"
                    >
                      <Check className="w-3.5 h-3.5 text-emerald-600" />
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="ghost"
                      onClick={() => {
                        setEditingTitle(false);
                        setTitleDraft(activeSession.title);
                      }}
                      className="h-7 w-7 p-0 cursor-pointer"
                    >
                      <X className="w-3.5 h-3.5" />
                    </Button>
                  </div>
                ) : (
                  <div className="flex items-center gap-1.5 min-w-0">
                    <h2 className="text-sm font-bold tracking-tight truncate" title={activeSession.title}>
                      {activeSession.title}
                    </h2>
                    <button
                      type="button"
                      onClick={() => {
                        setTitleDraft(activeSession.title);
                        setEditingTitle(true);
                      }}
                      title="Rename chat"
                      className="p-1 rounded text-muted-foreground/70 hover:text-foreground hover:bg-muted cursor-pointer shrink-0"
                    >
                      <Pencil className="w-3 h-3" />
                    </button>
                  </div>
                )
              ) : (
                <div className="min-w-0">
                  <h2 className="text-sm font-bold tracking-tight">New Profile Chat</h2>
                  <p className="text-[11px] text-muted-foreground truncate">
                    Ask anything or request edits — a persistent session is created automatically.
                  </p>
                </div>
              )}
            </div>

            <div className="flex items-center gap-2 shrink-0">
              {displayHash && (
                <Badge
                  variant="outline"
                  className="hidden sm:inline-flex text-[10px] font-mono h-5 px-2 text-muted-foreground"
                  title={`Live profile hash: ${displayHash}`}
                >
                  #{displayHash.slice(0, 7)}
                </Badge>
              )}
              {activeSession && !draftMode && messages.length > 0 && (
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={isClearing || isActivePending}
                  onClick={() => setClearOpen(true)}
                  className="h-7 px-2 text-[11px] cursor-pointer"
                  title="Clear messages in this session"
                >
                  <Eraser className="w-3 h-3 mr-1" />
                  Clear
                </Button>
              )}
            </div>
          </div>

          {detailError && (
            <div className="p-3 border-b border-border/50">
              <ErrorBanner
                message={`Failed to load chat history: ${getApiErrorMessage(detailError)}`}
                onRetry={() => void refetchDetail()}
              />
            </div>
          )}

          {actionError && (
            <div className="mx-4 mt-3 rounded-lg border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive flex items-center justify-between gap-2">
              <span className="break-words min-w-0">{actionError}</span>
              <button
                type="button"
                onClick={() => setActionError(null)}
                className="underline opacity-80 hover:opacity-100 shrink-0 cursor-pointer"
              >
                Dismiss
              </button>
            </div>
          )}

          {/* Message Stream */}
          <div className="flex-1 overflow-y-auto px-4 py-4 space-y-4 custom-scrollbar">
            {isLoadingDetail && !draftMode && effectiveSelectedId ? (
              <div className="flex items-center justify-center py-12 text-xs text-muted-foreground gap-2">
                <Spinner size="sm" />
                Loading conversation history...
              </div>
            ) : showEmptyDraft ? (
              <div className="h-full flex flex-col items-center justify-center text-center max-w-xl mx-auto py-8 px-2 space-y-5">
                <div className="w-12 h-12 rounded-2xl bg-indigo-500/10 border border-indigo-500/20 flex items-center justify-center">
                  <Sparkles className="w-6 h-6 text-indigo-600 dark:text-indigo-400" />
                </div>
                <div className="space-y-1.5">
                  <h3 className="text-base font-bold tracking-tight text-foreground">
                    Manage your profile with natural language
                  </h3>
                  <p className="text-xs text-muted-foreground leading-relaxed">
                    Query any detail across your core data, private fields, projects, experience, skills,
                    salary, notice period, preferences, rules, templates, and created resumes. Changes are
                    synchronized across all related files, verified on disk, and require your confirmation
                    for destructive or sensitive updates.
                  </p>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 w-full">
                  {STARTER_PROMPTS.map((prompt) => (
                    <button
                      key={prompt}
                      type="button"
                      onClick={() => void handleSend(prompt)}
                      className="text-left rounded-xl border border-border/70 bg-muted/25 hover:bg-indigo-500/8 hover:border-indigo-500/30 px-3 py-2.5 text-xs text-foreground/85 transition-colors cursor-pointer"
                    >
                      {prompt}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              <>
                {messages.map((msg) => {
                  const isUser = msg.role === "user";
                  return (
                    <div
                      key={msg.id}
                      className={cn("flex gap-2.5 items-start", isUser ? "justify-end" : "justify-start")}
                    >
                      {!isUser && (
                        <div className="w-7 h-7 rounded-lg bg-indigo-500/10 border border-indigo-500/20 flex items-center justify-center shrink-0 mt-0.5">
                          <Bot className="w-3.5 h-3.5 text-indigo-600 dark:text-indigo-400" />
                        </div>
                      )}

                      <div
                        className={cn(
                          "min-w-0 max-w-[92%] sm:max-w-[86%] rounded-2xl px-3.5 py-2.5 border",
                          isUser
                            ? "bg-indigo-600 text-white border-indigo-600 rounded-tr-sm"
                            : "bg-muted/35 text-foreground border-border/70 rounded-tl-sm"
                        )}
                      >
                        {isUser ? (
                          <p className="text-xs sm:text-[13px] whitespace-pre-wrap break-words leading-relaxed">
                            {msg.content}
                          </p>
                        ) : (
                          <>
                            <MarkdownRenderer content={msg.content} />
                            {msg.metadata && (
                              <ProfileChatChangeCard
                                metadata={msg.metadata}
                                onConfirm={
                                  msg.metadata.status === "pending_confirmation"
                                    ? () => void handleConfirm(msg.id)
                                    : undefined
                                }
                                onCancel={
                                  msg.metadata.status === "pending_confirmation"
                                    ? () => void handleCancel(msg.id)
                                    : undefined
                                }
                                isConfirming={isConfirming && confirmingMessageId === msg.id}
                                isCancelling={isCancelling && cancellingMessageId === msg.id}
                              />
                            )}
                          </>
                        )}
                        <div
                          className={cn(
                            "mt-1.5 text-[10px] flex items-center gap-2",
                            isUser ? "text-white/70 justify-end" : "text-muted-foreground"
                          )}
                        >
                          <span>{formatRelativeTime(msg.createdAt)}</span>
                          {!isUser && msg.profileHashAfter && (
                            <span className="font-mono opacity-75">#{msg.profileHashAfter.slice(0, 7)}</span>
                          )}
                        </div>
                      </div>

                      {isUser && (
                        <div className="w-7 h-7 rounded-lg bg-muted border border-border flex items-center justify-center shrink-0 mt-0.5">
                          <User className="w-3.5 h-3.5 text-muted-foreground" />
                        </div>
                      )}
                    </div>
                  );
                })}

                {isActivePending && (
                  <>
                    {optimisticUserMsg && !messages.some((m) => m.role === "user" && m.content === optimisticUserMsg) && (
                      <div className="flex gap-2.5 items-start justify-end">
                        <div className="min-w-0 max-w-[86%] rounded-2xl rounded-tr-sm px-3.5 py-2.5 border bg-indigo-600 text-white border-indigo-600">
                          <p className="text-xs sm:text-[13px] whitespace-pre-wrap break-words leading-relaxed">
                            {optimisticUserMsg}
                          </p>
                        </div>
                        <div className="w-7 h-7 rounded-lg bg-muted border border-border flex items-center justify-center shrink-0 mt-0.5">
                          <User className="w-3.5 h-3.5 text-muted-foreground" />
                        </div>
                      </div>
                    )}
                    <div className="flex gap-2.5 items-start">
                      <div className="w-7 h-7 rounded-lg bg-indigo-500/10 border border-indigo-500/20 flex items-center justify-center shrink-0 mt-0.5">
                        <Spinner size="xs" />
                      </div>
                      <div className="rounded-2xl rounded-tl-sm px-3.5 py-2.5 border border-border/70 bg-muted/35 text-xs text-muted-foreground">
                        Reading live profile data and checking cross-file references...
                      </div>
                    </div>
                  </>
                )}
              </>
            )}
            <div ref={scrollEndRef} />
          </div>

          {/* Sticky Composer */}
          <div className="p-3 border-t border-border/60 bg-muted/20 space-y-2 shrink-0">
            <div className="flex items-end gap-2">
              <Textarea
                ref={textareaRef}
                value={draftText}
                onChange={(e) => setDraftText(e.target.value)}
                onKeyDown={handleKeyDown}
                placeholder="Ask about your profile, or describe a change (e.g. add a skill, update expected CTC, edit a project, change notice period)..."
                rows={2}
                disabled={isActivePending}
                className="min-h-[54px] max-h-[160px] resize-y text-xs sm:text-[13px] bg-background"
              />
              <Button
                type="button"
                disabled={!draftText.trim() || isActivePending}
                onClick={() => void handleSend()}
                className="h-[54px] px-4 bg-indigo-600 hover:bg-indigo-700 text-white cursor-pointer shrink-0"
              >
                {isActivePending ? (
                  <Spinner size="sm" label="Sending" />
                ) : (
                  <Send className="w-4 h-4" />
                )}
              </Button>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-muted-foreground px-0.5">
              <label className="inline-flex items-center gap-1.5 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={alwaysConfirm}
                  onChange={(e) => setAlwaysConfirm(e.target.checked)}
                  className="accent-indigo-600 rounded"
                />
                <span>Always preview & confirm changes before applying</span>
              </label>
              <span>Enter to send · Shift+Enter for new line</span>
            </div>
          </div>
        </div>
      </div>

      <ConfirmDialog
        open={deleteOpen}
        onOpenChange={setDeleteOpen}
        variant="destructive"
        title="Delete chat session?"
        description="This will permanently delete this conversation history. Your profile data will not be changed."
        details={
          pendingDelete && (
            <div className="space-y-1">
              <p className="font-semibold text-foreground break-words">{pendingDelete.title}</p>
              <p className="text-[11px] text-muted-foreground">
                {pendingDelete.messageCount} {pendingDelete.messageCount === 1 ? "message" : "messages"}
              </p>
            </div>
          )
        }
        confirmLabel="Delete Chat"
        loadingLabel="Deleting..."
        isLoading={isDeleting && Boolean(pendingDelete) && deletingSessionId === pendingDelete?.id}
        onConfirm={() => {
          if (!pendingDelete) return;
          return handleDeleteSession(pendingDelete.id);
        }}
      />

      <ConfirmDialog
        open={deleteAllOpen}
        onOpenChange={setDeleteAllOpen}
        variant="destructive"
        title="Delete all profile chats?"
        description="This will permanently delete all saved chat sessions. Your profile data will not be affected."
        details={
          <p className="font-semibold text-foreground">
            {sessions.length} {sessions.length === 1 ? "chat" : "chats"} will be deleted
          </p>
        }
        confirmLabel={`Delete All (${sessions.length})`}
        loadingLabel="Deleting..."
        isLoading={isDeletingAll}
        onConfirm={handleDeleteAllSessions}
      />

      <ConfirmDialog
        open={clearOpen}
        onOpenChange={setClearOpen}
        variant="destructive"
        title="Clear chat history?"
        description="This removes all messages inside the current session. Your profile data will not be changed."
        confirmLabel="Clear Messages"
        loadingLabel="Clearing..."
        isLoading={isClearing}
        onConfirm={async () => {
          if (!effectiveSelectedId) return;
          await clearMessages(effectiveSelectedId);
        }}
      />
    </div>
  );
}
