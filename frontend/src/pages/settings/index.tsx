import * as React from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import {
  FileCode2,
  FileJson,
  FileText,
  GitBranch,
  Layers,
  MessageSquareCode,
  RefreshCw,
  Settings as SettingsIcon,
  ShieldCheck,
  SlidersHorizontal,
  Workflow,
  Wrench,
} from "lucide-react";
import { PageContainer, PageHeader } from "@/components/PageLayout";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Spinner } from "@/components/ui/spinner";
import { ErrorBanner } from "@/components/FeedbackStates";
import { Skeleton } from "@/components/ui/skeleton";
import {
  exportProfileSummary,
  runProfileValidation,
  useProfileOverview,
  type ProfileFileMeta,
  type ValidateProfileResponse,
} from "@/api/profileManagement";
import { cn, getApiErrorMessage } from "@/lib/utils";
import { AccordionGroup, AccordionItem } from "@/pages/profile/components/AccordionGroup";
import {
  AutoApplyRulesEditor,
  CommunicationRulesEditor,
  JobRulesEditor,
  TracksEditor,
  WorkflowPoliciesEditor,
} from "@/pages/profile/components/RulesEditors";
import { ExamplesAndSchemasTab } from "@/pages/profile/components/TemplatesAndFilesTab";

type SettingsTab =
  | "job_rules"
  | "tracks"
  | "auto_apply_rules"
  | "communication_rules"
  | "workflow_policies"
  | "files";

type FilesGroup = "examples" | "schemas" | "manifest" | "generated" | "docs";

const VALID_TABS: SettingsTab[] = [
  "job_rules",
  "tracks",
  "auto_apply_rules",
  "communication_rules",
  "workflow_policies",
  "files",
];

const VALID_GROUPS: FilesGroup[] = ["docs", "examples", "schemas", "manifest", "generated"];

interface NavItem {
  id: SettingsTab;
  label: string;
  hint: string;
  group: "Rules" | "System";
  icon: React.ComponentType<{ className?: string }>;
}

const NAV_ITEMS: NavItem[] = [
  { id: "job_rules", label: "Job Filters", hint: "Experience, domains & blacklist", group: "Rules", icon: SlidersHorizontal },
  { id: "tracks", label: "Track Rules", hint: "Role matching & priorities", group: "Rules", icon: GitBranch },
  { id: "auto_apply_rules", label: "Auto-Apply Rules", hint: "Form question rules & tester", group: "Rules", icon: Wrench },
  { id: "communication_rules", label: "Communication", hint: "Email signatures & Q&A rules", group: "Rules", icon: MessageSquareCode },
  { id: "workflow_policies", label: "Workflow Policies", hint: "Thresholds & portal toggles", group: "Rules", icon: Workflow },
  { id: "files", label: "System Files", hint: "Docs, schemas & index", group: "System", icon: FileJson },
];

const GROUPS: NavItem["group"][] = ["Rules", "System"];

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function Settings() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const { data: overview, isLoading, error, refetch, isFetching } = useProfileOverview();

  const rawTab = searchParams.get("tab") as SettingsTab | null;
  const activeTab: SettingsTab = rawTab && VALID_TABS.includes(rawTab) ? rawTab : "job_rules";

  const rawGroup = searchParams.get("group") as FilesGroup | null;
  const urlGroup: FilesGroup | undefined = rawGroup && VALID_GROUPS.includes(rawGroup) ? rawGroup : undefined;
  const urlPath = searchParams.get("path") || undefined;

  const [validationResult, setValidationResult] = React.useState<ValidateProfileResponse | null>(null);
  const [isValidating, setIsValidating] = React.useState(false);
  const [isExporting, setIsExporting] = React.useState(false);
  const [bannerMsg, setBannerMsg] = React.useState<{ type: "success" | "error"; message: string } | null>(null);

  const handleTabChange = (next: SettingsTab) => {
    setSearchParams(next === "job_rules" ? {} : { tab: next }, { replace: true });
  };

  const refreshOverview = React.useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: ["profile", "manage", "overview"] });
    void queryClient.invalidateQueries({ queryKey: ["profile", "health"] });
    void queryClient.invalidateQueries({ queryKey: ["profile", "public"] });
    void queryClient.invalidateQueries({ queryKey: ["profile", "tracks"] });
  }, [queryClient]);

  const handleValidate = async () => {
    setIsValidating(true);
    setBannerMsg(null);
    try {
      const res = await runProfileValidation();
      setValidationResult(res);
      setBannerMsg({
        type: res.ok ? "success" : "error",
        message: res.ok
          ? `Validation passed (${res.warnings.length} warning${res.warnings.length === 1 ? "" : "s"}).`
          : `Validation found ${res.errors?.length ?? 0} error(s).`,
      });
      refreshOverview();
    } catch (err) {
      setBannerMsg({ type: "error", message: getApiErrorMessage(err, "Validation failed.") });
    } finally {
      setIsValidating(false);
    }
  };

  const handleExportSummary = async () => {
    setIsExporting(true);
    setBannerMsg(null);
    try {
      const res = await exportProfileSummary();
      setBannerMsg({
        type: "success",
        message: res.downloadFileName
          ? `Exported profile/${res.path} (${(res.sizeBytes / 1024).toFixed(1)} KB) and saved to Downloads as ${res.downloadFileName}.`
          : `Exported profile/${res.path} (${(res.sizeBytes / 1024).toFixed(1)} KB).`,
      });
      refreshOverview();
      void queryClient.invalidateQueries({ queryKey: ["profile", "manage", "file", res.path] });
    } catch (err) {
      setBannerMsg({ type: "error", message: getApiErrorMessage(err, "Failed to export profile summary.") });
    } finally {
      setIsExporting(false);
    }
  };

  const handleOpenFile = (file: ProfileFileMeta) => {
    if (file.group === "core") {
      if (file.key === "identity") navigate("/profile?tab=personal&section=contact");
      else if (file.key === "private") navigate("/profile?tab=personal&section=private");
      else if (["experience", "projects", "skills", "education", "achievements"].includes(file.key)) {
        navigate(`/profile?tab=career&section=${encodeURIComponent(file.key)}`);
      } else if (file.key === "preferences") navigate("/profile?tab=preferences");
      else navigate("/profile");
      return;
    }
    if (file.group === "templates") {
      navigate("/resumes?tab=templates");
      return;
    }
    if (file.group === "rules") {
      if (file.key === "resume_creation_rules_md") {
        navigate("/resumes?tab=guide");
      } else if (file.key === "resume_layout_rules") {
        navigate("/resumes?tab=layout");
      } else if (VALID_TABS.includes(file.key as SettingsTab)) {
        handleTabChange(file.key as SettingsTab);
      }
      return;
    }
    if (
      file.group === "examples" ||
      file.group === "generated" ||
      file.group === "manifest" ||
      file.group === "schemas" ||
      file.group === "docs"
    ) {
      setSearchParams({ tab: "files", group: file.group, path: file.path }, { replace: true });
    }
  };

  const availableTemplates = (overview?.templates ?? []).map((t) => t.path);
  const allFiles: ProfileFileMeta[] = overview
    ? [
        ...overview.core,
        ...overview.rules,
        ...overview.templates,
        ...overview.examples,
        ...overview.schemas,
        ...overview.generated,
        ...(overview.docs ?? []),
        overview.manifest,
      ]
    : [];
  const errorCount = (validationResult ?? overview?.health)?.errors?.length ?? 0;

  return (
    <PageContainer className="max-w-[1440px]">
      <PageHeader
        title="Settings"
        description="Configure job filtering, track matching, auto-apply, communication rules, and system reference files."
        icon={SettingsIcon}
        actions={
          <>
            <Button type="button" size="sm" variant="outline" onClick={() => void refetch()} disabled={isFetching} className="h-8 text-xs">
              <RefreshCw className={cn("w-3.5 h-3.5 mr-1.5", isFetching && "animate-spin")} />
              Refresh
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={isValidating}
              onClick={() => void handleValidate()}
              className="h-8 text-xs bg-indigo-600 hover:bg-indigo-700 text-white"
            >
              {isValidating ? <Spinner size="sm" className="mr-1.5" /> : <ShieldCheck className="w-3.5 h-3.5 mr-1.5" />}
              Validate Config
            </Button>
          </>
        }
      />

      {bannerMsg && (
        <div
          className={cn(
            "rounded-xl border px-3.5 py-2.5 text-xs flex items-center justify-between gap-2",
            bannerMsg.type === "success"
              ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-800 dark:text-emerald-300"
              : "border-destructive/30 bg-destructive/10 text-destructive"
          )}
        >
          <span>{bannerMsg.message}</span>
          <button
            type="button"
            onClick={() => setBannerMsg(null)}
            className="text-xs underline opacity-80 hover:opacity-100 cursor-pointer"
          >
            Dismiss
          </button>
        </div>
      )}

      {isLoading ? (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          <Skeleton className="lg:col-span-3 h-[340px] rounded-xl" />
          <Skeleton className="lg:col-span-9 h-[520px] rounded-xl" />
        </div>
      ) : error || !overview ? (
        <ErrorBanner
          variant="panel"
          title="Unable to load Settings"
          message={getApiErrorMessage(error, "Backend settings API returned an error.")}
          onRetry={() => void refetch()}
        />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
          <aside className="lg:col-span-3 rounded-xl border border-border/70 bg-card/90 p-3 space-y-4 lg:sticky lg:top-4 shadow-xs">
            {GROUPS.map((group) => {
              const items = NAV_ITEMS.filter((i) => i.group === group);
              return (
                <div key={group} className="space-y-1">
                  <div className="px-2.5 text-[10px] font-bold uppercase tracking-wider text-muted-foreground">
                    {group}
                  </div>
                  {items.map((item) => {
                    const active = activeTab === item.id;
                    const badge =
                      item.id === "tracks"
                        ? overview.summaryCounts.tracks ?? 0
                        : item.id === "auto_apply_rules"
                          ? overview.summaryCounts.auto_apply_rules ?? 0
                          : item.id === "files" && errorCount > 0
                            ? `${errorCount}!`
                            : null;
                    const isDestructive = item.id === "files" && errorCount > 0;

                    return (
                      <button
                        key={item.id}
                        type="button"
                        onClick={() => handleTabChange(item.id)}
                        className={cn(
                          "w-full flex items-center justify-between gap-2 px-2.5 py-2.5 rounded-lg text-left transition-colors cursor-pointer",
                          active
                            ? "bg-indigo-500/10 text-indigo-700 dark:text-indigo-300"
                            : "text-foreground/85 hover:bg-muted/60"
                        )}
                      >
                        <span className="flex items-start gap-2.5 min-w-0">
                          <item.icon
                            className={cn(
                              "w-4 h-4 shrink-0 mt-0.5",
                              active ? "text-indigo-600 dark:text-indigo-400" : "text-muted-foreground"
                            )}
                          />
                          <span className="min-w-0">
                            <span className="block text-xs font-semibold leading-tight">{item.label}</span>
                            <span className="block text-[10px] text-muted-foreground leading-tight mt-0.5 truncate">
                              {item.hint}
                            </span>
                          </span>
                        </span>
                        {badge !== null && (
                          <Badge
                            variant={isDestructive ? "destructive" : "secondary"}
                            className="text-[10px] px-1.5 py-0 h-4 font-mono shrink-0"
                          >
                            {badge}
                          </Badge>
                        )}
                      </button>
                    );
                  })}
                </div>
              );
            })}
          </aside>

          <section className="lg:col-span-9 min-w-0 space-y-4">
            {activeTab === "job_rules" && <JobRulesEditor />}
            {activeTab === "tracks" && <TracksEditor availableTemplates={availableTemplates} />}
            {activeTab === "auto_apply_rules" && <AutoApplyRulesEditor />}
            {activeTab === "communication_rules" && <CommunicationRulesEditor />}
            {activeTab === "workflow_policies" && <WorkflowPoliciesEditor />}
            {activeTab === "files" && (
              <div className="space-y-4">
                <ExamplesAndSchemasTab
                  key={`${urlGroup ?? "docs"}::${urlPath ?? ""}`}
                  overview={overview}
                  isExporting={isExporting}
                  onExportSummary={() => void handleExportSummary()}
                  onOverviewRefresh={refreshOverview}
                  initialGroup={urlGroup}
                  initialPath={urlPath}
                />

                <AccordionGroup>
                  <AccordionItem
                    id="all-source-files"
                    icon={Layers}
                    title="All Source Files Index"
                    description="Complete inventory of every profile, rule, template, example, and schema file on disk"
                    badge={<Badge variant="secondary" className="text-[10px]">{allFiles.length}</Badge>}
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
                                <Badge variant="outline" className="text-[10px] uppercase">{f.group}</Badge>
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
                                <Button type="button" size="xs" variant="ghost" onClick={() => handleOpenFile(f)}>
                                  Open
                                </Button>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </AccordionItem>
                </AccordionGroup>
              </div>
            )}
          </section>
        </div>
      )}
    </PageContainer>
  );
}
