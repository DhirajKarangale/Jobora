import { Badge } from "@/components/ui/badge";
import { getJobStatusMeta } from "@/components/jobStatusMeta";
import { cn } from "@/lib/utils";
import type { JobStatus } from "@/types";

interface JobStatusBadgeProps {
  status?: JobStatus | string | null;
  className?: string;
}

export function JobStatusBadge({ status, className }: JobStatusBadgeProps) {
  const meta = getJobStatusMeta(status);

  return (
    <Badge
      variant="outline"
      className={cn(
        "inline-flex items-center gap-1.5 font-semibold px-2 py-0.5 text-[11px]",
        meta.badgeClass,
        className
      )}
    >
      <span className={cn("h-1.5 w-1.5 rounded-full shrink-0", meta.dotClass)} />
      {meta.label}
    </Badge>
  );
}
