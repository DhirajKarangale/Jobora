import type { ResumeCreationWorkflow, ResumeWorkflowStatus } from "@/types";

export function formatDurationMs(ms: number | null | undefined): string {
  if (ms === null || ms === undefined || !Number.isFinite(ms) || ms <= 0) {
    return "0s";
  }
  const totalSeconds = Math.round(ms / 1000);
  if (totalSeconds < 60) {
    return `${totalSeconds}s`;
  }
  const mins = Math.floor(totalSeconds / 60);
  const secs = totalSeconds % 60;
  if (mins < 60) {
    return `${mins}m ${secs}s`;
  }
  const hours = Math.floor(mins / 60);
  const remMins = mins % 60;
  return `${hours}h ${remMins}m ${secs}s`;
}

export function isTerminalStatus(status: ResumeWorkflowStatus): boolean {
  return status === "completed" || status === "cancelled" || status === "failed";
}

export function isOngoingStatus(status: ResumeWorkflowStatus): boolean {
  return status === "queued" || status === "running" || status === "awaiting_approval";
}

export function isDeletableStatus(status: ResumeWorkflowStatus): boolean {
  return status !== "running" && status !== "queued";
}

export function computeLiveTotalMs(workflow: ResumeCreationWorkflow, nowMs: number): number {
  if (isTerminalStatus(workflow.status)) {
    return workflow.totalDurationMs;
  }
  if (!workflow.createdAt) return workflow.totalDurationMs;
  const created = Date.parse(workflow.createdAt);
  if (!Number.isFinite(created)) return workflow.totalDurationMs;
  return Math.max(workflow.activeProcessingMs, nowMs - created);
}

export function computeLiveActiveMs(workflow: ResumeCreationWorkflow, nowMs: number): number {
  if (workflow.status !== "running") {
    return workflow.activeProcessingMs;
  }
  const anchorIso = workflow.resumedAt || workflow.startedAt;
  if (!anchorIso) return workflow.activeProcessingMs;
  const anchor = Date.parse(anchorIso);
  if (!Number.isFinite(anchor)) return workflow.activeProcessingMs;
  // Approximate live active time while running by adding elapsed since segment start
  // minus queue time when in Phase 1; persisted exact value replaces it on pause/finish.
  if (workflow.resumedAt) {
    return workflow.activeProcessingMs + Math.max(0, nowMs - anchor);
  }
  return Math.max(workflow.activeProcessingMs, nowMs - anchor);
}

export function getWorkflowStatusMeta(status: ResumeWorkflowStatus): {
  label: string;
  badgeClass: string;
  dotClass: string;
} {
  switch (status) {
    case "queued":
      return {
        label: "Queued",
        badgeClass: "bg-slate-500/10 text-slate-600 dark:text-slate-300 border-slate-500/25",
        dotClass: "bg-slate-400",
      };
    case "running":
      return {
        label: "Processing",
        badgeClass: "bg-indigo-500/10 text-indigo-600 dark:text-indigo-400 border-indigo-500/30",
        dotClass: "bg-indigo-500",
      };
    case "awaiting_approval":
      return {
        label: "Needs Approval",
        badgeClass: "bg-amber-500/15 text-amber-700 dark:text-amber-300 border-amber-500/35",
        dotClass: "bg-amber-500",
      };
    case "completed":
      return {
        label: "Completed",
        badgeClass: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30",
        dotClass: "bg-emerald-500",
      };
    case "cancelled":
      return {
        label: "Cancelled",
        badgeClass: "bg-muted text-muted-foreground border-border",
        dotClass: "bg-muted-foreground",
      };
    case "failed":
      return {
        label: "Failed",
        badgeClass: "bg-destructive/15 text-destructive border-destructive/30",
        dotClass: "bg-destructive",
      };
  }
}

export interface PipelineStepView {
  key: string;
  label: string;
  agent: string;
  state: "done" | "active" | "paused" | "failed" | "pending";
}

export function getPipelineSteps(workflow: ResumeCreationWorkflow, maxOptimizationAttempts = 3): PipelineStepView[] {
  const stage = workflow.currentStage;
  const status = workflow.status;

  const latestIndexEvent = [...(workflow.progressEvents || [])]
    .reverse()
    .find((evt) => evt.stage === "indexing_resume");
  const indexData = latestIndexEvent?.data;
  const vectorIndexed =
    typeof indexData?.vector_indexed === "boolean" ? indexData.vector_indexed : null;
  const indexingDurationMs =
    typeof indexData?.indexing_duration_ms === "number" ? indexData.indexing_duration_ms : null;

  const orderIndex = (() => {
    if (stage === "completed") return 6;
    if (stage === "indexing_resume") return 5;
    if (stage === "saving_resume") return 4;
    if (
      stage.startsWith("optimization_attempt_") ||
      stage.startsWith("reassessment_attempt_") ||
      stage.startsWith("attempt_")
    ) {
      return 3;
    }
    if (stage === "baseline_evaluation" || stage === "baseline_evaluated") return 2;
    if (
      stage === "resume_selection" ||
      stage === "auto_proceeding" ||
      stage === "awaiting_user_approval" ||
      stage === "approved_queued" ||
      stage === "resumed_after_approval"
    ) {
      return 1;
    }
    if (stage === "eligibility_check") return 0;
    if (
      stage === "validating_job" ||
      stage === "validation_awaiting_approval" ||
      stage === "validation_passed" ||
      stage === "validation_skipped"
    ) {
      return -1;
    }
    return -1;
  })();

  const embeddingModelLabel =
    typeof indexData?.embedding_model === "string" && indexData.embedding_model.trim()
      ? `${indexData.embedding_model.trim()} (pgvector)`
      : "pgvector";
  const indexAgentLabel =
    vectorIndexed === true
      ? indexingDurationMs !== null
        ? `Indexed (${indexingDurationMs}ms)`
        : "Indexed in pgvector"
      : vectorIndexed === false
        ? "Skipped (non-fatal)"
        : embeddingModelLabel;

  const defs = [
    { key: "eligibility", label: "Eligibility Check", agent: "JobEligibilityAgent" },
    { key: "selection", label: "Resume Selection", agent: "ResumeSelectionAgent" },
    { key: "evaluation", label: "Initial Evaluation", agent: "ResumeEvaluationAgent" },
    { key: "optimization", label: `Critic & Optimize (≤${maxOptimizationAttempts})`, agent: "Optimization ↔ Evaluation" },
    { key: "finalize", label: "Final PDF Saved", agent: "ResumeOptimizationAgent" },
    { key: "indexing", label: "Vector Index", agent: indexAgentLabel },
  ];

  return defs.map((d, idx) => {
    let state: PipelineStepView["state"] = "pending";
    if (status === "completed") {
      state = d.key === "indexing" && vectorIndexed === false ? "paused" : "done";
    } else if (status === "awaiting_approval") {
      if (stage === "validation_awaiting_approval") {
        state = idx === 0 ? "paused" : "pending";
      } else {
        state = idx < 1 ? "done" : idx === 1 ? "paused" : "pending";
      }
    } else if (status === "failed" || status === "cancelled") {
      if (idx < orderIndex) state = "done";
      else if (idx === Math.max(0, orderIndex)) state = "failed";
      else state = "pending";
    } else if (status === "running") {
      if (idx < orderIndex) state = "done";
      else if (idx === orderIndex) state = "active";
      else state = "pending";
    } else if (status === "queued") {
      if (idx < orderIndex) state = "done";
      else if (idx === Math.max(0, orderIndex)) state = "active";
      else state = "pending";
    }
    return { ...d, state };
  });
}

export function formatAgentDisplayName(agent: string): string {
  switch (agent) {
    case "eligibility":
      return "Eligibility Agent";
    case "resume_selection":
      return "Resume Selection Agent";
    case "resume_matching":
      return "Matching Agent";
    case "selection_probability":
      return "Probability Agent";
    case "resume_evaluation":
      return "Evaluation Agent";
    case "resume_optimization":
      return "Optimization Agent";
    case "resume_creation":
      return "Resume Creation Agent";
    case "vector_index":
      return "Vector Index";
    case "validator":
      return "Job Validator";
    case "coordinator":
      return "Coordinator";
    default:
      return agent;
  }
}
