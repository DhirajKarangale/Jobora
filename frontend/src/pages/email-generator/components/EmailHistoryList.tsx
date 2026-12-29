import { useState } from "react";
import { AlertCircle, FileText, Mail, Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Spinner } from "@/components/ui/spinner";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import type { EmailGeneration } from "@/types";
import { cn } from "@/lib/utils";

interface EmailHistoryListProps {
  emails: EmailGeneration[];
  selectedId: string | null;
  onSelect: (email: EmailGeneration) => void;
  onNewEmail: () => void;
  onDelete: (id: string) => Promise<unknown>;
  isDeleting: boolean;
  deletingId?: string;
  isRetrying?: boolean;
  retryingId?: string;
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

export function EmailHistoryList({
  emails,
  selectedId,
  onSelect,
  onNewEmail,
  onDelete,
  isDeleting,
  deletingId,
  isRetrying = false,
  retryingId,
}: EmailHistoryListProps) {
  const [pendingDelete, setPendingDelete] = useState<EmailGeneration | null>(null);
  const [deleteOpen, setDeleteOpen] = useState(false);

  return (
    <div className="bg-card border border-border rounded-xl shadow-sm flex flex-col h-full min-h-[280px] overflow-hidden">
      <div className="p-3.5 border-b border-border/60 flex items-center justify-between gap-2 shrink-0">
        <h2 className="text-sm font-bold tracking-tight truncate">
          Sessions
          <span className="ml-1.5 text-xs font-medium text-muted-foreground">
            ({emails.length})
          </span>
        </h2>

        <Button
          type="button"
          size="sm"
          onClick={onNewEmail}
          className="h-8 px-3 text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white cursor-pointer shrink-0"
        >
          <Plus className="w-3.5 h-3.5 mr-1" />
          New Email
        </Button>
      </div>

      <div className="flex-1 overflow-y-auto divide-y divide-border/50">
        {emails.length === 0 ? (
          <div className="p-8 text-center text-muted-foreground space-y-2">
            <Mail className="w-8 h-8 mx-auto text-indigo-500/30" />
            <p className="text-sm font-medium">No sessions yet</p>
            <p className="text-xs">Generated email sessions will appear here.</p>
          </div>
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

            return (
              <div
                key={email.id}
                className={cn(
                  "flex items-stretch transition-colors group",
                  isSelected
                    ? "bg-indigo-500/8 border-l-4 border-l-indigo-500"
                    : "hover:bg-muted/30 border-l-4 border-l-transparent"
                )}
              >
                <button
                  type="button"
                  onClick={() => onSelect(email)}
                  className="flex-1 min-w-0 text-left p-3.5 cursor-pointer space-y-1.5"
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
                </button>

                <div className="flex items-center pr-2">
                  <button
                    type="button"
                    disabled={isRowDeleting}
                    onClick={(e) => {
                      e.stopPropagation();
                      setPendingDelete(email);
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
        title="Delete email session?"
        description="This will permanently delete this session and its saved data."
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
    </div>
  );
}
