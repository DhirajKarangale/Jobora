import { useState } from "react";
import { FileText, MessageSquareText, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Spinner } from "@/components/ui/spinner";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { DeleteAllButton } from "@/components/DeleteAllButton";
import { EmptyState } from "@/components/FeedbackStates";
import {
  SessionDeleteButton,
  SessionPanel,
  SessionPanelHeader,
  SessionPanelList,
  SessionRow,
} from "@/components/SessionPanel";
import { cn, formatRelativeTime } from "@/lib/utils";
import type { QASession } from "@/types";

interface SessionListProps {
  sessions: QASession[];
  selectedId: string | null;
  pendingSessionIds?: string[];
  onSelect: (id: string) => void;
  onNewSession: () => void;
  isCreating: boolean;
  onDelete: (sessionId: string) => Promise<unknown>;
  onDeleteAll: () => Promise<unknown>;
  isDeleting: boolean;
  deletingSessionId?: string;
  isDeletingAll: boolean;
}

export function SessionList({
  sessions,
  selectedId,
  pendingSessionIds = [],
  onSelect,
  onNewSession,
  isCreating,
  onDelete,
  onDeleteAll,
  isDeleting,
  deletingSessionId,
  isDeletingAll,
}: SessionListProps) {
  const [pendingDelete, setPendingDelete] = useState<QASession | null>(null);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deleteAllOpen, setDeleteAllOpen] = useState(false);

  const pendingSet = new Set(pendingSessionIds);

  return (
    <SessionPanel>
      <SessionPanelHeader
        title="Sessions"
        count={sessions.length}
        actions={
          <>
            <DeleteAllButton
              count={sessions.length}
              isLoading={isDeletingAll}
              disabled={sessions.length === 0 || isDeletingAll || pendingSessionIds.length > 0}
              title={
                sessions.length === 0
                  ? "No sessions to delete"
                  : pendingSessionIds.length > 0
                    ? "Wait for active answers to finish before deleting all sessions"
                    : `Delete all ${sessions.length} session(s)`
              }
              onClick={() => setDeleteAllOpen(true)}
            />
            <Button
              type="button"
              size="sm"
              onClick={onNewSession}
              disabled={isCreating || isDeletingAll}
              className="h-8 px-3 text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white cursor-pointer shrink-0"
            >
              {isCreating ? (
                <Spinner size="sm" className="mr-1" label="Creating session" />
              ) : (
                <Plus className="w-3.5 h-3.5 mr-1" />
              )}
              New Session
            </Button>
          </>
        }
      />

      <SessionPanelList>
        {sessions.length === 0 ? (
          <EmptyState
            icon={MessageSquareText}
            title="No sessions yet"
            description="Start a new session or ask a question to begin."
          />
        ) : (
          sessions.map((session) => {
            const isSelected = session.id === selectedId;
            const isRowDeleting = isDeleting && deletingSessionId === session.id;
            const isRowGenerating = pendingSet.has(session.id);

            return (
              <SessionRow
                key={session.id}
                selected={isSelected}
                onSelect={() => onSelect(session.id)}
                trailing={
                  <SessionDeleteButton
                    disabled={isDeletingAll}
                    isDeleting={isRowDeleting}
                    title="Delete session"
                    onClick={() => {
                      setPendingDelete(session);
                      setDeleteOpen(true);
                    }}
                  />
                }
              >
                <div className="flex items-start justify-between gap-2">
                  <p
                    className="text-sm font-semibold text-foreground truncate"
                    title={session.title}
                  >
                    {session.title}
                  </p>
                  <span className="text-[10px] text-muted-foreground shrink-0 pt-0.5 tabular-nums">
                    {formatRelativeTime(session.updatedAt)}
                  </span>
                </div>

                <p
                  className={cn(
                    "text-xs truncate",
                    isRowGenerating
                      ? "text-indigo-600 dark:text-indigo-400 font-medium"
                      : "text-muted-foreground"
                  )}
                >
                  {isRowGenerating
                    ? "Generating answer..."
                    : session.lastQuestion || "No questions yet"}
                </p>

                <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                  {isRowGenerating && (
                    <Badge
                      variant="outline"
                      className="text-[10px] h-4.5 px-1.5 bg-indigo-500/10 text-indigo-700 dark:text-indigo-300 border-indigo-500/25"
                    >
                      <Spinner size="xs" className="mr-1 size-2.5" label="Generating" />
                      Generating
                    </Badge>
                  )}
                  {session.hasJd && (
                    <Badge
                      variant="outline"
                      className="text-[10px] h-4.5 px-1.5 bg-indigo-500/10 text-indigo-700 dark:text-indigo-300 border-indigo-500/20"
                    >
                      <FileText className="w-2.5 h-2.5 mr-0.5" />
                      JD
                    </Badge>
                  )}
                  <span className="text-[10px] text-muted-foreground font-medium tabular-nums">
                    {session.messageCount}{" "}
                    {session.messageCount === 1 ? "answer" : "answers"}
                  </span>
                </div>
              </SessionRow>
            );
          })
        )}
      </SessionPanelList>

      <ConfirmDialog
        open={deleteOpen}
        onOpenChange={setDeleteOpen}
        variant="destructive"
        title="Delete session?"
        description="This will permanently delete this session, its job description, and all saved questions and answers. This action cannot be undone."
        details={
          pendingDelete && (
            <div className="space-y-1">
              <p className="font-semibold text-foreground break-words">
                {pendingDelete.title}
              </p>
              <p className="text-[11px] text-muted-foreground">
                {pendingDelete.messageCount}{" "}
                {pendingDelete.messageCount === 1 ? "Q&A pair" : "Q&A pairs"}
                {pendingDelete.hasJd ? " · Includes JD" : ""}
              </p>
            </div>
          )
        }
        confirmLabel="Delete Session"
        loadingLabel="Deleting..."
        isLoading={
          isDeleting && Boolean(pendingDelete) && deletingSessionId === pendingDelete?.id
        }
        onConfirm={() => {
          if (!pendingDelete) return;
          return onDelete(pendingDelete.id);
        }}
      />

      <ConfirmDialog
        open={deleteAllOpen}
        onOpenChange={setDeleteAllOpen}
        variant="destructive"
        title="Delete all Q&A sessions?"
        description="This will permanently delete all sessions, their job descriptions, and all saved questions and answers. This action cannot be undone."
        details={
          <p className="font-semibold text-foreground">
            {sessions.length} {sessions.length === 1 ? "session" : "sessions"} will be deleted
          </p>
        }
        confirmLabel={`Delete All (${sessions.length})`}
        loadingLabel="Deleting..."
        isLoading={isDeletingAll}
        onConfirm={onDeleteAll}
      />
    </SessionPanel>
  );
}
