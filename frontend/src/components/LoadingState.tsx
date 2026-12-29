import { cn } from "@/lib/utils";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";

export function LoadingBar({
  className,
  barClassName,
}: {
  className?: string;
  barClassName?: string;
}) {
  return (
    <div
      role="progressbar"
      aria-label="Loading"
      className={cn(
        "relative h-0.5 w-full overflow-hidden rounded-full bg-indigo-500/15",
        className
      )}
    >
      <div
        className={cn(
          "h-full w-1/2 rounded-full bg-gradient-to-r from-indigo-500 via-purple-500 to-indigo-500 animate-indeterminate-bar",
          barClassName
        )}
      />
    </div>
  );
}

export function InlineLoader({
  label = "Loading...",
  className,
  spinnerClassName,
  size = "sm",
}: {
  label?: string;
  className?: string;
  spinnerClassName?: string;
  size?: "xs" | "sm" | "md" | "lg" | "xl";
}) {
  return (
    <span
      role="status"
      className={cn(
        "inline-flex items-center gap-1.5 text-xs font-medium text-muted-foreground",
        className
      )}
    >
      <Spinner size={size} className={cn("text-indigo-500", spinnerClassName)} label={label} />
      <span>{label}</span>
    </span>
  );
}

export function ThinkingDots({ className }: { className?: string }) {
  return (
    <span aria-hidden="true" className={cn("inline-flex items-center gap-1", className)}>
      <span className="size-1.5 rounded-full bg-indigo-500 animate-bounce [animation-delay:-0.25s]" />
      <span className="size-1.5 rounded-full bg-indigo-500 animate-bounce [animation-delay:-0.12s]" />
      <span className="size-1.5 rounded-full bg-indigo-500 animate-bounce" />
    </span>
  );
}

export function ListPanelSkeleton({
  rows = 5,
  hasAction = true,
  hasTabs = false,
  className,
}: {
  rows?: number;
  hasAction?: boolean;
  hasTabs?: boolean;
  className?: string;
}) {
  return (
    <div
      role="status"
      aria-label="Loading list"
      className={cn(
        "bg-card border border-border rounded-xl shadow-sm flex flex-col h-full min-h-[300px] overflow-hidden",
        className
      )}
    >
      <div className="p-3.5 border-b border-border/60 space-y-2.5 shrink-0">
        <div className="flex items-center justify-between gap-2">
          <Skeleton className="h-4 w-24" />
          {hasAction && (
            <div className="flex items-center gap-1.5">
              <Skeleton className="h-8 w-20 rounded-lg" />
              <Skeleton className="h-8 w-24 rounded-lg" />
            </div>
          )}
        </div>
        {hasTabs && (
          <div className="flex flex-wrap gap-1.5">
            <Skeleton className="h-6 w-12 rounded-full" />
            <Skeleton className="h-6 w-18 rounded-full" />
            <Skeleton className="h-6 w-20 rounded-full" />
            <Skeleton className="h-6 w-20 rounded-full" />
          </div>
        )}
      </div>

      <div className="divide-y divide-border/50 flex-1 overflow-hidden">
        {Array.from({ length: rows }).map((_, i) => (
          <div key={i} className="p-3.5 space-y-2">
            <div className="flex items-center justify-between gap-3">
              <Skeleton className={cn("h-4", i % 2 === 0 ? "w-3/5" : "w-1/2")} />
              <Skeleton className="h-3 w-12 shrink-0" />
            </div>
            <Skeleton className={cn("h-3", i % 3 === 0 ? "w-4/5" : "w-2/3")} />
            <div className="flex items-center gap-1.5 pt-0.5">
              <Skeleton className="h-4 w-10 rounded-full" />
              <Skeleton className="h-4 w-16 rounded-full" />
            </div>
          </div>
        ))}
      </div>
      <span className="sr-only">Loading...</span>
    </div>
  );
}

export function TableSkeleton({
  rows = 5,
  columns = 4,
  className,
}: {
  rows?: number;
  columns?: number;
  className?: string;
}) {
  return (
    <div role="status" aria-label="Loading table" className={cn("w-full", className)}>
      <div className="grid gap-4 px-6 py-3.5 bg-muted/30 border-b border-border/50" style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` }}>
        {Array.from({ length: columns }).map((_, c) => (
          <Skeleton key={c} className="h-3 w-16" />
        ))}
      </div>
      <div className="divide-y divide-border/50">
        {Array.from({ length: rows }).map((_, r) => (
          <div
            key={r}
            className="grid gap-4 px-6 py-4 items-center"
            style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` }}
          >
            {Array.from({ length: columns }).map((_, c) => (
              <Skeleton
                key={c}
                className={cn(
                  c === 0
                    ? "h-4 w-4/5"
                    : c === columns - 1
                      ? "h-7 w-20 justify-self-end rounded-lg"
                      : "h-4 w-2/3"
                )}
              />
            ))}
          </div>
        ))}
      </div>
      <span className="sr-only">Loading rows...</span>
    </div>
  );
}
