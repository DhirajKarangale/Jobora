import * as React from "react";
import { AlertCircle, RotateCcw, type LucideIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

interface ErrorBannerProps {
  message: string;
  title?: string;
  onRetry?: () => void;
  retryLabel?: string;
  variant?: "inline" | "banner" | "panel";
  className?: string;
}

export function ErrorBanner({
  message,
  title,
  onRetry,
  retryLabel = "Retry",
  variant = "banner",
  className,
}: ErrorBannerProps) {
  if (variant === "panel") {
    return (
      <div
        role="alert"
        className={cn(
          "bg-card border border-destructive/30 rounded-xl shadow-sm flex flex-col items-center justify-center p-8 text-center space-y-3",
          className
        )}
      >
        <AlertCircle className="w-9 h-9 text-destructive" />
        <div className="space-y-1 max-w-md">
          {title && <h3 className="text-base font-bold text-destructive">{title}</h3>}
          <p className="text-xs text-muted-foreground break-words">{message}</p>
        </div>
        {onRetry && (
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={onRetry}
            className="h-8 px-3 text-xs font-semibold border-destructive/30 text-destructive hover:bg-destructive/10 cursor-pointer"
          >
            <RotateCcw className="w-3.5 h-3.5 mr-1.5" />
            {retryLabel}
          </Button>
        )}
      </div>
    );
  }

  if (variant === "inline") {
    return (
      <div
        role="alert"
        className={cn(
          "p-2.5 rounded-lg border border-destructive/30 bg-destructive/10 text-destructive text-xs flex items-start gap-2",
          className
        )}
      >
        <AlertCircle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
        <span className="break-words min-w-0 flex-1">{message}</span>
      </div>
    );
  }

  return (
    <div
      role="alert"
      className={cn(
        "p-3.5 rounded-xl border border-destructive/30 bg-destructive/10 text-destructive text-xs flex items-center justify-between gap-3",
        className
      )}
    >
      <div className="flex items-start gap-2 min-w-0">
        <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
        <div className="min-w-0 space-y-0.5">
          {title && <span className="font-bold block">{title}</span>}
          <span className="break-words block">{message}</span>
        </div>
      </div>
      {onRetry && (
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={onRetry}
          className="h-7 px-2.5 text-xs font-semibold border-destructive/30 text-destructive hover:bg-destructive/10 shrink-0 cursor-pointer"
        >
          <RotateCcw className="w-3 h-3 mr-1" />
          {retryLabel}
        </Button>
      )}
    </div>
  );
}

interface EmptyStateProps {
  icon: LucideIcon;
  title: string;
  description?: string;
  action?: React.ReactNode;
  variant?: "plain" | "dashed" | "card";
  iconClassName?: string;
  className?: string;
}

export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
  variant = "plain",
  iconClassName,
  className,
}: EmptyStateProps) {
  return (
    <div
      className={cn(
        "flex flex-col items-center justify-center text-center text-muted-foreground space-y-2",
        variant === "plain" && "p-8",
        variant === "dashed" &&
          "bg-card border border-border border-dashed rounded-xl p-10",
        variant === "card" &&
          "bg-card border border-border rounded-xl shadow-sm p-10",
        className
      )}
    >
      <Icon
        className={cn("w-8 h-8 mx-auto text-indigo-500/35", iconClassName)}
      />
      <p className="text-sm font-medium text-foreground/85">{title}</p>
      {description && (
        <p className="text-xs text-muted-foreground max-w-md">{description}</p>
      )}
      {action && <div className="pt-2">{action}</div>}
    </div>
  );
}
