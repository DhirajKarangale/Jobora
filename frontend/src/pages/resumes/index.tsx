import * as React from "react";
import { useSearchParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import {
  BookOpen,
  FileCheck2,
  FileCode2,
  FilePlus2,
  FileText,
  LayoutTemplate,
  Wifi,
  WifiOff,
} from "lucide-react";
import { PageContainer, PageHeader } from "@/components/PageLayout";
import { SubTabBar, type SubTabOption } from "@/components/SubTabBar";
import { ErrorBanner } from "@/components/FeedbackStates";
import { Skeleton } from "@/components/ui/skeleton";
import { useProfileOverview } from "@/api/profileManagement";
import { getApiErrorMessage } from "@/lib/utils";
import { ResumeBuilderContent } from "@/pages/resume-creation";
import { CreatedResumesTab } from "@/pages/profile/components/CreatedResumesTab";
import {
  ResumeCreationRulesEditor,
  ResumeTemplatesTab,
} from "@/pages/profile/components/TemplatesAndFilesTab";
import { ResumeLayoutRulesEditor } from "@/pages/profile/components/RulesEditors";

type ResumesTab = "builder" | "created" | "templates" | "layout" | "guide";

const VALID_TABS: ResumesTab[] = ["builder", "created", "templates", "layout", "guide"];

export function Resumes() {
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const rawTab = searchParams.get("tab") as ResumesTab | null;
  const activeTab: ResumesTab = rawTab && VALID_TABS.includes(rawTab) ? rawTab : "builder";
  const [sseConnected, setSseConnected] = React.useState(false);

  const needsOverview = activeTab !== "builder" && activeTab !== "guide";
  const {
    data: overview,
    isLoading: isLoadingOverview,
    error: overviewError,
    refetch: refetchOverview,
  } = useProfileOverview();

  const handleTabChange = (next: ResumesTab) => {
    setSearchParams(next === "builder" ? {} : { tab: next }, { replace: true });
  };

  const refreshOverview = React.useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: ["profile", "manage", "overview"] });
    void queryClient.invalidateQueries({ queryKey: ["profile", "health"] });
    void queryClient.invalidateQueries({ queryKey: ["profile", "public"] });
    void queryClient.invalidateQueries({ queryKey: ["profile", "tracks"] });
  }, [queryClient]);

  const availableTemplates = (overview?.templates ?? []).map((t) => t.path);

  const tabs: SubTabOption<ResumesTab>[] = [
    {
      id: "builder",
      label: "Resume Builder",
      description: "Create tailored 1-page resumes for external job descriptions with multi-agent evaluation and optimization.",
      icon: FilePlus2,
    },
    {
      id: "created",
      label: "Created PDFs",
      description: "Browse, preview, download, or delete generated job-specific PDF resumes from ai/resumes/.",
      icon: FileCheck2,
      badge: overview?.summaryCounts.resumes_total ?? null,
    },
    {
      id: "templates",
      label: "Templates",
      description: "Preview and edit your LuaLaTeX resume templates with live PDF-like preview.",
      icon: FileCode2,
      badge: overview?.summaryCounts.templates ?? null,
    },
    {
      id: "layout",
      label: "Layout Rules",
      description: "Configure 1-page limits, section ordering, safety rules, and spacing defaults.",
      icon: LayoutTemplate,
    },
    {
      id: "guide",
      label: "Writing Guide",
      description: "Edit formatting and writing guidelines for LuaLaTeX resume generation.",
      icon: BookOpen,
    },
  ];

  return (
    <PageContainer className="max-w-[1440px]">
      <PageHeader
        title="Resumes"
        description="Build tailored resumes, manage generated PDFs, edit LaTeX templates, and configure resume rules."
        icon={FileText}
        actions={
          activeTab === "builder" ? (
            <div
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-semibold border ${
                sseConnected
                  ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/25"
                  : "bg-amber-500/10 text-amber-700 dark:text-amber-300 border-amber-500/25"
              }`}
            >
              {sseConnected ? <Wifi className="w-3.5 h-3.5" /> : <WifiOff className="w-3.5 h-3.5" />}
              {sseConnected ? "Live Updates Connected" : "Reconnecting..."}
            </div>
          ) : undefined
        }
      />

      <SubTabBar tabs={tabs} value={activeTab} onChange={handleTabChange} />

      {activeTab === "builder" && (
        <ResumeBuilderContent onConnectionChange={setSseConnected} />
      )}

      {activeTab === "created" && (
        <CreatedResumesTab onCountChanged={refreshOverview} />
      )}

      {activeTab === "guide" && <ResumeCreationRulesEditor />}

      {needsOverview && activeTab !== "created" && (
        isLoadingOverview ? (
          <Skeleton className="h-[520px] w-full rounded-xl" />
        ) : overviewError || !overview ? (
          <ErrorBanner
            variant="panel"
            title="Unable to load resume settings"
            message={getApiErrorMessage(overviewError, "Backend profile management API returned an error.")}
            onRetry={() => void refetchOverview()}
          />
        ) : (
          <>
            {activeTab === "templates" && (
              <ResumeTemplatesTab overview={overview} onOverviewRefresh={refreshOverview} />
            )}
            {activeTab === "layout" && (
              <ResumeLayoutRulesEditor availableTemplates={availableTemplates} />
            )}
          </>
        )
      )}
    </PageContainer>
  );
}
