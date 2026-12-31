import * as React from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  FileCode2,
  FileJson,
  FileText,
  Layers,
  ShieldCheck,
  Sparkles,
  XCircle,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Spinner } from "@/components/ui/spinner";
import type {
  ProfileFileMeta,
  ProfileOverviewResponse,
  ValidateProfileResponse,
} from "@/api/profileManagement";
import { SectionCard } from "./FieldPrimitives";

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function OverviewTab({
  overview,
  validationResult,
  isValidating,
  onValidate,
  isExporting,
  onExportSummary,
  onNavigate,
}: {
  overview: ProfileOverviewResponse;
  validationResult: ValidateProfileResponse | null;
  isValidating: boolean;
  onValidate: () => void;
  isExporting: boolean;
  onExportSummary: () => void;
  onNavigate: (tabId: string, fileTarget?: { group: "examples" | "schemas" | "manifest" | "generated" | "docs"; path: string }) => void;
}) {
  const health = validationResult ?? overview.health;
  const errors = health.errors ?? [];
  const warnings = health.warnings ?? [];
  const missingPrivate = health.missing_private_fields ?? [];
  const counts = overview.summaryCounts ?? {};

  const statCards = [
    { label: "Experience Roles", value: counts.roles ?? 0, tab: "experience" },
    { label: "Projects", value: counts.projects ?? 0, tab: "projects" },
    { label: "Owned Skills", value: counts.owned_skills ?? 0, tab: "skills" },
    { label: "Non-Owned Skills", value: counts.non_owned_skills ?? 0, tab: "skills" },
    { label: "Metrics / Achievements", value: `${counts.metrics ?? 0} / ${counts.achievements ?? 0}`, tab: "achievements" },
    { label: "Resume Tracks", value: counts.tracks ?? 0, tab: "tracks" },
    { label: "Auto-Apply Rules", value: counts.auto_apply_rules ?? 0, tab: "auto_apply_rules" },
    { label: "Resume Templates", value: counts.templates ?? 0, tab: "templates" },
    { label: "Created Resumes", value: counts.resumes_total ?? 0, tab: "resumes" },
  ];

  const allFiles: ProfileFileMeta[] = [
    ...overview.core,
    ...overview.rules,
    ...overview.templates,
    ...overview.examples,
    ...overview.schemas,
    ...overview.generated,
    ...(overview.docs ?? []),
    overview.manifest,
  ];

  const handleOpenFile = (file: ProfileFileMeta) => {
    if (file.group === "core" || file.group === "rules") {
      onNavigate(file.key === "resume_creation_rules_md" ? "resume_creation_rules_md" : file.key);
      return;
    }
    if (file.group === "templates") {
      onNavigate("templates");
      return;
    }
    if (
      file.group === "examples" ||
      file.group === "generated" ||
      file.group === "manifest" ||
      file.group === "schemas" ||
      file.group === "docs"
    ) {
      onNavigate("files", { group: file.group, path: file.path });
      return;
    }
    onNavigate("overview");
  };

  return (
    <div className="space-y-4">
      {/* Summary KPI Grid */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
        {statCards.map((card) => (
          <button
            key={card.label}
            type="button"
            onClick={() => onNavigate(card.tab)}
            className="text-left rounded-xl border border-border/70 bg-card hover:bg-muted/40 hover:border-indigo-500/40 transition-all p-3.5 shadow-xs cursor-pointer"
          >
            <div className="text-[11px] font-medium text-muted-foreground">{card.label}</div>
            <div className="text-2xl font-black tracking-tight text-foreground mt-1">{card.value}</div>
          </button>
        ))}
      </div>

      {/* Health & Validation Panel */}
      <SectionCard
        title="Profile Integrity & Validation"
        description={`Single source of truth at ${overview.profileRoot}`}
        badge={
          health.ok ? (
            <Badge className="bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30 text-[10px]">
              <CheckCircle2 className="w-3 h-3 mr-1" />
              Healthy
            </Badge>
          ) : (
            <Badge className="bg-destructive/15 text-destructive border-destructive/30 text-[10px]">
              <XCircle className="w-3 h-3 mr-1" />
              {errors.length} Error{errors.length === 1 ? "" : "s"}
            </Badge>
          )
        }
        actions={
          <>
            <Button type="button" size="sm" variant="outline" disabled={isExporting} onClick={onExportSummary} className="h-7 text-xs">
              {isExporting ? <Spinner size="sm" className="mr-1.5" /> : <Download className="w-3.5 h-3.5 mr-1" />}
              Export Summary
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={isValidating}
              onClick={onValidate}
              className="h-7 text-xs bg-indigo-600 hover:bg-indigo-700 text-white"
            >
              {isValidating ? <Spinner size="sm" className="mr-1.5" /> : <ShieldCheck className="w-3.5 h-3.5 mr-1" />}
              Run Full Validator
            </Button>
          </>
        }
      >
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
          <div className="rounded-lg border border-border/60 bg-background/60 p-3">
            <div className="text-muted-foreground font-medium">Active Hash</div>
            <div className="font-mono text-[11px] text-foreground mt-1 break-all">
              {overview.profileHash || "Unavailable"}
            </div>
          </div>
          <div className="rounded-lg border border-border/60 bg-background/60 p-3">
            <div className="text-muted-foreground font-medium">Last Check Engine</div>
            <div className="font-semibold text-foreground mt-1">
              {validationResult ? `${validationResult.engine.toUpperCase()} validator` : "Node live health check"}
            </div>
          </div>
          <div className="rounded-lg border border-border/60 bg-background/60 p-3">
            <div className="text-muted-foreground font-medium">Tracked Artifacts</div>
            <div className="font-semibold text-foreground mt-1">
              {overview.core.length} core • {overview.rules.length} rules • {overview.templates.length} templates • {overview.examples.length} examples
            </div>
          </div>
        </div>

        {errors.length > 0 && (
          <div className="rounded-lg border border-destructive/35 bg-destructive/10 p-3 space-y-1.5">
            <div className="text-xs font-bold text-destructive flex items-center gap-1.5">
              <XCircle className="w-4 h-4" />
              Validation Errors ({errors.length})
            </div>
            <ul className="list-disc pl-5 text-xs text-destructive/90 space-y-1">
              {errors.map((err, i) => (
                <li key={i} className="break-words">{err}</li>
              ))}
            </ul>
          </div>
        )}

        {warnings.length > 0 && (
          <div className="rounded-lg border border-amber-500/35 bg-amber-500/10 p-3 space-y-1.5">
            <div className="text-xs font-bold text-amber-800 dark:text-amber-300 flex items-center gap-1.5">
              <AlertTriangle className="w-4 h-4" />
              Warnings ({warnings.length})
            </div>
            <ul className="list-disc pl-5 text-xs text-amber-800/90 dark:text-amber-200 space-y-1">
              {warnings.map((w, i) => (
                <li key={i} className="break-words">{w}</li>
              ))}
            </ul>
          </div>
        )}

        {missingPrivate.length > 0 && (
          <div className="rounded-lg border border-border bg-muted/30 p-3 flex flex-wrap items-center justify-between gap-2">
            <div className="space-y-0.5 text-xs">
              <div className="font-semibold text-foreground">Missing private / optional fields:</div>
              <div className="text-muted-foreground font-mono text-[11px]">{missingPrivate.join(", ")}</div>
            </div>
            <Button type="button" size="xs" variant="outline" onClick={() => onNavigate("private")}>
              Complete Private Data
            </Button>
          </div>
        )}

        {errors.length === 0 && warnings.length === 0 && missingPrivate.length === 0 && (
          <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs text-emerald-800 dark:text-emerald-300 flex items-center gap-2">
            <Sparkles className="w-4 h-4 shrink-0" />
            All profile schemas, cross-file references, templates, metrics, and auto-apply rules passed verification.
          </div>
        )}
      </SectionCard>

      {/* Complete File Inventory */}
      <SectionCard
        title="All Discovered Profile Files"
        description="Every core file, rule, template, example, and generated file is loaded dynamically from disk."
      >
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-border/60 text-left text-muted-foreground">
                <th className="py-2 pr-3 font-semibold">File</th>
                <th className="py-2 px-2 font-semibold">Group</th>
                <th className="py-2 px-2 font-semibold">Size</th>
                <th className="py-2 px-2 font-semibold">Last Verified</th>
                <th className="py-2 px-2 font-semibold">Status</th>
                <th className="py-2 pl-2 text-right font-semibold">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/40">
              {allFiles.map((f) => (
                <tr key={f.path} className="hover:bg-muted/20">
                  <td className="py-2 pr-3">
                    <div className="flex items-center gap-2">
                      {f.kind === "json" ? (
                        <FileJson className="w-3.5 h-3.5 text-indigo-500 shrink-0" />
                      ) : f.kind === "latex" ? (
                        <FileCode2 className="w-3.5 h-3.5 text-purple-500 shrink-0" />
                      ) : (
                        <FileText className="w-3.5 h-3.5 text-emerald-500 shrink-0" />
                      )}
                      <div className="min-w-0">
                        <div className="font-mono text-[11px] font-medium text-foreground break-all">{f.path}</div>
                        {f.description && (
                          <div className="text-[10px] text-muted-foreground break-words">{f.description}</div>
                        )}
                      </div>
                    </div>
                  </td>
                  <td className="py-2 px-2">
                    <Badge variant="outline" className="text-[10px] uppercase">
                      {f.group}
                    </Badge>
                  </td>
                  <td className="py-2 px-2 font-mono text-[11px] text-muted-foreground">
                    {f.exists ? formatBytes(f.sizeBytes) : "—"}
                  </td>
                  <td className="py-2 px-2 font-mono text-[11px] text-muted-foreground">
                    {f.lastVerified ?? "—"}
                  </td>
                  <td className="py-2 px-2">
                    {f.exists ? (
                      <Badge
                        variant="secondary"
                        className="text-[10px] bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                      >
                        {f.status ?? (f.writable ? "ready" : "read-only")}
                      </Badge>
                    ) : (
                      <Badge variant="destructive" className="text-[10px]">
                        {f.group === "generated" ? "not generated" : "missing"}
                      </Badge>
                    )}
                  </td>
                  <td className="py-2 pl-2 text-right">
                    <Button
                      type="button"
                      size="xs"
                      variant="ghost"
                      onClick={() => handleOpenFile(f)}
                    >
                      <Layers className="w-3 h-3 mr-1" />
                      Open
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </SectionCard>
    </div>
  );
}
