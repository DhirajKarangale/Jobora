import { useState } from "react";
import {
  FileText,
  MessageSquareText,
  Plus,
  Trash2,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Spinner } from "@/components/ui/spinner";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import type { QASession } from "@/types";
import { cn } from "@/lib/utils";

interface SessionListProps {
  sessions: QASession[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  onNewSession: () => void;
  isCreating: boolean;
  onDelete: (sessionId: string) => Promise<unknown>;
  isDeleting: boolean;
  deletingSessionId?: string;
}

function formatRelativeTime(iso: string | null): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const diffMs = Date.now() - date.getTime();
  const diffMin = Math.floor(diffMs / 60000);
  if (diffMin < 1) return "Just now";
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  const diffDay = Math.floor(diffHr / 24);
  if (diffDay < 7) return `${diffDay}d ago`;
  return date.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

export function SessionList({
  sessions,
  selectedId,
  onSelect,
  onNewSession,
  isCreating,
  onDelete,
  isDeleting,
  deletingSessionId,
}: SessionListProps) {
  const [pendingDelete, setPendingDelete] = useState<QASession | null>(null);
  const [deleteOpen, setDeleteOpen] = useState(false);

  return (
    <div className="bg-card border border-border rounded-xl shadow-sm flex flex-col h-full min-h-[300px] overflow-hidden">
      <div className="p-3.5 border-b border-border/60 flex items-center justify-between gap-2 shrink-0">
        <div className="min-w-0">
          <h2 className="text-sm font-bold tracking-tight truncate">
            Sessions
            <span className="ml-1.5 text-xs font-medium text-muted-foreground">
              ({sessions.length})
            </span>
          </h2>
        </div>

        <Button
          type="button"
          size="sm"
          onClick={onNewSession}
          disabled={isCreating}
          className="h-8 px-3 text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white cursor-pointer shrink-0"
        >
          {isCreating ? (
            <Spinner size="sm" className="mr-1" label="Creating session" />
          ) : (
            <Plus className="w-3.5 h-3.5 mr-1" />
          )}
          New Session
        </Button>
      </div>

      <div className="flex-1 overflow-y-auto divide-y divide-border/50">
        {sessions.length === 0 ? (
          <div className="p-8 text-center text-muted-foreground space-y-2">
            <MessageSquareText className="w-8 h-8 mx-auto text-indigo-500/30" />
            <p className="text-sm font-medium">No sessions yet</p>
            <p className="text-xs">Start a new session or ask a question to begin.</p>
          </div>
        ) : (
          sessions.map((session) => {
            const isSelected = session.id === selectedId;
            const isRowDeleting = isDeleting && deletingSessionId === session.id;

            return (
              <div
                key={session.id}
                className={cn(
                  "flex items-stretch transition-colors group",
                  isSelected
                    ? "bg-indigo-500/8 border-l-4 border-l-indigo-500"
                    : "hover:bg-muted/30 border-l-4 border-l-transparent"
                )}
              >
                <button
                  type="button"
                  onClick={() => onSelect(session.id)}
                  className="flex-1 min-w-0 text-left p-3.5 cursor-pointer space-y-1.5"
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

                  <p className="text-xs text-muted-foreground truncate">
                    {session.lastQuestion || "No questions yet"}
                  </p>

                  <div className="flex items-center gap-1.5 pt-0.5">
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
                </button>

                <div className="flex items-center pr-2">
                  <button
                    type="button"
                    disabled={isRowDeleting}
                    onClick={(e) => {
                      e.stopPropagation();
                      setPendingDelete(session);
                      setDeleteOpen(true);
                    }}
                    title="Delete session"
                    className="p-1.5 rounded-lg text-muted-foreground/70 hover:text-destructive hover:bg-destructive/10 transition-colors cursor-pointer disabled:opacity-45"
                  >
                    {isRowDeleting ? (
                      <Spinner size="sm" label="Deleting session" />
                    ) : (
                      <Trash2 className="w-3.5 h-3.5" />
                    )}
                  </button>
                </div>
              </div>
            );
          })
        )}
      </div>

      <ConfirmDialog
        open={deleteOpen}
        onOpenChange={setDeleteOpen}
        variant="destructive"
        title="Delete session?"
        description="This will permanently delete this session, its job description, and all saved questions and answers."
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
    </div>
  );
}
