import type { JobStatus } from "@/types";

export interface JobStatusMeta {
  value: JobStatus;
  label: string;
  badgeClass: string;
  triggerClass: string;
  dotClass: string;
  cardClass: string;
  modalClass: string;
}

export const JOB_STATUS_OPTIONS: JobStatus[] = [
  "open_to_apply",
  "applied",
  "expired",
  "not_eligible",
  "review_pending",
];

export const JOB_STATUS_CONFIG: Record<JobStatus, JobStatusMeta> = {
  open_to_apply: {
    value: "open_to_apply",
    label: "Open To Apply",
    badgeClass: "bg-blue-500/10 text-blue-600 dark:text-blue-400 border-blue-500/25",
    triggerClass:
      "bg-blue-500/10 hover:bg-blue-500/15 text-blue-700 dark:text-blue-300 border-blue-500/30",
    dotClass: "bg-blue-500",
    cardClass:
      "border-border/60 hover:border-indigo-500/40 bg-card hover:bg-accent/20 hover:shadow-indigo-500/10",
    modalClass: "border border-border",
  },
  applied: {
    value: "applied",
    label: "Applied",
    badgeClass: "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 border-emerald-500/30",
    triggerClass:
      "bg-emerald-500/15 hover:bg-emerald-500/20 text-emerald-700 dark:text-emerald-300 border-emerald-500/40 font-semibold",
    dotClass: "bg-emerald-500",
    cardClass: "border-emerald-500/30 bg-emerald-500/5 dark:bg-emerald-950/10",
    modalClass: "border-2 border-emerald-500/50 shadow-[0_0_20px_-3px_rgba(16,185,129,0.15)]",
  },
  expired: {
    value: "expired",
    label: "Expired",
    badgeClass: "bg-red-500/10 text-red-600 dark:text-red-400 border-red-500/30",
    triggerClass:
      "bg-red-500/10 hover:bg-red-500/20 text-red-700 dark:text-red-300 border-red-500/35 font-semibold",
    dotClass: "bg-red-500",
    cardClass:
      "border-red-500/30 bg-red-500/5 dark:bg-red-950/10 hover:border-red-500/50 hover:shadow-red-500/10 opacity-75 hover:opacity-100",
    modalClass: "border-2 border-red-500/50 shadow-[0_0_20px_-3px_rgba(239,68,68,0.15)]",
  },
  not_eligible: {
    value: "not_eligible",
    label: "Not Eligible",
    badgeClass: "bg-slate-500/10 text-slate-600 dark:text-slate-400 border-slate-500/25",
    triggerClass:
      "bg-slate-500/10 hover:bg-slate-500/20 text-slate-700 dark:text-slate-300 border-slate-500/30",
    dotClass: "bg-slate-500",
    cardClass:
      "border-slate-500/30 bg-slate-500/5 dark:bg-slate-900/20 opacity-75 hover:opacity-100",
    modalClass: "border-2 border-slate-500/40",
  },
  review_pending: {
    value: "review_pending",
    label: "Review Pending",
    badgeClass: "bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/25",
    triggerClass:
      "bg-amber-500/10 hover:bg-amber-500/20 text-amber-700 dark:text-amber-300 border-amber-500/30",
    dotClass: "bg-amber-500",
    cardClass: "border-amber-500/30 bg-amber-500/5 dark:bg-amber-950/10",
    modalClass: "border-2 border-amber-500/40",
  },
};

export function getJobStatusMeta(status?: string | null): JobStatusMeta {
  if (status && status in JOB_STATUS_CONFIG) {
    return JOB_STATUS_CONFIG[status as JobStatus];
  }
  return JOB_STATUS_CONFIG.review_pending;
}
