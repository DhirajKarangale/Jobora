import * as React from "react";
import {
  BookOpen,
  FileCheck2,
  FileCode2,
  LayoutTemplate,
} from "lucide-react";
import type { ProfileOverviewResponse } from "@/api/profileManagement";
import { SubTabBar, type SubTabOption } from "./FieldPrimitives";
import { ResumeLayoutRulesEditor } from "./RulesEditors";
import { ResumeCreationRulesEditor, ResumeTemplatesTab } from "./TemplatesAndFilesTab";
import { CreatedResumesTab } from "./CreatedResumesTab";

export type ResumeHubSection =
  | "templates"
  | "created"
  | "layout"
  | "guide";

export function ResumesHubTab({
  overview,
  availableTemplates,
  section,
  onSectionChange,
  onOverviewRefresh,
}: {
  overview: ProfileOverviewResponse;
  availableTemplates: string[];
  section: ResumeHubSection;
  onSectionChange: (next: ResumeHubSection) => void;
  onOverviewRefresh: () => void;
}) {
  const tabs: SubTabOption<ResumeHubSection>[] = [
    {
      id: "templates",
      label: "Preview & Edit",
      description: "PDF-like preview and editor for your resume templates",
      icon: FileCode2,
      badge: overview.summaryCounts.templates ?? 0,
    },
    {
      id: "created",
      label: "Created PDFs",
      description: "Generated job-specific PDF resumes ready to view or download",
      icon: FileCheck2,
      badge: overview.summaryCounts.resumes_total ?? 0,
    },
    {
      id: "layout",
      label: "Layout Rules",
      description: "1-page limits, section ordering, safety rules, and spacing",
      icon: LayoutTemplate,
    },
    {
      id: "guide",
      label: "Writing Guide",
      description: "Formatting and writing guidelines for LuaLaTeX resumes",
      icon: BookOpen,
    },
  ];

  return (
    <div className="space-y-4">
      <SubTabBar tabs={tabs} value={section} onChange={onSectionChange} />

      {section === "templates" && (
        <ResumeTemplatesTab overview={overview} onOverviewRefresh={onOverviewRefresh} />
      )}
      {section === "created" && (
        <CreatedResumesTab onCountChanged={onOverviewRefresh} />
      )}
      {section === "layout" && (
        <ResumeLayoutRulesEditor availableTemplates={availableTemplates} />
      )}
      {section === "guide" && <ResumeCreationRulesEditor />}
    </div>
  );
}
