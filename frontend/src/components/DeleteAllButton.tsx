import { Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { cn } from "@/lib/utils";

interface DeleteAllButtonProps {
  onClick: () => void;
  count?: number;
  label?: string;
  isLoading?: boolean;
  loadingLabel?: string;
  disabled?: boolean;
  title?: string;
  className?: string;
}

export function DeleteAllButton({
  onClick,
  count,
  label = "Delete All",
  isLoading = false,
  loadingLabel = "Deleting...",
  disabled = false,
  title,
  className,
}: DeleteAllButtonProps) {
  const showCount = typeof count === "number" && count > 0;
  const resolvedDisabled = disabled || isLoading || count === 0;

  return (
    <Button
      type="button"
      variant="outline"
      size="sm"
      disabled={resolvedDisabled}
      onClick={onClick}
      title={title ?? label}
      className={cn(
        "h-8 px-2.5 text-xs font-semibold text-destructive hover:text-destructive hover:bg-destructive/10 hover:border-destructive/40 border-destructive/25 shrink-0 cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed",
        className
      )}
    >
      {isLoading ? (
        <>
          <Spinner size="xs" className="mr-1" label={loadingLabel} />
          <span>{loadingLabel}</span>
        </>
      ) : (
        <>
          <Trash2 className="w-3.5 h-3.5 mr-1" />
          <span>
            {label}
            {showCount ? ` (${count})` : ""}
          </span>
        </>
      )}
    </Button>
  );
}
