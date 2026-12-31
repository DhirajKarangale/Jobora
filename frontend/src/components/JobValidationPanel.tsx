import {
  AlertTriangle,
  Ban,
  CheckCircle2,
  Clock,
  Copy,
  Gauge,
  Globe,
  HelpCircle,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Target,
  XCircle,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import type { JobValidationOverallStatus, JobValidationResult, ValidationCheckState } from "@/types";

interface JobValidationPanelProps {
  result: JobValidationResult;
  onRevalidate?: () => void;
  isRevalidating?: boolean;
  compact?: boolean;
}

const STATUS_META: Record<
  JobValidationOverallStatus,
  {
    label: string;
    badgeClass: string;
    panelClass: string;
    Icon: typeof ShieldCheck;
  }
> = {
  valid: {
    label: "Verified & Eligible",
    badgeClass: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/30",
    panelClass: "border-emerald-500/30 bg-emerald-500/5",
    Icon: ShieldCheck,
  },
  already_applied: {
    label: "Already Applied",
    badgeClass: "bg-sky-500/10 text-sky-700 dark:text-sky-300 border-sky-500/30",
    panelClass: "border-sky-500/30 bg-sky-500/5",
    Icon: CheckCircle2,
  },
  duplicate: {
    label: "Duplicate Found",
    badgeClass: "bg-amber-500/10 text-amber-700 dark:text-amber-300 border-amber-500/30",
    panelClass: "border-amber-500/30 bg-amber-500/5",
    Icon: Copy,
  },
  expired: {
    label: "Expired",
    badgeClass: "bg-destructive/10 text-destructive border-destructive/30",
    panelClass: "border-destructive/30 bg-destructive/5",
    Icon: Clock,
  },
  closed: {
    label: "Closed",
    badgeClass: "bg-destructive/10 text-destructive border-destructive/30",
    panelClass: "border-destructive/30 bg-destructive/5",
    Icon: Ban,
  },
  unavailable: {
    label: "Unavailable",
    badgeClass: "bg-destructive/10 text-destructive border-destructive/30",
    panelClass: "border-destructive/30 bg-destructive/5",
    Icon: XCircle,
  },
  blocked_by_rules: {
    label: "Blocked by Job Rules",
    badgeClass: "bg-orange-500/10 text-orange-700 dark:text-orange-300 border-orange-500/30",
    panelClass: "border-orange-500/30 bg-orange-500/5",
    Icon: ShieldAlert,
  },
  ineligible: {
    label: "Ineligible",
    badgeClass: "bg-orange-500/10 text-orange-700 dark:text-orange-300 border-orange-500/30",
    panelClass: "border-orange-500/30 bg-orange-500/5",
    Icon: AlertTriangle,
  },
  unverified: {
    label: "Unverified — Check Manually",
    badgeClass: "bg-amber-500/10 text-amber-700 dark:text-amber-300 border-amber-500/30",
    panelClass: "border-amber-500/30 bg-amber-500/5",
    Icon: HelpCircle,
  },
};

function CheckIcon({ status }: { status: ValidationCheckState }) {
  if (status === "pass") return <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500 shrink-0 mt-0.5" />;
  if (status === "fail") return <XCircle className="w-3.5 h-3.5 text-destructive shrink-0 mt-0.5" />;
  if (status === "warn") return <AlertTriangle className="w-3.5 h-3.5 text-amber-500 shrink-0 mt-0.5" />;
  return <HelpCircle className="w-3.5 h-3.5 text-muted-foreground shrink-0 mt-0.5" />;
}

export function JobValidationPanel({
  result,
  onRevalidate,
  isRevalidating = false,
  compact = false,
}: JobValidationPanelProps) {
  const meta = STATUS_META[result.overallStatus];
  const StatusIcon = meta.Icon;
  const ai = result.aiEvaluation;

  return (
    <div className={`rounded-xl border p-3.5 sm:p-4 space-y-3 text-xs ${meta.panelClass}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="space-y-1 min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant="outline" className={`font-semibold text-[11px] gap-1 ${meta.badgeClass}`}>
              <StatusIcon className="w-3.5 h-3.5" />
              {meta.label}
            </Badge>
            <Badge variant="secondary" className="text-[10px] font-medium gap-1">
              <Globe className="w-3 h-3" />
              {result.portalName}
            </Badge>
            {result.portalJobId && (
              <span className="text-[10px] text-muted-foreground font-mono truncate max-w-[180px]">
                ID: {result.portalJobId}
              </span>
            )}
          </div>
          <p className="text-[10px] text-muted-foreground">
            Checked {new Date(result.verifiedAt).toLocaleString()}
          </p>
        </div>

        {onRevalidate && (
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={isRevalidating}
            onClick={onRevalidate}
            className="h-7 px-2.5 text-[11px] cursor-pointer shrink-0"
          >
            {isRevalidating ? (
              <>
                <Spinner size="xs" className="mr-1" label="Re-validating" />
                Checking...
              </>
            ) : (
              <>
                <RefreshCw className="w-3 h-3 mr-1" />
                Re-check
              </>
            )}
          </Button>
        )}
      </div>

      {ai?.checked && (ai.jdMatchScore !== null || ai.selectionProbability !== null) && (
        <div className={`grid grid-cols-1 ${compact ? "sm:grid-cols-2" : "sm:grid-cols-3"} gap-2`}>
          <div className="rounded-lg bg-background/80 border border-border/60 p-2.5">
            <div className="flex items-center gap-1 text-[10px] uppercase tracking-wider text-teal-700 dark:text-teal-300 font-semibold">
              <Target className="w-3 h-3" />
              JD Match Score
            </div>
            <div className="text-base font-extrabold tabular-nums mt-0.5">
              {ai.jdMatchScore !== null ? `${ai.jdMatchScore.toFixed(1)}%` : "—"}
            </div>
            {ai.selectedProfile && (
              <div className="text-[10px] text-muted-foreground">Track: {ai.selectedProfile}</div>
            )}
          </div>

          <div className="rounded-lg bg-background/80 border border-border/60 p-2.5">
            <div className="flex items-center gap-1 text-[10px] uppercase tracking-wider text-indigo-700 dark:text-indigo-300 font-semibold">
              <Gauge className="w-3 h-3" />
              Est. Selection Fit
            </div>
            <div className="text-base font-extrabold tabular-nums mt-0.5">
              {ai.selectionProbability !== null ? `~${ai.selectionProbability.toFixed(1)}%` : "—"}
            </div>
            <div className="text-[10px] text-muted-foreground">
              {ai.shortlistingChances ? `${ai.shortlistingChances.replace(/_/g, " ")} · Uncalibrated` : "Heuristic estimate"}
            </div>
          </div>

          {!compact && (
            <div className="rounded-lg bg-background/80 border border-border/60 p-2.5">
              <div className="text-[10px] uppercase tracking-wider text-muted-foreground font-semibold">
                Eligibility Verdict
              </div>
              <div className="text-sm font-bold mt-0.5">
                {ai.isEligible === true
                  ? `Eligible (${ai.matchTier || "HIGH"})`
                  : ai.isEligible === false
                    ? "Not Eligible"
                    : "Unknown"}
              </div>
              {ai.roleCategory && (
                <div className="text-[10px] text-muted-foreground">Category: {ai.roleCategory}</div>
              )}
            </div>
          )}
        </div>
      )}

      {result.blockingReasons.length > 0 && (
        <div className="rounded-lg bg-destructive/10 border border-destructive/25 p-2.5 space-y-1">
          <div className="text-[10px] font-bold uppercase tracking-wider text-destructive">
            Blocking Issues
          </div>
          <ul className="space-y-0.5 text-[11px] text-foreground/90 list-disc pl-4">
            {result.blockingReasons.map((reason, idx) => (
              <li key={idx}>{reason}</li>
            ))}
          </ul>
        </div>
      )}

      {result.warnings.length > 0 && (
        <div className="rounded-lg bg-amber-500/10 border border-amber-500/25 p-2.5 space-y-1">
          <div className="text-[10px] font-bold uppercase tracking-wider text-amber-700 dark:text-amber-300">
            Verification Warnings
          </div>
          <ul className="space-y-0.5 text-[11px] text-foreground/90 list-disc pl-4">
            {result.warnings.map((warn, idx) => (
              <li key={idx}>{warn}</li>
            ))}
          </ul>
        </div>
      )}

      <div className="space-y-1.5">
        {result.checks.map((check) => (
          <div
            key={check.key}
            className="flex items-start gap-2 rounded-lg bg-background/70 border border-border/50 px-2.5 py-1.5"
          >
            <CheckIcon status={check.status} />
            <div className="min-w-0 flex-1">
              <div className="font-semibold text-[11px] text-foreground">{check.label}</div>
              <div className="text-[11px] text-muted-foreground leading-snug break-words">
                {check.detail}
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
