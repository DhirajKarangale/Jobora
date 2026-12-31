import * as React from "react";
import {
  AlertTriangle,
  ArrowRight,
  Award,
  Briefcase,
  CheckCircle2,
  Code2,
  Download,
  ExternalLink,
  FileCode2,
  FileJson,
  FileText,
  FolderGit2,
  GitBranch,
  GraduationCap,
  Layers,
  Lock,
  Mail,
  MapPin,
  Pencil,
  Phone,
  ShieldCheck,
  Sparkles,
  XCircle,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Spinner } from "@/components/ui/spinner";
import { Skeleton } from "@/components/ui/skeleton";
import {
  useProfileFile,
  type ProfileFileMeta,
  type ProfileOverviewResponse,
  type ValidateProfileResponse,
} from "@/api/profileManagement";
import { AccordionGroup, AccordionItem } from "./AccordionGroup";

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

interface IdentitySnapshot {
  display_name?: string;
  preferred_first_name?: string;
  initials?: string;
  email?: string;
  secondary_email?: string | null;
  phone?: { display_spaced?: string; display_hyphenated?: string; e164?: string };
  links?: Record<string, { url: string; display: string; label: string }>;
  current_location?: { display?: string; city?: string; state?: string; country?: string };
  resume_download_filename?: string;
  summary?: { master?: string; short_neutral?: string };
}

interface PrivateSnapshot {
  availability?: {
    currently_employed?: boolean | null;
    serving_notice?: boolean | null;
    is_immediate_joiner?: boolean | null;
    last_working_day?: string | null;
  };
}

interface ExperienceSnapshot {
  roles?: Array<{
    id: string;
    company: string;
    base_title: string;
    start_date: string;
    end_date: string | null;
    is_current: boolean;
    location: string;
    employment_type: string;
    is_internship: boolean;
    systems?: Array<{ id: string; bullets?: unknown[] }>;
  }>;
}

interface EducationSnapshot {
  entries?: Array<{
    id: string;
    degree_full: string;
    degree_short: string;
    field_of_study: string;
    institution: string;
    university: string;
    location: string;
    start_date: string;
    end_date: string;
    grade?: { display?: string; value?: number; scale?: number };
  }>;
}

interface PreferencesSnapshot {
  employment_types?: string[];
  work_modes?: {
    preferred?: string;
    remote_india?: boolean;
    remote_international?: boolean;
    hybrid?: boolean;
    onsite?: boolean;
  };
  locations?: {
    preferred_cities?: string[];
    open_to_anywhere_in_india?: boolean;
    willing_to_relocate_india?: boolean;
    allowed_non_india_remote?: boolean;
  };
  willingness?: {
    english_proficiency?: string;
    willing_to_travel?: boolean;
  };
  self_ratings?: {
    scale_1_to_5?: number;
    scale_1_to_10?: number;
    primary_area?: string;
  };
}

interface ProjectsSnapshot {
  projects?: Array<{
    id: string;
    title: string;
    subtitle?: string;
    date_label?: string;
    year?: string;
    default_tech_stack?: string;
    urls?: Record<string, string>;
    primary_url_key?: string;
    priority?: number;
    track_tags?: string[];
  }>;
}

interface SkillsSnapshot {
  categories?: Array<{ id: string; title: string; lines?: string[] }>;
  owned_skills?: Array<{ id: string; category: string }>;
  known_non_owned_skills?: string[];
  jd_skill_catalog?: unknown[];
}

interface AchievementsSnapshot {
  signature_highlights?: string[];
  items?: Array<{ id: string; title: string; kind: string; year?: string | null; issuer?: string | null }>;
  metrics?: Record<string, unknown>;
}

interface TracksSnapshot {
  fallback_track?: string;
  tracks?: Record<string, { id: string; display_name: string; priority: number; resume_template: string; default_headline?: string }>;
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
  onNavigate: (
    tabId: string,
    fileTarget?: { group: "examples" | "schemas" | "manifest" | "generated" | "docs"; path: string }
  ) => void;
}) {
  const identityQuery = useProfileFile<IdentitySnapshot>("core/identity.json");
  const privateQuery = useProfileFile<PrivateSnapshot>("core/private.json");
  const expQuery = useProfileFile<ExperienceSnapshot>("core/experience.json");
  const eduQuery = useProfileFile<EducationSnapshot>("core/education.json");
  const prefQuery = useProfileFile<PreferencesSnapshot>("core/preferences.json");
  const projQuery = useProfileFile<ProjectsSnapshot>("core/projects.json");
  const skillsQuery = useProfileFile<SkillsSnapshot>("core/skills.json");
  const achQuery = useProfileFile<AchievementsSnapshot>("core/achievements.json");
  const tracksQuery = useProfileFile<TracksSnapshot>("rules/tracks.json");

  const identity = identityQuery.data?.data ?? null;
  const priv = privateQuery.data?.data ?? null;
  const experience = expQuery.data?.data ?? null;
  const education = eduQuery.data?.data ?? null;
  const preferences = prefQuery.data?.data ?? null;
  const projects = projQuery.data?.data ?? null;
  const skills = skillsQuery.data?.data ?? null;
  const achievements = achQuery.data?.data ?? null;
  const tracksData = tracksQuery.data?.data ?? null;

  const health = validationResult ?? overview.health;
  const errors = health.errors ?? [];
  const warnings = health.warnings ?? [];
  const missingPrivate = health.missing_private_fields ?? [];
  const counts = overview.summaryCounts ?? {};

  const statCards = [
    { label: "Experience Roles", value: counts.roles ?? 0, tab: "experience", icon: Briefcase },
    { label: "Projects", value: counts.projects ?? 0, tab: "projects", icon: FolderGit2 },
    { label: "Owned Skills", value: counts.owned_skills ?? 0, tab: "skills", icon: Code2 },
    { label: "Achievements", value: counts.achievements ?? 0, tab: "achievements", icon: Award },
    { label: "Resume Tracks", value: counts.tracks ?? 0, tab: "tracks", icon: GitBranch },
    { label: "Created Resumes", value: counts.resumes_total ?? 0, tab: "resumes", icon: FileText },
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

  const workModeChips = [
    preferences?.work_modes?.remote_india ? "Remote (India)" : null,
    preferences?.work_modes?.remote_international ? "Remote (Global)" : null,
    preferences?.work_modes?.hybrid ? "Hybrid" : null,
    preferences?.work_modes?.onsite ? "Onsite" : null,
  ].filter(Boolean) as string[];

  const skillCountByCat = React.useMemo(() => {
    const map = new Map<string, number>();
    for (const sk of skills?.owned_skills ?? []) {
      map.set(sk.category, (map.get(sk.category) ?? 0) + 1);
    }
    return map;
  }, [skills]);

  const sortedProjects = React.useMemo(
    () => [...(projects?.projects ?? [])].sort((a, b) => (a.priority ?? 99) - (b.priority ?? 99)),
    [projects]
  );

  const sortedTracks = React.useMemo(
    () =>
      Object.entries(tracksData?.tracks ?? {}).sort(
        ([, a], [, b]) => (a.priority ?? 99) - (b.priority ?? 99)
      ),
    [tracksData]
  );

  const phoneText =
    identity?.phone?.display_spaced || identity?.phone?.display_hyphenated || identity?.phone?.e164;

  return (
    <div className="space-y-5">
      {/* HERO: Complete General User Overview */}
      <div className="rounded-2xl border border-border/70 bg-card shadow-sm overflow-hidden">
        <div className="p-5 sm:p-6 space-y-4">
          {identityQuery.isLoading ? (
            <div className="space-y-3">
              <Skeleton className="h-12 w-64" />
              <Skeleton className="h-16 w-full" />
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="flex items-start gap-4 min-w-0">
                  <div className="w-14 h-14 rounded-2xl bg-indigo-500/12 border border-indigo-500/25 flex items-center justify-center text-lg font-bold text-indigo-700 dark:text-indigo-300 shrink-0">
                    {identity?.initials || "?"}
                  </div>
                  <div className="min-w-0 space-y-1.5">
                    <div className="flex items-center gap-2 flex-wrap">
                      <h2 className="text-xl font-bold tracking-tight text-foreground">
                        {identity?.display_name || "Profile Overview"}
                      </h2>
                      {priv?.availability?.is_immediate_joiner === true && (
                        <Badge className="bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30 text-[10px]">
                          Immediate Joiner
                        </Badge>
                      )}
                      {health.ok ? (
                        <Badge variant="outline" className="text-[10px] border-emerald-500/40 text-emerald-700 dark:text-emerald-300">
                          <CheckCircle2 className="w-3 h-3 mr-1" />
                          Verified
                        </Badge>
                      ) : (
                        <Badge variant="destructive" className="text-[10px]">
                          <XCircle className="w-3 h-3 mr-1" />
                          {errors.length} Error{errors.length === 1 ? "" : "s"}
                        </Badge>
                      )}
                    </div>

                    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
                      {identity?.current_location?.display && (
                        <span className="inline-flex items-center gap-1">
                          <MapPin className="w-3.5 h-3.5 text-indigo-500" />
                          {identity.current_location.display}
                        </span>
                      )}
                      {identity?.email && (
                        <a href={`mailto:${identity.email}`} className="inline-flex items-center gap-1 hover:text-foreground">
                          <Mail className="w-3.5 h-3.5 text-indigo-500" />
                          {identity.email}
                        </a>
                      )}
                      {phoneText && (
                        <span className="inline-flex items-center gap-1 font-mono">
                          <Phone className="w-3.5 h-3.5 text-indigo-500" />
                          {phoneText}
                        </span>
                      )}
                    </div>
                  </div>
                </div>

                <div className="flex items-center gap-2 shrink-0 flex-wrap">
                  <Button type="button" size="sm" variant="outline" className="h-8 text-xs" onClick={() => onNavigate("identity")}>
                    <Pencil className="w-3.5 h-3.5 mr-1.5" />
                    Edit Personal Info
                  </Button>
                  <Button type="button" size="sm" variant="outline" className="h-8 text-xs" onClick={() => onNavigate("templates")}>
                    <FileCode2 className="w-3.5 h-3.5 mr-1.5" />
                    View Resume
                  </Button>
                </div>
              </div>

              {identity?.summary?.master && (
                <p className="text-[13px] leading-relaxed text-foreground/85 bg-muted/25 rounded-xl p-4 border border-border/50">
                  {identity.summary.master}
                </p>
              )}

              {identity?.links && Object.keys(identity.links).length > 0 && (
                <div className="flex flex-wrap gap-2">
                  {Object.entries(identity.links).map(([key, link]) => (
                    <a
                      key={key}
                      href={link.url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-border/70 bg-background hover:bg-muted/60 hover:border-indigo-500/40 text-xs transition-colors"
                    >
                      <span className="font-semibold text-foreground">{link.label || key}</span>
                      <span className="text-muted-foreground text-[11px]">{link.display}</span>
                      <ExternalLink className="w-3 h-3 text-indigo-500 shrink-0" />
                    </a>
                  ))}
                </div>
              )}
            </>
          )}
        </div>
      </div>

      {/* Quick Stats */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
        {statCards.map((card) => (
          <button
            key={card.label}
            type="button"
            onClick={() => onNavigate(card.tab)}
            className="text-left rounded-xl border border-border/70 bg-card hover:bg-muted/40 hover:border-indigo-500/40 transition-all p-3.5 shadow-xs cursor-pointer group"
          >
            <div className="flex items-center justify-between gap-2">
              <card.icon className="w-4 h-4 text-muted-foreground group-hover:text-indigo-500 transition-colors" />
              <ArrowRight className="w-3.5 h-3.5 text-muted-foreground/40 group-hover:text-indigo-500 transition-colors" />
            </div>
            <div className="text-2xl font-bold tracking-tight text-foreground mt-2">{card.value}</div>
            <div className="text-[11px] font-medium text-muted-foreground mt-0.5">{card.label}</div>
          </button>
        ))}
      </div>

      {/* Clean General Information Snapshot Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Experience Snapshot */}
        <div className="rounded-xl border border-border/70 bg-card p-4 space-y-3 shadow-xs">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Briefcase className="w-4 h-4 text-indigo-500" />
              <h3 className="text-sm font-bold text-foreground">Work Experience</h3>
            </div>
            <Button type="button" size="xs" variant="ghost" onClick={() => onNavigate("experience")}>
              Manage <ArrowRight className="w-3 h-3 ml-1" />
            </Button>
          </div>
          {expQuery.isLoading ? (
            <Skeleton className="h-24 w-full" />
          ) : (experience?.roles?.length ?? 0) === 0 ? (
            <p className="text-xs text-muted-foreground italic">No experience roles added yet.</p>
          ) : (
            <div className="space-y-2.5">
              {(experience?.roles ?? []).map((role) => {
                const bulletCount = (role.systems ?? []).reduce((sum, s) => sum + (s.bullets?.length ?? 0), 0);
                return (
                  <div key={role.id} className="rounded-lg border border-border/50 bg-background/60 p-3 space-y-1">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-xs font-bold text-foreground">{role.base_title}</span>
                      <span className="text-[11px] font-mono text-muted-foreground">
                        {role.start_date} – {role.is_current ? "Present" : role.end_date || "—"}
                      </span>
                    </div>
                    <div className="text-xs text-muted-foreground">
                      {role.company}
                      {role.location ? ` · ${role.location}` : ""}
                    </div>
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      <Badge variant="outline" className="text-[10px]">
                        {role.is_internship ? "Internship" : role.employment_type}
                      </Badge>
                      <Badge variant="secondary" className="text-[10px]">
                        {role.systems?.length ?? 0} systems · {bulletCount} highlights
                      </Badge>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Education + Availability & Preferences */}
        <div className="space-y-4">
          <div className="rounded-xl border border-border/70 bg-card p-4 space-y-3 shadow-xs">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <GraduationCap className="w-4 h-4 text-indigo-500" />
                <h3 className="text-sm font-bold text-foreground">Education</h3>
              </div>
              <Button type="button" size="xs" variant="ghost" onClick={() => onNavigate("education")}>
                Manage <ArrowRight className="w-3 h-3 ml-1" />
              </Button>
            </div>
            {eduQuery.isLoading ? (
              <Skeleton className="h-16 w-full" />
            ) : (education?.entries?.length ?? 0) === 0 ? (
              <p className="text-xs text-muted-foreground italic">No education records added yet.</p>
            ) : (
              <div className="space-y-2">
                {(education?.entries ?? []).map((edu) => (
                  <div key={edu.id} className="rounded-lg border border-border/50 bg-background/60 p-3 space-y-1">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-xs font-bold text-foreground">{edu.degree_full || edu.degree_short}</span>
                      <span className="text-[11px] font-mono text-muted-foreground">
                        {edu.start_date} – {edu.end_date}
                      </span>
                    </div>
                    <div className="text-xs text-muted-foreground">
                      {edu.university || edu.institution}
                      {edu.location ? ` · ${edu.location}` : ""}
                    </div>
                    {edu.grade?.display && (
                      <Badge variant="secondary" className="text-[10px] mt-1">{edu.grade.display}</Badge>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="rounded-xl border border-border/70 bg-card p-4 space-y-3 shadow-xs">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Sparkles className="w-4 h-4 text-indigo-500" />
                <h3 className="text-sm font-bold text-foreground">Work Preferences &amp; Availability</h3>
              </div>
              <Button type="button" size="xs" variant="ghost" onClick={() => onNavigate("preferences")}>
                Edit <ArrowRight className="w-3 h-3 ml-1" />
              </Button>
            </div>
            {prefQuery.isLoading ? (
              <Skeleton className="h-20 w-full" />
            ) : (
              <div className="space-y-2.5 text-xs">
                <div className="flex flex-wrap gap-1.5">
                  {(preferences?.employment_types ?? []).map((t) => (
                    <Badge key={t} variant="secondary" className="text-[10px] capitalize">{t}</Badge>
                  ))}
                  {workModeChips.map((m) => (
                    <Badge key={m} variant="outline" className="text-[10px]">{m}</Badge>
                  ))}
                  {preferences?.willingness?.english_proficiency && (
                    <Badge variant="outline" className="text-[10px]">
                      English: {preferences.willingness.english_proficiency}
                    </Badge>
                  )}
                </div>

                {(preferences?.locations?.preferred_cities?.length ?? 0) > 0 && (
                  <div className="text-muted-foreground">
                    <strong className="text-foreground">Preferred Cities:</strong>{" "}
                    {preferences!.locations!.preferred_cities!.join(", ")}
                    {preferences?.locations?.open_to_anywhere_in_india ? " · Open anywhere in India" : ""}
                  </div>
                )}

                <div className="rounded-lg border border-border/50 bg-muted/25 px-3 py-2 flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 text-[11px] text-muted-foreground">
                    <Lock className="w-3.5 h-3.5 text-indigo-500 shrink-0" />
                    Salary &amp; notice period are hidden by default
                  </span>
                  <Button type="button" size="xs" variant="outline" onClick={() => onNavigate("private")}>
                    Private Info
                  </Button>
                </div>
              </div>
            )}
          </div>
        </div>

        {/* Projects Snapshot */}
        <div className="rounded-xl border border-border/70 bg-card p-4 space-y-3 shadow-xs">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <FolderGit2 className="w-4 h-4 text-indigo-500" />
              <h3 className="text-sm font-bold text-foreground">Projects ({sortedProjects.length})</h3>
            </div>
            <Button type="button" size="xs" variant="ghost" onClick={() => onNavigate("projects")}>
              View All <ArrowRight className="w-3 h-3 ml-1" />
            </Button>
          </div>
          {projQuery.isLoading ? (
            <Skeleton className="h-28 w-full" />
          ) : (
            <div className="space-y-2">
              {sortedProjects.map((p) => {
                const primaryUrl = p.primary_url_key ? p.urls?.[p.primary_url_key] : undefined;
                return (
                  <div key={p.id} className="rounded-lg border border-border/50 bg-background/60 px-3 py-2.5 flex items-start justify-between gap-3">
                    <div className="min-w-0 space-y-0.5">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="text-xs font-bold text-foreground">{p.title}</span>
                        {(p.date_label || p.year) && (
                          <span className="text-[10px] font-mono text-muted-foreground">{p.date_label || p.year}</span>
                        )}
                      </div>
                      {(p.default_tech_stack || p.subtitle) && (
                        <div className="text-[11px] text-muted-foreground break-words">
                          {p.default_tech_stack || p.subtitle}
                        </div>
                      )}
                    </div>
                    {primaryUrl && (
                      <a
                        href={primaryUrl}
                        target="_blank"
                        rel="noreferrer"
                        className="text-indigo-500 hover:text-indigo-600 shrink-0 mt-0.5"
                        title="Open project link"
                      >
                        <ExternalLink className="w-3.5 h-3.5" />
                      </a>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Skills + Achievements Snapshot */}
        <div className="space-y-4">
          <div className="rounded-xl border border-border/70 bg-card p-4 space-y-3 shadow-xs">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Code2 className="w-4 h-4 text-indigo-500" />
                <h3 className="text-sm font-bold text-foreground">Skills Summary</h3>
              </div>
              <Button type="button" size="xs" variant="ghost" onClick={() => onNavigate("skills")}>
                Explore <ArrowRight className="w-3 h-3 ml-1" />
              </Button>
            </div>
            {skillsQuery.isLoading ? (
              <Skeleton className="h-24 w-full" />
            ) : (
              <div className="space-y-2.5">
                <div className="flex flex-wrap gap-2 text-xs">
                  <Badge variant="secondary">{skills?.owned_skills?.length ?? 0} Owned</Badge>
                  <Badge variant="outline">{skills?.known_non_owned_skills?.length ?? 0} Non-Owned</Badge>
                  <Badge variant="outline">{skills?.jd_skill_catalog?.length ?? 0} JD Catalog</Badge>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
                  {(skills?.categories ?? []).map((cat) => (
                    <div key={cat.id} className="rounded-lg border border-border/50 bg-background/60 px-2.5 py-2 flex items-center justify-between gap-2">
                      <span className="text-[11px] font-medium text-foreground break-words">{cat.title}</span>
                      <Badge variant="secondary" className="text-[10px] font-mono shrink-0">
                        {skillCountByCat.get(cat.id) ?? 0}
                      </Badge>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          <div className="rounded-xl border border-border/70 bg-card p-4 space-y-3 shadow-xs">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Award className="w-4 h-4 text-indigo-500" />
                <h3 className="text-sm font-bold text-foreground">Signature Highlights</h3>
              </div>
              <Button type="button" size="xs" variant="ghost" onClick={() => onNavigate("achievements")}>
                Manage <ArrowRight className="w-3 h-3 ml-1" />
              </Button>
            </div>
            {achQuery.isLoading ? (
              <Skeleton className="h-20 w-full" />
            ) : (
              <ul className="space-y-1.5 text-xs text-foreground/85 list-disc pl-4 marker:text-indigo-500">
                {(achievements?.signature_highlights ?? []).map((h, i) => (
                  <li key={i} className="leading-relaxed break-words">{h}</li>
                ))}
              </ul>
            )}
          </div>
        </div>
      </div>

      {/* Collapsible Technical & Administrative Details (Single-open Accordion, all collapsed by default) */}
      <div className="space-y-2 pt-1">
        <div className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground px-1">
          Health, Tracks &amp; Source Files
        </div>
        <AccordionGroup>
          <AccordionItem
            id="health"
            icon={ShieldCheck}
            title="Profile Integrity & Validation"
            description={`Last check: ${validationResult ? `${validationResult.engine.toUpperCase()} validator` : "Node live health check"} · ${errors.length} error(s), ${warnings.length} warning(s)`}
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
              <div className="flex items-center gap-1.5">
                <Button type="button" size="xs" variant="outline" disabled={isExporting} onClick={onExportSummary}>
                  {isExporting ? <Spinner size="sm" className="mr-1" /> : <Download className="w-3 h-3 mr-1" />}
                  Export
                </Button>
                <Button
                  type="button"
                  size="xs"
                  disabled={isValidating}
                  onClick={onValidate}
                  className="bg-indigo-600 hover:bg-indigo-700 text-white"
                >
                  {isValidating ? <Spinner size="sm" className="mr-1" /> : <ShieldCheck className="w-3 h-3 mr-1" />}
                  Validate
                </Button>
              </div>
            }
          >
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
              <div className="rounded-lg border border-border/60 bg-background/60 p-3">
                <div className="text-muted-foreground font-medium">Profile Hash</div>
                <div className="font-mono text-[11px] text-foreground mt-1 break-all">
                  {overview.profileHash || "Unavailable"}
                </div>
              </div>
              <div className="rounded-lg border border-border/60 bg-background/60 p-3">
                <div className="text-muted-foreground font-medium">Profile Directory</div>
                <div className="font-mono text-[11px] text-foreground mt-1 break-all">
                  {overview.profileRoot}
                </div>
              </div>
              <div className="rounded-lg border border-border/60 bg-background/60 p-3">
                <div className="text-muted-foreground font-medium">Tracked Files</div>
                <div className="font-semibold text-foreground mt-1">
                  {overview.core.length} core · {overview.rules.length} rules · {overview.templates.length} templates · {overview.examples.length} examples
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
                All profile schemas, cross-file references, templates, metrics, and rules passed verification.
              </div>
            )}
          </AccordionItem>

          <AccordionItem
            id="tracks"
            icon={GitBranch}
            title="Resume Tracks & Templates"
            description={tracksData?.fallback_track ? `Fallback track: ${tracksData.fallback_track}` : "Configured resume tracks"}
            badge={<Badge variant="secondary" className="text-[10px]">{sortedTracks.length}</Badge>}
          >
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5">
              {sortedTracks.map(([id, track]) => (
                <div key={id} className="rounded-lg border border-border/60 bg-background/60 p-3 space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-bold text-foreground">{track.display_name}</span>
                    <div className="flex items-center gap-1">
                      <Badge variant="outline" className="text-[10px] font-mono">P{track.priority}</Badge>
                      {tracksData?.fallback_track === id && (
                        <Badge variant="secondary" className="text-[9px]">Fallback</Badge>
                      )}
                    </div>
                  </div>
                  {track.default_headline && (
                    <div className="text-[11px] text-muted-foreground break-words">{track.default_headline}</div>
                  )}
                  <div className="text-[10px] font-mono text-muted-foreground/80 break-all">
                    {track.resume_template}
                  </div>
                </div>
              ))}
            </div>
            <div className="flex justify-end gap-2">
              <Button type="button" size="xs" variant="outline" onClick={() => onNavigate("tracks")}>
                Configure Tracks
              </Button>
              <Button type="button" size="xs" variant="outline" onClick={() => onNavigate("templates")}>
                Open Resume Templates
              </Button>
            </div>
          </AccordionItem>

          <AccordionItem
            id="files"
            icon={Layers}
            title="All Discovered Profile Files"
            description="Every core file, rule, template, example, schema, and generated file on disk"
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
    </div>
  );
}
