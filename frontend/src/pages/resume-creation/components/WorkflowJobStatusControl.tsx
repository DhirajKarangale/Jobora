import React, { useState } from "react";
import { Hash, Link2, Loader2, ShieldCheck } from "lucide-react";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { JOB_STATUS_CONFIG, JOB_STATUS_OPTIONS } from "@/components/jobStatusMeta";
import { cn } from "@/lib/utils";
import type { JobStatus, ResumeCreationWorkflow } from "@/types";

interface WorkflowJobStatusControlProps {
  workflow: ResumeCreationWorkflow;
  onSaveStatus: (payload: {
    workflowId: string;
    status: JobStatus;
    jobUrl?: string;
    externalJobId?: string;
  }) => Promise<unknown>;
  isSaving: boolean;
}

export function WorkflowJobStatusControl({
  workflow,
  onSaveStatus,
  isSaving,
}: WorkflowJobStatusControlProps) {
  const [dialogOpen, setDialogOpen] = useState(false);
  const [pendingStatus, setPendingStatus] = useState<JobStatus>("applied");
  const [jobUrl, setJobUrl] = useState("");
  const [externalJobId, setExternalJobId] = useState("");
  const [formError, setFormError] = useState<string | null>(null);

  const currentMeta = workflow.jobStatus ? JOB_STATUS_CONFIG[workflow.jobStatus] : null;

  const openPromptForStatus = (nextStatus: JobStatus) => {
    setPendingStatus(nextStatus);
    setJobUrl(workflow.jobUrl || "");
    setExternalJobId(workflow.externalJobId || "");
    setFormError(null);
    setDialogOpen(true);
  };

  const handleSelectChange = (val: string | null) => {
    if (!val || isSaving) return;
    if ((JOB_STATUS_OPTIONS as readonly string[]).includes(val)) {
      openPromptForStatus(val as JobStatus);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);

    const trimmedUrl = jobUrl.trim();
    const trimmedId = externalJobId.trim();
    if (!trimmedUrl && !trimmedId) {
      setFormError("Please enter a Job URL or a Job ID so future scraper runs skip this job.");
      return;
    }

    try {
      await onSaveStatus({
        workflowId: workflow.id,
        status: pendingStatus,
        jobUrl: trimmedUrl || undefined,
        externalJobId: trimmedId || undefined,
      });
      setDialogOpen(false);
    } catch (err: unknown) {
      const axiosLike = err as { response?: { data?: { error?: string } }; message?: string };
      setFormError(
        axiosLike?.response?.data?.error ||
          (err instanceof Error ? err.message : null) ||
          "Failed to save job status."
      );
    }
  };

  const pendingMeta = JOB_STATUS_CONFIG[pendingStatus];

  return (
    <>
      <div className="inline-flex items-center gap-1.5">
        <Select
          value={workflow.jobStatus ?? ""}
          onValueChange={handleSelectChange}
          disabled={isSaving}
          modal={false}
        >
          <SelectTrigger
            size="sm"
            aria-label="Mark external job status"
            className={cn(
              "h-8 px-2.5 text-xs min-w-[152px] transition-all cursor-pointer",
              currentMeta
                ? currentMeta.triggerClass
                : "bg-muted/60 hover:bg-muted text-foreground border-border"
            )}
          >
            <SelectValue>
              {() => (
                <span className="inline-flex items-center gap-1.5 truncate">
                  {isSaving ? (
                    <Loader2 className="size-3 animate-spin shrink-0" />
                  ) : currentMeta ? (
                    <span className={cn("h-1.5 w-1.5 rounded-full shrink-0", currentMeta.dotClass)} />
                  ) : (
                    <ShieldCheck className="size-3.5 text-indigo-500 shrink-0" />
                  )}
                  <span className="truncate">
                    {currentMeta ? `Job: ${currentMeta.label}` : "Set Job Status"}
                  </span>
                </span>
              )}
            </SelectValue>
          </SelectTrigger>

          <SelectContent align="end" className="min-w-[175px]">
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

      <Dialog open={dialogOpen} onOpenChange={setDialogOpen}>
        <DialogContent className="sm:max-w-[480px] p-6 bg-background">
          <DialogHeader>
            <DialogTitle className="text-lg font-bold flex items-center gap-2">
              <span className={cn("h-2.5 w-2.5 rounded-full shrink-0", pendingMeta.dotClass)} />
              Save Job as &ldquo;{pendingMeta.label}&rdquo;
            </DialogTitle>
            <DialogDescription className="text-xs leading-relaxed">
              Enter the Job URL or Job ID for <span className="font-semibold text-foreground">{workflow.title}</span>. It will be saved to the jobs database with status <span className="font-semibold text-foreground">{pendingMeta.label}</span> so future scraper runs won&apos;t pick it up again.
            </DialogDescription>
          </DialogHeader>

          <form onSubmit={handleSubmit} className="space-y-4 mt-1">
            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-foreground block">
                Job URL <span className="text-muted-foreground font-normal">(optional if Job ID is provided)</span>
              </label>
              <div className="relative">
                <Link2 className="w-3.5 h-3.5 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                <Input
                  value={jobUrl}
                  onChange={(e) => {
                    setJobUrl(e.target.value);
                    if (formError) setFormError(null);
                  }}
                  placeholder="https://www.linkedin.com/jobs/view/... or company careers URL"
                  className="pl-8 h-9 text-xs"
                  autoFocus
                />
              </div>
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-foreground block">
                Job ID <span className="text-muted-foreground font-normal">(optional if Job URL is provided)</span>
              </label>
              <div className="relative">
                <Hash className="w-3.5 h-3.5 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                <Input
                  value={externalJobId}
                  onChange={(e) => {
                    setExternalJobId(e.target.value);
                    if (formError) setFormError(null);
                  }}
                  placeholder="e.g. 4482896082 or req-12345"
                  className="pl-8 h-9 text-xs"
                />
              </div>
            </div>

            {formError && (
              <p className="text-xs font-medium text-destructive">{formError}</p>
            )}

            <DialogFooter className="mx-0 mb-0 px-0 pb-0 pt-3 bg-transparent border-t border-border/50">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setDialogOpen(false)}
                disabled={isSaving}
                className="h-8 text-xs cursor-pointer"
              >
                Cancel
              </Button>
              <Button
                type="submit"
                size="sm"
                disabled={isSaving}
                className="h-8 text-xs bg-indigo-600 hover:bg-indigo-700 text-white font-semibold cursor-pointer"
              >
                {isSaving ? (
                  <>
                    <Loader2 className="w-3.5 h-3.5 mr-1.5 animate-spin" />
                    Saving...
                  </>
                ) : (
                  `Save as ${pendingMeta.label}`
                )}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}
