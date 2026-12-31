import { useEffect, useState } from "react";
import type { Job, JobStatus, JobValidationResult } from "@/types";
import { parseJobDescription, getStructuredJobSections, useJobDetail, useUpdateJobStatus } from "@/api/queries";
import { useValidateJob } from "@/api/jobValidation";
import { getJobStatusMeta } from "@/components/jobStatusMeta";
import { Dialog, DialogHeader, DialogTitle, DialogDescription, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { ErrorBanner } from "@/components/FeedbackStates";
import { JobStatusBadge } from "@/components/JobStatusBadge";
import { JobStatusDropdown } from "@/components/JobStatusDropdown";
import { DownloadResumeButton } from "@/components/DownloadResumeButton";
import { JobValidationPanel } from "@/components/JobValidationPanel";
import { getApiErrorMessage } from "@/lib/utils";
import {
  ExternalLink,
  Building2,
  Globe,
  MapPin,
  Briefcase,
  GraduationCap,
  DollarSign,
  Wrench,
  Sparkles,
  Clock,
  Calendar,
  FileText,
  ListChecks,
  Layers,
  ShieldCheck,
} from "lucide-react";

interface JobDetailModalProps {
  job?: Job | null;
  jobId?: string | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function JobDetailModal({ job: jobProp = null, jobId = null, open, onOpenChange }: JobDetailModalProps) {
  const { updateStatus, updatingJobIds } = useUpdateJobStatus();
  const validateJobMutation = useValidateJob();
  const [validationResult, setValidationResult] = useState<JobValidationResult | null>(null);
  const [validationError, setValidationError] = useState<string | null>(null);
  const shouldFetch = open && !jobProp && Boolean(jobId);
  const {
    data: fetchedJob,
    isLoading,
    error,
    refetch,
  } = useJobDetail(shouldFetch ? jobId : null, shouldFetch);

  const job = jobProp ?? fetchedJob ?? null;

  useEffect(() => {
    setValidationResult(null);
    setValidationError(null);
  }, [job?.id, open]);

  const handleValidateJob = async () => {
    if (!job || validateJobMutation.isPending) return;
    setValidationError(null);
    try {
      const res = await validateJobMutation.mutateAsync({
        jobRecordId: job.id,
        requireLiveCheck: true,
        runAiEvaluation: true,
      });
      setValidationResult(res);
    } catch (err: unknown) {
      setValidationError(getApiErrorMessage(err, "Failed to validate job."));
    }
  };

  if (!open && !job && !jobId) return null;

  if (!job) {
    if (!open) return null;
    return (
      <Dialog open={open} onOpenChange={onOpenChange}>
        <DialogContent className="sm:max-w-[850px] max-h-[90vh] overflow-y-auto overflow-x-hidden flex flex-col gap-5 p-6 bg-background border border-border">
          <DialogHeader>
            <DialogTitle className="text-xl font-bold text-foreground">Job Details</DialogTitle>
            <DialogDescription className="text-xs text-muted-foreground">
              {isLoading ? "Loading full job details..." : "Unable to display this job."}
            </DialogDescription>
          </DialogHeader>
          {isLoading ? (
            <div role="status" aria-label="Loading job details" className="space-y-4">
              <Skeleton className="h-7 w-2/3" />
              <div className="flex gap-2">
                <Skeleton className="h-5 w-28 rounded-full" />
                <Skeleton className="h-5 w-24 rounded-full" />
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 p-4 rounded-xl border border-border/50 bg-muted/30">
                <Skeleton className="h-10 w-full" />
                <Skeleton className="h-10 w-full" />
                <Skeleton className="h-10 w-full" />
                <Skeleton className="h-10 w-full" />
              </div>
              <Skeleton className="h-32 w-full rounded-xl" />
            </div>
          ) : error ? (
            <ErrorBanner
              variant="panel"
              title="Failed to load job details"
              message={getApiErrorMessage(error, "Could not fetch job details from the server.")}
              onRetry={() => void refetch()}
              className="py-10"
            />
          ) : (
            <p className="text-sm text-muted-foreground py-8 text-center">Job record not found.</p>
          )}
        </DialogContent>
      </Dialog>
    );
  }

  const parsed = parseJobDescription(job.description);
  const data = parsed.data;
  const sections = getStructuredJobSections(data);
  const jobTitle = job.role || parsed.title || job.companyName || "Job Details";
  const matchedRole = job.matchedRole || sections.matchedRole;
  const resumeMatchScore = typeof job.resumeMatchScore === "number" ? job.resumeMatchScore : sections.resumeMatchScore;
  const selectionProbability = typeof job.selectionProbability === "number" ? job.selectionProbability : sections.selectionProbability;
  const shortlistingChances = job.shortlistingChances || sections.shortlistingChances;
  const statusMeta = getJobStatusMeta(job.status);
  const isUpdating = Boolean(updatingJobIds[job.id]);

  const handleStatusChange = (jobId: string, newStatus: JobStatus) => {
    updateStatus({ jobId, status: newStatus });
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className={`sm:max-w-[850px] max-h-[90vh] overflow-y-auto overflow-x-hidden flex flex-col gap-6 p-6 transition-all duration-300 bg-background ${statusMeta.modalClass}`}>
        <DialogHeader className="min-w-0">
          <DialogTitle className="text-xl sm:text-2xl font-bold text-foreground leading-snug pr-6">
            {jobTitle}
          </DialogTitle>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 mt-1">
            <DialogDescription className="text-xs sm:text-sm text-indigo-500 font-semibold flex items-center gap-1.5 whitespace-nowrap shrink-0">
              <Building2 className="w-4 h-4 shrink-0 text-indigo-500" />
              {job.companyName || "Unknown Company"}
            </DialogDescription>
            {job.addedDate && (
              <div className="flex items-center gap-1.5 text-xs text-muted-foreground/80 font-medium whitespace-nowrap shrink-0">
                <Calendar className="w-3.5 h-3.5" />
                {new Date(job.addedDate).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" })}
              </div>
            )}
            <JobStatusBadge status={job.status} />
            {job.status === "applied" && job.appliedDate && (
              <Badge variant="secondary" className="bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/20 px-2 py-0.5 text-[10px]">
                {job.isAutoApply ? "Auto Applied" : "Manual Applied"}:{" "}
                {new Date(job.appliedDate).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" })}
              </Badge>
            )}
          </div>
          {((job.fitResume && job.fitResume !== "NONE") || (sections.matchTier === "HIGH" && resumeMatchScore === null) || resumeMatchScore !== null || selectionProbability !== null || shortlistingChances || matchedRole) && (
            <div className="flex flex-wrap items-center gap-2 mt-2 min-w-0">
              {job.fitResume && job.fitResume !== "NONE" && (
                <Badge variant="outline" className="bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/20 font-semibold px-2 py-0.5 text-[10px] uppercase">
                  <FileText className="w-3 h-3 mr-1 inline" />
                  Best Fit: {job.fitResume} Resume
                  {sections.secondaryResume ? ` (Alt: ${sections.secondaryResume})` : ""}
                </Badge>
              )}
              {sections.matchTier === "HIGH" && resumeMatchScore === null && (
                <Badge variant="outline" className="bg-indigo-500/10 text-indigo-600 dark:text-indigo-400 border-indigo-500/20 font-semibold px-2 py-0.5 text-[10px] uppercase">
                  High Match
                </Badge>
              )}
              {resumeMatchScore !== null && (
                <Badge variant="outline" className="bg-teal-500/10 text-teal-700 dark:text-teal-300 border-teal-500/25 font-semibold px-2 py-0.5 text-[10px] uppercase">
                  Match: {Math.round(resumeMatchScore)}%
                </Badge>
              )}
              {(selectionProbability !== null || shortlistingChances) && (
                <Badge
                  variant="outline"
                  className="bg-indigo-500/10 text-indigo-700 dark:text-indigo-300 border-indigo-500/25 font-semibold px-2 py-0.5 text-[10px] uppercase"
                  title="Uncalibrated heuristic shortlist-fit indicator distinct from JD Match Score. Does not predict actual hiring outcomes."
                >
                  Est. Selection: {selectionProbability !== null ? `~${Math.round(selectionProbability)}%` : ""}
                  {selectionProbability !== null && shortlistingChances ? " · " : ""}
                  {shortlistingChances ? shortlistingChances.replace(/_/g, " ") : ""}
                  {selectionProbability !== null ? " (Uncalibrated)" : ""}
                </Badge>
              )}
              {matchedRole && (
                <Badge
                  variant="outline"
                  className="bg-sky-500/10 text-sky-700 dark:text-sky-300 border-sky-500/25 font-semibold px-2 py-0.5 text-[10px] max-w-full shrink"
                  title={`Matched Role: ${matchedRole}`}
                >
                  <span className="truncate">Matched Role: {matchedRole}</span>
                </Badge>
              )}
            </div>
          )}
        </DialogHeader>

        {validationError && <ErrorBanner variant="inline" message={validationError} />}
        {validationResult && (
          <JobValidationPanel
            result={validationResult}
            onRevalidate={() => void handleValidateJob()}
            isRevalidating={validateJobMutation.isPending}
            compact
          />
        )}

        {parsed.isJson && data ? (
          <div className="space-y-5 text-sm">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 bg-muted/40 p-4 rounded-xl border border-border/50">
              {data.location && (
                <div className="flex items-start gap-2 text-xs">
                  <MapPin className="w-4 h-4 text-emerald-500 shrink-0 mt-0.5" />
                  <div>
                    <span className="font-semibold text-muted-foreground block text-[11px] uppercase tracking-wider">Location</span>
                    <span className="font-medium text-foreground">{data.location}</span>
                  </div>
                </div>
              )}

              {data.experience && (
                <div className="flex items-start gap-2 text-xs">
                  <Clock className="w-4 h-4 text-amber-500 shrink-0 mt-0.5" />
                  <div>
                    <span className="font-semibold text-muted-foreground block text-[11px] uppercase tracking-wider">Experience</span>
                    <span className="font-medium text-foreground">{data.experience}</span>
                  </div>
                </div>
              )}

              {data.education && (
                <div className="flex items-start gap-2 text-xs sm:col-span-2">
                  <GraduationCap className="w-4 h-4 text-purple-500 shrink-0 mt-0.5" />
                  <div>
                    <span className="font-semibold text-muted-foreground block text-[11px] uppercase tracking-wider">Education</span>
                    <span className="font-medium text-foreground">{data.education}</span>
                  </div>
                </div>
              )}

              {data.salary && data.salary !== "Not provided" && (
                <div className="flex items-start gap-2 text-xs">
                  <DollarSign className="w-4 h-4 text-green-500 shrink-0 mt-0.5" />
                  <div>
                    <span className="font-semibold text-muted-foreground block text-[11px] uppercase tracking-wider">Salary</span>
                    <span className="font-medium text-foreground">{data.salary}</span>
                  </div>
                </div>
              )}

              {data.employment_type && data.employment_type !== "Not provided" && (
                <div className="flex items-start gap-2 text-xs">
                  <Briefcase className="w-4 h-4 text-blue-500 shrink-0 mt-0.5" />
                  <div>
                    <span className="font-semibold text-muted-foreground block text-[11px] uppercase tracking-wider">Employment Type</span>
                    <span className="font-medium text-foreground">{data.employment_type}</span>
                  </div>
                </div>
              )}

              {sections.domain && (
                <div className="flex items-start gap-2 text-xs">
                  <Layers className="w-4 h-4 text-cyan-500 shrink-0 mt-0.5" />
                  <div>
                    <span className="font-semibold text-muted-foreground block text-[11px] uppercase tracking-wider">Domain</span>
                    <span className="font-medium text-foreground">{sections.domain}</span>
                  </div>
                </div>
              )}
            </div>

            {sections.eligibilityReason && (
              <div
                className={`p-3.5 rounded-xl border text-xs leading-relaxed ${
                  sections.matchTier === "NO"
                    ? "bg-orange-500/5 border-orange-500/25 text-foreground/90"
                    : sections.matchTier === "STRETCH"
                      ? "bg-amber-500/5 border-amber-500/25 text-foreground/90"
                      : "bg-indigo-500/5 border-indigo-500/20 text-foreground/90"
                }`}
              >
                <span className="font-bold uppercase tracking-wider text-[10px] text-muted-foreground block mb-1">
                  AI Evaluation Note
                </span>
                {sections.eligibilityReason}
              </div>
            )}

            {(sections.dimensionScores || sections.scoreExplanation) && (
              <div className="p-3.5 rounded-xl border border-border/60 bg-muted/25 space-y-2.5 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-bold uppercase tracking-wider text-[10px] text-muted-foreground">
                    Score Breakdown
                  </span>
                  <span className="text-[10px] text-muted-foreground">
                    {sections.scoreExplanation?.probability_calibration_status === "heuristic_uncalibrated"
                      ? "Est. Selection is an uncalibrated heuristic"
                      : sections.scoreExplanation?.estimate_label || "Heuristic estimate"}
                  </span>
                </div>
                {sections.dimensionScores && Object.keys(sections.dimensionScores).length > 0 && (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
                    {Object.entries(sections.dimensionScores).map(([key, val]) => (
                      <div key={key} className="flex items-center justify-between px-2 py-1 rounded bg-background/70 border border-border/40">
                        <span className="capitalize truncate">{key.replace(/_/g, " ")}</span>
                        <span className="font-semibold tabular-nums">{Number(val).toFixed(0)}</span>
                      </div>
                    ))}
                  </div>
                )}
                {Array.isArray(sections.scoreExplanation?.applied_factors) &&
                  sections.scoreExplanation.applied_factors.length > 0 && (
                    <div className="space-y-1">
                      {sections.scoreExplanation.applied_factors.map((f, i) => (
                        <div key={`${f.factor}-${i}`} className="flex items-center justify-between gap-2 text-[11px] text-muted-foreground">
                          <span className="truncate">
                            <strong className="text-foreground/85 capitalize">{f.factor.replace(/_/g, " ")}</strong>: {f.reason}
                          </span>
                          <span className="tabular-nums shrink-0 font-semibold">
                            {f.impact_pts > 0 ? `+${f.impact_pts}` : f.impact_pts} pts
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                {Array.isArray(sections.scoreExplanation?.limitations) &&
                  sections.scoreExplanation.limitations.length > 0 && (
                    <p className="text-[11px] text-muted-foreground">
                      {sections.scoreExplanation.limitations[0]}
                    </p>
                  )}
              </div>
            )}

            {sections.coreSkills.length > 0 && (
              <div className="space-y-3">
                <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-foreground/80">
                  <Wrench className="w-3.5 h-3.5 text-indigo-500" />
                  Core Skills ({sections.coreSkills.length})
                </div>
                <div className="flex flex-wrap gap-2">
                  {sections.coreSkills.map((skill, index) => (
                    <Badge
                      key={index}
                      variant="secondary"
                      className="bg-indigo-500/10 text-indigo-600 dark:text-indigo-300 border border-indigo-500/20 font-medium px-2.5 py-1 text-xs hover:bg-indigo-500/20 transition-colors h-auto whitespace-normal break-words max-w-full text-left"
                    >
                      {skill}
                    </Badge>
                  ))}
                </div>
              </div>
            )}

            {sections.preferredSkills.length > 0 && (
              <div className="space-y-3">
                <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-foreground/80">
                  <Sparkles className="w-3.5 h-3.5 text-amber-500" />
                  Preferred / Bonus Skills ({sections.preferredSkills.length})
                </div>
                <div className="flex flex-wrap gap-2">
                  {sections.preferredSkills.map((skill, index) => (
                    <Badge
                      key={index}
                      variant="secondary"
                      className="bg-amber-500/10 text-amber-700 dark:text-amber-300 border border-amber-500/20 font-medium px-2.5 py-1 text-xs h-auto whitespace-normal break-words max-w-full text-left"
                    >
                      {skill}
                    </Badge>
                  ))}
                </div>
              </div>
            )}

            {sections.secondarySkills.length > 0 && (
              <div className="space-y-3">
                <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-foreground/80">
                  <Wrench className="w-3.5 h-3.5 text-slate-500" />
                  Secondary Skills ({sections.secondarySkills.length})
                </div>
                <div className="flex flex-wrap gap-2">
                  {sections.secondarySkills.map((skill, index) => (
                    <Badge
                      key={index}
                      variant="secondary"
                      className="bg-muted/60 text-foreground/80 border border-border/60 font-medium px-2.5 py-1 text-xs h-auto whitespace-normal break-words max-w-full text-left"
                    >
                      {skill}
                    </Badge>
                  ))}
                </div>
              </div>
            )}

            {sections.legacySkills.length > 0 && (
              <div className="space-y-3">
                <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-foreground/80">
                  <Wrench className="w-3.5 h-3.5 text-indigo-500" />
                  Required Skills ({sections.legacySkills.length})
                </div>
                <div className="flex flex-wrap gap-2">
                  {sections.legacySkills.map((skill, index) => (
                    <Badge
                      key={index}
                      variant="secondary"
                      className="bg-indigo-500/10 text-indigo-600 dark:text-indigo-300 border border-indigo-500/20 font-medium px-2.5 py-1 text-xs hover:bg-indigo-500/20 transition-colors h-auto whitespace-normal break-words max-w-full text-left"
                    >
                      {skill}
                    </Badge>
                  ))}
                </div>
              </div>
            )}

            {sections.responsibilities.length > 0 && (
              <div className="space-y-3">
                <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-foreground/80">
                  <ListChecks className="w-3.5 h-3.5 text-emerald-500" />
                  Responsibilities ({sections.responsibilities.length})
                </div>
                <ul className="space-y-2 bg-muted/20 p-4 rounded-xl border border-border/40 text-xs">
                  {sections.responsibilities.map((item, index) => (
                    <li key={index} className="flex items-start gap-2.5 text-muted-foreground leading-relaxed">
                      <span className="h-1.5 w-1.5 rounded-full bg-emerald-500 shrink-0 mt-1.5" />
                      <span>{item}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {sections.extra.length > 0 && (
              <div className="space-y-3">
                <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-foreground/80">
                  <Sparkles className="w-3.5 h-3.5 text-amber-500" />
                  Key Highlights & Perks
                </div>
                <ul className="space-y-2 bg-muted/20 p-4 rounded-xl border border-border/40 text-xs">
                  {sections.extra.map((item, index) => (
                    <li key={index} className="flex items-start gap-2.5 text-muted-foreground leading-relaxed">
                      <span className="h-1.5 w-1.5 rounded-full bg-indigo-500 shrink-0 mt-1.5" />
                      <span>{item}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        ) : (
          <div className="whitespace-pre-wrap text-sm text-foreground/90 leading-relaxed font-sans bg-muted/30 p-4 rounded-xl border border-border/40 max-h-[50vh] overflow-y-auto">
            {job.description || "No description provided."}
          </div>
        )}

        <DialogFooter className="mx-0 mb-0 px-0 pb-0 pt-4 bg-transparent rounded-none flex-col sm:flex-row sm:items-center sm:justify-between gap-2.5 border-t border-border/50 mt-2 shrink-0">
          <div className="flex items-center gap-2 shrink-0 text-xs">
            <Badge variant="secondary" className="bg-indigo-500/10 text-indigo-600 dark:text-indigo-400 border border-indigo-500/20 font-semibold px-2 py-0.5 text-[11px]">
              <Globe className="w-3 h-3 mr-1 inline" />
              {job.sourceName || "Unknown Portal"}
            </Badge>
          </div>

          <div className="flex flex-wrap items-center justify-end gap-1.5">
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={validateJobMutation.isPending}
              onClick={() => void handleValidateJob()}
              className="font-semibold text-xs h-8 px-2.5 whitespace-nowrap shrink-0 cursor-pointer"
            >
              {validateJobMutation.isPending ? (
                <>
                  <Spinner size="xs" className="mr-1.5" label="Validating job" />
                  Validating...
                </>
              ) : (
                <>
                  <ShieldCheck className="w-3.5 h-3.5 mr-1.5 text-indigo-500" />
                  Validate Job
                </>
              )}
            </Button>

            <JobStatusDropdown
              jobId={job.id}
              status={job.status}
              onStatusChange={handleStatusChange}
              isUpdating={isUpdating}
              size="default"
            />

            <DownloadResumeButton
              jobId={job.id}
              resumePath={job.resumePath}
              variant="button"
            />

            {job.portal_link ? (
              <a href={job.portal_link} target="_blank" rel="noopener noreferrer">
                <Button
                  size="sm"
                  variant="outline"
                  className="bg-indigo-50/50 hover:bg-indigo-100/50 text-indigo-700 dark:bg-indigo-950/30 dark:hover:bg-indigo-900/50 dark:text-indigo-300 border-indigo-200 dark:border-indigo-800 font-semibold text-xs h-8 px-2.5 whitespace-nowrap shrink-0"
                >
                  Portal Link
                  <ExternalLink className="w-3.5 h-3.5 ml-1.5" />
                </Button>
              </a>
            ) : (
              <Button
                size="sm"
                variant="outline"
                disabled
                title="No portal link available for this job"
                className="font-semibold text-xs h-8 px-2.5 whitespace-nowrap shrink-0 opacity-60"
              >
                Portal Link
                <ExternalLink className="w-3.5 h-3.5 ml-1.5" />
              </Button>
            )}

            {job.link && (
              <a href={job.link} target="_blank" rel="noopener noreferrer">
                <Button
                  size="sm"
                  className={
                    validationResult && !validationResult.canProceed
                      ? "bg-amber-600 hover:bg-amber-700 text-white font-semibold shadow-xs text-xs h-8 px-2.5 whitespace-nowrap shrink-0"
                      : "bg-gradient-to-r from-indigo-600 to-purple-600 hover:from-indigo-500 hover:to-purple-500 text-white font-semibold shadow-xs hover:shadow-indigo-500/20 text-xs h-8 px-2.5 whitespace-nowrap shrink-0"
                  }
                  title={
                    validationResult && !validationResult.canProceed
                      ? `Validation status: ${validationResult.overallStatus.replace(/_/g, " ")}. Review validation results above before applying.`
                      : undefined
                  }
                >
                  {validationResult?.overallStatus === "already_applied"
                    ? "View (Applied)"
                    : validationResult && (validationResult.overallStatus === "expired" || validationResult.overallStatus === "closed" || validationResult.overallStatus === "unavailable")
                      ? "View (Unavailable)"
                      : "Apply Now"}
                  <ExternalLink className="w-3.5 h-3.5 ml-1.5" />
                </Button>
              </a>
            )}
          </div>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
