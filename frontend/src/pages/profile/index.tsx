import * as React from "react";
import {
  Award,
  Briefcase,
  Code2,
  FileJson,
  FileText,
  FolderGit2,
  GitBranch,
  GraduationCap,
  Lock,
  MessageSquareCode,
  RefreshCw,
  ShieldCheck,
  Sliders,
  SlidersHorizontal,
  Sparkles,
  UserCircle2,
  Workflow,
  Wrench,
} from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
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
  type ValidateProfileResponse,
} from "@/api/profileManagement";
import { cn, getApiErrorMessage } from "@/lib/utils";
import { SubTabBar } from "./components/FieldPrimitives";
import { OverviewTab } from "./components/OverviewTab";
import { ProfileChatTab } from "./components/ProfileChatTab";
import { EducationEditor, IdentityEditor, PreferencesEditor, PrivateEditor } from "./components/CoreEditors";
import { AchievementsEditor, ExperienceEditor, ProjectsEditor } from "./components/CareerEditors";
import { SkillsEditor } from "./components/SkillsEditor";
import {
  AutoApplyRulesEditor,
  CommunicationRulesEditor,
  JobRulesEditor,
  TracksEditor,
  WorkflowPoliciesEditor,
} from "./components/RulesEditors";
import { ExamplesAndSchemasTab } from "./components/TemplatesAndFilesTab";
import { ResumesHubTab, type ResumeHubSection } from "./components/ResumesHubTab";

type PrimaryTab =
  | "overview"
  | "chat"
  | "personal"
  | "career"
  | "preferences"
  | "resumes"
  | "rules"
  | "files";

type PersonalSubTab = "contact" | "private";
type CareerSubTab = "experience" | "projects" | "skills" | "education" | "achievements";
type RulesSubTab = "job_rules" | "tracks" | "auto_apply_rules" | "communication_rules" | "workflow_policies";

interface NavItem {
  id: PrimaryTab;
  label: string;
  hint: string;
  group: "Profile" | "Workspace";
  icon: React.ComponentType<{ className?: string }>;
}

const NAV_ITEMS: NavItem[] = [
  { id: "overview", label: "Overview", hint: "Full profile summary", group: "Profile", icon: ShieldCheck },
  { id: "chat", label: "Profile Chat", hint: "Ask & update via chat", group: "Profile", icon: Sparkles },
  { id: "personal", label: "Personal Info", hint: "Contact, private & salary", group: "Profile", icon: UserCircle2 },
  { id: "career", label: "Career & Skills", hint: "Experience, projects, skills", group: "Profile", icon: Briefcase },
  { id: "preferences", label: "Preferences", hint: "Work modes & locations", group: "Profile", icon: Sliders },

  { id: "resumes", label: "Resumes", hint: "Preview, PDFs, layout & guide", group: "Workspace", icon: FileText },
  { id: "rules", label: "Rules & Automation", hint: "Filters, auto-apply & email", group: "Workspace", icon: SlidersHorizontal },
  { id: "files", label: "Advanced Files", hint: "Docs, schemas & examples", group: "Workspace", icon: FileJson },
];

const GROUPS: NavItem["group"][] = ["Profile", "Workspace"];

export function ProfileManagement() {
  const queryClient = useQueryClient();
  const { data: overview, isLoading, error, refetch, isFetching } = useProfileOverview();

  const [activeTab, setActiveTab] = React.useState<PrimaryTab>(() => {
    try {
      const saved = window.sessionStorage.getItem("jobora.profile.activeTab");
      const valid: PrimaryTab[] = ["overview", "chat", "personal", "career", "preferences", "resumes", "rules", "files"];
      if (saved && valid.includes(saved as PrimaryTab)) return saved as PrimaryTab;
    } catch {
      // Ignore storage access errors
    }
    return "overview";
  });

  React.useEffect(() => {
    try {
      window.sessionStorage.setItem("jobora.profile.activeTab", activeTab);
    } catch {
      // Ignore storage access errors
    }
  }, [activeTab]);
  const [personalSection, setPersonalSection] = React.useState<PersonalSubTab>("contact");
  const [careerSection, setCareerSection] = React.useState<CareerSubTab>("experience");
  const [rulesSection, setRulesSection] = React.useState<RulesSubTab>("job_rules");
  const [resumeSection, setResumeSection] = React.useState<ResumeHubSection>("templates");
  const [filesTarget, setFilesTarget] = React.useState<{
    group: "examples" | "schemas" | "manifest" | "generated" | "docs";
    path: string;
  } | null>(null);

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

  const handleNavigate = (
    tabId: string,
    target?: { group: "examples" | "schemas" | "manifest" | "generated" | "docs"; path: string }
  ) => {
    if (target) setFilesTarget(target);

    if (tabId === "identity" || tabId === "personal") {
      setPersonalSection("contact");
      setActiveTab("personal");
      return;
    }
    if (tabId === "private") {
      setPersonalSection("private");
      setActiveTab("personal");
      return;
    }

    const careerMap: Record<string, CareerSubTab> = {
      experience: "experience",
      projects: "projects",
      skills: "skills",
      education: "education",
      achievements: "achievements",
    };
    if (tabId in careerMap) {
      setCareerSection(careerMap[tabId]);
      setActiveTab("career");
      return;
    }

    const resumeMap: Record<string, ResumeHubSection> = {
      templates: "templates",
      resumes: "created",
      resume_layout_rules: "layout",
      resume_creation_rules_md: "guide",
    };
    if (tabId in resumeMap) {
      setResumeSection(resumeMap[tabId]);
      setActiveTab("resumes");
      return;
    }

    const rulesMap: Record<string, RulesSubTab> = {
      job_rules: "job_rules",
      tracks: "tracks",
      auto_apply_rules: "auto_apply_rules",
      communication_rules: "communication_rules",
      workflow_policies: "workflow_policies",
    };
    if (tabId in rulesMap) {
      setRulesSection(rulesMap[tabId]);
      setActiveTab("rules");
      return;
    }

    if (tabId === "preferences" || tabId === "files" || tabId === "overview" || tabId === "chat") {
      setActiveTab(tabId);
      return;
    }

    setActiveTab("overview");
  };

  const availableTemplates = (overview?.templates ?? []).map((t) => t.path);
  const errorCount = (validationResult ?? overview?.health)?.errors?.length ?? 0;

  return (
    <PageContainer className="max-w-[1440px]">
      <PageHeader
        title="Profile Management"
        description="View and manage your profile, career history, preferences, resumes, and automation rules."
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
          <Skeleton className="lg:col-span-3 h-[420px] rounded-xl" />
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
          {/* Clean 7-item Sidebar */}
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
                      item.id === "overview" && errorCount > 0
                        ? { text: `${errorCount}!`, destructive: true }
                        : item.id === "resumes"
                          ? { text: String(overview.summaryCounts.resumes_total ?? 0), destructive: false }
                          : null;

                    return (
                      <button
                        key={item.id}
                        type="button"
                        onClick={() => setActiveTab(item.id)}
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
                        {badge && (
                          <Badge
                            variant={badge.destructive ? "destructive" : "secondary"}
                            className="text-[10px] px-1.5 py-0 h-4 font-mono shrink-0"
                          >
                            {badge.text}
                          </Badge>
                        )}
                      </button>
                    );
                  })}
                </div>
              );
            })}
          </aside>

          {/* Main Content */}
          <section className="lg:col-span-9 min-w-0 space-y-4">
            {activeTab === "overview" && (
              <OverviewTab
                overview={overview}
                validationResult={validationResult}
                isValidating={isValidating}
                onValidate={() => void handleValidate()}
                isExporting={isExporting}
                onExportSummary={() => void handleExportSummary()}
                onNavigate={handleNavigate}
              />
            )}

            {activeTab === "chat" && (
              <ProfileChatTab
                profileHash={overview.profileHash}
                onProfileUpdated={() => {
                  setValidationResult(null);
                  refreshOverview();
                  void queryClient.invalidateQueries({ queryKey: ["profile", "manage", "file"] });
                  void queryClient.invalidateQueries({ queryKey: ["profile", "manage", "resumes"] });
                }}
              />
            )}

            {activeTab === "personal" && (
              <>
                <SubTabBar
                  value={personalSection}
                  onChange={setPersonalSection}
                  tabs={[
                    {
                      id: "contact",
                      label: "Contact & Links",
                      description: "Public name, email, phone, location, profile links, and professional summaries",
                      icon: UserCircle2,
                    },
                    {
                      id: "private",
                      label: "Private & Salary",
                      description: "Salary and notice period are hidden by default; all other private info is visible normally",
                      icon: Lock,
                    },
                  ]}
                />
                {personalSection === "contact" ? <IdentityEditor /> : <PrivateEditor />}
              </>
            )}

            {activeTab === "career" && (
              <>
                <SubTabBar
                  value={careerSection}
                  onChange={setCareerSection}
                  tabs={[
                    {
                      id: "experience",
                      label: "Experience",
                      description: "Roles, responsibilities, systems, and supporting evidence",
                      icon: Briefcase,
                      badge: overview.summaryCounts.roles ?? 0,
                    },
                    {
                      id: "projects",
                      label: "Projects",
                      description: "Portfolio projects, links, tech stacks, highlights, and proof pitches",
                      icon: FolderGit2,
                      badge: overview.summaryCounts.projects ?? 0,
                    },
                    {
                      id: "skills",
                      label: "Skills",
                      description: "Owned skills, categories, non-owned skills, aliases, and JD catalog",
                      icon: Code2,
                      badge: overview.summaryCounts.owned_skills ?? 0,
                    },
                    {
                      id: "education",
                      label: "Education",
                      description: "Degrees, institutions, dates, grades, and form option aliases",
                      icon: GraduationCap,
                      badge: overview.summaryCounts.education_entries ?? 0,
                    },
                    {
                      id: "achievements",
                      label: "Achievements",
                      description: "Certifications, awards, open source, hackathons, and verified metrics",
                      icon: Award,
                      badge: overview.summaryCounts.achievements ?? 0,
                    },
                  ]}
                />
                {careerSection === "experience" && <ExperienceEditor />}
                {careerSection === "projects" && <ProjectsEditor />}
                {careerSection === "skills" && <SkillsEditor />}
                {careerSection === "education" && <EducationEditor />}
                {careerSection === "achievements" && <AchievementsEditor />}
              </>
            )}

            {activeTab === "preferences" && <PreferencesEditor />}

            {activeTab === "resumes" && (
              <ResumesHubTab
                overview={overview}
                availableTemplates={availableTemplates}
                section={resumeSection}
                onSectionChange={setResumeSection}
                onOverviewRefresh={refreshOverview}
              />
            )}

            {activeTab === "rules" && (
              <>
                <SubTabBar
                  value={rulesSection}
                  onChange={setRulesSection}
                  tabs={[
                    {
                      id: "job_rules",
                      label: "Job Filters",
                      description: "Experience ceiling, domains, blacklist, expected CTC, classifier, and locations",
                      icon: SlidersHorizontal,
                    },
                    {
                      id: "tracks",
                      label: "Track Rules",
                      description: "Role-matching priorities, fallback track, headlines, signals, and eligibility policies",
                      icon: GitBranch,
                      badge: overview.summaryCounts.tracks ?? 0,
                    },
                    {
                      id: "auto_apply_rules",
                      label: "Auto-Apply",
                      description: "Question-matching rules and live form question tester",
                      icon: Wrench,
                      badge: overview.summaryCounts.auto_apply_rules ?? 0,
                    },
                    {
                      id: "communication_rules",
                      label: "Communication",
                      description: "Email signatures, Q&A rules, banned phrases, and sharing policy",
                      icon: MessageSquareCode,
                    },
                    {
                      id: "workflow_policies",
                      label: "Workflow",
                      description: "Automation toggles, match thresholds, portal limits, and staleness checks",
                      icon: Workflow,
                    },
                  ]}
                />
                {rulesSection === "job_rules" && <JobRulesEditor />}
                {rulesSection === "tracks" && <TracksEditor availableTemplates={availableTemplates} />}
                {rulesSection === "auto_apply_rules" && <AutoApplyRulesEditor />}
                {rulesSection === "communication_rules" && <CommunicationRulesEditor />}
                {rulesSection === "workflow_policies" && <WorkflowPoliciesEditor />}
              </>
            )}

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
