import * as React from "react";
import {
  ArrowDown,
  ArrowUp,
  Ban,
  Briefcase,
  Clock,
  FlaskConical,
  Gauge,
  GitBranch,
  Globe,
  Layers,
  LayoutTemplate,
  ListChecks,
  Mail,
  MapPin,
  MessageSquare,
  Plus,
  Search,
  Shield,
  Sliders,
  SlidersHorizontal,
  Trash2,
  Workflow,
  Wrench,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import { AccordionGroup, AccordionItem } from "./AccordionGroup";
import {
  DynamicObjectEditor,
  ExtraFieldsAccordion,
  FormField,
  MetaEditorAccordion,
  ShadcnSelect,
  StringMapOfListsEditor,
  TagListEditor,
  ToggleRow,
  type ProvenanceMeta,
} from "./FieldPrimitives";
import { ProfileFileEditorShell } from "./ProfileFileEditorShell";

/* ---------------- JOB RULES ---------------- */
interface JobRulesData extends Record<string, unknown> {
  meta: ProvenanceMeta;
  experience_policy: {
    hard_ceiling_years: number;
    buffer_years: number;
    pre_llm_yoe_cutoff: number;
    pre_llm_yoe_max: number;
  };
  seniority_hard_reject: string[];
  ai_relaxable_seniority_titles: string[];
  compatible_domains: string[];
  incompatible_domains: string[];
  incompatible_primary_stacks: string[];
  core_skill_match_min_ratio: number;
  employment_type_catalog: Record<
    string,
    {
      aliases: string[];
      category: "permanent" | "contract" | "internship" | "part_time" | "freelance" | "temporary";
      linkedin_jt_code?: string | null;
      cutshort_role_type?: string | null;
      selection_prob_multiplier?: number | null;
    }
  >;
  blacklisted_companies: Array<{ name: string; aliases: string[]; reason: string | null }>;
  pre_llm_triage: { hard_skip_title_patterns: Array<{ pattern: string; label: string }> };
  classifier_rules: {
    non_target_title_patterns: Array<{ label: string; pattern: string }>;
    off_target_stacks: string[];
    hard_discipline_override_stacks: string[];
    non_mern_java_py_stacks: string[];
    override_guards: Record<string, unknown>;
    score_weights?: Record<string, unknown>;
    tie_break_order?: string[];
  };
  portal_search: Record<string, unknown>;
  location_catalog?: {
    india_markers: string[];
    india_cities: string[];
    india_states: string[];
    city_aliases?: Record<string, string[]>;
  };
}

export function JobRulesEditor() {
  const [newEmpKey, setNewEmpKey] = React.useState("");

  return (
    <ProfileFileEditorShell<JobRulesData>
      filePath="rules/job_rules.json"
      renderForm={(data, onChange) => (
        <AccordionGroup>
          <AccordionItem
            id="experience"
            icon={Gauge}
            title="Experience & Seniority Policy"
            description={`Max ${data.experience_policy?.hard_ceiling_years ?? 0} yrs · Core match ratio ${data.core_skill_match_min_ratio ?? 0}`}
          >
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-3">
              {(
                [
                  ["hard_ceiling_years", "Hard Ceiling (Years)"],
                  ["buffer_years", "Buffer (Years)"],
                  ["pre_llm_yoe_cutoff", "Pre-LLM YoE Cutoff"],
                  ["pre_llm_yoe_max", "Pre-LLM YoE Max"],
                ] as const
              ).map(([k, label]) => (
                <FormField key={k} label={label}>
                  <Input
                    type="number"
                    step="0.5"
                    min={0}
                    value={data.experience_policy?.[k] ?? 0}
                    onChange={(e) =>
                      onChange({ ...data, experience_policy: { ...data.experience_policy, [k]: Number(e.target.value) } })
                    }
                    className="h-9 text-xs font-mono"
                  />
                </FormField>
              ))}
              <FormField label="Core Skill Match Min Ratio (0-1)">
                <Input
                  type="number"
                  step="0.05"
                  min={0}
                  max={1}
                  value={data.core_skill_match_min_ratio ?? 0}
                  onChange={(e) => onChange({ ...data, core_skill_match_min_ratio: Number(e.target.value) })}
                  className="h-9 text-xs font-mono"
                />
              </FormField>
            </div>
            <FormField label={`Seniority Hard Reject (${data.seniority_hard_reject?.length ?? 0})`}>
              <TagListEditor values={data.seniority_hard_reject ?? []} onChange={(v) => onChange({ ...data, seniority_hard_reject: v })} />
            </FormField>
            <FormField label={`AI Relaxable Seniority Titles (${data.ai_relaxable_seniority_titles?.length ?? 0})`}>
              <TagListEditor values={data.ai_relaxable_seniority_titles ?? []} onChange={(v) => onChange({ ...data, ai_relaxable_seniority_titles: v })} />
            </FormField>
          </AccordionItem>

          <AccordionItem
            id="domains"
            icon={Layers}
            title="Domains & Incompatible Stacks"
            description={`${data.compatible_domains?.length ?? 0} compatible · ${data.incompatible_domains?.length ?? 0} incompatible · ${data.incompatible_primary_stacks?.length ?? 0} blocked stacks`}
          >
            <FormField label={`Compatible Domains (${data.compatible_domains?.length ?? 0})`}>
              <TagListEditor values={data.compatible_domains ?? []} onChange={(v) => onChange({ ...data, compatible_domains: v })} />
            </FormField>
            <FormField label={`Incompatible Domains (${data.incompatible_domains?.length ?? 0})`}>
              <TagListEditor values={data.incompatible_domains ?? []} onChange={(v) => onChange({ ...data, incompatible_domains: v })} />
            </FormField>
            <FormField label={`Incompatible Primary Stacks (${data.incompatible_primary_stacks?.length ?? 0})`}>
              <TagListEditor values={data.incompatible_primary_stacks ?? []} onChange={(v) => onChange({ ...data, incompatible_primary_stacks: v })} />
            </FormField>
          </AccordionItem>

          <AccordionItem
            id="blacklist"
            icon={Ban}
            title="Blacklisted Companies"
            description="Companies excluded from job matching and applications"
            badge={<Badge variant="secondary" className="text-[10px]">{data.blacklisted_companies?.length ?? 0}</Badge>}
          >
            <div className="flex justify-end">
              <Button
                type="button"
                size="xs"
                variant="outline"
                onClick={() =>
                  onChange({
                    ...data,
                    blacklisted_companies: [{ name: "New Company", aliases: [], reason: null }, ...(data.blacklisted_companies ?? [])],
                  })
                }
              >
                <Plus className="w-3 h-3 mr-1" /> Add Company
              </Button>
            </div>
            <div className="space-y-2.5">
              {(data.blacklisted_companies ?? []).map((c, idx) => (
                <div key={idx} className="rounded-xl border border-border/60 bg-background/60 p-3 space-y-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <Input
                      value={c.name}
                      placeholder="Company Name"
                      onChange={(e) => {
                        const next = [...data.blacklisted_companies];
                        next[idx] = { ...c, name: e.target.value };
                        onChange({ ...data, blacklisted_companies: next });
                      }}
                      className="h-8 text-xs font-semibold flex-1 min-w-[160px]"
                    />
                    <Input
                      value={c.reason ?? ""}
                      placeholder="Reason (optional)"
                      onChange={(e) => {
                        const next = [...data.blacklisted_companies];
                        next[idx] = { ...c, reason: e.target.value.trim() || null };
                        onChange({ ...data, blacklisted_companies: next });
                      }}
                      className="h-8 text-xs flex-1 min-w-[160px]"
                    />
                    <Button
                      type="button"
                      size="icon-xs"
                      variant="ghost"
                      className="text-destructive"
                      onClick={() => onChange({ ...data, blacklisted_companies: data.blacklisted_companies.filter((_, i) => i !== idx) })}
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </Button>
                  </div>
                  <FormField label="Aliases">
                    <TagListEditor
                      values={c.aliases ?? []}
                      onChange={(v) => {
                        const next = [...data.blacklisted_companies];
                        next[idx] = { ...c, aliases: v };
                        onChange({ ...data, blacklisted_companies: next });
                      }}
                    />
                  </FormField>
                </div>
              ))}
            </div>
          </AccordionItem>

          <AccordionItem
            id="employment"
            icon={Briefcase}
            title="Employment Type Catalog"
            description={Object.keys(data.employment_type_catalog ?? {}).join(", ")}
            badge={<Badge variant="secondary" className="text-[10px]">{Object.keys(data.employment_type_catalog ?? {}).length}</Badge>}
          >
            <div className="flex justify-end gap-1.5">
              <Input
                value={newEmpKey}
                onChange={(e) => setNewEmpKey(e.target.value)}
                placeholder="e.g. full-time"
                className="h-8 text-xs w-40 font-mono"
              />
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="h-8 text-xs"
                onClick={() => {
                  const k = newEmpKey.trim();
                  if (!k || k in (data.employment_type_catalog ?? {})) return;
                  onChange({
                    ...data,
                    employment_type_catalog: {
                      ...data.employment_type_catalog,
                      [k]: { aliases: [k], category: "permanent", linkedin_jt_code: null, cutshort_role_type: null },
                    },
                  });
                  setNewEmpKey("");
                }}
              >
                <Plus className="w-3.5 h-3.5 mr-1" /> Add
              </Button>
            </div>
            <div className="space-y-2.5">
              {Object.entries(data.employment_type_catalog ?? {}).map(([k, spec]) => (
                <div key={k} className="rounded-xl border border-border/60 bg-background/60 p-3 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold font-mono">{k}</span>
                    <Button
                      type="button"
                      size="icon-xs"
                      variant="ghost"
                      className="text-destructive"
                      onClick={() => {
                        const next = { ...data.employment_type_catalog };
                        delete next[k];
                        onChange({ ...data, employment_type_catalog: next });
                      }}
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </Button>
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-4 gap-2">
                    <FormField label="Category">
                      <ShadcnSelect
                        value={spec.category}
                        onValueChange={(v) =>
                          onChange({ ...data, employment_type_catalog: { ...data.employment_type_catalog, [k]: { ...spec, category: v as (typeof spec)["category"] } } })
                        }
                        options={["permanent", "contract", "internship", "part_time", "freelance", "temporary"]}
                        className="w-full"
                        ariaLabel="Category"
                      />
                    </FormField>
                    <FormField label="LinkedIn f_JT Code">
                      <Input
                        value={spec.linkedin_jt_code ?? ""}
                        onChange={(e) =>
                          onChange({ ...data, employment_type_catalog: { ...data.employment_type_catalog, [k]: { ...spec, linkedin_jt_code: e.target.value || null } } })
                        }
                        className="h-8 text-xs font-mono"
                      />
                    </FormField>
                    <FormField label="Cutshort Role Type">
                      <Input
                        value={spec.cutshort_role_type ?? ""}
                        onChange={(e) =>
                          onChange({ ...data, employment_type_catalog: { ...data.employment_type_catalog, [k]: { ...spec, cutshort_role_type: e.target.value || null } } })
                        }
                        className="h-8 text-xs font-mono"
                      />
                    </FormField>
                    <FormField label="Selection Prob Multiplier">
                      <Input
                        type="number"
                        step="0.05"
                        min={0}
                        max={1}
                        value={spec.selection_prob_multiplier ?? ""}
                        onChange={(e) =>
                          onChange({
                            ...data,
                            employment_type_catalog: {
                              ...data.employment_type_catalog,
                              [k]: { ...spec, selection_prob_multiplier: e.target.value === "" ? null : Number(e.target.value) },
                            },
                          })
                        }
                        className="h-8 text-xs font-mono"
                      />
                    </FormField>
                  </div>
                  <FormField label="Aliases">
                    <TagListEditor
                      values={spec.aliases ?? []}
                      onChange={(v) => onChange({ ...data, employment_type_catalog: { ...data.employment_type_catalog, [k]: { ...spec, aliases: v } } })}
                    />
                  </FormField>
                </div>
              ))}
            </div>
          </AccordionItem>

          <AccordionItem
            id="portals"
            icon={Search}
            title="Expected CTC & Portal Search"
            description="Search queries, expected CTC, and portal-specific filters"
          >
            <DynamicObjectEditor value={data.portal_search ?? {}} onChange={(next) => onChange({ ...data, portal_search: next })} />
          </AccordionItem>

          <AccordionItem
            id="classifier"
            icon={SlidersHorizontal}
            title="Triage & Classifier Rules"
            description="Title skip patterns, override stacks, score weights, and tie-break rules"
          >
            <div className="space-y-4">
              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold">Pre-LLM Hard Skip Title Patterns ({data.pre_llm_triage?.hard_skip_title_patterns?.length ?? 0})</span>
                  <Button
                    type="button"
                    size="xs"
                    variant="outline"
                    onClick={() =>
                      onChange({
                        ...data,
                        pre_llm_triage: { ...data.pre_llm_triage, hard_skip_title_patterns: [{ label: "New Pattern", pattern: "" }, ...(data.pre_llm_triage?.hard_skip_title_patterns ?? [])] },
                      })
                    }
                  >
                    <Plus className="w-3 h-3 mr-1" /> Add
                  </Button>
                </div>
                {(data.pre_llm_triage?.hard_skip_title_patterns ?? []).map((p, idx) => (
                  <div key={idx} className="flex flex-wrap gap-2 items-center">
                    <Input
                      value={p.label}
                      placeholder="Label"
                      onChange={(e) => {
                        const next = [...data.pre_llm_triage.hard_skip_title_patterns];
                        next[idx] = { ...p, label: e.target.value };
                        onChange({ ...data, pre_llm_triage: { ...data.pre_llm_triage, hard_skip_title_patterns: next } });
                      }}
                      className="h-8 text-xs w-48"
                    />
                    <Input
                      value={p.pattern}
                      placeholder="Regex pattern"
                      onChange={(e) => {
                        const next = [...data.pre_llm_triage.hard_skip_title_patterns];
                        next[idx] = { ...p, pattern: e.target.value };
                        onChange({ ...data, pre_llm_triage: { ...data.pre_llm_triage, hard_skip_title_patterns: next } });
                      }}
                      className="h-8 text-xs font-mono flex-1 min-w-[200px]"
                    />
                    <Button
                      type="button"
                      size="icon-xs"
                      variant="ghost"
                      className="text-destructive"
                      onClick={() =>
                        onChange({
                          ...data,
                          pre_llm_triage: { ...data.pre_llm_triage, hard_skip_title_patterns: data.pre_llm_triage.hard_skip_title_patterns.filter((_, i) => i !== idx) },
                        })
                      }
                    >
                      <Trash2 className="w-3 h-3" />
                    </Button>
                  </div>
                ))}
              </div>

              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold">Non-Target Title Patterns ({data.classifier_rules?.non_target_title_patterns?.length ?? 0})</span>
                  <Button
                    type="button"
                    size="xs"
                    variant="outline"
                    onClick={() =>
                      onChange({
                        ...data,
                        classifier_rules: { ...data.classifier_rules, non_target_title_patterns: [{ label: "New Pattern", pattern: "" }, ...(data.classifier_rules?.non_target_title_patterns ?? [])] },
                      })
                    }
                  >
                    <Plus className="w-3 h-3 mr-1" /> Add
                  </Button>
                </div>
                {(data.classifier_rules?.non_target_title_patterns ?? []).map((p, idx) => (
                  <div key={idx} className="flex flex-wrap gap-2 items-center">
                    <Input
                      value={p.label}
                      onChange={(e) => {
                        const next = [...data.classifier_rules.non_target_title_patterns];
                        next[idx] = { ...p, label: e.target.value };
                        onChange({ ...data, classifier_rules: { ...data.classifier_rules, non_target_title_patterns: next } });
                      }}
                      className="h-8 text-xs w-48"
                    />
                    <Input
                      value={p.pattern}
                      onChange={(e) => {
                        const next = [...data.classifier_rules.non_target_title_patterns];
                        next[idx] = { ...p, pattern: e.target.value };
                        onChange({ ...data, classifier_rules: { ...data.classifier_rules, non_target_title_patterns: next } });
                      }}
                      className="h-8 text-xs font-mono flex-1 min-w-[200px]"
                    />
                    <Button
                      type="button"
                      size="icon-xs"
                      variant="ghost"
                      className="text-destructive"
                      onClick={() =>
                        onChange({
                          ...data,
                          classifier_rules: { ...data.classifier_rules, non_target_title_patterns: data.classifier_rules.non_target_title_patterns.filter((_, i) => i !== idx) },
                        })
                      }
                    >
                      <Trash2 className="w-3 h-3" />
                    </Button>
                  </div>
                ))}
              </div>

              <FormField label="Off-Target Stacks">
                <TagListEditor values={data.classifier_rules?.off_target_stacks ?? []} onChange={(v) => onChange({ ...data, classifier_rules: { ...data.classifier_rules, off_target_stacks: v } })} />
              </FormField>
              <FormField label="Hard Discipline Override Stacks">
                <TagListEditor values={data.classifier_rules?.hard_discipline_override_stacks ?? []} onChange={(v) => onChange({ ...data, classifier_rules: { ...data.classifier_rules, hard_discipline_override_stacks: v } })} />
              </FormField>
              <FormField label="Non-MERN/Java/Python Stacks">
                <TagListEditor values={data.classifier_rules?.non_mern_java_py_stacks ?? []} onChange={(v) => onChange({ ...data, classifier_rules: { ...data.classifier_rules, non_mern_java_py_stacks: v } })} />
              </FormField>
              <FormField label="Tie-Break Order">
                <TagListEditor values={data.classifier_rules?.tie_break_order ?? []} onChange={(v) => onChange({ ...data, classifier_rules: { ...data.classifier_rules, tie_break_order: v } })} />
              </FormField>
              <FormField label="Override Guards">
                <DynamicObjectEditor value={data.classifier_rules?.override_guards ?? {}} onChange={(next) => onChange({ ...data, classifier_rules: { ...data.classifier_rules, override_guards: next } })} />
              </FormField>
              <FormField label="Score Weights">
                <DynamicObjectEditor value={data.classifier_rules?.score_weights ?? {}} onChange={(next) => onChange({ ...data, classifier_rules: { ...data.classifier_rules, score_weights: next } })} />
              </FormField>
            </div>
          </AccordionItem>

          <AccordionItem
            id="locations"
            icon={MapPin}
            title="Location Catalog"
            description="India markers, cities, states, and city alias mappings"
          >
            <FormField label="India Markers">
              <TagListEditor
                values={data.location_catalog?.india_markers ?? []}
                onChange={(v) =>
                  onChange({
                    ...data,
                    location_catalog: {
                      india_markers: v,
                      india_cities: data.location_catalog?.india_cities ?? [],
                      india_states: data.location_catalog?.india_states ?? [],
                      city_aliases: data.location_catalog?.city_aliases ?? {},
                    },
                  })
                }
              />
            </FormField>
            <FormField label="India Cities">
              <TagListEditor
                values={data.location_catalog?.india_cities ?? []}
                onChange={(v) =>
                  onChange({
                    ...data,
                    location_catalog: {
                      india_markers: data.location_catalog?.india_markers ?? [],
                      india_cities: v,
                      india_states: data.location_catalog?.india_states ?? [],
                      city_aliases: data.location_catalog?.city_aliases ?? {},
                    },
                  })
                }
              />
            </FormField>
            <FormField label="India States">
              <TagListEditor
                values={data.location_catalog?.india_states ?? []}
                onChange={(v) =>
                  onChange({
                    ...data,
                    location_catalog: {
                      india_markers: data.location_catalog?.india_markers ?? [],
                      india_cities: data.location_catalog?.india_cities ?? [],
                      india_states: v,
                      city_aliases: data.location_catalog?.city_aliases ?? {},
                    },
                  })
                }
              />
            </FormField>
            <FormField label="City Aliases">
              <StringMapOfListsEditor
                searchable
                keyLabel="City"
                map={data.location_catalog?.city_aliases ?? {}}
                onChange={(next) =>
                  onChange({
                    ...data,
                    location_catalog: {
                      india_markers: data.location_catalog?.india_markers ?? [],
                      india_cities: data.location_catalog?.india_cities ?? [],
                      india_states: data.location_catalog?.india_states ?? [],
                      city_aliases: next,
                    },
                  })
                }
              />
            </FormField>
          </AccordionItem>

          <ExtraFieldsAccordion
            data={data}
            knownKeys={[
              "meta",
              "experience_policy",
              "seniority_hard_reject",
              "ai_relaxable_seniority_titles",
              "compatible_domains",
              "incompatible_domains",
              "incompatible_primary_stacks",
              "core_skill_match_min_ratio",
              "employment_type_catalog",
              "blacklisted_companies",
              "pre_llm_triage",
              "classifier_rules",
              "portal_search",
              "location_catalog",
            ]}
            onChange={(next) => onChange(next as JobRulesData)}
          />

          <MetaEditorAccordion meta={data.meta} onChange={(meta) => onChange({ ...data, meta })} />
        </AccordionGroup>
      )}
    />
  );
}

/* ---------------- TRACKS ---------------- */
interface TrackSpec {
  id: string;
  display_name: string;
  priority: number;
  resume_template: string;
  default_headline: string;
  experience_policy: {
    experience_hard_ceiling_years: number;
    experience_senior_range_min: number;
    experience_senior_range_max: number;
    stretch_exp_threshold: number;
    core_skill_match_min_ratio: number;
    single_incompatible_min_ratio: number;
  };
  location_policy: {
    allow_non_india_location: boolean;
    allow_other_india_cities: boolean;
    other_india_city_is_stretch: boolean;
  };
  allow_contract: boolean;
  allow_stretch_seniority_titles: boolean;
  flexible_adjacent_stacks: string[];
  flexible_domains: string[];
  target_roles: string[];
  signals: Record<string, unknown>;
  preferred_subsystems: string[];
  preferred_projects: string[];
  preferred_achievements: string[];
  tech_family_label: string;
  tech_family_keywords: string[];
  default_proof_link_ids?: string[];
  forbidden_primary_signals?: string[];
}

interface TracksData extends Record<string, unknown> {
  meta: ProvenanceMeta;
  fallback_track: string;
  tracks: Record<string, TrackSpec>;
}

export function TracksEditor({ availableTemplates }: { availableTemplates: string[] }) {
  const [newTrackId, setNewTrackId] = React.useState("");
  const [openTrackId, setOpenTrackId] = React.useState<string | null>(null);

  return (
    <ProfileFileEditorShell<TracksData>
      filePath="rules/tracks.json"
      renderForm={(data, onChange) => {
        const trackIds = Object.keys(data.tracks ?? {}).sort(
          (a, b) => (data.tracks[a]?.priority ?? 99) - (data.tracks[b]?.priority ?? 99)
        );

        return (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-xs">
                <span className="text-muted-foreground font-medium">Fallback Track:</span>
                <ShadcnSelect
                  size="sm"
                  value={data.fallback_track}
                  onValueChange={(v) => onChange({ ...data, fallback_track: v })}
                  options={trackIds}
                  className="min-w-[120px] font-mono"
                  ariaLabel="Fallback track"
                />
              </div>
              <div className="flex items-center gap-1.5">
                <Input
                  value={newTrackId}
                  onChange={(e) => setNewTrackId(e.target.value)}
                  placeholder="New track ID"
                  className="h-8 text-xs w-36 font-mono"
                />
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  className="h-8 text-xs"
                  onClick={() => {
                    const id = newTrackId.trim();
                    if (!id || data.tracks[id]) return;
                    onChange({
                      ...data,
                      tracks: {
                        ...data.tracks,
                        [id]: {
                          id,
                          display_name: id,
                          priority: trackIds.length + 1,
                          resume_template: availableTemplates[0] ?? "templates/resume/master_template.tex",
                          default_headline: "",
                          experience_policy: {
                            experience_hard_ceiling_years: 4,
                            experience_senior_range_min: 1,
                            experience_senior_range_max: 3,
                            stretch_exp_threshold: 3,
                            core_skill_match_min_ratio: 0.4,
                            single_incompatible_min_ratio: 0.5,
                          },
                          location_policy: {
                            allow_non_india_location: true,
                            allow_other_india_cities: true,
                            other_india_city_is_stretch: false,
                          },
                          allow_contract: false,
                          allow_stretch_seniority_titles: false,
                          flexible_adjacent_stacks: [],
                          flexible_domains: [],
                          target_roles: [],
                          signals: {},
                          preferred_subsystems: [],
                          preferred_projects: [],
                          preferred_achievements: [],
                          tech_family_label: id,
                          tech_family_keywords: [],
                          default_proof_link_ids: [],
                          forbidden_primary_signals: [],
                        },
                      },
                    });
                    setOpenTrackId(id);
                    setNewTrackId("");
                  }}
                >
                  <Plus className="w-3.5 h-3.5 mr-1" /> Add Track
                </Button>
              </div>
            </div>

            <AccordionGroup value={openTrackId} onValueChange={setOpenTrackId}>
              {trackIds.map((activeId) => {
                const track = data.tracks[activeId];
                const updateTrack = (next: TrackSpec) => {
                  onChange({ ...data, tracks: { ...data.tracks, [activeId]: next } });
                };

                return (
                  <AccordionItem
                    key={activeId}
                    id={activeId}
                    icon={GitBranch}
                    title={track.display_name}
                    description={[track.default_headline || null, track.resume_template].filter(Boolean).join(" · ")}
                    badge={
                      <div className="flex items-center gap-1">
                        <Badge variant="outline" className="font-mono text-[10px]">P{track.priority}</Badge>
                        {data.fallback_track === activeId && (
                          <Badge className="text-[9px] bg-purple-500/15 text-purple-700 dark:text-purple-300 border-purple-500/30">
                            Fallback
                          </Badge>
                        )}
                      </div>
                    }
                    actions={
                      <Button
                        type="button"
                        size="icon-xs"
                        variant="ghost"
                        className="text-destructive"
                        disabled={trackIds.length <= 1 || data.fallback_track === activeId}
                        onClick={() => {
                          const nextTracks = { ...data.tracks };
                          delete nextTracks[activeId];
                          onChange({ ...data, tracks: nextTracks });
                          if (openTrackId === activeId) setOpenTrackId(null);
                        }}
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </Button>
                    }
                  >
                    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
                      <FormField label="Track ID" hint="Updates key and fallback_track">
                        <Input
                          value={track.id}
                          onChange={(e) => {
                            const newId = e.target.value.trim();
                            if (!newId || (newId !== activeId && newId in data.tracks)) {
                              updateTrack({ ...track, id: e.target.value });
                              return;
                            }
                            const nextTracks: Record<string, TrackSpec> = {};
                            for (const [k, v] of Object.entries(data.tracks)) {
                              if (k === activeId) nextTracks[newId] = { ...v, id: newId };
                              else nextTracks[k] = v;
                            }
                            onChange({
                              ...data,
                              fallback_track: data.fallback_track === activeId ? newId : data.fallback_track,
                              tracks: nextTracks,
                            });
                            setOpenTrackId(newId);
                          }}
                          className="h-9 text-xs font-mono"
                        />
                      </FormField>
                      <FormField label="Display Name">
                        <Input value={track.display_name} onChange={(e) => updateTrack({ ...track, display_name: e.target.value })} className="h-9 text-xs" />
                      </FormField>
                      <FormField label="Priority">
                        <Input type="number" min={1} value={track.priority} onChange={(e) => updateTrack({ ...track, priority: Number(e.target.value) })} className="h-9 text-xs font-mono" />
                      </FormField>
                      <FormField label="Tech Family Label">
                        <Input value={track.tech_family_label} onChange={(e) => updateTrack({ ...track, tech_family_label: e.target.value })} className="h-9 text-xs" />
                      </FormField>
                      <FormField label="Resume Template Path" className="lg:col-span-2">
                        <Input
                          list="available-templates-list"
                          value={track.resume_template}
                          onChange={(e) => updateTrack({ ...track, resume_template: e.target.value })}
                          className="h-9 text-xs font-mono"
                        />
                        <datalist id="available-templates-list">
                          {availableTemplates.map((tpl) => (
                            <option key={tpl} value={tpl} />
                          ))}
                        </datalist>
                      </FormField>
                      <FormField label="Default Headline" className="lg:col-span-2">
                        <Input value={track.default_headline} onChange={(e) => updateTrack({ ...track, default_headline: e.target.value })} className="h-9 text-xs" />
                      </FormField>
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-2">
                      <ToggleRow label="Allow Contract" checked={track.allow_contract} onChange={(v) => updateTrack({ ...track, allow_contract: Boolean(v) })} />
                      <ToggleRow label="Allow Stretch Seniority" checked={track.allow_stretch_seniority_titles} onChange={(v) => updateTrack({ ...track, allow_stretch_seniority_titles: Boolean(v) })} />
                      <ToggleRow
                        label="Allow Non-India Location"
                        checked={track.location_policy.allow_non_india_location}
                        onChange={(v) => updateTrack({ ...track, location_policy: { ...track.location_policy, allow_non_india_location: Boolean(v) } })}
                      />
                      <ToggleRow
                        label="Allow Other India Cities"
                        checked={track.location_policy.allow_other_india_cities}
                        onChange={(v) => updateTrack({ ...track, location_policy: { ...track.location_policy, allow_other_india_cities: Boolean(v) } })}
                      />
                      <ToggleRow
                        label="Other India City Is Stretch"
                        checked={track.location_policy.other_india_city_is_stretch}
                        onChange={(v) => updateTrack({ ...track, location_policy: { ...track.location_policy, other_india_city_is_stretch: Boolean(v) } })}
                      />
                    </div>

                    <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-2.5">
                      {(
                        [
                          ["experience_hard_ceiling_years", "Hard Ceiling"],
                          ["experience_senior_range_min", "Senior Min"],
                          ["experience_senior_range_max", "Senior Max"],
                          ["stretch_exp_threshold", "Stretch Threshold"],
                          ["core_skill_match_min_ratio", "Core Min Ratio"],
                          ["single_incompatible_min_ratio", "Single Incomp Ratio"],
                        ] as const
                      ).map(([k, label]) => (
                        <FormField key={k} label={label}>
                          <Input
                            type="number"
                            step="any"
                            value={track.experience_policy[k]}
                            onChange={(e) =>
                              updateTrack({
                                ...track,
                                experience_policy: { ...track.experience_policy, [k]: Number(e.target.value) },
                              })
                            }
                            className="h-8 text-xs font-mono"
                          />
                        </FormField>
                      ))}
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                      <FormField label="Target Roles">
                        <TagListEditor values={track.target_roles ?? []} onChange={(v) => updateTrack({ ...track, target_roles: v })} />
                      </FormField>
                      <FormField label="Tech Family Keywords">
                        <TagListEditor values={track.tech_family_keywords ?? []} onChange={(v) => updateTrack({ ...track, tech_family_keywords: v })} />
                      </FormField>
                      <FormField label="Flexible Adjacent Stacks">
                        <TagListEditor values={track.flexible_adjacent_stacks ?? []} onChange={(v) => updateTrack({ ...track, flexible_adjacent_stacks: v })} />
                      </FormField>
                      <FormField label="Flexible Domains">
                        <TagListEditor values={track.flexible_domains ?? []} onChange={(v) => updateTrack({ ...track, flexible_domains: v })} />
                      </FormField>
                      <FormField label="Preferred Subsystems">
                        <TagListEditor values={track.preferred_subsystems ?? []} onChange={(v) => updateTrack({ ...track, preferred_subsystems: v })} />
                      </FormField>
                      <FormField label="Preferred Projects">
                        <TagListEditor values={track.preferred_projects ?? []} onChange={(v) => updateTrack({ ...track, preferred_projects: v })} />
                      </FormField>
                      <FormField label="Preferred Achievements">
                        <TagListEditor values={track.preferred_achievements ?? []} onChange={(v) => updateTrack({ ...track, preferred_achievements: v })} />
                      </FormField>
                      <FormField label="Default Proof Link IDs">
                        <TagListEditor values={track.default_proof_link_ids ?? []} onChange={(v) => updateTrack({ ...track, default_proof_link_ids: v })} />
                      </FormField>
                      <FormField label="Forbidden Primary Signals" className="md:col-span-2">
                        <TagListEditor values={track.forbidden_primary_signals ?? []} onChange={(v) => updateTrack({ ...track, forbidden_primary_signals: v })} />
                      </FormField>
                    </div>

                    <FormField label="Track Signals & Regex Patterns">
                      <DynamicObjectEditor value={track.signals ?? {}} onChange={(next) => updateTrack({ ...track, signals: next })} />
                    </FormField>
                  </AccordionItem>
                );
              })}

              <ExtraFieldsAccordion
                data={data}
                knownKeys={["meta", "fallback_track", "tracks"]}
                onChange={(next) => onChange(next as TracksData)}
              />

              <MetaEditorAccordion meta={data.meta} onChange={(meta) => onChange({ ...data, meta })} />
            </AccordionGroup>
          </div>
        );
      }}
    />
  );
}

/* ---------------- AUTO APPLY RULES ---------------- */
interface AutoApplyRule {
  id: string;
  category?: string;
  pattern: string;
  verification_policy:
    | "verified_fact"
    | "computed_skill_check"
    | "computed_availability_check"
    | "computed_comfort_check"
    | "manual_review"
    | "static_policy";
  value_ref?: string;
  fallback_ref?: string;
  numeric_value?: string | number | null;
  fallback_numeric_value?: string | number | null;
  text_value?: string | null;
  fallback_text_value?: string | null;
  dropdown_value?: string | null;
  preferred_options?: string[];
  note?: string;
}

interface AutoApplyData extends Record<string, unknown> {
  meta: ProvenanceMeta;
  unmatched_policy: "skip_and_flag" | "manual_review";
  rules: AutoApplyRule[];
}

export function AutoApplyRulesEditor() {
  const [search, setSearch] = React.useState("");
  const [catFilter, setCatFilter] = React.useState("all");
  const [polFilter, setPolFilter] = React.useState("all");
  const [testQuestion, setTestQuestion] = React.useState("");
  const [openRuleId, setOpenRuleId] = React.useState<string | null>(null);

  return (
    <ProfileFileEditorShell<AutoApplyData>
      filePath="rules/auto_apply_rules.json"
      renderForm={(data, onChange) => {
        const rules = data.rules ?? [];
        const categories = Array.from(new Set(rules.map((r) => r.category || "uncategorized"))).sort();
        const policies = [
          "verified_fact",
          "computed_skill_check",
          "computed_availability_check",
          "computed_comfort_check",
          "manual_review",
          "static_policy",
        ] as const;

        const testMatchRule = (() => {
          const q = testQuestion.trim();
          if (!q) return null;
          for (let i = 0; i < rules.length; i++) {
            try {
              const pat = rules[i].pattern
                .replace(/\{current_city_state_regex\}/g, "city|state")
                .replace(/\{home_country_regex\}/g, "india")
                .replace(/\{explicit_no_cities_regex\}/g, "blocked_city")
                .replace(/\{explicit_no_states_regex\}/g, "blocked_state");
              if (new RegExp(pat, "i").test(q)) return { idx: i, rule: rules[i] };
            } catch {
              // ignore invalid regex
            }
          }
          return null;
        })();

        const filtered = rules
          .map((rule, idx) => ({ rule, idx }))
          .filter(({ rule }) => {
            if (catFilter !== "all" && (rule.category || "uncategorized") !== catFilter) return false;
            if (polFilter !== "all" && rule.verification_policy !== polFilter) return false;
            if (!search.trim()) return true;
            const q = search.toLowerCase();
            return (
              rule.id.toLowerCase().includes(q) ||
              rule.pattern.toLowerCase().includes(q) ||
              (rule.value_ref ?? "").toLowerCase().includes(q) ||
              (rule.text_value ?? "").toLowerCase().includes(q) ||
              (rule.note ?? "").toLowerCase().includes(q)
            );
          });

        const moveRule = (idx: number, dir: -1 | 1) => {
          const target = idx + dir;
          if (target < 0 || target >= rules.length) return;
          const next = [...rules];
          const [moved] = next.splice(idx, 1);
          next.splice(target, 0, moved);
          onChange({ ...data, rules: next });
        };

        return (
          <AccordionGroup>
            <AccordionItem
              id="tester"
              icon={FlaskConical}
              title="Policy & Live Question Tester"
              description={`Unmatched policy: ${data.unmatched_policy}`}
            >
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3 items-end">
                <FormField label="Unmatched Question Policy">
                  <ShadcnSelect
                    value={data.unmatched_policy}
                    onValueChange={(v) => onChange({ ...data, unmatched_policy: v as AutoApplyData["unmatched_policy"] })}
                    options={["skip_and_flag", "manual_review"]}
                    className="w-full"
                    ariaLabel="Unmatched Question Policy"
                  />
                </FormField>
                <FormField label="Test a Form Question (first matching rule wins)" className="md:col-span-2">
                  <Input
                    value={testQuestion}
                    onChange={(e) => setTestQuestion(e.target.value)}
                    placeholder="e.g. How many years of experience do you have with Python?"
                    className="h-9 text-xs"
                  />
                </FormField>
              </div>
              {testQuestion.trim() && (
                <div className="rounded-lg border border-border/60 bg-muted/30 p-3 text-xs">
                  {testMatchRule ? (
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge className="bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30 text-[10px]">
                        Matched #{testMatchRule.idx + 1}
                      </Badge>
                      <code className="font-mono font-bold">{testMatchRule.rule.id}</code>
                      <Badge variant="outline" className="text-[10px]">{testMatchRule.rule.verification_policy}</Badge>
                      {testMatchRule.rule.value_ref && (
                        <code className="text-[11px] text-indigo-600 dark:text-indigo-400">{testMatchRule.rule.value_ref}</code>
                      )}
                      {testMatchRule.rule.text_value && (
                        <span className="text-muted-foreground">→ &ldquo;{testMatchRule.rule.text_value}&rdquo;</span>
                      )}
                    </div>
                  ) : (
                    <span className="text-amber-700 dark:text-amber-300">
                      No rule matched — falls back to <code>{data.unmatched_policy}</code>.
                    </span>
                  )}
                </div>
              )}
            </AccordionItem>

            <AccordionItem
              id="rules"
              icon={Wrench}
              title="Matching Rules"
              description="Evaluated top to bottom · only one rule expands at a time"
              badge={<Badge variant="secondary" className="text-[10px]">{rules.length}</Badge>}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap gap-2 flex-1">
                  <Input
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder="Search ID, pattern, value_ref, note..."
                    className="h-8 text-xs flex-1 min-w-[200px]"
                  />
                  <ShadcnSelect
                    value={catFilter}
                    onValueChange={setCatFilter}
                    options={[{ value: "all", label: "All categories" }, ...categories.map((c) => ({ value: c, label: c }))]}
                    className="min-w-[140px]"
                    ariaLabel="Filter by category"
                  />
                  <ShadcnSelect
                    value={polFilter}
                    onValueChange={setPolFilter}
                    options={[{ value: "all", label: "All policies" }, ...policies.map((p) => ({ value: p, label: p }))]}
                    className="min-w-[140px]"
                    ariaLabel="Filter by policy"
                  />
                </div>
                <Button
                  type="button"
                  size="xs"
                  variant="outline"
                  onClick={() => {
                    const id = `rule_${Date.now()}`;
                    onChange({ ...data, rules: [{ id, category: "preferences", pattern: "", verification_policy: "manual_review" }, ...rules] });
                    setOpenRuleId(`${id}-0`);
                  }}
                >
                  <Plus className="w-3 h-3 mr-1" /> Add Rule
                </Button>
              </div>

              <AccordionGroup value={openRuleId} onValueChange={setOpenRuleId}>
                {filtered.map(({ rule, idx }) => {
                  const updateRule = (next: AutoApplyRule) => {
                    const copy = [...rules];
                    copy[idx] = next;
                    onChange({ ...data, rules: copy });
                  };
                  return (
                    <AccordionItem
                      key={`${rule.id}-${idx}`}
                      id={`${rule.id}-${idx}`}
                      nested
                      title={`#${idx + 1} · ${rule.id}`}
                      description={rule.note || rule.pattern || "No pattern"}
                      badge={
                        <div className="flex items-center gap-1">
                          <Badge variant="outline" className="text-[10px]">{rule.category || "—"}</Badge>
                          <Badge variant="secondary" className="text-[10px]">{rule.verification_policy}</Badge>
                        </div>
                      }
                      actions={
                        <div className="flex items-center gap-0.5">
                          <Button type="button" size="icon-xs" variant="ghost" disabled={idx === 0} onClick={() => moveRule(idx, -1)}>
                            <ArrowUp className="w-3 h-3" />
                          </Button>
                          <Button type="button" size="icon-xs" variant="ghost" disabled={idx === rules.length - 1} onClick={() => moveRule(idx, 1)}>
                            <ArrowDown className="w-3 h-3" />
                          </Button>
                          <Button
                            type="button"
                            size="icon-xs"
                            variant="ghost"
                            className="text-destructive"
                            onClick={() => onChange({ ...data, rules: rules.filter((_, i) => i !== idx) })}
                          >
                            <Trash2 className="w-3 h-3" />
                          </Button>
                        </div>
                      }
                    >
                      <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
                        <FormField label="Rule ID">
                          <Input value={rule.id} onChange={(e) => updateRule({ ...rule, id: e.target.value })} className="h-8 text-xs font-mono" />
                        </FormField>
                        <FormField label="Category">
                          <Input value={rule.category ?? ""} onChange={(e) => updateRule({ ...rule, category: e.target.value || undefined })} className="h-8 text-xs" />
                        </FormField>
                        <FormField label="Verification Policy">
                          <ShadcnSelect
                            value={rule.verification_policy}
                            onValueChange={(v) => updateRule({ ...rule, verification_policy: v as AutoApplyRule["verification_policy"] })}
                            options={policies}
                            className="w-full"
                            ariaLabel="Verification Policy"
                          />
                        </FormField>
                      </div>
                      <FormField label="Regex Pattern">
                        <Textarea value={rule.pattern} onChange={(e) => updateRule({ ...rule, pattern: e.target.value })} className="text-xs font-mono min-h-[55px]" />
                      </FormField>
                      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2">
                        <FormField label="Value Ref">
                          <Input value={rule.value_ref ?? ""} onChange={(e) => updateRule({ ...rule, value_ref: e.target.value || undefined })} className="h-8 text-xs font-mono" />
                        </FormField>
                        <FormField label="Fallback Ref">
                          <Input value={rule.fallback_ref ?? ""} onChange={(e) => updateRule({ ...rule, fallback_ref: e.target.value || undefined })} className="h-8 text-xs font-mono" />
                        </FormField>
                        <FormField label="Dropdown Value">
                          <Input value={rule.dropdown_value ?? ""} onChange={(e) => updateRule({ ...rule, dropdown_value: e.target.value || undefined })} className="h-8 text-xs" />
                        </FormField>
                        <FormField label="Text Value">
                          <Input value={rule.text_value ?? ""} onChange={(e) => updateRule({ ...rule, text_value: e.target.value || undefined })} className="h-8 text-xs" />
                        </FormField>
                        <FormField label="Fallback Text Value">
                          <Input value={rule.fallback_text_value ?? ""} onChange={(e) => updateRule({ ...rule, fallback_text_value: e.target.value || undefined })} className="h-8 text-xs" />
                        </FormField>
                        <FormField label="Numeric Value / Fallback">
                          <div className="flex gap-1.5">
                            <Input
                              value={rule.numeric_value ?? ""}
                              placeholder="numeric"
                              onChange={(e) => updateRule({ ...rule, numeric_value: e.target.value === "" ? undefined : e.target.value })}
                              className="h-8 text-xs font-mono"
                            />
                            <Input
                              value={rule.fallback_numeric_value ?? ""}
                              placeholder="fallback"
                              onChange={(e) => updateRule({ ...rule, fallback_numeric_value: e.target.value === "" ? undefined : e.target.value })}
                              className="h-8 text-xs font-mono"
                            />
                          </div>
                        </FormField>
                      </div>
                      <FormField label="Preferred Options">
                        <TagListEditor values={rule.preferred_options ?? []} onChange={(v) => updateRule({ ...rule, preferred_options: v })} />
                      </FormField>
                      <FormField label="Note">
                        <Input value={rule.note ?? ""} onChange={(e) => updateRule({ ...rule, note: e.target.value || undefined })} className="h-8 text-xs" />
                      </FormField>
                    </AccordionItem>
                  );
                })}
              </AccordionGroup>
            </AccordionItem>

            <ExtraFieldsAccordion
              data={data}
              knownKeys={["meta", "unmatched_policy", "rules"]}
              onChange={(next) => onChange(next as AutoApplyData)}
            />

            <MetaEditorAccordion meta={data.meta} onChange={(meta) => onChange({ ...data, meta })} />
          </AccordionGroup>
        );
      }}
    />
  );
}

/* ---------------- COMMUNICATION RULES ---------------- */
interface CommunicationData extends Record<string, unknown> {
  meta: ProvenanceMeta;
  email: {
    signature_template: string;
    signature_link_order: string[];
    banned_phrases: string[];
    max_profile_chars: number;
    max_jd_chars: number;
    word_range: [number, number];
    max_bold_phrases: number;
    max_achievements: number;
    subject_word_range: [number, number];
  };
  qa: {
    banned_phrases: string[];
    expected_ctc_format: string;
    missing_field_fallback: string;
    restricted_field_fallback: string;
    max_history_turns: number;
  };
  sharing_policy: {
    expose_to_qa: string[];
    expose_to_email: string[];
    expose_to_resume: string[];
    expose_to_frontend: string[];
    expose_to_auto_apply: string[];
    never_expose_to_llm: string[];
  };
  plain_english_replacements: Array<{ from: string; to: string }>;
}

export function CommunicationRulesEditor() {
  return (
    <ProfileFileEditorShell<CommunicationData>
      filePath="rules/communication_rules.json"
      renderForm={(data, onChange) => (
        <AccordionGroup>
          <AccordionItem
            id="email"
            icon={Mail}
            title="Email Rules"
            description={`Body ${data.email.word_range?.[0]}–${data.email.word_range?.[1]} words · ${data.email.banned_phrases?.length ?? 0} banned phrases`}
          >
            <FormField label="Signature Template">
              <Textarea
                value={data.email.signature_template}
                onChange={(e) => onChange({ ...data, email: { ...data.email, signature_template: e.target.value } })}
                className="text-xs font-mono min-h-[85px]"
              />
            </FormField>
            <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-2.5">
              <FormField label="Max Profile Chars">
                <Input type="number" value={data.email.max_profile_chars} onChange={(e) => onChange({ ...data, email: { ...data.email, max_profile_chars: Number(e.target.value) } })} className="h-8 text-xs font-mono" />
              </FormField>
              <FormField label="Max JD Chars">
                <Input type="number" value={data.email.max_jd_chars} onChange={(e) => onChange({ ...data, email: { ...data.email, max_jd_chars: Number(e.target.value) } })} className="h-8 text-xs font-mono" />
              </FormField>
              <FormField label="Max Bold Phrases">
                <Input type="number" value={data.email.max_bold_phrases} onChange={(e) => onChange({ ...data, email: { ...data.email, max_bold_phrases: Number(e.target.value) } })} className="h-8 text-xs font-mono" />
              </FormField>
              <FormField label="Max Achievements">
                <Input type="number" value={data.email.max_achievements} onChange={(e) => onChange({ ...data, email: { ...data.email, max_achievements: Number(e.target.value) } })} className="h-8 text-xs font-mono" />
              </FormField>
              <FormField label="Body Words (min-max)">
                <div className="flex gap-1">
                  <Input
                    type="number"
                    value={data.email.word_range?.[0] ?? 0}
                    onChange={(e) => onChange({ ...data, email: { ...data.email, word_range: [Number(e.target.value), data.email.word_range?.[1] ?? 0] } })}
                    className="h-8 text-xs font-mono"
                  />
                  <Input
                    type="number"
                    value={data.email.word_range?.[1] ?? 0}
                    onChange={(e) => onChange({ ...data, email: { ...data.email, word_range: [data.email.word_range?.[0] ?? 0, Number(e.target.value)] } })}
                    className="h-8 text-xs font-mono"
                  />
                </div>
              </FormField>
              <FormField label="Subject Words (min-max)">
                <div className="flex gap-1">
                  <Input
                    type="number"
                    value={data.email.subject_word_range?.[0] ?? 0}
                    onChange={(e) => onChange({ ...data, email: { ...data.email, subject_word_range: [Number(e.target.value), data.email.subject_word_range?.[1] ?? 0] } })}
                    className="h-8 text-xs font-mono"
                  />
                  <Input
                    type="number"
                    value={data.email.subject_word_range?.[1] ?? 0}
                    onChange={(e) => onChange({ ...data, email: { ...data.email, subject_word_range: [data.email.subject_word_range?.[0] ?? 0, Number(e.target.value)] } })}
                    className="h-8 text-xs font-mono"
                  />
                </div>
              </FormField>
            </div>
            <FormField label="Signature Link Order">
              <TagListEditor values={data.email.signature_link_order ?? []} onChange={(v) => onChange({ ...data, email: { ...data.email, signature_link_order: v } })} />
            </FormField>
            <FormField label={`Email Banned Phrases (${data.email.banned_phrases?.length ?? 0})`}>
              <TagListEditor splitOnComma={false} values={data.email.banned_phrases ?? []} onChange={(v) => onChange({ ...data, email: { ...data.email, banned_phrases: v } })} />
            </FormField>
          </AccordionItem>

          <AccordionItem
            id="qa"
            icon={MessageSquare}
            title="Q&A Rules"
            description={`Max ${data.qa.max_history_turns} turns · ${data.qa.banned_phrases?.length ?? 0} banned phrases`}
          >
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
              <FormField label="Expected CTC Format">
                <Input value={data.qa.expected_ctc_format} onChange={(e) => onChange({ ...data, qa: { ...data.qa, expected_ctc_format: e.target.value } })} className="h-9 text-xs font-mono" />
              </FormField>
              <FormField label="Max History Turns">
                <Input type="number" min={1} value={data.qa.max_history_turns} onChange={(e) => onChange({ ...data, qa: { ...data.qa, max_history_turns: Number(e.target.value) } })} className="h-9 text-xs font-mono" />
              </FormField>
              <FormField label="Missing Field Fallback">
                <Input value={data.qa.missing_field_fallback} onChange={(e) => onChange({ ...data, qa: { ...data.qa, missing_field_fallback: e.target.value } })} className="h-9 text-xs" />
              </FormField>
              <FormField label="Restricted Field Fallback">
                <Input value={data.qa.restricted_field_fallback} onChange={(e) => onChange({ ...data, qa: { ...data.qa, restricted_field_fallback: e.target.value } })} className="h-9 text-xs" />
              </FormField>
            </div>
            <FormField label={`Q&A Banned Phrases (${data.qa.banned_phrases?.length ?? 0})`}>
              <TagListEditor splitOnComma={false} values={data.qa.banned_phrases ?? []} onChange={(v) => onChange({ ...data, qa: { ...data.qa, banned_phrases: v } })} />
            </FormField>
          </AccordionItem>

          <AccordionItem
            id="sharing"
            icon={Shield}
            title="Global Sharing Policy"
            description="Field visibility rules for Q&A, Email, Resume, Frontend, and Auto-Apply"
          >
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {(Object.keys(data.sharing_policy ?? {}) as Array<keyof CommunicationData["sharing_policy"]>).map((k) => (
                <FormField key={k} label={k.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase())}>
                  <TagListEditor values={data.sharing_policy[k] ?? []} onChange={(v) => onChange({ ...data, sharing_policy: { ...data.sharing_policy, [k]: v } })} />
                </FormField>
              ))}
            </div>
          </AccordionItem>

          <AccordionItem
            id="replacements"
            icon={ListChecks}
            title="Plain-English Replacements"
            description="Automated wording substitutions for clearer copy"
            badge={<Badge variant="secondary" className="text-[10px]">{data.plain_english_replacements?.length ?? 0}</Badge>}
          >
            <div className="flex justify-end">
              <Button
                type="button"
                size="xs"
                variant="outline"
                onClick={() =>
                  onChange({ ...data, plain_english_replacements: [{ from: "", to: "" }, ...(data.plain_english_replacements ?? [])] })
                }
              >
                <Plus className="w-3 h-3 mr-1" /> Add Replacement
              </Button>
            </div>
            <div className="space-y-2">
              {(data.plain_english_replacements ?? []).map((rep, idx) => (
                <div key={idx} className="flex gap-2 items-center">
                  <Input
                    value={rep.from}
                    placeholder="From phrase"
                    onChange={(e) => {
                      const next = [...data.plain_english_replacements];
                      next[idx] = { ...rep, from: e.target.value };
                      onChange({ ...data, plain_english_replacements: next });
                    }}
                    className="h-8 text-xs flex-1"
                  />
                  <span className="text-muted-foreground text-xs">→</span>
                  <Input
                    value={rep.to}
                    placeholder="To replacement (empty removes)"
                    onChange={(e) => {
                      const next = [...data.plain_english_replacements];
                      next[idx] = { ...rep, to: e.target.value };
                      onChange({ ...data, plain_english_replacements: next });
                    }}
                    className="h-8 text-xs flex-1"
                  />
                  <Button
                    type="button"
                    size="icon-xs"
                    variant="ghost"
                    className="text-destructive"
                    onClick={() => onChange({ ...data, plain_english_replacements: data.plain_english_replacements.filter((_, i) => i !== idx) })}
                  >
                    <Trash2 className="w-3 h-3" />
                  </Button>
                </div>
              ))}
            </div>
          </AccordionItem>

          <ExtraFieldsAccordion
            data={data}
            knownKeys={["meta", "email", "qa", "sharing_policy", "plain_english_replacements"]}
            onChange={(next) => onChange(next as CommunicationData)}
          />

          <MetaEditorAccordion meta={data.meta} onChange={(meta) => onChange({ ...data, meta })} />
        </AccordionGroup>
      )}
    />
  );
}

/* ---------------- RESUME LAYOUT RULES ---------------- */
interface ResumeLayoutData extends Record<string, unknown> {
  meta: ProvenanceMeta;
  template_style: string;
  master_template?: string;
  required_section_order: string[];
  recommended_section_order: string[];
  bounds: Record<string, number>;
  safety: { forbidden_visible_chars: string; forbidden_macros: string[] };
  layout_tightening_levels: Array<Record<string, unknown>>;
  condensation_order: string[];
  internship_inclusion_policy: { min_jd_years: number; keywords: string[] };
  section_rules: Record<string, unknown>;
  default_lengths?: Record<string, unknown>;
}

export function ResumeLayoutRulesEditor({ availableTemplates }: { availableTemplates: string[] }) {
  return (
    <ProfileFileEditorShell<ResumeLayoutData>
      filePath="rules/resume_layout_rules.json"
      renderForm={(data, onChange) => (
        <AccordionGroup>
          <AccordionItem
            id="ordering"
            icon={LayoutTemplate}
            title="Template & Section Ordering"
            description={data.template_style || data.master_template || "Master template and section order"}
          >
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <FormField label="Template Style">
                <Input value={data.template_style} onChange={(e) => onChange({ ...data, template_style: e.target.value })} className="h-9 text-xs font-mono" />
              </FormField>
              <FormField label="Master Template Path">
                <Input
                  list="layout-templates-list"
                  value={data.master_template ?? ""}
                  onChange={(e) => onChange({ ...data, master_template: e.target.value })}
                  className="h-9 text-xs font-mono"
                />
                <datalist id="layout-templates-list">
                  {availableTemplates.map((t) => (
                    <option key={t} value={t} />
                  ))}
                </datalist>
              </FormField>
              <FormField label="Required Section Order">
                <TagListEditor values={data.required_section_order ?? []} onChange={(v) => onChange({ ...data, required_section_order: v })} />
              </FormField>
              <FormField label="Recommended Section Order">
                <TagListEditor values={data.recommended_section_order ?? []} onChange={(v) => onChange({ ...data, recommended_section_order: v })} />
              </FormField>
            </div>
          </AccordionItem>

          <AccordionItem
            id="bounds"
            icon={Gauge}
            title="Page Bounds & Limits"
            description={`${Object.keys(data.bounds ?? {}).length} numeric constraints for 1-page resumes`}
          >
            <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-2.5">
              {Object.entries(data.bounds ?? {}).map(([k, val]) => (
                <FormField key={k} label={k.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase())}>
                  <Input
                    type="number"
                    value={val}
                    disabled={k === "target_pages"}
                    onChange={(e) => onChange({ ...data, bounds: { ...data.bounds, [k]: Number(e.target.value) } })}
                    className="h-8 text-xs font-mono"
                  />
                </FormField>
              ))}
            </div>
          </AccordionItem>

          <AccordionItem
            id="safety"
            icon={Shield}
            title="Safety, Condensation & Internship Policy"
            description="Forbidden macros/characters, condensation order, and internship rules"
          >
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <FormField label="Forbidden Visible Characters">
                <Input
                  value={data.safety?.forbidden_visible_chars ?? ""}
                  onChange={(e) => onChange({ ...data, safety: { ...data.safety, forbidden_visible_chars: e.target.value } })}
                  className="h-9 text-xs font-mono"
                />
              </FormField>
              <FormField label="Internship Inclusion Min JD Years">
                <Input
                  type="number"
                  step="0.5"
                  value={data.internship_inclusion_policy?.min_jd_years ?? 2}
                  onChange={(e) =>
                    onChange({ ...data, internship_inclusion_policy: { ...data.internship_inclusion_policy, min_jd_years: Number(e.target.value) } })
                  }
                  className="h-9 text-xs font-mono"
                />
              </FormField>
            </div>
            <FormField label="Forbidden LaTeX Macros">
              <TagListEditor values={data.safety?.forbidden_macros ?? []} onChange={(v) => onChange({ ...data, safety: { ...data.safety, forbidden_macros: v } })} />
            </FormField>
            <FormField label="Internship Inclusion Keywords">
              <TagListEditor
                values={data.internship_inclusion_policy?.keywords ?? []}
                onChange={(v) => onChange({ ...data, internship_inclusion_policy: { ...data.internship_inclusion_policy, keywords: v } })}
              />
            </FormField>
            <FormField label="Condensation Order">
              <TagListEditor values={data.condensation_order ?? []} onChange={(v) => onChange({ ...data, condensation_order: v })} />
            </FormField>
          </AccordionItem>

          <AccordionItem
            id="section_rules"
            icon={Sliders}
            title="Section Rules"
            description="Per-section bullet counts, ordering, and formatting constraints"
          >
            <DynamicObjectEditor value={data.section_rules ?? {}} onChange={(next) => onChange({ ...data, section_rules: next })} />
          </AccordionItem>

          <AccordionItem
            id="default_lengths"
            icon={Layers}
            title="Default LaTeX Lengths"
            description="Spacing and margin variables injected into templates"
          >
            <DynamicObjectEditor value={data.default_lengths ?? {}} onChange={(next) => onChange({ ...data, default_lengths: next })} />
          </AccordionItem>

          <AccordionItem
            id="tightening"
            icon={SlidersHorizontal}
            title="Layout Tightening Levels"
            description="Progressive spacing adjustments to keep resumes to 1 page"
            badge={<Badge variant="secondary" className="text-[10px]">{data.layout_tightening_levels?.length ?? 0}</Badge>}
          >
            <div className="space-y-3">
              {(data.layout_tightening_levels ?? []).map((lvl, idx) => (
                <div key={idx} className="rounded-xl border border-border/60 bg-background/60 p-3 space-y-2">
                  <div className="text-xs font-bold">{String(lvl.name ?? `Level ${idx + 1}`)}</div>
                  <DynamicObjectEditor
                    value={lvl}
                    onChange={(next) => {
                      const copy = [...data.layout_tightening_levels];
                      copy[idx] = next;
                      onChange({ ...data, layout_tightening_levels: copy });
                    }}
                  />
                </div>
              ))}
            </div>
          </AccordionItem>

          <ExtraFieldsAccordion
            data={data}
            knownKeys={[
              "meta",
              "template_style",
              "master_template",
              "required_section_order",
              "recommended_section_order",
              "bounds",
              "safety",
              "layout_tightening_levels",
              "condensation_order",
              "internship_inclusion_policy",
              "section_rules",
              "default_lengths",
            ]}
            onChange={(next) => onChange(next as ResumeLayoutData)}
          />

          <MetaEditorAccordion meta={data.meta} onChange={(meta) => onChange({ ...data, meta })} />
        </AccordionGroup>
      )}
    />
  );
}

/* ---------------- WORKFLOW POLICIES ---------------- */
interface WorkflowPoliciesData extends Record<string, unknown> {
  meta: ProvenanceMeta;
  resume_creation: {
    enable_resume_creation: boolean;
    require_direct_apply_link: boolean;
    reuse_existing_resumes: boolean;
    process_ineligible_resumes: boolean;
    ignored_resume_apply_domains: string[];
    auto_accept_match_score: number;
    target_match_score: number;
    max_optimization_attempts: number;
    min_jd_chars: number;
  };
  reuse_thresholds: {
    direct_reuse_threshold: number;
    llm_shortlist_threshold: number;
    llm_suitable_min_score: number;
  };
  portal_automation: {
    instahyre_apply_limit: number;
    linkedin_auto_apply_enabled: boolean;
    naukri_skip_external_apply: boolean;
    job_portal_pagination: number;
    max_concurrent_portals: number;
    wait_time_ms: number;
    wait_time_auto_apply_ms: number;
    enabled_portals: string[];
    portal_domains: string[];
  };
  staleness_thresholds: {
    max_verified_age_days: number;
    warn_lwd_days_before: number;
  };
}

export function WorkflowPoliciesEditor() {
  return (
    <ProfileFileEditorShell<WorkflowPoliciesData>
      filePath="rules/workflow_policies.json"
      renderForm={(data, onChange) => (
        <AccordionGroup>
          <AccordionItem
            id="resume_creation"
            icon={Workflow}
            title="Resume Creation Policies"
            description={`Auto-accept ≥ ${data.resume_creation.auto_accept_match_score}% · Target ${data.resume_creation.target_match_score}% · Max ${data.resume_creation.max_optimization_attempts} attempts`}
          >
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-2">
              <ToggleRow
                label="Enable Resume Creation"
                checked={data.resume_creation.enable_resume_creation}
                onChange={(v) => onChange({ ...data, resume_creation: { ...data.resume_creation, enable_resume_creation: Boolean(v) } })}
              />
              <ToggleRow
                label="Require Direct Apply Link"
                checked={data.resume_creation.require_direct_apply_link}
                onChange={(v) => onChange({ ...data, resume_creation: { ...data.resume_creation, require_direct_apply_link: Boolean(v) } })}
              />
              <ToggleRow
                label="Reuse Existing Resumes"
                checked={data.resume_creation.reuse_existing_resumes}
                onChange={(v) => onChange({ ...data, resume_creation: { ...data.resume_creation, reuse_existing_resumes: Boolean(v) } })}
              />
              <ToggleRow
                label="Process Ineligible Resumes"
                checked={data.resume_creation.process_ineligible_resumes}
                onChange={(v) => onChange({ ...data, resume_creation: { ...data.resume_creation, process_ineligible_resumes: Boolean(v) } })}
              />
            </div>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              {(
                [
                  ["auto_accept_match_score", "Auto Accept Score"],
                  ["target_match_score", "Target Match Score"],
                  ["max_optimization_attempts", "Max Attempts"],
                  ["min_jd_chars", "Min JD Chars"],
                ] as const
              ).map(([k, label]) => (
                <FormField key={k} label={label}>
                  <Input
                    type="number"
                    value={data.resume_creation[k]}
                    onChange={(e) => onChange({ ...data, resume_creation: { ...data.resume_creation, [k]: Number(e.target.value) } })}
                    className="h-9 text-xs font-mono"
                  />
                </FormField>
              ))}
            </div>
            <FormField label="Ignored Resume Apply Domains">
              <TagListEditor
                values={data.resume_creation.ignored_resume_apply_domains ?? []}
                onChange={(v) => onChange({ ...data, resume_creation: { ...data.resume_creation, ignored_resume_apply_domains: v } })}
              />
            </FormField>
          </AccordionItem>

          <AccordionItem
            id="reuse"
            icon={Gauge}
            title="Reuse Thresholds"
            description={`Direct reuse ${data.reuse_thresholds.direct_reuse_threshold}% · Shortlist ${data.reuse_thresholds.llm_shortlist_threshold}% · Min ${data.reuse_thresholds.llm_suitable_min_score}%`}
          >
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              {(
                [
                  ["direct_reuse_threshold", "Direct Reuse Threshold"],
                  ["llm_shortlist_threshold", "LLM Shortlist Threshold"],
                  ["llm_suitable_min_score", "LLM Suitable Min Score"],
                ] as const
              ).map(([k, label]) => (
                <FormField key={k} label={label}>
                  <Input
                    type="number"
                    value={data.reuse_thresholds[k]}
                    onChange={(e) => onChange({ ...data, reuse_thresholds: { ...data.reuse_thresholds, [k]: Number(e.target.value) } })}
                    className="h-9 text-xs font-mono"
                  />
                </FormField>
              ))}
            </div>
          </AccordionItem>

          <AccordionItem
            id="portal_automation"
            icon={Globe}
            title="Portal Automation Settings"
            description={`${data.portal_automation.enabled_portals?.length ?? 0} enabled portals · Instahyre limit ${data.portal_automation.instahyre_apply_limit}`}
          >
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
              <ToggleRow
                label="LinkedIn Auto-Apply Enabled"
                checked={data.portal_automation.linkedin_auto_apply_enabled}
                onChange={(v) => onChange({ ...data, portal_automation: { ...data.portal_automation, linkedin_auto_apply_enabled: Boolean(v) } })}
              />
              <ToggleRow
                label="Naukri Skip External Apply"
                checked={data.portal_automation.naukri_skip_external_apply}
                onChange={(v) => onChange({ ...data, portal_automation: { ...data.portal_automation, naukri_skip_external_apply: Boolean(v) } })}
              />
            </div>
            <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
              {(
                [
                  ["instahyre_apply_limit", "Instahyre Apply Limit"],
                  ["job_portal_pagination", "Pagination"],
                  ["max_concurrent_portals", "Max Concurrent"],
                  ["wait_time_ms", "Wait Time (ms)"],
                  ["wait_time_auto_apply_ms", "Auto-Apply Wait (ms)"],
                ] as const
              ).map(([k, label]) => (
                <FormField key={k} label={label}>
                  <Input
                    type="number"
                    value={data.portal_automation[k]}
                    onChange={(e) => onChange({ ...data, portal_automation: { ...data.portal_automation, [k]: Number(e.target.value) } })}
                    className="h-9 text-xs font-mono"
                  />
                </FormField>
              ))}
            </div>
            <FormField label="Enabled Portals">
              <TagListEditor values={data.portal_automation.enabled_portals ?? []} onChange={(v) => onChange({ ...data, portal_automation: { ...data.portal_automation, enabled_portals: v } })} />
            </FormField>
            <FormField label="Portal Domains">
              <TagListEditor values={data.portal_automation.portal_domains ?? []} onChange={(v) => onChange({ ...data, portal_automation: { ...data.portal_automation, portal_domains: v } })} />
            </FormField>
          </AccordionItem>

          <AccordionItem
            id="staleness"
            icon={Clock}
            title="Staleness Thresholds"
            description={`Max verified age ${data.staleness_thresholds.max_verified_age_days} days · Warn LWD ${data.staleness_thresholds.warn_lwd_days_before} days before`}
          >
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <FormField label="Max Verified Age (Days)">
                <Input
                  type="number"
                  min={1}
                  value={data.staleness_thresholds.max_verified_age_days}
                  onChange={(e) => onChange({ ...data, staleness_thresholds: { ...data.staleness_thresholds, max_verified_age_days: Number(e.target.value) } })}
                  className="h-9 text-xs font-mono"
                />
              </FormField>
              <FormField label="Warn LWD Days Before">
                <Input
                  type="number"
                  min={0}
                  value={data.staleness_thresholds.warn_lwd_days_before}
                  onChange={(e) => onChange({ ...data, staleness_thresholds: { ...data.staleness_thresholds, warn_lwd_days_before: Number(e.target.value) } })}
                  className="h-9 text-xs font-mono"
                />
              </FormField>
            </div>
          </AccordionItem>

          <ExtraFieldsAccordion
            data={data}
            knownKeys={["meta", "resume_creation", "reuse_thresholds", "portal_automation", "staleness_thresholds"]}
            onChange={(next) => onChange(next as WorkflowPoliciesData)}
          />

          <MetaEditorAccordion meta={data.meta} onChange={(meta) => onChange({ ...data, meta })} />
        </AccordionGroup>
      )}
    />
  );
}
