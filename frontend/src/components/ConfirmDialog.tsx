import * as React from "react";
import { AlertCircle, AlertTriangle } from "lucide-react";

import { cn } from "@/lib/utils";
import { Spinner } from "@/components/ui/spinner";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogMedia,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";

export interface ConfirmDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: React.ReactNode;
  description?: React.ReactNode;
  details?: React.ReactNode;
  icon?: React.ReactNode;
  confirmLabel?: string;
  cancelLabel?: string;
  loadingLabel?: string;
  variant?: "default" | "destructive";
  isLoading?: boolean;
  onConfirm: () => void | Promise<unknown>;
  className?: string;
}

export function ConfirmDialog({
  open,
  onOpenChange,
  title,
  description,
  details,
  icon,
  confirmLabel = "Confirm",
  cancelLabel = "Cancel",
  loadingLabel = "Processing...",
  variant = "default",
  isLoading = false,
  onConfirm,
  className,
}: ConfirmDialogProps) {
  const [isConfirming, setIsConfirming] = React.useState(false);
  const [errorMessage, setErrorMessage] = React.useState<string | null>(null);
  const [prevOpen, setPrevOpen] = React.useState(open);
  const cancelRef = React.useRef<HTMLButtonElement | null>(null);

  if (open !== prevOpen) {
    setPrevOpen(open);
    if (!open) {
      setErrorMessage(null);
      setIsConfirming(false);
    }
  }

  const isBusy = isLoading || isConfirming;
  const isDestructive = variant === "destructive";

  const handleOpenChange = (nextOpen: boolean) => {
    if (!nextOpen && isBusy) return;
    if (!nextOpen) {
      setErrorMessage(null);
    }
    onOpenChange(nextOpen);
  };

  const handleConfirm = async () => {
    if (isBusy) return;
    setErrorMessage(null);
    try {
      const result = onConfirm();
      if (result instanceof Promise) {
        setIsConfirming(true);
        await result;
      }
      onOpenChange(false);
    } catch (err) {
      const message =
        err instanceof Error && err.message
          ? err.message
          : "Something went wrong. Please try again.";
      setErrorMessage(message);
    } finally {
      setIsConfirming(false);
    }
  };

  const resolvedIcon =
    icon !== undefined ? (
      icon
    ) : isDestructive ? (
      <AlertTriangle className="text-destructive" />
    ) : null;

  return (
    <AlertDialog open={open} onOpenChange={handleOpenChange}>
      <AlertDialogContent
        className={cn("bg-background", className)}
        initialFocus={isDestructive ? cancelRef : undefined}
      >
        <AlertDialogHeader>
          {resolvedIcon && (
            <AlertDialogMedia
              className={cn(
                isDestructive
                  ? "bg-destructive/10 text-destructive ring-1 ring-destructive/20"
                  : "bg-indigo-500/10 text-indigo-600 dark:text-indigo-400 ring-1 ring-indigo-500/20"
              )}
            >
              {resolvedIcon}
            </AlertDialogMedia>
          )}
          <AlertDialogTitle>{title}</AlertDialogTitle>
          {description && (
            <AlertDialogDescription>{description}</AlertDialogDescription>
          )}
        </AlertDialogHeader>

        {details && (
          <div
            className={cn(
              "rounded-lg border px-3.5 py-2.5 text-xs",
              isDestructive
                ? "border-destructive/20 bg-destructive/5 text-foreground"
                : "border-border bg-muted/40 text-foreground"
            )}
          >
            {details}
          </div>
        )}

        {errorMessage && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-lg border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
          >
            <AlertCircle className="mt-0.5 size-3.5 shrink-0" />
            <span className="break-words">{errorMessage}</span>
          </div>
        )}

        <AlertDialogFooter>
          <AlertDialogCancel
            ref={cancelRef}
            disabled={isBusy}
            className="cursor-pointer"
          >
            {cancelLabel}
          </AlertDialogCancel>
          <AlertDialogAction
            type="button"
            disabled={isBusy}
            onClick={() => void handleConfirm()}
            variant={isDestructive ? "destructive" : "default"}
            className={cn(
              "cursor-pointer font-semibold",
              isDestructive &&
                "bg-destructive text-white hover:bg-destructive/90 focus-visible:ring-destructive/30 dark:bg-red-600 dark:text-white dark:hover:bg-red-700"
            )}
          >
            {isBusy ? (
              <>
                <Spinner size="sm" className="mr-1.5" label={loadingLabel} />
                {loadingLabel}
              </>
            ) : (
              confirmLabel
            )}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
