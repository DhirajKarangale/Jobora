import * as React from "react";
import { Trash2 } from "lucide-react";
import { Spinner } from "@/components/ui/spinner";
import { cn } from "@/lib/utils";

interface SessionPanelProps {
  children: React.ReactNode;
  className?: string;
}

export function SessionPanel({ children, className }: SessionPanelProps) {
  return (
    <div
      className={cn(
        "bg-card border border-border rounded-xl shadow-sm flex flex-col h-full min-h-[300px] overflow-hidden",
        className
      )}
    >
      {children}
    </div>
  );
}

interface SessionPanelHeaderProps {
  title: string;
  count: number;
  actions?: React.ReactNode;
  children?: React.ReactNode;
  className?: string;
}

export function SessionPanelHeader({
  title,
  count,
  actions,
  children,
  className,
}: SessionPanelHeaderProps) {
  return (
    <div
      className={cn(
        "p-3.5 border-b border-border/60 space-y-2.5 shrink-0",
        className
      )}
    >
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-sm font-bold tracking-tight truncate min-w-0">
          {title}
          <span className="ml-1.5 text-xs font-medium text-muted-foreground tabular-nums">
            ({count})
          </span>
        </h2>
        {actions && (
          <div className="flex items-center gap-1.5 shrink-0">{actions}</div>
        )}
      </div>
      {children}
    </div>
  );
}

interface SessionPanelListProps {
  children: React.ReactNode;
  className?: string;
}

export function SessionPanelList({ children, className }: SessionPanelListProps) {
  return (
    <div className={cn("flex-1 overflow-y-auto divide-y divide-border/50", className)}>
      {children}
    </div>
  );
}

interface SessionRowProps {
  selected: boolean;
  onSelect: () => void;
  children: React.ReactNode;
  trailing?: React.ReactNode;
  className?: string;
}

export function SessionRow({
  selected,
  onSelect,
  children,
  trailing,
  className,
}: SessionRowProps) {
  return (
    <div
      className={cn(
        "flex items-stretch transition-colors group",
        selected
          ? "bg-indigo-500/8 border-l-4 border-l-indigo-500"
          : "hover:bg-muted/30 border-l-4 border-l-transparent",
        className
      )}
    >
      <button
        type="button"
        onClick={onSelect}
        className="flex-1 min-w-0 text-left p-3.5 cursor-pointer space-y-1.5"
      >
        {children}
      </button>
      {trailing && <div className="flex items-center pr-2">{trailing}</div>}
    </div>
  );
}

interface SessionDeleteButtonProps {
  onClick: (e: React.MouseEvent<HTMLButtonElement>) => void;
  disabled?: boolean;
  isDeleting?: boolean;
  title?: string;
}

export function SessionDeleteButton({
  onClick,
  disabled = false,
  isDeleting = false,
  title = "Delete session",
}: SessionDeleteButtonProps) {
  return (
    <button
      type="button"
      disabled={disabled || isDeleting}
      onClick={(e) => {
        e.stopPropagation();
        onClick(e);
      }}
      title={title}
      aria-label={title}
      className="p-1.5 rounded-lg text-muted-foreground/70 hover:text-destructive hover:bg-destructive/10 transition-colors cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed"
    >
      {isDeleting ? (
        <Spinner size="sm" label={title} />
      ) : (
        <Trash2 className="w-3.5 h-3.5" />
      )}
    </button>
  );
}
