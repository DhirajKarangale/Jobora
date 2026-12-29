import React from "react";
import { Spinner } from "@/components/ui/spinner";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { JOB_STATUS_CONFIG, JOB_STATUS_OPTIONS, getJobStatusMeta } from "@/components/jobStatusMeta";
import { cn } from "@/lib/utils";
import type { JobStatus } from "@/types";

interface JobStatusDropdownProps {
  jobId: string;
  status: JobStatus;
  onStatusChange: (jobId: string, newStatus: JobStatus) => void;
  isUpdating?: boolean;
  size?: "sm" | "default";
  className?: string;
}

export function JobStatusDropdown({
  jobId,
  status,
  onStatusChange,
  isUpdating = false,
  size = "default",
  className,
}: JobStatusDropdownProps) {
  const currentMeta = getJobStatusMeta(status);

  const handleValueChange = (nextValue: JobStatus | null) => {
    if (!nextValue || nextValue === status || isUpdating) return;
    onStatusChange(jobId, nextValue);
  };

  return (
    <div
      className="inline-flex"
      onClick={(e: React.MouseEvent) => e.stopPropagation()}
    >
      <Select
        value={currentMeta.value}
        onValueChange={handleValueChange}
        disabled={isUpdating}
        modal={false}
      >
        <SelectTrigger
          size={size}
          aria-label="Change job status"
          className={cn(
            "min-w-[132px] transition-all",
            currentMeta.triggerClass,
            size === "sm" && "h-7 px-2 text-[11px] min-w-[122px]",
            className
          )}
        >
          <SelectValue>
            {() => (
              <span className="inline-flex items-center gap-1.5 truncate">
                {isUpdating ? (
                  <Spinner size="xs" label="Updating status" />
                ) : (
                  <span className={cn("h-1.5 w-1.5 rounded-full shrink-0", currentMeta.dotClass)} />
                )}
                <span className="truncate">{currentMeta.label}</span>
              </span>
            )}
          </SelectValue>
        </SelectTrigger>

        <SelectContent align="start" className="min-w-[165px]">
          {JOB_STATUS_OPTIONS.map((optionStatus) => {
            const optionMeta = JOB_STATUS_CONFIG[optionStatus];
            return (
              <SelectItem key={optionStatus} value={optionStatus}>
                <span className={cn("h-2 w-2 rounded-full shrink-0", optionMeta.dotClass)} />
                <span>{optionMeta.label}</span>
              </SelectItem>
            );
          })}
        </SelectContent>
      </Select>
    </div>
  );
}
