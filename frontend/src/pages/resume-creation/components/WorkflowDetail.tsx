import { useState } from "react";
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Cpu,
  Download,
  Eye,
  FileText,
  Gauge,
  Loader2,
  Play,
  Sparkles,
  Target,
  Trash2,
  XCircle,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { getWorkflowResumeDownloadUrl } from "@/api/resumeCreation";
import { JOB_STATUS_CONFIG } from "@/components/jobStatusMeta";
import type { JobStatus, ResumeCreationWorkflow } from "@/types";
import { WorkflowJobStatusControl } from "./WorkflowJobStatusControl";
import {
  computeLiveActiveMs,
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
  }) => Promise<unknown>;
  isDeciding: boolean;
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

const RESUME_PROFILES = ["AI", "MERN", "Java"] as const;

export function WorkflowDetail({
  workflow,
  nowMs,
  onDecision,
  isDeciding,
  onDelete,
  isDeleting,
  onSaveJobStatus,
  isSavingJobStatus,
}: WorkflowDetailProps) {
  const [selectedOverrideProfile, setSelectedOverrideProfile] = useState<string>("");
  const [showPreview, setShowPreview] = useState(false);
  const [showJd, setShowJd] = useState(false);

  if (!workflow) {
    return (
      <Card className="border-dashed border-border/80 bg-card/50 py-14 flex flex-col items-center justify-center p-8 text-center">
        <FileText className="w-12 h-12 text-indigo-500/30 mb-3" />
        <h3 className="text-lg font-bold">No Workflow Selected</h3>
        <p className="text-xs sm:text-sm text-muted-foreground max-w-md mt-1">
          Submit a job description above or select an ongoing or previous workflow to view live multi-agent progress, scores, timing metrics, and generated resumes.
        </p>
      </Card>
    );
  }

  const meta = getWorkflowStatusMeta(workflow.status);
  const steps = getPipelineSteps(workflow);
  const liveTotalMs = computeLiveTotalMs(workflow, nowMs);
  const liveActiveMs = computeLiveActiveMs(workflow, nowMs);
  const activeProfile =
    selectedOverrideProfile &&
    (RESUME_PROFILES as readonly string[]).includes(selectedOverrideProfile)
      ? selectedOverrideProfile
      : workflow.selectedProfile || "MERN";

  const displayMatch = workflow.finalMatchScore ?? workflow.baselineMatchScore;
  const displaySelection =
    workflow.finalSelectionProbability ?? workflow.baselineSelectionProbability;

  const downloadUrl = getWorkflowResumeDownloadUrl(workflow.id, false);
  const previewUrl = getWorkflowResumeDownloadUrl(workflow.id, true);

  return (
    <div className="space-y-5">
      {/* Full-Width Workflow Overview Card */}
      <Card className="border-border shadow-sm">
        <CardHeader className="pb-4">
          <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
            <div className="space-y-1.5 min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant="outline" className={`text-xs font-semibold ${meta.badgeClass}`}>
                  {workflow.status === "running" && <Loader2 className="w-3 h-3 mr-1 animate-spin" />}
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

              <CardTitle className="text-xl font-extrabold tracking-tight break-words">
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
                  onClick={() => {
                    if (confirm("Delete this workflow record and its generated resume?")) {
                      void onDelete(workflow.id);
                    }
                  }}
                  className="text-xs h-8 text-destructive hover:bg-destructive/10 border-destructive/25 shrink-0 cursor-pointer"
                >
                  <Trash2 className="w-3.5 h-3.5 mr-1.5" />
                  Delete
                </Button>
              )}
            </div>
          </div>
        </CardHeader>

        <CardContent className="space-y-5">
          {/* 4 Balanced Metric Cards */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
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

            <div className="p-4 rounded-xl bg-indigo-500/5 border border-indigo-500/20 space-y-1">
              <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-indigo-700 dark:text-indigo-300">
                <span>Selection %</span>
                <Gauge className="w-4 h-4 shrink-0" />
              </div>
              <div className="text-2xl font-black text-foreground tabular-nums">
                {displaySelection !== null ? `${displaySelection.toFixed(1)}%` : "—"}
              </div>
              <div className="text-[11px] text-muted-foreground">
                {workflow.baselineSelectionProbability !== null &&
                workflow.finalSelectionProbability !== null
                  ? `Initial: ${workflow.baselineSelectionProbability.toFixed(1)}%`
                  : workflow.shortlistingChances
                    ? `Chances: ${workflow.shortlistingChances.replace(/_/g, " ")}`
                    : "Pending evaluation"}
              </div>
            </div>

            <div className="p-4 rounded-xl bg-muted/40 border border-border/60 space-y-1">
              <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                <span>Total Time</span>
                <Clock className="w-4 h-4 shrink-0" />
              </div>
              <div className="text-2xl font-black text-foreground tabular-nums">
                {formatDurationMs(liveTotalMs)}
              </div>
              <div className="text-[11px] text-muted-foreground">
                Incl. queue & wait time
              </div>
            </div>

            <div className="p-4 rounded-xl bg-emerald-500/5 border border-emerald-500/20 space-y-1">
              <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-emerald-700 dark:text-emerald-300">
                <span>Actual Processing</span>
                <Cpu className="w-4 h-4 shrink-0" />
              </div>
              <div className="text-2xl font-black text-foreground tabular-nums">
                {formatDurationMs(liveActiveMs)}
              </div>
              <div className="text-[11px] text-muted-foreground">
                Excl. queue ({formatDurationMs(workflow.queueTimeMs)}) & wait ({formatDurationMs(workflow.approvalWaitMs)})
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
                    {workflow.isEligible === false
                      ? "Candidate Marked Ineligible — Proceed Anyway?"
                      : "No Suitable Primary Resume Matched — Proceed Anyway?"}
                  </h4>
                  <p className="text-xs leading-relaxed text-foreground/90">
                    {workflow.approvalReason || workflow.eligibilityReasoning}
                  </p>
                </div>
              </div>

              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-2 border-t border-amber-500/20">
                <div className="flex items-center gap-2 text-xs">
                  <span className="font-semibold text-muted-foreground">Resume track to use:</span>
                  <select
                    value={activeProfile}
                    onChange={(e) => setSelectedOverrideProfile(e.target.value)}
                    className="h-8 px-2.5 rounded-md border border-border bg-background text-xs font-semibold"
                  >
                    {RESUME_PROFILES.map((p) => (
                      <option key={p} value={p}>
                        {p} {p === workflow.selectedProfile ? "(Suggested Fallback)" : ""}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="flex items-center gap-2">
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={isDeciding}
                    onClick={() =>
                      void onDecision({ workflowId: workflow.id, decision: "cancel" })
                    }
                    className="h-8 text-xs border-destructive/40 text-destructive hover:bg-destructive/10 cursor-pointer"
                  >
                    <XCircle className="w-3.5 h-3.5 mr-1.5" />
                    Cancel
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    disabled={isDeciding}
                    onClick={() =>
                      void onDecision({
                        workflowId: workflow.id,
                        decision: "proceed",
                        profileName: activeProfile,
                      })
                    }
                    className="h-8 text-xs bg-amber-600 hover:bg-amber-700 text-white font-semibold cursor-pointer"
                  >
                    {isDeciding ? (
                      <Loader2 className="w-3.5 h-3.5 mr-1.5 animate-spin" />
                    ) : (
                      <Play className="w-3.5 h-3.5 mr-1.5" />
                    )}
                    Proceed Anyway
                  </Button>
                </div>
              </div>
            </div>
          )}

          {/* Error Banner */}
          {workflow.status === "failed" && workflow.errorMessage && (
            <div className="p-4 rounded-xl border border-destructive/40 bg-destructive/10 flex items-start gap-2.5 text-xs text-destructive">
              <XCircle className="w-4 h-4 shrink-0 mt-0.5" />
              <div>
                <span className="font-bold block">Workflow Failed</span>
                <span>{workflow.errorMessage}</span>
              </div>
            </div>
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

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5">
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
                    {step.state === "active" && <Loader2 className="w-3.5 h-3.5 shrink-0 animate-spin" />}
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
                  Attempts: {workflow.optimizationAttempts}/3 (Best: #{workflow.bestAttempt})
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
                      Retained {workflow.bestAttempt === 0 ? "Baseline" : `Optimization Attempt #${workflow.bestAttempt}`} · {workflow.pageCount || 1} page PDF · {workflow.shortlistingChances?.replace(/_/g, " ") || "READY"}
                    </p>
                  </div>

                  <div className="flex items-center gap-2 shrink-0">
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      onClick={() => setShowPreview((v) => !v)}
                      className="h-9 text-xs font-semibold cursor-pointer"
                    >
                      <Eye className="w-3.5 h-3.5 mr-1.5" />
                      {showPreview ? "Hide Preview" : "Preview PDF"}
                    </Button>
                    <a href={downloadUrl} download="DhirajKarangale.pdf">
                      <Button
                        type="button"
                        size="sm"
                        className="h-9 text-xs font-bold bg-emerald-600 hover:bg-emerald-700 text-white cursor-pointer"
                      >
                        <Download className="w-3.5 h-3.5 mr-1.5" />
                        Download Resume
                      </Button>
                    </a>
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
                  <div className="rounded-xl overflow-hidden border border-border bg-background">
                    <iframe
                      title={`Generated Resume Preview - ${workflow.title}`}
                      src={previewUrl}
                      className="w-full h-[640px]"
                    />
                  </div>
                )}
              </CardContent>
            </Card>
          )}

          {workflow.attemptHistory.length > 0 && (
            <Card className="border-border shadow-sm">
              <CardHeader className="pb-3">
                <CardTitle className="text-sm font-bold">
                  Evaluation & Optimization Critic Loop (Max 3 Attempts)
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
                          Selection:{" "}
                          <strong className="tabular-nums">
                            {item.selection_probability !== null
                              ? `${item.selection_probability.toFixed(1)}%`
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
    </div>
  );
}
