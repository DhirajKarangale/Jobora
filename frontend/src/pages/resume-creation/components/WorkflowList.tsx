import { useMemo, useState } from "react";
import { Clock, CheckCircle2, AlertTriangle, Loader2, XCircle, Sparkles } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import type { ResumeCreationWorkflow } from "@/types";
import {
  computeLiveTotalMs,
  formatDurationMs,
  getWorkflowStatusMeta,
  isOngoingStatus,
} from "../utils";

type FilterTab = "all" | "ongoing" | "approval" | "completed" | "stopped";

interface WorkflowListProps {
  workflows: ResumeCreationWorkflow[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  nowMs: number;
}

export function WorkflowList({ workflows, selectedId, onSelect, nowMs }: WorkflowListProps) {
  const [filter, setFilter] = useState<FilterTab>("all");

  const filtered = useMemo(() => {
    switch (filter) {
      case "ongoing":
        return workflows.filter((w) => isOngoingStatus(w.status));
      case "approval":
        return workflows.filter((w) => w.status === "awaiting_approval");
      case "completed":
        return workflows.filter((w) => w.status === "completed");
      case "stopped":
        return workflows.filter((w) => w.status === "cancelled" || w.status === "failed");
      default:
        return workflows;
    }
  }, [workflows, filter]);

  const tabs: { key: FilterTab; label: string; count: number }[] = [
    { key: "all", label: "All", count: workflows.length },
    { key: "ongoing", label: "Ongoing", count: workflows.filter((w) => isOngoingStatus(w.status)).length },
    {
      key: "approval",
      label: "Approval",
      count: workflows.filter((w) => w.status === "awaiting_approval").length,
    },
    { key: "completed", label: "Completed", count: workflows.filter((w) => w.status === "completed").length },
    {
      key: "stopped",
      label: "Stopped",
      count: workflows.filter((w) => w.status === "cancelled" || w.status === "failed").length,
    },
  ];

  return (
    <div className="bg-card border border-border rounded-xl shadow-sm overflow-hidden flex flex-col h-full min-h-[320px] max-h-[420px]">
      <div className="p-4 border-b border-border/60 space-y-2.5 shrink-0">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-bold tracking-tight">Ongoing & Previous Workflows</h3>
          <span className="text-[11px] text-muted-foreground font-medium">
            {filtered.length} shown
          </span>
        </div>

        <div className="flex flex-wrap gap-1.5">
          {tabs.map((tab) => (
            <button
              key={tab.key}
              type="button"
              onClick={() => setFilter(tab.key)}
              className={`px-2.5 py-1 rounded-full text-[11px] font-semibold transition-colors cursor-pointer ${
                filter === tab.key
                  ? "bg-indigo-600 text-white"
                  : "bg-muted/60 text-muted-foreground hover:bg-muted hover:text-foreground"
              }`}
            >
              {tab.label} ({tab.count})
            </button>
          ))}
        </div>
      </div>

      <div className="divide-y divide-border/50 flex-1 overflow-y-auto">
        {filtered.length === 0 ? (
          <div className="p-10 text-center text-muted-foreground space-y-2">
            <Sparkles className="w-8 h-8 mx-auto text-indigo-500/30" />
            <p className="text-sm font-medium">No workflows match this filter.</p>
            <p className="text-xs">Paste a job description above to start a resume creation workflow.</p>
          </div>
        ) : (
          filtered.map((wf) => {
            const meta = getWorkflowStatusMeta(wf.status);
            const isSelected = wf.id === selectedId;
            const liveTotal = computeLiveTotalMs(wf, nowMs);

            return (
              <button
                key={wf.id}
                type="button"
                onClick={() => onSelect(wf.id)}
                className={`w-full text-left p-4 transition-all cursor-pointer space-y-2.5 ${
                  isSelected
                    ? "bg-indigo-500/8 border-l-4 border-l-indigo-500"
                    : "hover:bg-muted/30 border-l-4 border-l-transparent"
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="text-sm font-bold text-foreground truncate" title={wf.title}>
                      {wf.title}
                    </p>
                    <p className="text-[11px] text-muted-foreground truncate mt-0.5">
                      {wf.currentActivity || wf.currentStage}
                    </p>
                  </div>
                  <Badge variant="outline" className={`text-[10px] shrink-0 ${meta.badgeClass}`}>
                    {wf.status === "running" && <Loader2 className="w-2.5 h-2.5 mr-1 animate-spin" />}
                    {wf.status === "awaiting_approval" && <AlertTriangle className="w-2.5 h-2.5 mr-1" />}
                    {wf.status === "completed" && <CheckCircle2 className="w-2.5 h-2.5 mr-1" />}
                    {(wf.status === "failed" || wf.status === "cancelled") && <XCircle className="w-2.5 h-2.5 mr-1" />}
                    {meta.label}
                  </Badge>
                </div>

                {(wf.status === "running" || wf.status === "queued" || wf.status === "awaiting_approval") && (
                  <div className="space-y-1">
                    <div className="h-1.5 w-full bg-muted rounded-full overflow-hidden">
                      <div
                        className={`h-full transition-all duration-300 rounded-full ${
                          wf.status === "awaiting_approval" ? "bg-amber-500" : "bg-indigo-500"
                        }`}
                        style={{ width: `${Math.max(4, Math.min(100, wf.progressPercent))}%` }}
                      />
                    </div>
                  </div>
                )}

                <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-muted-foreground">
                  <div className="flex items-center gap-1.5 flex-wrap">
                    {wf.selectedProfile && (
                      <span className="px-1.5 py-0.5 rounded bg-muted font-semibold text-foreground/80">
                        {wf.selectedProfile}
                      </span>
                    )}
                    {wf.finalMatchScore !== null && (
                      <span className="px-1.5 py-0.5 rounded bg-teal-500/10 text-teal-700 dark:text-teal-300 font-semibold">
                        {wf.finalMatchScore.toFixed(1)}% Match
                      </span>
                    )}
                    {wf.finalSelectionProbability !== null && (
                      <span className="px-1.5 py-0.5 rounded bg-indigo-500/10 text-indigo-700 dark:text-indigo-300 font-semibold">
                        {wf.finalSelectionProbability.toFixed(1)}% Sel
                      </span>
                    )}
                  </div>

                  <span className="inline-flex items-center gap-1 tabular-nums">
                    <Clock className="w-3 h-3" />
                    {formatDurationMs(liveTotal)}
                  </span>
                </div>
              </button>
            );
          })
        )}
      </div>
    </div>
  );
}
