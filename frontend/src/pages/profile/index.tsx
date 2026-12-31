import * as React from "react";
import {
  Award,
  BookOpen,
  Briefcase,
  Code2,
  FileCheck2,
  FileCode2,
  FileJson,
  FileText,
  FolderGit2,
  GitBranch,
  GraduationCap,
  LayoutTemplate,
  Lock,
  MessageSquareCode,
  RefreshCw,
  ShieldCheck,
  Sliders,
  SlidersHorizontal,
  UserCircle2,
  Workflow,
  Wrench,
} from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { PageContainer, PageHeader } from "@/components/PageLayout";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Spinner } from "@/components/ui/spinner";
import { ErrorBanner } from "@/components/FeedbackStates";
import { Skeleton } from "@/components/ui/skeleton";
import {
  exportProfileSummary,
  runProfileValidation,
  useProfileOverview,
  type ValidateProfileResponse,
} from "@/api/profileManagement";
import { cn, getApiErrorMessage } from "@/lib/utils";
import { OverviewTab } from "./components/OverviewTab";
import { EducationEditor, IdentityEditor, PreferencesEditor, PrivateEditor } from "./components/CoreEditors";
import { AchievementsEditor, ExperienceEditor, ProjectsEditor } from "./components/CareerEditors";
import { SkillsEditor } from "./components/SkillsEditor";
import {
  AutoApplyRulesEditor,
  CommunicationRulesEditor,
  JobRulesEditor,
  ResumeLayoutRulesEditor,
  TracksEditor,
  WorkflowPoliciesEditor,
} from "./components/RulesEditors";
import {
  ExamplesAndSchemasTab,
  ResumeCreationRulesEditor,
  ResumeTemplatesTab,
} from "./components/TemplatesAndFilesTab";
import { CreatedResumesTab } from "./components/CreatedResumesTab";

interface NavItem {
  id: string;
  label: string;
  group: "General" | "Core Profile" | "Rules & Config" | "Resumes & Files";
  icon: React.ComponentType<{ className?: string }>;
  keywords?: string;
}

const NAV_ITEMS: NavItem[] = [
  { id: "overview", label: "Overview", group: "General", icon: ShieldCheck, keywords: "general summary identity profile health validate hash" },

  { id: "identity", label: "Personal & Contact", group: "Core Profile", icon: UserCircle2, keywords: "name email phone links location summary" },
  { id: "private", label: "Private Information", group: "Core Profile", icon: Lock, keywords: "pii dob address ctc salary notice lwd eeo declarations portal sharing" },
  { id: "experience", label: "Experience", group: "Core Profile", icon: Briefcase, keywords: "roles employers systems bullets evidence" },
  { id: "projects", label: "Projects", group: "Core Profile", icon: FolderGit2, keywords: "portfolio urls highlights proof" },
  { id: "skills", label: "Skills Taxonomy", group: "Core Profile", icon: Code2, keywords: "owned non-owned aliases synonyms clusters catalog" },
  { id: "education", label: "Education", group: "Core Profile", icon: GraduationCap, keywords: "degree university cgpa grade" },
  { id: "achievements", label: "Achievements & Metrics", group: "Core Profile", icon: Award, keywords: "metrics certifications awards oss hackathons" },
  { id: "preferences", label: "Preferences", group: "Core Profile", icon: Sliders, keywords: "employment remote relocate likes dislikes willingness ratings" },

  { id: "job_rules", label: "Job Rules & Filters", group: "Rules & Config", icon: SlidersHorizontal, keywords: "seniority domains stacks blacklist portal search ctc classifier location" },
  { id: "tracks", label: "Resume Tracks", group: "Rules & Config", icon: GitBranch, keywords: "tracks fallback headlines signals policies" },
  { id: "auto_apply_rules", label: "Auto-Apply Rules", group: "Rules & Config", icon: Wrench, keywords: "regex rules tester policies pointers" },
  { id: "communication_rules", label: "Communication Rules", group: "Rules & Config", icon: MessageSquareCode, keywords: "email qa banned phrases signature sharing plain english" },
  { id: "resume_layout_rules", label: "Resume Layout Rules", group: "Rules & Config", icon: LayoutTemplate, keywords: "bounds margins tightening condensation safety sections" },
  { id: "resume_creation_rules_md", label: "Creation Guide (.md)", group: "Rules & Config", icon: BookOpen, keywords: "lualatex markdown rules formatting" },
  { id: "workflow_policies", label: "Workflow Policies", group: "Rules & Config", icon: Workflow, keywords: "thresholds automation limits staleness toggles" },

  { id: "templates", label: "Resume & Templates", group: "Resumes & Files", icon: FileCode2, keywords: "preview pdf master_template latex tex track templates edit" },
  { id: "resumes", label: "Created Resumes", group: "Resumes & Files", icon: FileCheck2, keywords: "pdf generated external download preview" },
  { id: "files", label: "Examples, Schemas & Docs", group: "Resumes & Files", icon: FileJson, keywords: "example json schema manifest profile_summary readme docs markdown" },
];

const GROUPS: NavItem["group"][] = ["General", "Core Profile", "Rules & Config", "Resumes & Files"];

export function ProfileManagement() {
  const queryClient = useQueryClient();
  const { data: overview, isLoading, error, refetch, isFetching } = useProfileOverview();

  const [activeTab, setActiveTab] = React.useState<string>("overview");
  const [filesTarget, setFilesTarget] = React.useState<{
    group: "examples" | "schemas" | "manifest" | "generated" | "docs";
    path: string;
  } | null>(null);
  const [navSearch, setNavSearch] = React.useState("");
  const [validationResult, setValidationResult] = React.useState<ValidateProfileResponse | null>(null);
  const [isValidating, setIsValidating] = React.useState(false);
  const [isExporting, setIsExporting] = React.useState(false);
  const [bannerMsg, setBannerMsg] = React.useState<{ type: "success" | "error"; message: string } | null>(null);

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
          ? `Validation passed via ${res.engine} validator (${res.warnings.length} warning${res.warnings.length === 1 ? "" : "s"}).`
          : `Validation found ${res.errors?.length ?? 0} error(s) via ${res.engine} validator.`,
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
        message: `Exported profile/${res.path} (${(res.sizeBytes / 1024).toFixed(1)} KB).`,
      });
      refreshOverview();
      void queryClient.invalidateQueries({ queryKey: ["profile", "manage", "file", res.path] });
    } catch (err) {
      setBannerMsg({ type: "error", message: getApiErrorMessage(err, "Failed to export profile summary.") });
    } finally {
      setIsExporting(false);
    }
  };

  const filteredNav = NAV_ITEMS.filter((item) => {
    if (!navSearch.trim()) return true;
    const q = navSearch.toLowerCase();
    return (
      item.label.toLowerCase().includes(q) ||
      item.id.toLowerCase().includes(q) ||
      (item.keywords ?? "").toLowerCase().includes(q)
    );
  });

  const availableTemplates = (overview?.templates ?? []).map((t) => t.path);
  const errorCount = (validationResult ?? overview?.health)?.errors?.length ?? 0;

  return (
    <PageContainer className="max-w-[1440px]">
      <PageHeader
        title="Profile Management"
        description="Manage your personal details, private information, career profile, rules, resume preview & templates, and generated resumes."
        icon={UserCircle2}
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
              Validate Profile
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
          <Skeleton className="lg:col-span-3 h-[520px] rounded-xl" />
          <Skeleton className="lg:col-span-9 h-[520px] rounded-xl" />
        </div>
      ) : error || !overview ? (
        <ErrorBanner
          variant="panel"
          title="Unable to load Profile Management"
          message={getApiErrorMessage(error, "Backend profile management API returned an error.")}
          onRetry={() => void refetch()}
        />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
          {/* Sub-navigation */}
          <aside className="lg:col-span-3 rounded-xl border border-border/70 bg-card/90 p-3 space-y-3 lg:sticky lg:top-4 shadow-xs">
            <Input
              value={navSearch}
              onChange={(e) => setNavSearch(e.target.value)}
              placeholder="Filter sections or fields..."
              className="h-8 text-xs"
            />
            <div className="space-y-3 max-h-[calc(100vh-220px)] overflow-y-auto pr-1 custom-scrollbar">
              {GROUPS.map((group) => {
                const items = filteredNav.filter((i) => i.group === group);
                if (items.length === 0) return null;
                return (
                  <div key={group} className="space-y-1">
                    <div className="px-2 text-[10px] font-bold uppercase tracking-wider text-muted-foreground">
                      {group}
                    </div>
                    {items.map((item) => {
                      const active = activeTab === item.id;
                      const badgeCount =
                        item.id === "overview" && errorCount > 0
                          ? { text: `${errorCount}!`, destructive: true }
                          : item.id === "skills"
                            ? { text: String(overview.summaryCounts.owned_skills ?? 0), destructive: false }
                            : item.id === "projects"
                              ? { text: String(overview.summaryCounts.projects ?? 0), destructive: false }
                              : item.id === "tracks"
                                ? { text: String(overview.summaryCounts.tracks ?? 0), destructive: false }
                                : item.id === "auto_apply_rules"
                                  ? { text: String(overview.summaryCounts.auto_apply_rules ?? 0), destructive: false }
                                  : item.id === "templates"
                                    ? { text: String(overview.summaryCounts.templates ?? 0), destructive: false }
                                    : item.id === "resumes"
                                      ? { text: String(overview.summaryCounts.resumes_total ?? 0), destructive: false }
                                      : null;

                      return (
                        <button
                          key={item.id}
                          type="button"
                          onClick={() => setActiveTab(item.id)}
                          className={cn(
                            "w-full flex items-center justify-between gap-2 px-2.5 py-2 rounded-lg text-xs font-medium transition-colors text-left cursor-pointer",
                            active
                              ? "bg-indigo-500/10 text-indigo-700 dark:text-indigo-300"
                              : "text-muted-foreground hover:bg-muted/60 hover:text-foreground"
                          )}
                        >
                          <span className="flex items-center gap-2 min-w-0">
                            <item.icon
                              className={cn(
                                "w-3.5 h-3.5 shrink-0",
                                active ? "text-indigo-600 dark:text-indigo-400" : "text-muted-foreground"
                              )}
                            />
                            <span className="truncate">{item.label}</span>
                          </span>
                          {badgeCount && (
                            <Badge
                              variant={badgeCount.destructive ? "destructive" : "secondary"}
                              className="text-[10px] px-1.5 py-0 h-4 font-mono shrink-0"
                            >
                              {badgeCount.text}
                            </Badge>
                          )}
                        </button>
                      );
                    })}
                  </div>
                );
              })}
              {filteredNav.length === 0 && (
                <div className="py-6 text-center text-xs text-muted-foreground">
                  <FileText className="w-5 h-5 mx-auto mb-1 opacity-40" />
                  No matching sections
                </div>
              )}
            </div>
          </aside>

          {/* Active Editor Canvas */}
          <section className="lg:col-span-9 min-w-0">
            {activeTab === "overview" && (
              <OverviewTab
                overview={overview}
                validationResult={validationResult}
                isValidating={isValidating}
                onValidate={() => void handleValidate()}
                isExporting={isExporting}
                onExportSummary={() => void handleExportSummary()}
                onNavigate={(tabId, target) => {
                  if (target) setFilesTarget(target);
                  setActiveTab(tabId);
                }}
              />
            )}
            {activeTab === "identity" && <IdentityEditor />}
            {activeTab === "private" && <PrivateEditor />}
            {activeTab === "experience" && <ExperienceEditor />}
            {activeTab === "projects" && <ProjectsEditor />}
            {activeTab === "skills" && <SkillsEditor />}
            {activeTab === "education" && <EducationEditor />}
            {activeTab === "achievements" && <AchievementsEditor />}
            {activeTab === "preferences" && <PreferencesEditor />}
            {activeTab === "job_rules" && <JobRulesEditor />}
            {activeTab === "tracks" && <TracksEditor availableTemplates={availableTemplates} />}
            {activeTab === "auto_apply_rules" && <AutoApplyRulesEditor />}
            {activeTab === "communication_rules" && <CommunicationRulesEditor />}
            {activeTab === "resume_layout_rules" && <ResumeLayoutRulesEditor availableTemplates={availableTemplates} />}
            {activeTab === "resume_creation_rules_md" && <ResumeCreationRulesEditor />}
            {activeTab === "workflow_policies" && <WorkflowPoliciesEditor />}
            {activeTab === "templates" && (
              <ResumeTemplatesTab overview={overview} onOverviewRefresh={refreshOverview} />
            )}
            {activeTab === "resumes" && <CreatedResumesTab onCountChanged={refreshOverview} />}
            {activeTab === "files" && (
              <ExamplesAndSchemasTab
                key={`${filesTarget?.group ?? "docs"}::${filesTarget?.path ?? ""}`}
                overview={overview}
                isExporting={isExporting}
                onExportSummary={() => void handleExportSummary()}
                onOverviewRefresh={refreshOverview}
                initialGroup={filesTarget?.group}
                initialPath={filesTarget?.path}
              />
            )}
          </section>
        </div>
      )}
    </PageContainer>
  );
}
