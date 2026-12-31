import * as React from "react";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  FileCode2,
  Info,
  ShieldAlert,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import type { ProfileChatMessageMetadata } from "@/api/profileChat";
import { cn } from "@/lib/utils";

function formatPreviewValue(val: unknown): string {
  if (val === undefined || val === null) return "∅ (empty)";
  if (typeof val === "string") return val;
  if (typeof val === "boolean" || typeof val === "number") return String(val);
  try {
    return JSON.stringify(val, null, 2);
  } catch {
    return String(val);
  }
}

const ACTION_BADGE_MAP: Record<string, { label: string; cls: string }> = {
  add: { label: "ADD", cls: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30" },
  create_file: { label: "NEW FILE", cls: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30" },
  update: { label: "UPDATE", cls: "bg-indigo-500/15 text-indigo-700 dark:text-indigo-300 border-indigo-500/30" },
  replace: { label: "REPLACE", cls: "bg-sky-500/15 text-sky-700 dark:text-sky-300 border-sky-500/30" },
  sync: { label: "SYNC", cls: "bg-violet-500/15 text-violet-700 dark:text-violet-300 border-violet-500/30" },
  regenerate: { label: "REGEN", cls: "bg-slate-500/15 text-slate-700 dark:text-slate-300 border-slate-500/30" },
  remove: { label: "REMOVE", cls: "bg-rose-500/15 text-rose-700 dark:text-rose-300 border-rose-500/30" },
  delete_file: { label: "DELETE", cls: "bg-rose-500/15 text-rose-700 dark:text-rose-300 border-rose-500/30" },
};

const STATUS_STYLE_MAP: Record<string, { label: string; cls: string; icon: React.ComponentType<{ className?: string }> }> = {
  pending_confirmation: {
    label: "Awaiting Confirmation",
    cls: "border-amber-500/35 bg-amber-500/10 text-amber-800 dark:text-amber-300",
    icon: ShieldAlert,
  },
  applied: {
    label: "Applied & Verified",
    cls: "border-emerald-500/35 bg-emerald-500/10 text-emerald-800 dark:text-emerald-300",
    icon: CheckCircle2,
  },
  cancelled: {
    label: "Cancelled",
    cls: "border-border bg-muted/60 text-muted-foreground",
    icon: XCircle,
  },
  failed: {
    label: "Not Applied",
    cls: "border-destructive/35 bg-destructive/10 text-destructive",
    icon: AlertTriangle,
  },
};

interface ProfileChatChangeCardProps {
  metadata: ProfileChatMessageMetadata;
  onConfirm?: () => void;
  onCancel?: () => void;
  isConfirming?: boolean;
  isCancelling?: boolean;
}

export function ProfileChatChangeCard({
  metadata,
  onConfirm,
  onCancel,
  isConfirming = false,
  isCancelling = false,
}: ProfileChatChangeCardProps) {
  const status = metadata.status ?? "answered";
  const changes = metadata.changes ?? [];
  const impacted = metadata.impactedReferences ?? [];
  const verification = metadata.verification ?? null;

  const [refsOpen, setRefsOpen] = React.useState(
    impacted.some((r) => r.severity === "warning")
  );
  const [changesExpanded, setChangesExpanded] = React.useState(
    status === "pending_confirmation" || changes.length <= 5
  );

  if (changes.length === 0 && !verification && impacted.length === 0) {
    return null;
  }

  const statusMeta = STATUS_STYLE_MAP[status] ?? STATUS_STYLE_MAP.applied;
  const StatusIcon = statusMeta.icon;
  const touchedFiles = Array.from(new Set(changes.map((c) => c.file)));

  return (
    <div className="mt-3 rounded-xl border border-border/80 bg-background/80 overflow-hidden shadow-xs">
      {/* Header */}
      <div className="px-3.5 py-2.5 border-b border-border/60 bg-muted/30 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <Badge variant="outline" className={cn("text-[10px] font-semibold h-5 px-2 gap-1", statusMeta.cls)}>
            <StatusIcon className="w-3 h-3" />
            {verification?.rolled_back ? "Rolled Back" : statusMeta.label}
          </Badge>
          {metadata.changeSummary && (
            <span className="text-xs font-semibold text-foreground truncate" title={metadata.changeSummary}>
              {metadata.changeSummary}
            </span>
          )}
        </div>
        {touchedFiles.length > 0 && (
          <span className="text-[10px] font-mono text-muted-foreground tabular-nums">
            {changes.length} change{changes.length === 1 ? "" : "s"} · {touchedFiles.length} file
            {touchedFiles.length === 1 ? "" : "s"}
          </span>
        )}
      </div>

      {/* Changes list */}
      {changes.length > 0 && (
        <div className="divide-y divide-border/50">
          {changes.length > 5 && (
            <button
              type="button"
              onClick={() => setChangesExpanded((v) => !v)}
              className="w-full px-3.5 py-2 text-left text-[11px] font-medium text-muted-foreground hover:text-foreground hover:bg-muted/30 flex items-center gap-1.5 cursor-pointer"
            >
              {changesExpanded ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
              {changesExpanded ? "Hide" : "Show"} all {changes.length} file changes
            </button>
          )}

          {changesExpanded &&
            changes.map((c, idx) => {
              const act = ACTION_BADGE_MAP[c.action] ?? ACTION_BADGE_MAP.update;
              return (
                <div key={`${c.file}-${c.location}-${idx}`} className="px-3.5 py-2.5 space-y-1.5">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Badge variant="outline" className={cn("text-[9px] font-bold h-4 px-1.5", act.cls)}>
                      {act.label}
                    </Badge>
                    {c.sensitivity === "destructive" && (
                      <Badge variant="destructive" className="text-[9px] font-bold h-4 px-1.5">
                        DESTRUCTIVE
                      </Badge>
                    )}
                    {c.sensitivity === "sensitive" && (
                      <Badge
                        variant="outline"
                        className="text-[9px] font-bold h-4 px-1.5 bg-amber-500/15 text-amber-800 dark:text-amber-300 border-amber-500/30"
                      >
                        SENSITIVE
                      </Badge>
                    )}
                    {c.auto_synced && (
                      <Badge variant="secondary" className="text-[9px] h-4 px-1.5">
                        auto-sync
                      </Badge>
                    )}
                    <span className="inline-flex items-center gap-1 text-[11px] font-mono font-semibold text-foreground break-all">
                      <FileCode2 className="w-3 h-3 text-muted-foreground shrink-0" />
                      {c.file}
                    </span>
                    <span className="text-[11px] font-mono text-muted-foreground break-all">
                      → {c.location}
                    </span>
                  </div>

                  {c.reason && (
                    <p className="text-[11px] text-muted-foreground leading-snug">{c.reason}</p>
                  )}

                  {(c.before !== null || c.after !== null) && c.action !== "regenerate" && (
                    <div className="grid grid-cols-1 sm:grid-cols-[1fr_auto_1fr] gap-1.5 items-stretch pt-0.5">
                      <div className="rounded-md border border-rose-500/20 bg-rose-500/5 px-2 py-1.5 min-w-0">
                        <span className="block text-[9px] uppercase font-bold tracking-wider text-rose-700/80 dark:text-rose-300/80 mb-0.5">
                          Before
                        </span>
                        <pre className="text-[10.5px] font-mono whitespace-pre-wrap break-words text-foreground/85 max-h-28 overflow-y-auto custom-scrollbar">
                          {formatPreviewValue(c.before)}
                        </pre>
                      </div>
                      <div className="hidden sm:flex items-center justify-center text-muted-foreground/60">
                        <ArrowRight className="w-3.5 h-3.5" />
                      </div>
                      <div className="rounded-md border border-emerald-500/20 bg-emerald-500/5 px-2 py-1.5 min-w-0">
                        <span className="block text-[9px] uppercase font-bold tracking-wider text-emerald-700/80 dark:text-emerald-300/80 mb-0.5">
                          After
                        </span>
                        <pre className="text-[10.5px] font-mono whitespace-pre-wrap break-words text-foreground/90 max-h-28 overflow-y-auto custom-scrollbar">
                          {formatPreviewValue(c.after)}
                        </pre>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
        </div>
      )}

      {/* Impacted References */}
      {impacted.length > 0 && (
        <div className="border-t border-border/60 bg-muted/20">
          <button
            type="button"
            onClick={() => setRefsOpen((v) => !v)}
            className="w-full px-3.5 py-2 text-left text-[11px] font-semibold text-foreground/85 hover:bg-muted/40 flex items-center justify-between gap-2 cursor-pointer"
          >
            <span className="inline-flex items-center gap-1.5">
              {refsOpen ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
              Related references scanned ({impacted.length})
            </span>
            {impacted.some((r) => r.severity === "warning") && (
              <Badge
                variant="outline"
                className="text-[9px] h-4 px-1.5 border-amber-500/35 bg-amber-500/10 text-amber-800 dark:text-amber-300"
              >
                Review
              </Badge>
            )}
          </button>
          {refsOpen && (
            <div className="px-3.5 pb-2.5 space-y-1.5">
              {impacted.map((ref, idx) => (
                <div
                  key={`${ref.location}-${idx}`}
                  className={cn(
                    "rounded-md border px-2.5 py-1.5 text-[11px] flex items-start gap-2",
                    ref.severity === "warning"
                      ? "border-amber-500/30 bg-amber-500/8 text-amber-900 dark:text-amber-200"
                      : "border-border/60 bg-background/70 text-muted-foreground"
                  )}
                >
                  {ref.severity === "warning" ? (
                    <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5 text-amber-600 dark:text-amber-400" />
                  ) : (
                    <Info className="w-3.5 h-3.5 shrink-0 mt-0.5 text-indigo-500" />
                  )}
                  <div className="min-w-0 space-y-0.5">
                    <div className="font-mono text-[10.5px] font-semibold break-all">{ref.location}</div>
                    {ref.note && <p className="leading-snug">{ref.note}</p>}
                    {ref.snippet && (
                      <p className="font-mono text-[10px] opacity-80 break-all">{ref.snippet}</p>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Verification Bar */}
      {verification && (
        <div
          className={cn(
            "px-3.5 py-2 border-t border-border/60 flex flex-wrap items-center gap-x-3 gap-y-1 text-[10.5px]",
            verification.ok
              ? "bg-emerald-500/8 text-emerald-800 dark:text-emerald-300"
              : "bg-destructive/8 text-destructive"
          )}
        >
          <span className="inline-flex items-center gap-1 font-semibold">
            {verification.ok ? <ShieldCheck className="w-3.5 h-3.5" /> : <AlertTriangle className="w-3.5 h-3.5" />}
            {verification.rolled_back
              ? "Automatically rolled back"
              : verification.ok
                ? "Verified on disk"
                : "Verification issue"}
          </span>
          <span>
            Readback: {verification.readback_verified ? "OK" : "FAIL"} ({verification.readback_checks} checks)
          </span>
          <span>
            Validator: {verification.validation_ok ? "Passed" : `${verification.validation_errors.length} error(s)`}
            {verification.warnings.length > 0 ? ` · ${verification.warnings.length} warn` : ""}
          </span>
          {verification.summary_regenerated && <span>Summary regenerated</span>}
          {verification.profile_hash_before &&
            verification.profile_hash_after &&
            verification.profile_hash_before !== verification.profile_hash_after && (
              <span className="font-mono opacity-80">
                {verification.profile_hash_before.slice(0, 7)} → {verification.profile_hash_after.slice(0, 7)}
              </span>
            )}
        </div>
      )}

      {/* Confirmation Actions */}
      {status === "pending_confirmation" && onConfirm && onCancel && (
        <div className="px-3.5 py-2.5 border-t border-amber-500/25 bg-amber-500/8 flex flex-wrap items-center justify-between gap-2">
          <span className="text-[11px] font-medium text-amber-900 dark:text-amber-200">
            Review the exact changes above before applying them to your profile.
          </span>
          <div className="flex items-center gap-2">
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={isConfirming || isCancelling}
              onClick={onCancel}
              className="h-7 px-3 text-xs cursor-pointer"
            >
              {isCancelling ? <Spinner size="xs" className="mr-1" /> : <XCircle className="w-3.5 h-3.5 mr-1" />}
              Cancel
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={isConfirming || isCancelling}
              onClick={onConfirm}
              className="h-7 px-3 text-xs bg-indigo-600 hover:bg-indigo-700 text-white cursor-pointer"
            >
              {isConfirming ? <Spinner size="xs" className="mr-1" /> : <CheckCircle2 className="w-3.5 h-3.5 mr-1" />}
              Confirm & Apply
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
