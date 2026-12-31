import * as React from "react";
import {
  Award,
  BarChart3,
  Briefcase,
  ExternalLink,
  Eye,
  FolderGit2,
  Pencil,
  Plus,
  Sparkles,
  Trash2,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import { AccordionGroup, AccordionItem } from "./AccordionGroup";
import {
  ExtraFieldsAccordion,
  FormField,
  LongTextListEditor,
  MetaEditorAccordion,
  ShadcnSelect,
  TagListEditor,
  ToggleRow,
  type ProvenanceMeta,
} from "./FieldPrimitives";
import { ProfileFileEditorShell } from "./ProfileFileEditorShell";

/* ---------------- EXPERIENCE ---------------- */
interface ExperienceBullet {
  id: string;
  group: string | null;
  text: string;
  skill_ids: string[];
  metric_refs: string[];
}

interface EvidenceBlock {
  id: string;
  system: string;
  lenses: string[];
  skills: string[];
  metric_refs: string[];
  text: string;
}

interface ExperienceSystem {
  id: string;
  name: string;
  overview: string;
  tech_stack_labels: string[];
  skill_ids: string[];
  track_tags: string[];
  bullets: ExperienceBullet[];
  evidence_blocks: EvidenceBlock[];
}

interface ExperienceRole {
  id: string;
  company: string;
  base_title: string;
  role_variants_allowed: string[];
  employment_type: string;
  is_internship: boolean;
  yoe_weight: number;
  start_date: string;
  end_date: string | null;
  is_current: boolean;
  location: string;
  resume_location: string;
  summary_default: string;
  track_specializations: string[];
  track_tags: string[];
  status: "verified" | "unverified" | "draft" | "deprecated";
  last_verified: string;
  source: string;
  systems: ExperienceSystem[];
}

interface ExperienceData extends Record<string, unknown> {
  meta: ProvenanceMeta;
  roles: ExperienceRole[];
}

export function ExperienceEditor() {
  const [viewMode, setViewMode] = React.useState<"view" | "edit">("view");
  const [openRoleId, setOpenRoleId] = React.useState<string | null>(null);

  return (
    <ProfileFileEditorShell<ExperienceData>
      filePath="core/experience.json"
      renderForm={(data, onChange) => {
        const roles = data.roles ?? [];
        const updateRole = (rIdx: number, nextRole: ExperienceRole) => {
          const next = [...roles];
          next[rIdx] = nextRole;
          onChange({ ...data, roles: next });
        };

        return (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-xs text-muted-foreground">
                {roles.length} experience {roles.length === 1 ? "role" : "roles"} · only one role expands at a time
              </div>
              <div className="flex items-center gap-2 flex-wrap">
                <div className="inline-flex rounded-lg border border-border/60 p-0.5 bg-muted/40">
                  <button
                    type="button"
                    onClick={() => setViewMode("view")}
                    className={cn(
                      "px-2.5 py-1 rounded-md text-[11px] font-medium inline-flex items-center gap-1 cursor-pointer",
                      viewMode === "view" ? "bg-background text-foreground shadow-xs" : "text-muted-foreground hover:text-foreground"
                    )}
                  >
                    <Eye className="w-3 h-3" /> Read View
                  </button>
                  <button
                    type="button"
                    onClick={() => setViewMode("edit")}
                    className={cn(
                      "px-2.5 py-1 rounded-md text-[11px] font-medium inline-flex items-center gap-1 cursor-pointer",
                      viewMode === "edit" ? "bg-background text-foreground shadow-xs" : "text-muted-foreground hover:text-foreground"
                    )}
                  >
                    <Pencil className="w-3 h-3" /> Edit Fields
                  </button>
                </div>
                <Button
                  type="button"
                  size="xs"
                  variant="outline"
                  onClick={() => {
                    const today = new Date().toISOString().slice(0, 10);
                    const id = `role_${Date.now()}`;
                    setOpenRoleId(id);
                    setViewMode("edit");
                    onChange({
                      ...data,
                      roles: [
                        ...roles,
                        {
                          id,
                          company: "New Company",
                          base_title: "Software Engineer",
                          role_variants_allowed: [],
                          employment_type: "full-time",
                          is_internship: false,
                          yoe_weight: 1,
                          start_date: today.slice(0, 7),
                          end_date: null,
                          is_current: true,
                          location: "",
                          resume_location: "",
                          summary_default: "",
                          track_specializations: [],
                          track_tags: [],
                          status: "draft",
                          last_verified: today,
                          source: "manual",
                          systems: [],
                        },
                      ],
                    });
                  }}
                >
                  <Plus className="w-3 h-3 mr-1" />
                  Add Role
                </Button>
              </div>
            </div>

            <AccordionGroup value={openRoleId} onValueChange={setOpenRoleId}>
              {roles.map((role, rIdx) => {
                const totalBullets = (role.systems ?? []).reduce((acc, s) => acc + (s.bullets?.length ?? 0), 0);
                const totalEvidence = (role.systems ?? []).reduce((acc, s) => acc + (s.evidence_blocks?.length ?? 0), 0);

                return (
                  <AccordionItem
                    key={`${role.id}-${rIdx}`}
                    id={role.id}
                    icon={Briefcase}
                    title={`${role.base_title || "Untitled Role"} — ${role.company || "Company"}`}
                    description={[
                      `${role.start_date} – ${role.is_current ? "Present" : role.end_date || "?"}`,
                      role.location || null,
                      `${role.systems?.length ?? 0} systems · ${totalBullets} bullets · ${totalEvidence} evidence`,
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                    badge={
                      <div className="flex items-center gap-1">
                        <Badge variant={role.status === "verified" ? "secondary" : "outline"} className="text-[10px]">
                          {role.status}
                        </Badge>
                        <Badge variant="outline" className="text-[10px]">
                          {role.is_internship ? "Internship" : role.employment_type}
                        </Badge>
                      </div>
                    }
                  >
                    {viewMode === "view" ? (
                      <div className="space-y-4 text-xs">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap gap-x-4 gap-y-1 text-muted-foreground">
                            <span><strong className="text-foreground">Resume Location:</strong> {role.resume_location || role.location || "—"}</span>
                            <span><strong className="text-foreground">YoE Weight:</strong> <code className="font-mono">{role.yoe_weight}</code></span>
                            <span><strong className="text-foreground">Verified:</strong> <code className="font-mono">{role.last_verified}</code> ({role.source})</span>
                          </div>
                          <Button type="button" size="xs" variant="outline" onClick={() => setViewMode("edit")}>
                            <Pencil className="w-3 h-3 mr-1" /> Edit Role
                          </Button>
                        </div>

                        {role.summary_default && (
                          <p className="text-[13px] leading-relaxed text-foreground/90 bg-muted/25 rounded-xl p-3.5 border border-border/50">
                            {role.summary_default}
                          </p>
                        )}

                        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                          {role.role_variants_allowed?.length > 0 && (
                            <div className="space-y-1.5">
                              <div className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground">Allowed Title Variants</div>
                              <div className="flex flex-wrap gap-1">
                                {role.role_variants_allowed.map((v, i) => (
                                  <Badge key={i} variant="outline" className="text-[11px] font-normal whitespace-normal">{v}</Badge>
                                ))}
                              </div>
                            </div>
                          )}
                          {role.track_specializations?.length > 0 && (
                            <div className="space-y-1.5">
                              <div className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground">Track Specializations</div>
                              <div className="flex flex-wrap gap-1">
                                {role.track_specializations.map((v, i) => (
                                  <Badge key={i} variant="secondary" className="text-[11px] font-normal whitespace-normal">{v}</Badge>
                                ))}
                              </div>
                            </div>
                          )}
                          {role.track_tags?.length > 0 && (
                            <div className="space-y-1.5">
                              <div className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground">Track Tags</div>
                              <div className="flex flex-wrap gap-1">
                                {role.track_tags.map((v, i) => (
                                  <Badge key={i} className="text-[11px] bg-indigo-500/10 text-indigo-700 dark:text-indigo-300 border-indigo-500/30">{v}</Badge>
                                ))}
                              </div>
                            </div>
                          )}
                        </div>

                        <div className="space-y-2.5 pt-2 border-t border-border/50">
                          <h4 className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                            Systems &amp; Contributions ({role.systems?.length ?? 0})
                          </h4>
                          <AccordionGroup>
                            {(role.systems ?? []).map((sysItem, sIdx) => (
                              <AccordionItem
                                key={`${sysItem.id}-${sIdx}`}
                                id={sysItem.id}
                                nested
                                title={sysItem.name}
                                description={`${sysItem.bullets?.length ?? 0} bullets · ${sysItem.evidence_blocks?.length ?? 0} evidence blocks`}
                              >
                                {sysItem.overview && (
                                  <p className="text-xs leading-relaxed text-foreground/90">{sysItem.overview}</p>
                                )}

                                {(sysItem.tech_stack_labels?.length > 0 || sysItem.track_tags?.length > 0) && (
                                  <div className="flex flex-wrap gap-1.5">
                                    {(sysItem.tech_stack_labels ?? []).map((t, i) => (
                                      <Badge key={i} variant="secondary" className="text-[10px] whitespace-normal">{t}</Badge>
                                    ))}
                                    {(sysItem.track_tags ?? []).map((t, i) => (
                                      <Badge key={`tt-${i}`} variant="outline" className="text-[10px] border-indigo-500/30 text-indigo-600 dark:text-indigo-400">{t}</Badge>
                                    ))}
                                  </div>
                                )}

                                {sysItem.skill_ids?.length > 0 && (
                                  <div className="space-y-1">
                                    <div className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground">
                                      Linked Skills ({sysItem.skill_ids.length})
                                    </div>
                                    <div className="flex flex-wrap gap-1">
                                      {sysItem.skill_ids.map((sid, i) => (
                                        <code key={i} className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-muted text-foreground/80">{sid}</code>
                                      ))}
                                    </div>
                                  </div>
                                )}

                                {sysItem.bullets?.length > 0 && (
                                  <div className="space-y-2 pt-2 border-t border-border/40">
                                    <div className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground">
                                      Responsibilities &amp; Achievements ({sysItem.bullets.length})
                                    </div>
                                    <ul className="space-y-2">
                                      {sysItem.bullets.map((bl, bIdx) => (
                                        <li key={`${bl.id}-${bIdx}`} className="rounded-lg border border-border/50 bg-background/60 p-3 space-y-1.5">
                                          <div className="flex items-start gap-2">
                                            <span className="text-[10px] font-mono text-muted-foreground pt-0.5 shrink-0">{bIdx + 1}.</span>
                                            <div className="space-y-1.5 flex-1 min-w-0">
                                              {bl.group && <Badge variant="outline" className="text-[10px] font-semibold">{bl.group}</Badge>}
                                              <p className="text-xs leading-relaxed text-foreground/95 break-words">{bl.text}</p>
                                              {(bl.metric_refs?.length > 0 || bl.skill_ids?.length > 0) && (
                                                <div className="flex flex-wrap gap-1 items-center">
                                                  {(bl.metric_refs ?? []).map((mr, i) => (
                                                    <Badge key={i} className="text-[9px] px-1.5 py-0 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/30">
                                                      {mr}
                                                    </Badge>
                                                  ))}
                                                  {(bl.skill_ids ?? []).map((sid, i) => (
                                                    <code key={i} className="text-[9px] font-mono px-1 py-0 rounded bg-muted/80 text-muted-foreground">{sid}</code>
                                                  ))}
                                                </div>
                                              )}
                                            </div>
                                          </div>
                                        </li>
                                      ))}
                                    </ul>
                                  </div>
                                )}

                                {sysItem.evidence_blocks?.length > 0 && (
                                  <div className="space-y-2 pt-2 border-t border-border/40">
                                    <div className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground">
                                      Evidence Blocks ({sysItem.evidence_blocks.length})
                                    </div>
                                    <div className="space-y-2">
                                      {sysItem.evidence_blocks.map((eb, eIdx) => (
                                        <div key={`${eb.id}-${eIdx}`} className="rounded-lg border border-border/50 bg-muted/20 p-3 space-y-1.5">
                                          <div className="flex flex-wrap items-center gap-1.5">
                                            <span className="text-[11px] font-semibold text-foreground">{eb.system || eb.id}</span>
                                            {(eb.lenses ?? []).map((l, i) => (
                                              <Badge key={i} variant="secondary" className="text-[10px]">{l}</Badge>
                                            ))}
                                          </div>
                                          <p className="text-xs leading-relaxed text-foreground/90 break-words">{eb.text}</p>
                                          <div className="flex flex-wrap gap-1">
                                            {(eb.metric_refs ?? []).map((mr, i) => (
                                              <Badge key={i} className="text-[9px] px-1.5 py-0 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/30">
                                                {mr}
                                              </Badge>
                                            ))}
                                            {(eb.skills ?? []).map((s, i) => (
                                              <Badge key={i} variant="outline" className="text-[9px] px-1.5 py-0">{s}</Badge>
                                            ))}
                                          </div>
                                        </div>
                                      ))}
                                    </div>
                                  </div>
                                )}
                              </AccordionItem>
                            ))}
                          </AccordionGroup>
                        </div>
                      </div>
                    ) : (
                      <div className="space-y-4">
                        <div className="flex justify-end">
                          <Button
                            type="button"
                            size="xs"
                            variant="destructive"
                            onClick={() => onChange({ ...data, roles: roles.filter((_, i) => i !== rIdx) })}
                          >
                            <Trash2 className="w-3 h-3 mr-1" />
                            Delete Role
                          </Button>
                        </div>

                        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
                          <FormField label="Role ID">
                            <Input value={role.id} onChange={(e) => updateRole(rIdx, { ...role, id: e.target.value })} className="h-9 text-xs font-mono" />
                          </FormField>
                          <FormField label="Company">
                            <Input value={role.company} onChange={(e) => updateRole(rIdx, { ...role, company: e.target.value })} className="h-9 text-xs" />
                          </FormField>
                          <FormField label="Base Title">
                            <Input value={role.base_title} onChange={(e) => updateRole(rIdx, { ...role, base_title: e.target.value })} className="h-9 text-xs" />
                          </FormField>
                          <FormField label="Employment Type">
                            <Input value={role.employment_type} onChange={(e) => updateRole(rIdx, { ...role, employment_type: e.target.value })} className="h-9 text-xs" />
                          </FormField>
                          <FormField label="Start Date (YYYY-MM)">
                            <Input value={role.start_date} onChange={(e) => updateRole(rIdx, { ...role, start_date: e.target.value })} className="h-9 text-xs font-mono" />
                          </FormField>
                          <FormField label="End Date (YYYY-MM)">
                            <Input
                              value={role.end_date ?? ""}
                              disabled={role.is_current}
                              onChange={(e) => updateRole(rIdx, { ...role, end_date: e.target.value.trim() || null })}
                              className="h-9 text-xs font-mono"
                            />
                          </FormField>
                          <FormField label="Location">
                            <Input value={role.location} onChange={(e) => updateRole(rIdx, { ...role, location: e.target.value })} className="h-9 text-xs" />
                          </FormField>
                          <FormField label="Resume Location">
                            <Input value={role.resume_location} onChange={(e) => updateRole(rIdx, { ...role, resume_location: e.target.value })} className="h-9 text-xs" />
                          </FormField>
                          <FormField label="YoE Weight (0-1)">
                            <Input
                              type="number"
                              step="0.1"
                              min={0}
                              max={1}
                              value={role.yoe_weight}
                              onChange={(e) => updateRole(rIdx, { ...role, yoe_weight: Number(e.target.value) })}
                              className="h-9 text-xs font-mono"
                            />
                          </FormField>
                          <ToggleRow
                            label="Is Current"
                            checked={role.is_current}
                            onChange={(v) => updateRole(rIdx, { ...role, is_current: Boolean(v), end_date: v ? null : role.end_date })}
                          />
                          <ToggleRow
                            label="Is Internship"
                            checked={role.is_internship}
                            onChange={(v) => updateRole(rIdx, { ...role, is_internship: Boolean(v) })}
                          />
                          <FormField label="Status">
                            <ShadcnSelect
                              value={role.status}
                              onValueChange={(v) => updateRole(rIdx, { ...role, status: v as ExperienceRole["status"] })}
                              options={["verified", "unverified", "draft", "deprecated"]}
                              className="w-full"
                              ariaLabel="Status"
                            />
                          </FormField>
                          <FormField label="Last Verified">
                            <Input type="date" value={role.last_verified} onChange={(e) => updateRole(rIdx, { ...role, last_verified: e.target.value })} className="h-9 text-xs font-mono" />
                          </FormField>
                          <FormField label="Source" className="lg:col-span-3">
                            <Input value={role.source} onChange={(e) => updateRole(rIdx, { ...role, source: e.target.value })} className="h-9 text-xs" />
                          </FormField>
                        </div>

                        <FormField label="Default Summary">
                          <Textarea
                            value={role.summary_default}
                            onChange={(e) => updateRole(rIdx, { ...role, summary_default: e.target.value })}
                            className="text-xs min-h-[75px] leading-relaxed"
                          />
                        </FormField>

                        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                          <FormField label="Role Variants Allowed">
                            <TagListEditor values={role.role_variants_allowed ?? []} onChange={(v) => updateRole(rIdx, { ...role, role_variants_allowed: v })} />
                          </FormField>
                          <FormField label="Track Specializations">
                            <TagListEditor values={role.track_specializations ?? []} onChange={(v) => updateRole(rIdx, { ...role, track_specializations: v })} />
                          </FormField>
                          <FormField label="Track Tags">
                            <TagListEditor values={role.track_tags ?? []} onChange={(v) => updateRole(rIdx, { ...role, track_tags: v })} />
                          </FormField>
                        </div>

                        <div className="space-y-2.5 pt-2 border-t border-border/50">
                          <div className="flex items-center justify-between">
                            <h4 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                              Systems ({role.systems?.length ?? 0})
                            </h4>
                            <Button
                              type="button"
                              size="xs"
                              variant="outline"
                              onClick={() => {
                                const sid = `sys_${Date.now()}`;
                                updateRole(rIdx, {
                                  ...role,
                                  systems: [
                                    ...(role.systems ?? []),
                                    {
                                      id: sid,
                                      name: "New System",
                                      overview: "",
                                      tech_stack_labels: [],
                                      skill_ids: [],
                                      track_tags: [],
                                      bullets: [],
                                      evidence_blocks: [],
                                    },
                                  ],
                                });
                              }}
                            >
                              <Plus className="w-3 h-3 mr-1" /> Add System
                            </Button>
                          </div>

                          <AccordionGroup>
                            {(role.systems ?? []).map((sysItem, sIdx) => {
                              const updateSys = (nextSys: ExperienceSystem) => {
                                const nextSystems = [...role.systems];
                                nextSystems[sIdx] = nextSys;
                                updateRole(rIdx, { ...role, systems: nextSystems });
                              };
                              return (
                                <AccordionItem
                                  key={`${sysItem.id}-${sIdx}`}
                                  id={sysItem.id}
                                  nested
                                  title={sysItem.name}
                                  description={`${sysItem.bullets?.length ?? 0} bullets · ${sysItem.evidence_blocks?.length ?? 0} evidence`}
                                  actions={
                                    <Button
                                      type="button"
                                      size="icon-xs"
                                      variant="ghost"
                                      className="text-destructive hover:bg-destructive/10"
                                      onClick={() =>
                                        updateRole(rIdx, { ...role, systems: role.systems.filter((_, i) => i !== sIdx) })
                                      }
                                    >
                                      <Trash2 className="w-3.5 h-3.5" />
                                    </Button>
                                  }
                                >
                                  <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                                    <FormField label="System ID">
                                      <Input value={sysItem.id} onChange={(e) => updateSys({ ...sysItem, id: e.target.value })} className="h-8 text-xs font-mono" />
                                    </FormField>
                                    <FormField label="System Name">
                                      <Input value={sysItem.name} onChange={(e) => updateSys({ ...sysItem, name: e.target.value })} className="h-8 text-xs" />
                                    </FormField>
                                  </div>
                                  <FormField label="Overview">
                                    <Textarea value={sysItem.overview} onChange={(e) => updateSys({ ...sysItem, overview: e.target.value })} className="text-xs min-h-[60px]" />
                                  </FormField>
                                  <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
                                    <FormField label="Tech Stack Labels">
                                      <TagListEditor values={sysItem.tech_stack_labels ?? []} onChange={(v) => updateSys({ ...sysItem, tech_stack_labels: v })} />
                                    </FormField>
                                    <FormField label="Skill IDs">
                                      <TagListEditor values={sysItem.skill_ids ?? []} onChange={(v) => updateSys({ ...sysItem, skill_ids: v })} />
                                    </FormField>
                                    <FormField label="Track Tags">
                                      <TagListEditor values={sysItem.track_tags ?? []} onChange={(v) => updateSys({ ...sysItem, track_tags: v })} />
                                    </FormField>
                                  </div>

                                  <div className="space-y-2 pt-2 border-t border-border/40">
                                    <div className="flex items-center justify-between">
                                      <span className="text-[11px] font-bold text-muted-foreground uppercase">
                                        Bullets ({sysItem.bullets?.length ?? 0})
                                      </span>
                                      <Button
                                        type="button"
                                        size="xs"
                                        variant="outline"
                                        onClick={() =>
                                          updateSys({
                                            ...sysItem,
                                            bullets: [
                                              ...(sysItem.bullets ?? []),
                                              { id: `b_${Date.now()}`, group: null, text: "", skill_ids: [], metric_refs: [] },
                                            ],
                                          })
                                        }
                                      >
                                        <Plus className="w-3 h-3 mr-1" /> Add Bullet
                                      </Button>
                                    </div>
                                    {(sysItem.bullets ?? []).map((bl, bIdx) => (
                                      <div key={`${bl.id}-${bIdx}`} className="rounded-lg border border-border/50 bg-background/50 p-2.5 space-y-2">
                                        <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
                                          <Input
                                            value={bl.id}
                                            onChange={(e) => {
                                              const bullets = [...sysItem.bullets];
                                              bullets[bIdx] = { ...bl, id: e.target.value };
                                              updateSys({ ...sysItem, bullets });
                                            }}
                                            placeholder="Bullet ID"
                                            className="h-7 text-[11px] font-mono"
                                          />
                                          <Input
                                            value={bl.group ?? ""}
                                            onChange={(e) => {
                                              const bullets = [...sysItem.bullets];
                                              bullets[bIdx] = { ...bl, group: e.target.value.trim() || null };
                                              updateSys({ ...sysItem, bullets });
                                            }}
                                            placeholder="Group (optional)"
                                            className="h-7 text-[11px]"
                                          />
                                          <div className="flex justify-end">
                                            <Button
                                              type="button"
                                              size="icon-xs"
                                              variant="ghost"
                                              className="text-destructive"
                                              onClick={() =>
                                                updateSys({ ...sysItem, bullets: sysItem.bullets.filter((_, i) => i !== bIdx) })
                                              }
                                            >
                                              <Trash2 className="w-3 h-3" />
                                            </Button>
                                          </div>
                                        </div>
                                        <Textarea
                                          value={bl.text}
                                          onChange={(e) => {
                                            const bullets = [...sysItem.bullets];
                                            bullets[bIdx] = { ...bl, text: e.target.value };
                                            updateSys({ ...sysItem, bullets });
                                          }}
                                          className="text-xs min-h-[55px]"
                                        />
                                        <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                                          <FormField label="Skill IDs">
                                            <TagListEditor
                                              values={bl.skill_ids ?? []}
                                              onChange={(v) => {
                                                const bullets = [...sysItem.bullets];
                                                bullets[bIdx] = { ...bl, skill_ids: v };
                                                updateSys({ ...sysItem, bullets });
                                              }}
                                            />
                                          </FormField>
                                          <FormField label="Metric Refs">
                                            <TagListEditor
                                              values={bl.metric_refs ?? []}
                                              onChange={(v) => {
                                                const bullets = [...sysItem.bullets];
                                                bullets[bIdx] = { ...bl, metric_refs: v };
                                                updateSys({ ...sysItem, bullets });
                                              }}
                                            />
                                          </FormField>
                                        </div>
                                      </div>
                                    ))}
                                  </div>

                                  <div className="space-y-2 pt-2 border-t border-border/40">
                                    <div className="flex items-center justify-between">
                                      <span className="text-[11px] font-bold text-muted-foreground uppercase">
                                        Evidence Blocks ({sysItem.evidence_blocks?.length ?? 0})
                                      </span>
                                      <Button
                                        type="button"
                                        size="xs"
                                        variant="outline"
                                        onClick={() =>
                                          updateSys({
                                            ...sysItem,
                                            evidence_blocks: [
                                              ...(sysItem.evidence_blocks ?? []),
                                              { id: `eb_${Date.now()}`, system: sysItem.name, lenses: [], skills: [], metric_refs: [], text: "" },
                                            ],
                                          })
                                        }
                                      >
                                        <Plus className="w-3 h-3 mr-1" /> Add Evidence
                                      </Button>
                                    </div>
                                    {(sysItem.evidence_blocks ?? []).map((eb, eIdx) => (
                                      <div key={`${eb.id}-${eIdx}`} className="rounded-lg border border-border/50 bg-background/50 p-2.5 space-y-2">
                                        <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
                                          <Input
                                            value={eb.id}
                                            onChange={(e) => {
                                              const evidence_blocks = [...sysItem.evidence_blocks];
                                              evidence_blocks[eIdx] = { ...eb, id: e.target.value };
                                              updateSys({ ...sysItem, evidence_blocks });
                                            }}
                                            className="h-7 text-[11px] font-mono"
                                            placeholder="Evidence ID"
                                          />
                                          <Input
                                            value={eb.system}
                                            onChange={(e) => {
                                              const evidence_blocks = [...sysItem.evidence_blocks];
                                              evidence_blocks[eIdx] = { ...eb, system: e.target.value };
                                              updateSys({ ...sysItem, evidence_blocks });
                                            }}
                                            className="h-7 text-[11px]"
                                            placeholder="System"
                                          />
                                          <div className="flex justify-end">
                                            <Button
                                              type="button"
                                              size="icon-xs"
                                              variant="ghost"
                                              className="text-destructive"
                                              onClick={() =>
                                                updateSys({
                                                  ...sysItem,
                                                  evidence_blocks: sysItem.evidence_blocks.filter((_, i) => i !== eIdx),
                                                })
                                              }
                                            >
                                              <Trash2 className="w-3 h-3" />
                                            </Button>
                                          </div>
                                        </div>
                                        <Textarea
                                          value={eb.text}
                                          onChange={(e) => {
                                            const evidence_blocks = [...sysItem.evidence_blocks];
                                            evidence_blocks[eIdx] = { ...eb, text: e.target.value };
                                            updateSys({ ...sysItem, evidence_blocks });
                                          }}
                                          className="text-xs min-h-[60px]"
                                        />
                                        <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
                                          <FormField label="Lenses">
                                            <TagListEditor
                                              values={eb.lenses ?? []}
                                              onChange={(v) => {
                                                const evidence_blocks = [...sysItem.evidence_blocks];
                                                evidence_blocks[eIdx] = { ...eb, lenses: v };
                                                updateSys({ ...sysItem, evidence_blocks });
                                              }}
                                            />
                                          </FormField>
                                          <FormField label="Skills">
                                            <TagListEditor
                                              values={eb.skills ?? []}
                                              onChange={(v) => {
                                                const evidence_blocks = [...sysItem.evidence_blocks];
                                                evidence_blocks[eIdx] = { ...eb, skills: v };
                                                updateSys({ ...sysItem, evidence_blocks });
                                              }}
                                            />
                                          </FormField>
                                          <FormField label="Metric Refs">
                                            <TagListEditor
                                              values={eb.metric_refs ?? []}
                                              onChange={(v) => {
                                                const evidence_blocks = [...sysItem.evidence_blocks];
                                                evidence_blocks[eIdx] = { ...eb, metric_refs: v };
                                                updateSys({ ...sysItem, evidence_blocks });
                                              }}
                                            />
                                          </FormField>
                                        </div>
                                      </div>
                                    ))}
                                  </div>
                                </AccordionItem>
                              );
                            })}
                          </AccordionGroup>
                        </div>
                      </div>
                    )}
                  </AccordionItem>
                );
              })}

              <ExtraFieldsAccordion
                data={data}
                knownKeys={["meta", "roles"]}
                onChange={(next) => onChange(next as ExperienceData)}
              />

              <MetaEditorAccordion meta={data.meta} onChange={(meta) => onChange({ ...data, meta })} />
            </AccordionGroup>
          </div>
        );
      }}
    />
  );
}

/* ---------------- PROJECTS ---------------- */
interface ProjectHighlight {
  id: string;
  text: string;
  skill_ids: string[];
  metric_refs: string[];
}

interface ProjectItem {
  id: string;
  title: string;
  subtitle: string;
  date_label: string;
  year: string;
  urls: Record<string, string>;
  primary_url_key: string;
  inline_links: Array<{ label: string; url: string }>;
  summary: string;
  default_tech_stack: string;
  highlights: ProjectHighlight[];
  tech_labels: string[];
  skill_ids: string[];
  metric_refs: string[];
  track_tags: string[];
  proof_pitch: string | null;
  proof_tags: string[];
  proof_name: string | null;
  priority: number;
  status: "verified" | "unverified" | "draft" | "deprecated";
  last_verified: string;
  source: string;
}

interface ProjectsData extends Record<string, unknown> {
  meta: ProvenanceMeta;
  projects: ProjectItem[];
}

export function ProjectsEditor() {
  const [viewMode, setViewMode] = React.useState<"view" | "edit">("view");
  const [search, setSearch] = React.useState("");
  const [trackFilter, setTrackFilter] = React.useState("all");
  const [openProjectId, setOpenProjectId] = React.useState<string | null>(null);
  const [newUrlKey, setNewUrlKey] = React.useState<Record<string, string>>({});

  return (
    <ProfileFileEditorShell<ProjectsData>
      filePath="core/projects.json"
      renderForm={(data, onChange) => {
        const projects = data.projects ?? [];
        const allTracks = Array.from(new Set(projects.flatMap((p) => p.track_tags ?? []))).sort();
        const filtered = projects
          .map((p, idx) => ({ p, idx }))
          .filter(({ p }) => {
            if (trackFilter !== "all" && !(p.track_tags ?? []).includes(trackFilter)) return false;
            if (!search.trim()) return true;
            const q = search.toLowerCase();
            return (
              p.title.toLowerCase().includes(q) ||
              (p.subtitle ?? "").toLowerCase().includes(q) ||
              p.id.toLowerCase().includes(q) ||
              p.summary.toLowerCase().includes(q) ||
              p.default_tech_stack.toLowerCase().includes(q) ||
              (p.tech_labels ?? []).some((t) => t.toLowerCase().includes(q)) ||
              (p.track_tags ?? []).some((t) => t.toLowerCase().includes(q)) ||
              (p.highlights ?? []).some((h) => h.text.toLowerCase().includes(q))
            );
          });

        const updateProject = (idx: number, next: ProjectItem) => {
          const copy = [...projects];
          copy[idx] = next;
          onChange({ ...data, projects: copy });
        };

        return (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap gap-2 flex-1 min-w-[240px]">
                <Input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search projects by title, tech, or highlights..."
                  className="h-8 text-xs flex-1 min-w-[200px]"
                />
                {allTracks.length > 0 && (
                  <ShadcnSelect
                    size="sm"
                    value={trackFilter}
                    onValueChange={setTrackFilter}
                    options={[
                      { value: "all", label: "All tracks" },
                      ...allTracks.map((t) => ({ value: t, label: t })),
                    ]}
                    className="min-w-[130px]"
                    ariaLabel="Filter by track"
                  />
                )}
              </div>
              <div className="flex items-center gap-2">
                <div className="inline-flex rounded-lg border border-border/60 p-0.5 bg-muted/40">
                  <button
                    type="button"
                    onClick={() => setViewMode("view")}
                    className={cn(
                      "px-2.5 py-1 rounded-md text-[11px] font-medium inline-flex items-center gap-1 cursor-pointer",
                      viewMode === "view" ? "bg-background text-foreground shadow-xs" : "text-muted-foreground hover:text-foreground"
                    )}
                  >
                    <Eye className="w-3 h-3" /> Read View
                  </button>
                  <button
                    type="button"
                    onClick={() => setViewMode("edit")}
                    className={cn(
                      "px-2.5 py-1 rounded-md text-[11px] font-medium inline-flex items-center gap-1 cursor-pointer",
                      viewMode === "edit" ? "bg-background text-foreground shadow-xs" : "text-muted-foreground hover:text-foreground"
                    )}
                  >
                    <Pencil className="w-3 h-3" /> Edit Fields
                  </button>
                </div>
                <Button
                  type="button"
                  size="xs"
                  variant="outline"
                  onClick={() => {
                    const today = new Date().toISOString().slice(0, 10);
                    const id = `proj_${Date.now()}`;
                    setOpenProjectId(id);
                    setViewMode("edit");
                    onChange({
                      ...data,
                      projects: [
                        {
                          id,
                          title: "New Project",
                          subtitle: "",
                          date_label: today.slice(0, 7),
                          year: today.slice(0, 4),
                          urls: { github: "https://github.com/" },
                          primary_url_key: "github",
                          inline_links: [],
                          summary: "",
                          default_tech_stack: "",
                          highlights: [],
                          tech_labels: [],
                          skill_ids: [],
                          metric_refs: [],
                          track_tags: [],
                          proof_pitch: null,
                          proof_tags: [],
                          proof_name: null,
                          priority: projects.length + 1,
                          status: "draft",
                          last_verified: today,
                          source: "manual",
                        },
                        ...projects,
                      ],
                    });
                  }}
                >
                  <Plus className="w-3 h-3 mr-1" /> Add Project
                </Button>
              </div>
            </div>

            <AccordionGroup value={openProjectId} onValueChange={setOpenProjectId}>
              {filtered.map(({ p, idx }) => {
                const primaryUrl = p.urls?.[p.primary_url_key];
                return (
                  <AccordionItem
                    key={`${p.id}-${idx}`}
                    id={p.id}
                    icon={FolderGit2}
                    title={p.title}
                    description={[
                      p.date_label || p.year,
                      p.default_tech_stack || p.subtitle || null,
                      `${p.highlights?.length ?? 0} highlights`,
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                    badge={
                      <div className="flex items-center gap-1 flex-wrap">
                        <Badge variant="outline" className="font-mono text-[10px]">#{p.priority}</Badge>
                        {(p.track_tags ?? []).map((t) => (
                          <Badge key={t} variant="secondary" className="text-[10px]">{t}</Badge>
                        ))}
                      </div>
                    }
                    actions={
                      primaryUrl ? (
                        <a
                          href={primaryUrl}
                          target="_blank"
                          rel="noreferrer"
                          className="p-1.5 rounded-md text-indigo-500 hover:bg-muted/60"
                          title="Open primary link"
                        >
                          <ExternalLink className="w-3.5 h-3.5" />
                        </a>
                      ) : undefined
                    }
                  >
                    {viewMode === "view" ? (
                      <div className="space-y-3 text-xs">
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div className="space-y-1 min-w-0 flex-1">
                            {p.subtitle && <div className="text-xs font-medium text-muted-foreground">{p.subtitle}</div>}
                            <div className="flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-muted-foreground">
                              <span><strong className="text-foreground">Status:</strong> {p.status}</span>
                              <span><strong className="text-foreground">Verified:</strong> <code className="font-mono">{p.last_verified}</code> ({p.source})</span>
                            </div>
                          </div>
                          <Button type="button" size="xs" variant="outline" onClick={() => setViewMode("edit")}>
                            <Pencil className="w-3 h-3 mr-1" /> Edit
                          </Button>
                        </div>

                        {p.summary && (
                          <p className="text-[13px] leading-relaxed text-foreground/90 bg-muted/25 rounded-xl p-3.5 border border-border/50 break-words">
                            {p.summary}
                          </p>
                        )}

                        {p.default_tech_stack && (
                          <div>
                            <span className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground">Tech Stack: </span>
                            <span className="text-xs text-foreground/90">{p.default_tech_stack}</span>
                          </div>
                        )}

                        {(Object.keys(p.urls ?? {}).length > 0 || (p.inline_links?.length ?? 0) > 0) && (
                          <div className="flex flex-wrap gap-2">
                            {Object.entries(p.urls ?? {}).map(([uk, uval]) => (
                              <a
                                key={uk}
                                href={uval}
                                target="_blank"
                                rel="noreferrer"
                                className="inline-flex items-center gap-1 rounded-lg border border-border/60 bg-background px-2.5 py-1 text-[11px] text-indigo-600 dark:text-indigo-400 hover:bg-muted/50 break-all"
                              >
                                <span className="font-semibold text-foreground capitalize">{uk}:</span>
                                <span>{uval}</span>
                                <ExternalLink className="w-3 h-3 shrink-0" />
                              </a>
                            ))}
                            {(p.inline_links ?? []).map((lnk, i) => (
                              <a
                                key={`il-${i}`}
                                href={lnk.url}
                                target="_blank"
                                rel="noreferrer"
                                className="inline-flex items-center gap-1 rounded-lg border border-indigo-500/30 bg-indigo-500/5 px-2.5 py-1 text-[11px] text-indigo-600 dark:text-indigo-400 hover:bg-indigo-500/10 break-all"
                              >
                                <span className="font-semibold">{lnk.label}:</span>
                                <span>{lnk.url}</span>
                                <ExternalLink className="w-3 h-3 shrink-0" />
                              </a>
                            ))}
                          </div>
                        )}

                        {(p.proof_name || p.proof_pitch) && (
                          <div className="rounded-lg border border-border/50 bg-muted/20 p-3 space-y-1.5">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground">Proof Pitch</span>
                              {p.proof_name && <Badge variant="outline" className="text-[10px]">{p.proof_name}</Badge>}
                              {(p.proof_tags ?? []).map((pt, i) => (
                                <Badge key={i} variant="secondary" className="text-[10px]">{pt}</Badge>
                              ))}
                            </div>
                            {p.proof_pitch && <p className="text-xs leading-relaxed text-foreground/90 break-words">{p.proof_pitch}</p>}
                          </div>
                        )}

                        {p.highlights?.length > 0 && (
                          <div className="space-y-2 pt-2 border-t border-border/40">
                            <div className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground">
                              Highlights ({p.highlights.length})
                            </div>
                            <ul className="space-y-1.5">
                              {p.highlights.map((h, hIdx) => (
                                <li key={`${h.id}-${hIdx}`} className="rounded-lg border border-border/50 bg-background/60 p-2.5 flex items-start gap-2">
                                  <span className="text-[10px] font-mono text-muted-foreground pt-0.5 shrink-0">{hIdx + 1}.</span>
                                  <div className="space-y-1 flex-1 min-w-0">
                                    <p className="text-xs leading-relaxed text-foreground/95 break-words">{h.text}</p>
                                    {(h.metric_refs?.length > 0 || h.skill_ids?.length > 0) && (
                                      <div className="flex flex-wrap gap-1">
                                        {(h.metric_refs ?? []).map((mr, i) => (
                                          <Badge key={i} className="text-[9px] px-1.5 py-0 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/30">
                                            {mr}
                                          </Badge>
                                        ))}
                                        {(h.skill_ids ?? []).map((sid, i) => (
                                          <code key={i} className="text-[9px] font-mono px-1 py-0 rounded bg-muted/80 text-muted-foreground">{sid}</code>
                                        ))}
                                      </div>
                                    )}
                                  </div>
                                </li>
                              ))}
                            </ul>
                          </div>
                        )}

                        {(p.tech_labels?.length > 0 || p.skill_ids?.length > 0 || p.metric_refs?.length > 0) && (
                          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 pt-2 border-t border-border/40">
                            {p.tech_labels?.length > 0 && (
                              <div className="space-y-1">
                                <div className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground">Technologies</div>
                                <div className="flex flex-wrap gap-1">
                                  {p.tech_labels.map((t, i) => (
                                    <Badge key={i} variant="secondary" className="text-[10px] whitespace-normal">{t}</Badge>
                                  ))}
                                </div>
                              </div>
                            )}
                            {p.skill_ids?.length > 0 && (
                              <div className="space-y-1">
                                <div className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground">Skill IDs</div>
                                <div className="flex flex-wrap gap-1">
                                  {p.skill_ids.map((sid, i) => (
                                    <code key={i} className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-muted text-foreground/80">{sid}</code>
                                  ))}
                                </div>
                              </div>
                            )}
                            {p.metric_refs?.length > 0 && (
                              <div className="space-y-1">
                                <div className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground">Metric Refs</div>
                                <div className="flex flex-wrap gap-1">
                                  {p.metric_refs.map((mr, i) => (
                                    <Badge key={i} className="text-[10px] bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/30">{mr}</Badge>
                                  ))}
                                </div>
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    ) : (
                      <div className="space-y-3">
                        <div className="flex justify-end">
                          <Button
                            type="button"
                            size="xs"
                            variant="destructive"
                            onClick={() => onChange({ ...data, projects: projects.filter((_, i) => i !== idx) })}
                          >
                            <Trash2 className="w-3 h-3 mr-1" /> Delete Project
                          </Button>
                        </div>

                        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
                          <FormField label="Project ID">
                            <Input value={p.id} onChange={(e) => updateProject(idx, { ...p, id: e.target.value })} className="h-9 text-xs font-mono" />
                          </FormField>
                          <FormField label="Title">
                            <Input value={p.title} onChange={(e) => updateProject(idx, { ...p, title: e.target.value })} className="h-9 text-xs" />
                          </FormField>
                          <FormField label="Subtitle">
                            <Input value={p.subtitle} onChange={(e) => updateProject(idx, { ...p, subtitle: e.target.value })} className="h-9 text-xs" />
                          </FormField>
                          <FormField label="Priority">
                            <Input type="number" min={1} value={p.priority} onChange={(e) => updateProject(idx, { ...p, priority: Number(e.target.value) })} className="h-9 text-xs font-mono" />
                          </FormField>
                          <FormField label="Date Label">
                            <Input value={p.date_label} onChange={(e) => updateProject(idx, { ...p, date_label: e.target.value })} className="h-9 text-xs" />
                          </FormField>
                          <FormField label="Year (YYYY)">
                            <Input value={p.year} onChange={(e) => updateProject(idx, { ...p, year: e.target.value })} className="h-9 text-xs font-mono" />
                          </FormField>
                          <FormField label="Primary URL Key">
                            <ShadcnSelect
                              value={p.primary_url_key}
                              onValueChange={(v) => updateProject(idx, { ...p, primary_url_key: v })}
                              options={Object.keys(p.urls ?? {})}
                              className="w-full font-mono"
                              ariaLabel="Primary URL Key"
                            />
                          </FormField>
                          <FormField label="Status">
                            <ShadcnSelect
                              value={p.status}
                              onValueChange={(v) => updateProject(idx, { ...p, status: v as ProjectItem["status"] })}
                              options={["verified", "unverified", "draft", "deprecated"]}
                              className="w-full"
                              ariaLabel="Status"
                            />
                          </FormField>
                        </div>

                        <FormField label="Default Tech Stack">
                          <Input value={p.default_tech_stack} onChange={(e) => updateProject(idx, { ...p, default_tech_stack: e.target.value })} className="h-9 text-xs" />
                        </FormField>
                        <FormField label="Summary">
                          <Textarea value={p.summary} onChange={(e) => updateProject(idx, { ...p, summary: e.target.value })} className="text-xs min-h-[70px] leading-relaxed" />
                        </FormField>

                        <div className="rounded-lg border border-border/50 p-3 space-y-2">
                          <div className="flex items-center justify-between gap-2 flex-wrap">
                            <span className="text-xs font-bold">URLs</span>
                            <div className="flex gap-1.5">
                              <Input
                                value={newUrlKey[p.id] ?? ""}
                                onChange={(e) => setNewUrlKey((m) => ({ ...m, [p.id]: e.target.value }))}
                                placeholder="Key (e.g. demo)"
                                className="h-7 text-xs w-32 font-mono"
                              />
                              <Button
                                type="button"
                                size="xs"
                                variant="outline"
                                onClick={() => {
                                  const k = (newUrlKey[p.id] ?? "").trim();
                                  if (!k || k in (p.urls ?? {})) return;
                                  updateProject(idx, { ...p, urls: { ...p.urls, [k]: "https://" } });
                                  setNewUrlKey((m) => ({ ...m, [p.id]: "" }));
                                }}
                              >
                                <Plus className="w-3 h-3 mr-1" /> Add
                              </Button>
                            </div>
                          </div>
                          {Object.entries(p.urls ?? {}).map(([uk, uval]) => (
                            <div key={uk} className="flex gap-2 items-center">
                              <code className="text-[11px] font-mono w-24 shrink-0 truncate">{uk}</code>
                              <Input
                                value={uval}
                                onChange={(e) => updateProject(idx, { ...p, urls: { ...p.urls, [uk]: e.target.value } })}
                                className="h-7 text-xs font-mono flex-1"
                              />
                              <Button
                                type="button"
                                size="icon-xs"
                                variant="ghost"
                                className="text-destructive"
                                disabled={Object.keys(p.urls ?? {}).length <= 1}
                                onClick={() => {
                                  const nextUrls = { ...p.urls };
                                  delete nextUrls[uk];
                                  updateProject(idx, {
                                    ...p,
                                    urls: nextUrls,
                                    primary_url_key: p.primary_url_key === uk ? Object.keys(nextUrls)[0] ?? "" : p.primary_url_key,
                                  });
                                }}
                              >
                                <Trash2 className="w-3 h-3" />
                              </Button>
                            </div>
                          ))}
                        </div>

                        <div className="rounded-lg border border-border/50 p-3 space-y-2">
                          <div className="flex items-center justify-between">
                            <span className="text-xs font-bold">Inline Links ({p.inline_links?.length ?? 0})</span>
                            <Button
                              type="button"
                              size="xs"
                              variant="outline"
                              onClick={() => updateProject(idx, { ...p, inline_links: [...(p.inline_links ?? []), { label: "", url: "https://" }] })}
                            >
                              <Plus className="w-3 h-3 mr-1" /> Add Link
                            </Button>
                          </div>
                          {(p.inline_links ?? []).map((lnk, lIdx) => (
                            <div key={lIdx} className="flex gap-2 items-center">
                              <Input
                                value={lnk.label}
                                onChange={(e) => {
                                  const inline_links = [...p.inline_links];
                                  inline_links[lIdx] = { ...lnk, label: e.target.value };
                                  updateProject(idx, { ...p, inline_links });
                                }}
                                placeholder="Label"
                                className="h-7 text-xs w-40"
                              />
                              <Input
                                value={lnk.url}
                                onChange={(e) => {
                                  const inline_links = [...p.inline_links];
                                  inline_links[lIdx] = { ...lnk, url: e.target.value };
                                  updateProject(idx, { ...p, inline_links });
                                }}
                                placeholder="https://"
                                className="h-7 text-xs font-mono flex-1"
                              />
                              <Button
                                type="button"
                                size="icon-xs"
                                variant="ghost"
                                className="text-destructive"
                                onClick={() => updateProject(idx, { ...p, inline_links: p.inline_links.filter((_, i) => i !== lIdx) })}
                              >
                                <Trash2 className="w-3 h-3" />
                              </Button>
                            </div>
                          ))}
                        </div>

                        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
                          <FormField label="Tech Labels">
                            <TagListEditor values={p.tech_labels ?? []} onChange={(v) => updateProject(idx, { ...p, tech_labels: v })} />
                          </FormField>
                          <FormField label="Skill IDs">
                            <TagListEditor values={p.skill_ids ?? []} onChange={(v) => updateProject(idx, { ...p, skill_ids: v })} />
                          </FormField>
                          <FormField label="Metric Refs">
                            <TagListEditor values={p.metric_refs ?? []} onChange={(v) => updateProject(idx, { ...p, metric_refs: v })} />
                          </FormField>
                          <FormField label="Track Tags">
                            <TagListEditor values={p.track_tags ?? []} onChange={(v) => updateProject(idx, { ...p, track_tags: v })} />
                          </FormField>
                        </div>

                        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                          <FormField label="Proof Name">
                            <Input value={p.proof_name ?? ""} onChange={(e) => updateProject(idx, { ...p, proof_name: e.target.value || null })} className="h-9 text-xs" />
                          </FormField>
                          <FormField label="Proof Tags">
                            <TagListEditor values={p.proof_tags ?? []} onChange={(v) => updateProject(idx, { ...p, proof_tags: v })} />
                          </FormField>
                          <FormField label="Last Verified / Source">
                            <div className="flex gap-1.5">
                              <Input type="date" value={p.last_verified} onChange={(e) => updateProject(idx, { ...p, last_verified: e.target.value })} className="h-9 text-xs font-mono" />
                              <Input value={p.source} onChange={(e) => updateProject(idx, { ...p, source: e.target.value })} className="h-9 text-xs" placeholder="Source" />
                            </div>
                          </FormField>
                        </div>
                        <FormField label="Proof Pitch">
                          <Textarea value={p.proof_pitch ?? ""} onChange={(e) => updateProject(idx, { ...p, proof_pitch: e.target.value || null })} className="text-xs min-h-[55px]" />
                        </FormField>

                        <div className="space-y-2 pt-2 border-t border-border/40">
                          <div className="flex items-center justify-between">
                            <span className="text-xs font-bold">Highlights ({p.highlights?.length ?? 0})</span>
                            <Button
                              type="button"
                              size="xs"
                              variant="outline"
                              onClick={() =>
                                updateProject(idx, {
                                  ...p,
                                  highlights: [...(p.highlights ?? []), { id: `h_${Date.now()}`, text: "", skill_ids: [], metric_refs: [] }],
                                })
                              }
                            >
                              <Plus className="w-3 h-3 mr-1" /> Add Highlight
                            </Button>
                          </div>
                          {(p.highlights ?? []).map((h, hIdx) => (
                            <div key={`${h.id}-${hIdx}`} className="rounded-lg border border-border/50 bg-card p-2.5 space-y-2">
                              <div className="flex items-center justify-between gap-2">
                                <Input
                                  value={h.id}
                                  onChange={(e) => {
                                    const highlights = [...p.highlights];
                                    highlights[hIdx] = { ...h, id: e.target.value };
                                    updateProject(idx, { ...p, highlights });
                                  }}
                                  className="h-7 text-[11px] font-mono w-48"
                                />
                                <Button
                                  type="button"
                                  size="icon-xs"
                                  variant="ghost"
                                  className="text-destructive"
                                  onClick={() => updateProject(idx, { ...p, highlights: p.highlights.filter((_, i) => i !== hIdx) })}
                                >
                                  <Trash2 className="w-3 h-3" />
                                </Button>
                              </div>
                              <Textarea
                                value={h.text}
                                onChange={(e) => {
                                  const highlights = [...p.highlights];
                                  highlights[hIdx] = { ...h, text: e.target.value };
                                  updateProject(idx, { ...p, highlights });
                                }}
                                className="text-xs min-h-[50px]"
                              />
                              <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                                <FormField label="Skill IDs">
                                  <TagListEditor
                                    values={h.skill_ids ?? []}
                                    onChange={(v) => {
                                      const highlights = [...p.highlights];
                                      highlights[hIdx] = { ...h, skill_ids: v };
                                      updateProject(idx, { ...p, highlights });
                                    }}
                                  />
                                </FormField>
                                <FormField label="Metric Refs">
                                  <TagListEditor
                                    values={h.metric_refs ?? []}
                                    onChange={(v) => {
                                      const highlights = [...p.highlights];
                                      highlights[hIdx] = { ...h, metric_refs: v };
                                      updateProject(idx, { ...p, highlights });
                                    }}
                                  />
                                </FormField>
                              </div>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </AccordionItem>
                );
              })}

              <ExtraFieldsAccordion
                data={data}
                knownKeys={["meta", "projects"]}
                onChange={(next) => onChange(next as ProjectsData)}
              />

              <MetaEditorAccordion meta={data.meta} onChange={(meta) => onChange({ ...data, meta })} />
            </AccordionGroup>
          </div>
        );
      }}
    />
  );
}

/* ---------------- ACHIEVEMENTS & METRICS ---------------- */
interface MetricEntry {
  value: number | string;
  display: string;
  anchor_tokens: string[];
  last_verified: string;
  source: string;
}

interface AchievementItem {
  id: string;
  kind: "certification" | "award" | "open_source" | "hackathon";
  title: string;
  issuer: string | null;
  year: string | null;
  participation_level: "certified" | "winner" | "finalist" | "selected" | "ranked" | "published" | "participant";
  text: string;
  metric_refs: string[];
  track_tags: string[];
  links: Array<{ label: string; url: string }>;
  highlight_priority: number;
  resume_include: boolean;
  email_include: boolean;
  status: "verified" | "unverified" | "draft" | "deprecated";
  last_verified: string;
  source: string;
}

interface AchievementsData extends Record<string, unknown> {
  meta: ProvenanceMeta;
  superseded_metrics?: string[];
  metrics: Record<string, MetricEntry>;
  signature_highlights: string[];
  items: AchievementItem[];
}

export function AchievementsEditor() {
  const [kindFilter, setKindFilter] = React.useState<string>("all");
  const [newMetricKey, setNewMetricKey] = React.useState("");

  return (
    <ProfileFileEditorShell<AchievementsData>
      filePath="core/achievements.json"
      renderForm={(data, onChange) => {
        const items = data.items ?? [];
        const filteredItems = items
          .map((item, idx) => ({ item, idx }))
          .filter(({ item }) => kindFilter === "all" || item.kind === kindFilter);

        return (
          <AccordionGroup>
            <AccordionItem
              id="items"
              icon={Award}
              title="Achievements & Certifications"
              description="Awards, certifications, open source contributions, and hackathons"
              badge={<Badge variant="secondary" className="text-[10px]">{items.length}</Badge>}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <ShadcnSelect
                  size="sm"
                  value={kindFilter}
                  onValueChange={setKindFilter}
                  options={[
                    { value: "all", label: "All kinds" },
                    { value: "certification", label: "Certification" },
                    { value: "award", label: "Award" },
                    { value: "open_source", label: "Open Source" },
                    { value: "hackathon", label: "Hackathon" },
                  ]}
                  className="min-w-[140px]"
                  ariaLabel="Filter by kind"
                />
                <Button
                  type="button"
                  size="xs"
                  variant="outline"
                  onClick={() => {
                    const today = new Date().toISOString().slice(0, 10);
                    onChange({
                      ...data,
                      items: [
                        {
                          id: `ach_${Date.now()}`,
                          kind: "award",
                          title: "New Achievement",
                          issuer: null,
                          year: today.slice(0, 4),
                          participation_level: "winner",
                          text: "",
                          metric_refs: [],
                          track_tags: [],
                          links: [],
                          highlight_priority: items.length + 1,
                          resume_include: true,
                          email_include: false,
                          status: "draft",
                          last_verified: today,
                          source: "manual",
                        },
                        ...items,
                      ],
                    });
                  }}
                >
                  <Plus className="w-3 h-3 mr-1" /> Add Item
                </Button>
              </div>

              <AccordionGroup>
                {filteredItems.map(({ item, idx }) => {
                  const updateItem = (next: AchievementItem) => {
                    const copy = [...items];
                    copy[idx] = next;
                    onChange({ ...data, items: copy });
                  };
                  return (
                    <AccordionItem
                      key={`${item.id}-${idx}`}
                      id={`${item.id}-${idx}`}
                      nested
                      title={item.title}
                      description={[item.issuer, item.year, item.participation_level].filter(Boolean).join(" · ")}
                      badge={<Badge variant="outline" className="text-[10px] uppercase">{item.kind}</Badge>}
                      actions={
                        <Button
                          type="button"
                          size="icon-xs"
                          variant="ghost"
                          className="text-destructive"
                          onClick={() => onChange({ ...data, items: items.filter((_, i) => i !== idx) })}
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </Button>
                      }
                    >
                      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-2.5">
                        <FormField label="ID">
                          <Input value={item.id} onChange={(e) => updateItem({ ...item, id: e.target.value })} className="h-8 text-xs font-mono" />
                        </FormField>
                        <FormField label="Title">
                          <Input value={item.title} onChange={(e) => updateItem({ ...item, title: e.target.value })} className="h-8 text-xs" />
                        </FormField>
                        <FormField label="Kind">
                          <ShadcnSelect
                            value={item.kind}
                            onValueChange={(v) => updateItem({ ...item, kind: v as AchievementItem["kind"] })}
                            options={["certification", "award", "open_source", "hackathon"]}
                            className="w-full"
                            ariaLabel="Kind"
                          />
                        </FormField>
                        <FormField label="Participation Level">
                          <ShadcnSelect
                            value={item.participation_level}
                            onValueChange={(v) => updateItem({ ...item, participation_level: v as AchievementItem["participation_level"] })}
                            options={["certified", "winner", "finalist", "selected", "ranked", "published", "participant"]}
                            className="w-full"
                            ariaLabel="Participation Level"
                          />
                        </FormField>
                        <FormField label="Issuer">
                          <Input value={item.issuer ?? ""} onChange={(e) => updateItem({ ...item, issuer: e.target.value || null })} className="h-8 text-xs" />
                        </FormField>
                        <FormField label="Year">
                          <Input value={item.year ?? ""} onChange={(e) => updateItem({ ...item, year: e.target.value || null })} className="h-8 text-xs font-mono" />
                        </FormField>
                        <FormField label="Priority">
                          <Input type="number" min={1} value={item.highlight_priority} onChange={(e) => updateItem({ ...item, highlight_priority: Number(e.target.value) })} className="h-8 text-xs font-mono" />
                        </FormField>
                        <FormField label="Status">
                          <ShadcnSelect
                            value={item.status}
                            onValueChange={(v) => updateItem({ ...item, status: v as AchievementItem["status"] })}
                            options={["verified", "unverified", "draft", "deprecated"]}
                            className="w-full"
                            ariaLabel="Status"
                          />
                        </FormField>
                      </div>

                      <FormField label="Description">
                        <Textarea value={item.text} onChange={(e) => updateItem({ ...item, text: e.target.value })} className="text-xs min-h-[60px]" />
                      </FormField>

                      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-2.5">
                        <FormField label="Metric Refs">
                          <TagListEditor values={item.metric_refs ?? []} onChange={(v) => updateItem({ ...item, metric_refs: v })} />
                        </FormField>
                        <FormField label="Track Tags">
                          <TagListEditor values={item.track_tags ?? []} onChange={(v) => updateItem({ ...item, track_tags: v })} />
                        </FormField>
                        <ToggleRow label="Include in Resume" checked={item.resume_include} onChange={(v) => updateItem({ ...item, resume_include: Boolean(v) })} />
                        <ToggleRow label="Include in Email" checked={item.email_include} onChange={(v) => updateItem({ ...item, email_include: Boolean(v) })} />
                      </div>

                      <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                        <FormField label="Last Verified">
                          <Input type="date" value={item.last_verified} onChange={(e) => updateItem({ ...item, last_verified: e.target.value })} className="h-8 text-xs font-mono" />
                        </FormField>
                        <FormField label="Source">
                          <Input value={item.source} onChange={(e) => updateItem({ ...item, source: e.target.value })} className="h-8 text-xs" />
                        </FormField>
                      </div>

                      <div className="space-y-1.5">
                        <div className="flex items-center justify-between">
                          <span className="text-[11px] font-semibold">Links ({item.links?.length ?? 0})</span>
                          <Button
                            type="button"
                            size="xs"
                            variant="outline"
                            onClick={() => updateItem({ ...item, links: [...(item.links ?? []), { label: "", url: "https://" }] })}
                          >
                            <Plus className="w-3 h-3 mr-1" /> Add Link
                          </Button>
                        </div>
                        {(item.links ?? []).map((l, lIdx) => (
                          <div key={lIdx} className="flex gap-2">
                            <Input
                              value={l.label}
                              onChange={(e) => {
                                const links = [...item.links];
                                links[lIdx] = { ...l, label: e.target.value };
                                updateItem({ ...item, links });
                              }}
                              placeholder="Label"
                              className="h-7 text-xs w-36"
                            />
                            <Input
                              value={l.url}
                              onChange={(e) => {
                                const links = [...item.links];
                                links[lIdx] = { ...l, url: e.target.value };
                                updateItem({ ...item, links });
                              }}
                              placeholder="https://"
                              className="h-7 text-xs font-mono flex-1"
                            />
                            <Button
                              type="button"
                              size="icon-xs"
                              variant="ghost"
                              className="text-destructive"
                              onClick={() => updateItem({ ...item, links: item.links.filter((_, i) => i !== lIdx) })}
                            >
                              <Trash2 className="w-3 h-3" />
                            </Button>
                          </div>
                        ))}
                      </div>
                    </AccordionItem>
                  );
                })}
              </AccordionGroup>
            </AccordionItem>

            <AccordionItem
              id="metrics"
              icon={BarChart3}
              title="Canonical Metrics Registry"
              description="Verified numbers referenced across experience, projects, achievements, and resumes"
              badge={<Badge variant="secondary" className="text-[10px]">{Object.keys(data.metrics ?? {}).length}</Badge>}
            >
              <div className="flex justify-end gap-1.5">
                <Input
                  value={newMetricKey}
                  onChange={(e) => setNewMetricKey(e.target.value)}
                  placeholder="metric_key"
                  className="h-8 text-xs w-44 font-mono"
                />
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  className="h-8 text-xs"
                  onClick={() => {
                    const k = newMetricKey.trim();
                    if (!k || k in (data.metrics ?? {})) return;
                    const today = new Date().toISOString().slice(0, 10);
                    onChange({
                      ...data,
                      metrics: {
                        ...data.metrics,
                        [k]: { value: "", display: "", anchor_tokens: [], last_verified: today, source: "manual" },
                      },
                    });
                    setNewMetricKey("");
                  }}
                >
                  <Plus className="w-3.5 h-3.5 mr-1" /> Add Metric
                </Button>
              </div>
              <div className="space-y-2.5">
                {Object.entries(data.metrics ?? {}).map(([k, m]) => (
                  <div key={k} className="rounded-xl border border-border/60 bg-background/60 p-3 space-y-2">
                    <div className="flex items-center justify-between gap-2">
                      <code className="text-xs font-mono font-bold text-indigo-600 dark:text-indigo-400">{k}</code>
                      <Button
                        type="button"
                        size="icon-xs"
                        variant="ghost"
                        className="text-destructive"
                        onClick={() => {
                          const next = { ...data.metrics };
                          delete next[k];
                          onChange({ ...data, metrics: next });
                        }}
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </Button>
                    </div>
                    <div className="grid grid-cols-1 md:grid-cols-4 gap-2">
                      <FormField label="Value">
                        <Input
                          value={String(m.value ?? "")}
                          onChange={(e) => {
                            const raw = e.target.value;
                            const num = Number(raw);
                            const val = raw !== "" && !Number.isNaN(num) && /^-?\d+(\.\d+)?$/.test(raw) ? num : raw;
                            onChange({ ...data, metrics: { ...data.metrics, [k]: { ...m, value: val } } });
                          }}
                          className="h-8 text-xs font-mono"
                        />
                      </FormField>
                      <FormField label="Display">
                        <Input
                          value={m.display}
                          onChange={(e) => onChange({ ...data, metrics: { ...data.metrics, [k]: { ...m, display: e.target.value } } })}
                          className="h-8 text-xs"
                        />
                      </FormField>
                      <FormField label="Last Verified">
                        <Input
                          type="date"
                          value={m.last_verified}
                          onChange={(e) => onChange({ ...data, metrics: { ...data.metrics, [k]: { ...m, last_verified: e.target.value } } })}
                          className="h-8 text-xs font-mono"
                        />
                      </FormField>
                      <FormField label="Source">
                        <Input
                          value={m.source}
                          onChange={(e) => onChange({ ...data, metrics: { ...data.metrics, [k]: { ...m, source: e.target.value } } })}
                          className="h-8 text-xs"
                        />
                      </FormField>
                    </div>
                    <FormField label="Anchor Tokens">
                      <TagListEditor
                        values={m.anchor_tokens ?? []}
                        onChange={(v) => onChange({ ...data, metrics: { ...data.metrics, [k]: { ...m, anchor_tokens: v } } })}
                      />
                    </FormField>
                  </div>
                ))}
              </div>
            </AccordionItem>

            <AccordionItem
              id="highlights"
              icon={Sparkles}
              title="Signature Highlights & Superseded Metrics"
              description={`${data.signature_highlights?.length ?? 0} highlights · ${data.superseded_metrics?.length ?? 0} superseded`}
            >
              <FormField label={`Signature Highlights (${data.signature_highlights?.length ?? 0})`}>
                <LongTextListEditor
                  values={data.signature_highlights ?? []}
                  onChange={(v) => onChange({ ...data, signature_highlights: v })}
                  placeholder="Enter signature highlight..."
                  addLabel="Add Highlight"
                />
              </FormField>
              <FormField label={`Superseded Metrics (${data.superseded_metrics?.length ?? 0})`} hint="Stale values flagged by validator">
                <LongTextListEditor
                  values={data.superseded_metrics ?? []}
                  onChange={(v) => onChange({ ...data, superseded_metrics: v })}
                  placeholder="e.g. old metric text"
                  addLabel="Add Superseded Metric"
                />
              </FormField>
            </AccordionItem>

            <ExtraFieldsAccordion
              data={data}
              knownKeys={["meta", "superseded_metrics", "metrics", "signature_highlights", "items"]}
              onChange={(next) => onChange(next as AchievementsData)}
            />

            <MetaEditorAccordion meta={data.meta} onChange={(meta) => onChange({ ...data, meta })} />
          </AccordionGroup>
        );
      }}
    />
  );
}
