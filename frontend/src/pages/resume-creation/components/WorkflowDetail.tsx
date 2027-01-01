import { useRef, useState } from "react";
import {
  AlertCircle,
  AlertTriangle,
  Bot,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Eye,
  FileText,
  Gauge,
  Hash,
  Link2,
  Play,
  ShieldCheck,
  Sparkles,
  Target,
  Trash2,
  XCircle,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { LoadingBar } from "@/components/LoadingState";
import { EmptyState, ErrorBanner } from "@/components/FeedbackStates";
import { getApiErrorMessage } from "@/lib/utils";
import {
  downloadWorkflowResume,
  getWorkflowResumeDownloadUrl,
} from "@/api/resumeCreation";
import { useProfileTracks, usePublicProfile } from "@/api/profile";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { DownloadResumeButton } from "@/components/DownloadResumeButton";
import { JobDetailModal } from "@/components/JobDetailModal";
import { JobValidationPanel } from "@/components/JobValidationPanel";
import { JOB_STATUS_CONFIG } from "@/components/jobStatusMeta";
import { useValidateJob } from "@/api/jobValidation";
import type { JobStatus, JobValidationResult, ResumeCreationWorkflow } from "@/types";
import { WorkflowJobStatusControl } from "./WorkflowJobStatusControl";
import {
  computeLiveTotalMs,
  formatAgentDisplayName,
  formatDurationMs,
  getPipelineSteps,
  getWorkflowStatusMeta,
  isDeletableStatus,
} from "../utils";

interface WorkflowDetailProps {
  workflow: ResumeCreationWorkflow | null;
  nowMs: number;
  onDecision: (payload: {
    workflowId: string;
    decision: "proceed" | "cancel";
    profileName?: string;
    jobUrl?: string;
    externalJobId?: string;
  }) => Promise<unknown>;
  isDeciding: boolean;
  decidingDecision?: "proceed" | "cancel";
  onDelete: (workflowId: string) => Promise<unknown>;
  isDeleting: boolean;
  onSaveJobStatus: (payload: {
    workflowId: string;
    status: JobStatus;
    jobUrl?: string;
    externalJobId?: string;
  }) => Promise<unknown>;
  isSavingJobStatus: boolean;
}

export function WorkflowDetail({
  workflow,
  nowMs,
  onDecision,
  isDeciding,
  decidingDecision,
  onDelete,
  isDeleting,
  onSaveJobStatus,
  isSavingJobStatus,
}: WorkflowDetailProps) {
  const [selectedOverrideProfile, setSelectedOverrideProfile] = useState<string>("");
  const [reviewJobUrl, setReviewJobUrl] = useState<string>(workflow?.jobUrl || "");
  const [reviewJobId, setReviewJobId] = useState<string>(workflow?.externalJobId || "");
  const [reviewValidation, setReviewValidation] = useState<JobValidationResult | null>(null);
  const [reviewValidationError, setReviewValidationError] = useState<string | null>(null);
  const [showPreview, setShowPreview] = useState(false);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState(false);
  const [showJd, setShowJd] = useState(false);
  const [confirmDeleteOpen, setConfirmDeleteOpen] = useState(false);
  const [jobModalOpen, setJobModalOpen] = useState(false);
  const [decisionError, setDecisionError] = useState<string | null>(null);
  const decidingRef = useRef(false);
  const validateJobMutation = useValidateJob();
  const { data: profileTracksData } = useProfileTracks();
  const { data: publicProfile } = usePublicProfile();
  const maxAttempts = publicProfile?.max_optimization_attempts ?? 3;
  const targetPages = publicProfile?.target_pages ?? 1;
  const trackMap = new Map((profileTracksData?.tracks ?? []).map((t) => [t.id, t.display_name]));
  const resumeProfiles = profileTracksData?.tracks.map((t) => t.id) ?? (workflow?.selectedProfile ? [workflow.selectedProfile] : []);
  const fallbackProfile = profileTracksData?.fallback_track || resumeProfiles[0] || "";

  if (!workflow) {
    return (
      <EmptyState
        variant="dashed"
        icon={FileText}
        title="No Workflow Selected"
        description="Submit a job description above or select an ongoing or previous workflow to view live multi-agent progress, scores, timing metrics, and generated resumes."
        iconClassName="w-10 h-10 text-indigo-500/30"
        className="py-14"
      />
    );
  }

  const handleReviewValidate = async () => {
    const trimmedUrl = reviewJobUrl.trim();
    const trimmedId = reviewJobId.trim();
    setReviewValidationError(null);
    if (!trimmedUrl && !trimmedId && !workflow.jdText.trim()) {
      setReviewValidationError("Enter a Job URL or Job ID to validate.");
      return;
    }
    try {
      const result = await validateJobMutation.mutateAsync({
        jdText: workflow.jdText.trim() || undefined,
        company: workflow.company || undefined,
        role: workflow.role || undefined,
        jobUrl: trimmedUrl || undefined,
        externalJobId: trimmedId || undefined,
        requireLiveCheck: Boolean(trimmedUrl),
        runAiEvaluation: false,
      });
      setReviewValidation(result);
    } catch (err: unknown) {
      setReviewValidationError(getApiErrorMessage(err, "Failed to validate job details."));
    }
  };

  const handleDecision = async (decision: "proceed" | "cancel", profileName?: string) => {
    if (decidingRef.current || isDeciding) return;
    decidingRef.current = true;
    setDecisionError(null);
    try {
      await onDecision({
        workflowId: workflow.id,
        decision,
        profileName,
        jobUrl: reviewJobUrl.trim() || undefined,
        externalJobId: reviewJobId.trim() || undefined,
      });
    } catch (err: unknown) {
      setDecisionError(
        getApiErrorMessage(err, "Failed to submit decision. Please try again.")
      );
    } finally {
      decidingRef.current = false;
    }
  };

  const cancelledFlaggedReason =
    workflow.status === "cancelled"
      ? workflow.approvalReason ||
        workflow.eligibilityReasoning ||
        [...(workflow.progressEvents || [])]
          .reverse()
          .find(
            (evt) =>
              evt.stage === "validation_awaiting_approval" ||
              evt.stage === "awaiting_user_approval"
          )?.message ||
        null
      : null;

  const cancelledDueToValidation =
    workflow.status === "cancelled" &&
    (workflow.progressEvents || []).some((evt) => evt.stage === "validation_awaiting_approval") &&
    workflow.isEligible === null;

  const isWorkflowActive = workflow.status === "running" || workflow.status === "queued";

  const meta = getWorkflowStatusMeta(workflow.status);
  const steps = getPipelineSteps(workflow, maxAttempts);
  const liveTotalMs = computeLiveTotalMs(workflow, nowMs);
  const activeProfile =
    selectedOverrideProfile && resumeProfiles.includes(selectedOverrideProfile)
      ? selectedOverrideProfile
      : workflow.selectedProfile || fallbackProfile;

  const displayMatch = workflow.finalMatchScore ?? workflow.baselineMatchScore;
  const displaySelection =
    workflow.finalSelectionProbability ?? workflow.baselineSelectionProbability;

  const previewUrl = getWorkflowResumeDownloadUrl(workflow.id, true);

  return (
    <div className="space-y-5">
      {/* Full-Width Workflow Overview Card */}
      <Card className="relative border-border shadow-sm overflow-hidden">
        {isWorkflowActive && (
          <LoadingBar className="absolute top-0 left-0 right-0 rounded-none" />
        )}
        <CardHeader className="pb-4">
          <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
            <div className="space-y-1.5 min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant="outline" className={`text-xs font-semibold ${meta.badgeClass}`}>
                  {isWorkflowActive && <Spinner size="xs" className="mr-1" label={meta.label} />}
                  {meta.label}
                </Badge>
                {workflow.roleCategory && (
                  <Badge variant="outline" className="text-[11px]">
                    Track: {workflow.roleCategory}
                  </Badge>
                )}
                {workflow.selectedProfile && (
                  <Badge
                    variant="outline"
                    className="bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/25 text-[11px]"
                  >
                    Resume: {workflow.selectedProfile}
                  </Badge>
                )}
                {workflow.matchTier && (
                  <Badge variant="outline" className="text-[11px]">
                    Tier: {workflow.matchTier}
                  </Badge>
                )}
                {workflow.jobStatus && (
                  <Badge
                    variant="outline"
                    className={`text-[11px] ${JOB_STATUS_CONFIG[workflow.jobStatus].badgeClass}`}
                  >
                    Saved: {JOB_STATUS_CONFIG[workflow.jobStatus].label}
                  </Badge>
                )}
              </div>

              <CardTitle
                role={workflow.jobRecordId ? "button" : undefined}
                tabIndex={workflow.jobRecordId ? 0 : undefined}
                onClick={() => {
                  if (workflow.jobRecordId) setJobModalOpen(true);
                }}
                onKeyDown={(e) => {
                  if (workflow.jobRecordId && (e.key === "Enter" || e.key === " ")) {
                    e.preventDefault();
                    setJobModalOpen(true);
                  }
                }}
                title={workflow.jobRecordId ? "Click to view saved job details" : undefined}
                className={`text-xl font-extrabold tracking-tight break-words ${
                  workflow.jobRecordId
                    ? "cursor-pointer hover:text-indigo-600 dark:hover:text-indigo-400 transition-colors"
                    : ""
                }`}
              >
                {workflow.title}
              </CardTitle>

              <p className="text-xs text-muted-foreground">
                Started {workflow.createdAt ? new Date(workflow.createdAt).toLocaleString() : "—"}
                {workflow.matchedRole ? ` · Matched Role: ${workflow.matchedRole}` : ""}
                {workflow.externalJobId ? ` · Job ID: ${workflow.externalJobId}` : ""}
                {workflow.jobUrl ? (
                  <>
                    {" · "}
                    <a
                      href={workflow.jobUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-indigo-600 dark:text-indigo-400 hover:underline"
                    >
                      Job Link
                    </a>
                  </>
                ) : null}
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2 shrink-0">
              {workflow.jobRecordId && (
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setJobModalOpen(true)}
                  className="text-xs h-8 text-indigo-600 dark:text-indigo-400 hover:bg-indigo-500/10 border-indigo-500/25 shrink-0 cursor-pointer"
                >
                  <Eye className="w-3.5 h-3.5 mr-1.5" />
                  Job Details
                </Button>
              )}

              <WorkflowJobStatusControl
                workflow={workflow}
                onSaveStatus={onSaveJobStatus}
                isSaving={isSavingJobStatus}
              />

              {isDeletableStatus(workflow.status) && (
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={isDeleting}
                  onClick={() => setConfirmDeleteOpen(true)}
                  className="text-xs h-8 text-destructive hover:bg-destructive/10 border-destructive/25 shrink-0 cursor-pointer"
                >
                  {isDeleting ? (
                    <>
                      <Spinner size="sm" className="mr-1.5" label="Deleting workflow" />
                      Deleting...
                    </>
                  ) : (
                    <>
                      <Trash2 className="w-3.5 h-3.5 mr-1.5" />
                      Delete
                    </>
                  )}
                </Button>
              )}
            </div>
          </div>
        </CardHeader>

        <CardContent className="space-y-5">
          {/* 3 Balanced Metric Cards */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3.5">
            <div className="p-4 rounded-xl bg-teal-500/5 border border-teal-500/20 space-y-1">
              <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-teal-700 dark:text-teal-300">
                <span>JD Match Score</span>
                <Target className="w-4 h-4 shrink-0" />
              </div>
              <div className="text-2xl font-black text-foreground tabular-nums">
                {displayMatch !== null ? `${displayMatch.toFixed(1)}%` : "—"}
              </div>
              <div className="text-[11px] text-muted-foreground">
                {workflow.baselineMatchScore !== null && workflow.finalMatchScore !== null
                  ? `Initial: ${workflow.baselineMatchScore.toFixed(1)}%`
                  : workflow.shortlistingChances
                    ? workflow.shortlistingChances.replace(/_/g, " ")
                    : "Pending evaluation"}
              </div>
            </div>

            <div
              className="p-4 rounded-xl bg-indigo-500/5 border border-indigo-500/20 space-y-1"
              title="Heuristic shortlist-fit estimate derived from Content Fit adjusted by experience, seniority, degree, domain, location, and bullet-evidence factors. Not a calibrated hiring prediction."
            >
              <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-indigo-700 dark:text-indigo-300">
                <span>Est. Selection Fit</span>
                <Gauge className="w-4 h-4 shrink-0" />
              </div>
              <div className="text-2xl font-black text-foreground tabular-nums">
                {displaySelection !== null ? `~${displaySelection.toFixed(1)}%` : "—"}
              </div>
              <div className="text-[11px] text-muted-foreground">
                {workflow.baselineSelectionProbability !== null &&
                workflow.finalSelectionProbability !== null
                  ? `Initial: ~${workflow.baselineSelectionProbability.toFixed(1)}% · Uncalibrated`
                  : workflow.shortlistingChances
                    ? `Heuristic · ${workflow.shortlistingChances.replace(/_/g, " ")}`
                    : "Pending evaluation"}
              </div>
            </div>

            <div className="p-4 rounded-xl bg-muted/40 border border-border/60 space-y-1">
              <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                <span>Time Taken</span>
                <Clock className="w-4 h-4 shrink-0" />
              </div>
              <div className="text-2xl font-black text-foreground tabular-nums">
                {formatDurationMs(liveTotalMs)}
              </div>
              <div className="text-[11px] text-muted-foreground">
                Incl. queue & wait time
              </div>
            </div>
          </div>

          {/* Approval Prompt Banner */}
          {workflow.status === "awaiting_approval" && (
            <div className="p-4 sm:p-5 rounded-xl border-2 border-amber-500/40 bg-amber-500/10 space-y-4">
              <div className="flex items-start gap-3">
                <AlertTriangle className="w-5 h-5 text-amber-600 dark:text-amber-400 shrink-0 mt-0.5" />
                <div className="space-y-1.5 min-w-0">
                  <h4 className="text-sm font-bold text-amber-800 dark:text-amber-200">
                    {workflow.currentStage === "validation_awaiting_approval"
                      ? "Job Validation Flagged Issues — Proceed Anyway?"
                      : workflow.isEligible === false
                        ? "Candidate Marked Ineligible — Proceed Anyway?"
                        : "No Suitable Primary Resume Matched — Proceed Anyway?"}
                  </h4>
                  <p className="text-xs leading-relaxed text-foreground/90">
                    {workflow.approvalReason || workflow.eligibilityReasoning}
                  </p>
                </div>
              </div>

              <div className="space-y-2 pt-2 border-t border-amber-500/20">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-[11px] font-semibold text-foreground/90">
                    Job URL / Job ID{" "}
                    <span className="font-normal text-muted-foreground">
                      {!reviewJobUrl.trim() && !reviewJobId.trim()
                        ? "(none provided yet — add one to check duplicates & track this job)"
                        : "(saved with your decision)"}
                    </span>
                  </span>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={
                      isDeciding ||
                      validateJobMutation.isPending ||
                      (!reviewJobUrl.trim() && !reviewJobId.trim())
                    }
                    onClick={() => void handleReviewValidate()}
                    className="h-7 px-2.5 text-[11px] font-semibold bg-background cursor-pointer"
                  >
                    {validateJobMutation.isPending ? (
                      <>
                        <Spinner size="xs" className="mr-1.5" label="Validating" />
                        Checking...
                      </>
                    ) : (
                      <>
                        <ShieldCheck className="w-3.5 h-3.5 mr-1 text-indigo-500" />
                        Check URL / ID
                      </>
                    )}
                  </Button>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  <div className="relative">
                    <Link2 className="w-3.5 h-3.5 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                    <Input
                      value={reviewJobUrl}
                      onChange={(e) => {
                        setReviewJobUrl(e.target.value);
                        if (reviewValidationError) setReviewValidationError(null);
                      }}
                      placeholder="External portal URL (LinkedIn, Naukri, company site...)"
                      className="pl-8 h-8 text-xs bg-background"
                      disabled={isDeciding || validateJobMutation.isPending}
                    />
                  </div>
                  <div className="relative">
                    <Hash className="w-3.5 h-3.5 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                    <Input
                      value={reviewJobId}
                      onChange={(e) => {
                        setReviewJobId(e.target.value);
                        if (reviewValidationError) setReviewValidationError(null);
                      }}
                      placeholder="Portal Job ID (optional — for dedup & applied check)"
                      className="pl-8 h-8 text-xs bg-background"
                      disabled={isDeciding || validateJobMutation.isPending}
                    />
                  </div>
                </div>

                {reviewValidationError && (
                  <ErrorBanner variant="inline" message={reviewValidationError} />
                )}

                {reviewValidation && (
                  <JobValidationPanel
                    result={reviewValidation}
                    onRevalidate={() => void handleReviewValidate()}
                    isRevalidating={validateJobMutation.isPending}
                    compact
                  />
                )}
              </div>

              {decisionError && <ErrorBanner variant="inline" message={decisionError} />}

              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-2 border-t border-amber-500/20">
                {workflow.currentStage !== "validation_awaiting_approval" ? (
                  <div className="flex items-center gap-2 text-xs">
                    <span className="font-semibold text-muted-foreground">Resume track to use:</span>
                    <Select
                      value={activeProfile}
                      disabled={isDeciding}
                      onValueChange={(value) => {
                        if (value !== null) setSelectedOverrideProfile(value);
                      }}
                      modal={false}
                    >
                      <SelectTrigger
                        aria-label="Resume track to use"
                        className="min-w-[200px] h-8 font-semibold bg-background border-border"
                      >
                        <SelectValue>
                          {() =>
                            `${trackMap.get(activeProfile) || activeProfile}${
                              activeProfile === workflow.selectedProfile ? " (Suggested Fallback)" : ""
                            }`
                          }
                        </SelectValue>
                      </SelectTrigger>
                      <SelectContent align="start" className="min-w-[220px]">
                        {resumeProfiles.map((p) => (
                          <SelectItem key={p} value={p}>
                            {trackMap.get(p) || p} {p === workflow.selectedProfile ? "(Suggested Fallback)" : ""}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                ) : (
                  <span className="text-xs text-muted-foreground">
                    Proceeding will run the AI eligibility &amp; resume creation pipeline.
                  </span>
                )}

                <div className="flex items-center gap-2">
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={isDeciding}
                    onClick={() => void handleDecision("cancel")}
                    className="h-8 text-xs border-destructive/40 text-destructive hover:bg-destructive/10 cursor-pointer"
                  >
                    {isDeciding && decidingDecision === "cancel" ? (
                      <>
                        <Spinner size="sm" className="mr-1.5" label="Cancelling workflow" />
                        Cancelling...
                      </>
                    ) : (
                      <>
                        <XCircle className="w-3.5 h-3.5 mr-1.5" />
                        Cancel
                      </>
                    )}
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    disabled={isDeciding}
                    onClick={() =>
                      void handleDecision(
                        "proceed",
                        workflow.currentStage === "validation_awaiting_approval"
                          ? undefined
                          : activeProfile
                      )
                    }
                    className="h-8 text-xs bg-amber-600 hover:bg-amber-700 text-white font-semibold cursor-pointer"
                  >
                    {isDeciding && decidingDecision !== "cancel" ? (
                      <>
                        <Spinner size="sm" className="mr-1.5" label="Proceeding" />
                        Proceeding...
                      </>
                    ) : (
                      <>
                        <Play className="w-3.5 h-3.5 mr-1.5" />
                        Proceed Anyway
                      </>
                    )}
                  </Button>
                </div>
              </div>
            </div>
          )}

          {/* Cancelled Issues Banner */}
          {workflow.status === "cancelled" && cancelledFlaggedReason && (
            <div className="p-4 rounded-xl border border-amber-500/30 bg-amber-500/5">
              <div className="flex items-start gap-3">
                <AlertTriangle className="w-5 h-5 text-amber-600 dark:text-amber-400 shrink-0 mt-0.5" />
                <div className="space-y-1 min-w-0">
                  <h4 className="text-sm font-bold text-amber-800 dark:text-amber-200">
                    {cancelledDueToValidation
                      ? "Cancelled — Job Validation Flagged Issues"
                      : workflow.isEligible === false
                        ? "Cancelled — Candidate Marked Ineligible"
                        : workflow.suitableResumeFound === false
                          ? "Cancelled — No Suitable Primary Resume Matched"
                          : "Cancelled — Issues Flagged"}
                  </h4>
                  <p className="text-xs leading-relaxed text-foreground/90 whitespace-pre-wrap break-words">
                    {cancelledFlaggedReason}
                  </p>
                </div>
              </div>
            </div>
          )}

          {/* Error Banner */}
          {workflow.status === "failed" && workflow.errorMessage && (
            <ErrorBanner title="Workflow Failed" message={workflow.errorMessage} />
          )}

          {/* Full-Width Multi-Agent Stage Pipeline Stepper */}
          <div className="space-y-3">
            <div className="flex items-center justify-between text-xs">
              <div className="flex items-center gap-2 font-semibold">
                <Bot className="w-4 h-4 text-indigo-500" />
                <span>Multi-Agent Workflow Progress</span>
              </div>
              <span className="font-bold text-indigo-600 dark:text-indigo-400 tabular-nums">
                {workflow.progressPercent}%
              </span>
            </div>

            <div className="h-2 w-full bg-muted rounded-full overflow-hidden">
              <div
                className={`h-full transition-all duration-300 rounded-full ${
                  workflow.status === "failed"
                    ? "bg-destructive"
                    : workflow.status === "awaiting_approval"
                      ? "bg-amber-500"
                      : workflow.status === "completed"
                        ? "bg-emerald-500"
                        : "bg-gradient-to-r from-indigo-500 to-purple-500"
                }`}
                style={{ width: `${Math.max(2, Math.min(100, workflow.progressPercent))}%` }}
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-2.5">
              {steps.map((step, i) => (
                <div
                  key={step.key}
                  className={`p-3 rounded-xl border text-xs transition-colors ${
                    step.state === "done"
                      ? "bg-emerald-500/8 border-emerald-500/30 text-emerald-700 dark:text-emerald-300"
                      : step.state === "active"
                        ? "bg-indigo-500/10 border-indigo-500/40 text-indigo-700 dark:text-indigo-300 shadow-xs"
                        : step.state === "paused"
                          ? "bg-amber-500/10 border-amber-500/40 text-amber-700 dark:text-amber-300"
                          : step.state === "failed"
                            ? "bg-destructive/10 border-destructive/40 text-destructive"
                            : "bg-muted/30 border-border/50 text-muted-foreground"
                  }`}
                >
                  <div className="flex items-center justify-between gap-1.5 font-bold">
                    <span>
                      {i + 1}. {step.label}
                    </span>
                    {step.state === "done" && <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />}
                    {step.state === "active" && <Spinner size="sm" label={`${step.label} in progress`} />}
                    {step.state === "paused" && <AlertTriangle className="w-3.5 h-3.5 shrink-0" />}
                    {step.state === "failed" && <XCircle className="w-3.5 h-3.5 shrink-0" />}
                  </div>
                  <div className="text-[11px] opacity-80 mt-0.5 truncate">{step.agent}</div>
                </div>
              ))}
            </div>

            <div className="p-3 rounded-xl bg-muted/40 border border-border/50 flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="flex items-center gap-2 min-w-0">
                <Badge variant="secondary" className="text-[11px] font-semibold shrink-0">
                  {formatAgentDisplayName(workflow.currentAgent)}
                </Badge>
                <span className="text-foreground/90 break-words">
                  {workflow.currentActivity || workflow.currentStage}
                </span>
              </div>
              {workflow.optimizationAttempts > 0 && (
                <span className="text-[11px] font-semibold text-muted-foreground shrink-0">
                  Attempts: {workflow.optimizationAttempts}/{maxAttempts} (Best: #{workflow.bestAttempt})
                </span>
              )}
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Balanced 2-Column Detail Section */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        {/* Left 7 Cols: Final Resume + Critic Loop Attempts */}
        <div className="lg:col-span-7 space-y-5">
          {workflow.status === "completed" && workflow.resumePath && (
            <Card className="border-emerald-500/30 bg-emerald-500/5 shadow-sm">
              <CardHeader className="pb-3">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div>
                    <CardTitle className="text-base font-bold flex items-center gap-2 text-emerald-700 dark:text-emerald-300">
                      <Sparkles className="w-4 h-4" />
                      Final Generated Resume Ready
                    </CardTitle>
                    <p className="text-xs text-muted-foreground mt-0.5">
                      Retained {workflow.bestAttempt === 0 ? "Baseline" : `Optimization Attempt #${workflow.bestAttempt}`} · {workflow.pageCount || targetPages} page PDF · {workflow.shortlistingChances?.replace(/_/g, " ") || "READY"}
                    </p>
                  </div>

                  <div className="flex items-center gap-2 shrink-0">
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      onClick={() => {
                        setShowPreview((prev) => {
                          const next = !prev;
                          if (next) {
                            setPreviewLoading(true);
                            setPreviewError(false);
                          }
                          return next;
                        });
                      }}
                      className="h-9 text-xs font-semibold cursor-pointer"
                    >
                      <Eye className="w-3.5 h-3.5 mr-1.5" />
                      {showPreview ? "Hide Preview" : "Preview PDF"}
                    </Button>
                    <DownloadResumeButton
                      jobId={workflow.id}
                      resumePath={workflow.resumePath}
                      downloadFn={downloadWorkflowResume}
                    />
                  </div>
                </div>
              </CardHeader>

              <CardContent className="space-y-4">
                {workflow.evaluationSummary && (
                  <p className="text-xs leading-relaxed text-foreground/90 bg-background/70 p-3 rounded-lg border border-border/60">
                    {workflow.evaluationSummary}
                  </p>
                )}

                {(workflow.matchedKeywords.length > 0 || workflow.missingKeywords.length > 0) && (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                    {workflow.matchedKeywords.length > 0 && (
                      <div className="space-y-1.5">
                        <span className="font-bold text-[11px] uppercase tracking-wider text-emerald-700 dark:text-emerald-300">
                          Matched Keywords ({workflow.matchedKeywords.length})
                        </span>
                        <div className="flex flex-wrap gap-1.5">
                          {workflow.matchedKeywords.slice(0, 18).map((kw, i) => (
                            <Badge
                              key={i}
                              variant="secondary"
                              className="bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border border-emerald-500/20 text-[11px]"
                            >
                              {kw}
                            </Badge>
                          ))}
                        </div>
                      </div>
                    )}

                    {workflow.missingKeywords.length > 0 && (
                      <div className="space-y-1.5">
                        <span className="font-bold text-[11px] uppercase tracking-wider text-amber-700 dark:text-amber-300">
                          Remaining Gaps ({workflow.missingKeywords.length})
                        </span>
                        <div className="flex flex-wrap gap-1.5">
                          {workflow.missingKeywords.slice(0, 15).map((kw, i) => (
                            <Badge
                              key={i}
                              variant="secondary"
                              className="bg-amber-500/10 text-amber-700 dark:text-amber-300 border border-amber-500/20 text-[11px]"
                            >
                              {kw}
                            </Badge>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                )}

                {showPreview && (
                  <div className="relative rounded-xl overflow-hidden border border-border bg-background min-h-[260px]">
                    {previewLoading && !previewError && (
                      <div
                        role="status"
                        aria-label="Loading PDF preview"
                        className="absolute inset-0 z-10 flex flex-col items-center justify-center gap-3 bg-card/95 p-6"
                      >
                        <Spinner size="lg" className="text-indigo-500" label="Loading PDF preview" />
                        <p className="text-xs font-medium text-muted-foreground">
                          Loading resume PDF preview...
                        </p>
                        <div className="w-full max-w-sm space-y-2 pt-2">
                          <Skeleton className="h-3 w-1/2 mx-auto" />
                          <Skeleton className="h-3 w-full" />
                          <Skeleton className="h-3 w-5/6 mx-auto" />
                        </div>
                      </div>
                    )}
                    {previewError ? (
                      <div className="flex flex-col items-center justify-center gap-2 p-10 text-center text-destructive">
                        <AlertCircle className="w-7 h-7" />
                        <p className="text-sm font-semibold">Unable to load PDF preview</p>
                        <p className="text-xs text-muted-foreground">
                          Try downloading the resume instead.
                        </p>
                      </div>
                    ) : (
                      <iframe
                        title={`Generated Resume Preview - ${workflow.title}`}
                        src={previewUrl}
                        onLoad={() => setPreviewLoading(false)}
                        onError={() => {
                          setPreviewLoading(false);
                          setPreviewError(true);
                        }}
                        className="w-full h-[640px]"
                      />
                    )}
                  </div>
                )}
              </CardContent>
            </Card>
          )}

          {workflow.scoreExplanation && (
            <Card className="border-border shadow-sm">
              <CardHeader className="pb-3">
                <CardTitle className="text-sm font-bold flex items-center justify-between gap-2">
                  <span>Score Breakdown &amp; Methodology</span>
                  <Badge variant="outline" className="text-[10px] font-normal text-muted-foreground">
                    {workflow.probabilityCalibrationStatus === "heuristic_uncalibrated" ||
                    workflow.scoreExplanation.probability_calibration_status === "heuristic_uncalibrated"
                      ? "Heuristic · Uncalibrated"
                      : String(workflow.scoreExplanation.probability_calibration_status || "Estimate")}
                  </Badge>
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-3 text-xs">
                {workflow.dimensionScores && Object.keys(workflow.dimensionScores).length > 0 && (
                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                      <span>JD Match Dimensions</span>
                      {typeof workflow.scoreExplanation.raw_weighted_score === "number" && (
                        <span className="normal-case font-normal tabular-nums">
                          Weighted: {workflow.scoreExplanation.raw_weighted_score.toFixed(1)}%
                          {typeof workflow.scoreExplanation.jd_match_score === "number" &&
                          Math.abs(workflow.scoreExplanation.raw_weighted_score - workflow.scoreExplanation.jd_match_score) >= 0.2
                            ? ` → Capped: ${workflow.scoreExplanation.jd_match_score.toFixed(1)}%`
                            : ""}
                        </span>
                      )}
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
                      {Object.entries(workflow.dimensionScores).map(([key, val]) => {
                        const weight = workflow.scoreExplanation?.dimension_weights?.[key];
                        return (
                          <div key={key} className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg bg-muted/30 border border-border/50">
                            <span className="capitalize truncate text-foreground/90">
                              {key.replace(/_/g, " ")}
                              {typeof weight === "number" ? ` (${Math.round(weight * 100)}%)` : ""}
                            </span>
                            <span className="font-semibold tabular-nums shrink-0">{Number(val).toFixed(0)}</span>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}

                {Array.isArray(workflow.scoreExplanation.applied_factors) &&
                  workflow.scoreExplanation.applied_factors.length > 0 && (
                    <div className="space-y-1.5">
                      <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                        <span>Est. Selection Fit Adjustments</span>
                        {typeof workflow.scoreExplanation.content_fit_score === "number" && (
                          <span className="normal-case font-normal tabular-nums">
                            Content Fit Base: {workflow.scoreExplanation.content_fit_score.toFixed(1)}%
                          </span>
                        )}
                      </div>
                      <div className="space-y-1">
                        {workflow.scoreExplanation.applied_factors.map((f, i) => (
                          <div key={`${f.factor}-${i}`} className="flex items-start justify-between gap-2 px-2.5 py-1.5 rounded-lg bg-indigo-500/5 border border-indigo-500/15">
                            <div className="min-w-0">
                              <span className="font-semibold capitalize">{f.factor.replace(/_/g, " ")}</span>{" "}
                              <span className="text-muted-foreground">({f.category})</span>
                              <p className="text-[11px] text-muted-foreground">{f.reason}</p>
                            </div>
                            <span className="font-semibold tabular-nums shrink-0 text-indigo-700 dark:text-indigo-300">
                              {f.impact_pts > 0 ? `+${f.impact_pts}` : f.impact_pts} pts
                            </span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                {Array.isArray(workflow.scoreExplanation.limitations) &&
                  workflow.scoreExplanation.limitations.length > 0 && (
                    <div className="p-2.5 rounded-lg bg-muted/35 border border-border/50 text-[11px] text-muted-foreground space-y-0.5">
                      <span className="font-semibold text-foreground/80 block">Limitations</span>
                      {workflow.scoreExplanation.limitations.map((lim, i) => (
                        <p key={i}>• {lim}</p>
                      ))}
                    </div>
                  )}
              </CardContent>
            </Card>
          )}

          {workflow.attemptHistory.length > 0 && (
            <Card className="border-border shadow-sm">
              <CardHeader className="pb-3">
                <CardTitle className="text-sm font-bold">
                  Evaluation & Optimization Critic Loop (Max {maxAttempts} Attempts)
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  {workflow.attemptHistory.map((item) => (
                    <div
                      key={`${item.attempt}-${item.label}`}
                      className={`p-3.5 rounded-xl border space-y-2 ${
                        item.is_best
                          ? "bg-emerald-500/5 border-emerald-500/35"
                          : "bg-muted/25 border-border/60"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-bold">{item.label}</span>
                        <div className="flex items-center gap-1.5">
                          {item.is_best && (
                            <Badge className="bg-emerald-600 text-white text-[10px]">
                              Best Retained
                            </Badge>
                          )}
                          <Badge variant="outline" className="text-[10px]">
                            {item.shortlisting_chances?.replace(/_/g, " ") || "—"}
                          </Badge>
                        </div>
                      </div>

                      <div className="flex items-center gap-4 text-xs">
                        <span>
                          Match:{" "}
                          <strong className="tabular-nums">
                            {item.matching_score !== null ? `${item.matching_score.toFixed(1)}%` : "—"}
                          </strong>
                        </span>
                        <span>
                          Est. Fit:{" "}
                          <strong className="tabular-nums">
                            {item.selection_probability !== null
                              ? `~${item.selection_probability.toFixed(1)}%`
                              : "—"}
                          </strong>
                        </span>
                        <span className="text-muted-foreground">
                          {item.page_count ? `${item.page_count}p` : "—"}
                        </span>
                      </div>

                      {item.error && (
                        <p className="text-[11px] text-destructive">{item.error}</p>
                      )}
                    </div>
                  ))}
                </div>
              </CardContent>
            </Card>
          )}
        </div>

        {/* Right 5 Cols: Eligibility + Live Agent Activity Log + Submitted JD */}
        <div className="lg:col-span-5">
          <Card className="border-border shadow-sm">
            <CardHeader className="pb-3">
              <CardTitle className="text-sm font-bold">
                Live Agent Activity Log ({workflow.progressEvents.length})
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              {workflow.eligibilityReasoning && (
                <div className="p-3 rounded-xl bg-muted/35 border border-border/50 text-xs space-y-1">
                  <span className="font-bold text-[11px] uppercase tracking-wider text-muted-foreground block">
                    Eligibility Assessment ({workflow.isEligible ? "Eligible" : "Ineligible"})
                  </span>
                  <p className="text-foreground/90 leading-relaxed">{workflow.eligibilityReasoning}</p>
                </div>
              )}

              <div className="max-h-[340px] overflow-y-auto space-y-2 pr-1">
                {workflow.progressEvents.length === 0 ? (
                  <p className="text-xs text-muted-foreground">No events recorded yet.</p>
                ) : (
                  [...workflow.progressEvents].reverse().map((evt, idx) => (
                    <div
                      key={`${evt.timestamp}-${idx}`}
                      className="flex items-start gap-2 text-xs p-2.5 rounded-lg bg-muted/25 border border-border/40"
                    >
                      <span className="text-[10px] font-mono text-muted-foreground shrink-0 mt-0.5 tabular-nums">
                        {new Date(evt.timestamp).toLocaleTimeString()}
                      </span>
                      <Badge variant="outline" className="text-[10px] shrink-0">
                        {formatAgentDisplayName(evt.agent)}
                      </Badge>
                      <span className="text-foreground/90 leading-snug break-words">{evt.message}</span>
                    </div>
                  ))
                )}
              </div>

              <div className="pt-2 border-t border-border/50">
                <button
                  type="button"
                  onClick={() => setShowJd((v) => !v)}
                  className="flex items-center gap-1.5 text-xs font-semibold text-indigo-600 dark:text-indigo-400 hover:underline cursor-pointer"
                >
                  {showJd ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                  {showJd ? "Hide Submitted Job Description" : "View Submitted Job Description"}
                </button>
                {showJd && (
                  <pre className="mt-2 whitespace-pre-wrap text-xs font-sans text-foreground/85 bg-muted/30 p-3.5 rounded-xl border border-border/50 max-h-[300px] overflow-y-auto">
                    {workflow.jdText}
                  </pre>
                )}
              </div>
            </CardContent>
          </Card>
        </div>
      </div>

      <ConfirmDialog
        open={confirmDeleteOpen}
        onOpenChange={setConfirmDeleteOpen}
        variant="destructive"
        title="Delete workflow?"
        description="This will permanently delete this workflow record and its generated resume. This action cannot be undone."
        details={
          <div className="space-y-1">
            <p className="font-semibold text-foreground break-words">
              {workflow.title}
            </p>
            <p className="text-[11px] text-muted-foreground">
              Status: {meta.label}
              {workflow.selectedProfile ? ` · Resume: ${workflow.selectedProfile}` : ""}
            </p>
          </div>
        }
        confirmLabel="Delete Workflow"
        loadingLabel="Deleting..."
        isLoading={isDeleting}
        onConfirm={() => onDelete(workflow.id)}
      />

      <JobDetailModal
        jobId={workflow.jobRecordId}
        open={jobModalOpen}
        onOpenChange={setJobModalOpen}
      />
    </div>
  );
}
