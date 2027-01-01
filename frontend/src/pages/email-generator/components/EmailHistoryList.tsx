import { useState } from "react";
import { AlertCircle, FileText, Mail, Plus } from "lucide-react";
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
import type { EmailGeneration } from "@/types";

interface EmailHistoryListProps {
  emails: EmailGeneration[];
  selectedId: string | null;
  onSelect: (email: EmailGeneration) => void;
  onNewEmail: () => void;
  onDelete: (id: string) => Promise<unknown>;
  onDeleteAll: () => Promise<unknown>;
  isDeleting: boolean;
  deletingId?: string;
  isDeletingAll: boolean;
  isRetrying?: boolean;
  retryingId?: string;
}

export function EmailHistoryList({
  emails,
  selectedId,
  onSelect,
  onNewEmail,
  onDelete,
  onDeleteAll,
  isDeleting,
  deletingId,
  isDeletingAll,
  isRetrying = false,
  retryingId,
}: EmailHistoryListProps) {
  const [pendingDelete, setPendingDelete] = useState<EmailGeneration | null>(null);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deleteAllOpen, setDeleteAllOpen] = useState(false);

  return (
    <SessionPanel className="min-h-[280px]">
      <SessionPanelHeader
        title="Sessions"
        count={emails.length}
        actions={
          <>
            <DeleteAllButton
              count={emails.length}
              isLoading={isDeletingAll}
              disabled={emails.length === 0 || isDeletingAll}
              title={
                emails.length === 0
                  ? "No sessions to delete"
                  : `Delete all ${emails.length} email session(s)`
              }
              onClick={() => setDeleteAllOpen(true)}
            />
            <Button
              type="button"
              size="sm"
              onClick={onNewEmail}
              disabled={isDeletingAll}
              className="h-8 px-3 text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white cursor-pointer shrink-0"
            >
              <Plus className="w-3.5 h-3.5 mr-1" />
              New Email
            </Button>
          </>
        }
      />

      <SessionPanelList>
        {emails.length === 0 ? (
          <EmptyState
            icon={Mail}
            title="No sessions yet"
            description="Generated email sessions will appear here."
          />
        ) : (
          emails.map((email) => {
            const isSelected = email.id === selectedId;
            const isRowDeleting = isDeleting && deletingId === email.id;
            const isRowRetrying = isRetrying && retryingId === email.id;
            const isRowGenerating = email.status === "generating" || isRowRetrying;
            const isRowFailed = email.status === "failed" && !isRowRetrying;

            const previewText = isRowRetrying
              ? "Retrying email generation..."
              : isRowGenerating
                ? "Generating email..."
                : isRowFailed
                  ? email.errorMessage || "Generation failed"
                  : email.subject;

            const isOptimistic = email.id.startsWith("pending-");
            return (
              <SessionRow
                key={email.id}
                selected={isSelected}
                onSelect={() => onSelect(email)}
                trailing={
                  !isOptimistic ? (
                    <SessionDeleteButton
                      disabled={isDeletingAll}
                      isDeleting={isRowDeleting}
                      title="Delete session"
                      onClick={() => {
                        setPendingDelete(email);
                        setDeleteOpen(true);
                      }}
                    />
                  ) : undefined
                }
              >
                <div className="flex items-start justify-between gap-2">
                  <p
                    className="text-sm font-semibold text-foreground truncate"
                    title={email.title}
                  >
                    {email.title}
                  </p>
                  <span className="text-[10px] text-muted-foreground shrink-0 pt-0.5 tabular-nums">
                    {formatRelativeTime(email.createdAt)}
                  </span>
                </div>

                <p
                  className={cn(
                    "text-xs truncate",
                    isRowGenerating
                      ? "text-indigo-600 dark:text-indigo-400 font-medium"
                      : isRowFailed
                        ? "text-destructive"
                        : "text-muted-foreground"
                  )}
                  title={previewText}
                >
                  {previewText}
                </p>

                <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                  {isRowGenerating && (
                    <Badge
                      variant="outline"
                      className="text-[10px] h-4.5 px-1.5 bg-indigo-500/10 text-indigo-700 dark:text-indigo-300 border-indigo-500/25"
                    >
                      <Spinner size="xs" className="mr-1 size-2.5" label="Generating" />
                      {isRowRetrying ? "Retrying" : "Generating"}
                    </Badge>
                  )}
                  {isRowFailed && (
                    <Badge
                      variant="outline"
                      className="text-[10px] h-4.5 px-1.5 bg-destructive/10 text-destructive border-destructive/25"
                    >
                      <AlertCircle className="w-2.5 h-2.5 mr-1" />
                      Failed
                    </Badge>
                  )}
                  {email.hasJd && (
                    <Badge
                      variant="outline"
                      className="text-[10px] h-4.5 px-1.5 bg-indigo-500/10 text-indigo-700 dark:text-indigo-300 border-indigo-500/20"
                    >
                      <FileText className="w-2.5 h-2.5 mr-0.5" />
                      JD
                    </Badge>
                  )}
                  {email.suggestedResume && (
                    <Badge
                      variant="outline"
                      className="text-[10px] h-4.5 px-1.5 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/20"
                    >
                      {email.suggestedResume.track} Resume
                    </Badge>
                  )}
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
        title="Delete email session?"
        description="This will permanently delete this session and its saved data. This action cannot be undone."
        details={
          pendingDelete && (
            <div className="space-y-1">
              <p className="font-semibold text-foreground break-words">
                {pendingDelete.title}
              </p>
              {pendingDelete.subject && (
                <p className="text-[11px] text-muted-foreground break-words">
                  {pendingDelete.subject}
                </p>
              )}
            </div>
          )
        }
        confirmLabel="Delete Session"
        loadingLabel="Deleting..."
        isLoading={
          isDeleting && Boolean(pendingDelete) && deletingId === pendingDelete?.id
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
        title="Delete all email sessions?"
        description="This will permanently delete all saved email sessions and their generated content. This action cannot be undone."
        details={
          <p className="font-semibold text-foreground">
            {emails.length} {emails.length === 1 ? "session" : "sessions"} will be deleted
          </p>
        }
        confirmLabel={`Delete All (${emails.length})`}
        loadingLabel="Deleting..."
        isLoading={isDeletingAll}
        onConfirm={onDeleteAll}
      />
    </SessionPanel>
  );
}
