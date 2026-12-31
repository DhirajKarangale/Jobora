import * as React from "react";
import { ChevronLeft, ChevronRight, Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import {
  ExtraFieldsCard,
  FormField,
  MetaEditor,
  SectionCard,
  ShadcnSelect,
  StringMapOfListsEditor,
  TagListEditor,
  ToggleRow,
  type ProvenanceMeta,
} from "./FieldPrimitives";
import { ProfileFileEditorShell } from "./ProfileFileEditorShell";

interface SkillCategory {
  id: string;
  title: string;
  lines: string[];
}

interface OwnedSkill {
  id: string;
  canonical: string;
  category: string;
  aliases: string[];
  evidence_level: "production" | "project" | "listed_only";
  evidence_refs: string[];
  track_tags: string[];
  is_generic_supporting: boolean;
  rating_1_to_5: number | null;
  rating_1_to_10: number | null;
}

interface TechFamily {
  keywords: string[];
  unrelated_label: string;
}

interface JdSkillCatalogEntry {
  label: string;
  token: string;
}

interface SkillsData extends Record<string, unknown> {
  meta: ProvenanceMeta;
  categories: SkillCategory[];
  owned_skills: OwnedSkill[];
  known_non_owned_skills: string[];
  skill_aliases: Record<string, string[]>;
  strict_synonyms: Record<string, string[]>;
  adjacent_tech_groups: string[][];
  umbrella_evidence_map: Record<string, string[]>;
  semantic_concept_clusters: Record<string, string[]>;
  industry_domain_terms: Record<string, string[]>;
  tech_families: Record<string, TechFamily>;
  generic_supporting_skills: string[];
  jd_skill_catalog: JdSkillCatalogEntry[];
}

const DEFAULT_PAGE_SIZE = 25;

export function SkillsEditor() {
  const [subTab, setSubTab] = React.useState<
    "owned" | "categories" | "non_owned" | "aliases" | "groups" | "catalog"
  >("owned");
  const [search, setSearch] = React.useState("");
  const [evFilter, setEvFilter] = React.useState("all");
  const [catFilter, setCatFilter] = React.useState("all");
  const [page, setPage] = React.useState(0);
  const [pageSize, setPageSize] = React.useState<string>(String(DEFAULT_PAGE_SIZE));
  const [editingIdx, setEditingIdx] = React.useState<number | null>(null);
  const [newFamilyKey, setNewFamilyKey] = React.useState("");

  return (
    <ProfileFileEditorShell<SkillsData>
      filePath="core/skills.json"
      renderForm={(data, onChange) => {
        const owned = data.owned_skills ?? [];
        const categories = data.categories ?? [];
        const filteredOwned = owned
          .map((sk, idx) => ({ sk, idx }))
          .filter(({ sk }) => {
            if (evFilter !== "all" && sk.evidence_level !== evFilter) return false;
            if (catFilter !== "all" && sk.category !== catFilter) return false;
            if (!search.trim()) return true;
            const q = search.toLowerCase();
            return (
              sk.canonical.toLowerCase().includes(q) ||
              sk.id.toLowerCase().includes(q) ||
              sk.aliases.some((a) => a.toLowerCase().includes(q)) ||
              sk.track_tags.some((t) => t.toLowerCase().includes(q))
            );
          });

        const numericPageSize = pageSize === "all" ? Math.max(1, filteredOwned.length) : Number(pageSize);
        const totalPages = pageSize === "all" ? 1 : Math.max(1, Math.ceil(filteredOwned.length / numericPageSize));
        const safePage = Math.min(page, totalPages - 1);
        const pageSlice =
          pageSize === "all"
            ? filteredOwned
            : filteredOwned.slice(safePage * numericPageSize, (safePage + 1) * numericPageSize);

        const catalog = data.jd_skill_catalog ?? [];
        const filteredCatalog = catalog
          .map((c, idx) => ({ c, idx }))
          .filter(({ c }) => {
            if (!search.trim()) return true;
            const q = search.toLowerCase();
            return c.label.toLowerCase().includes(q) || c.token.toLowerCase().includes(q);
          });

        return (
          <>
            <div className="flex flex-wrap gap-1.5">
              {(
                [
                  ["owned", `Owned Skills (${owned.length})`],
                  ["categories", `Categories (${categories.length})`],
                  ["non_owned", `Non-Owned & Generic (${data.known_non_owned_skills?.length ?? 0})`],
                  ["aliases", `Aliases & Synonyms`],
                  ["groups", `Clusters, Domains & Families`],
                  ["catalog", `JD Skill Catalog (${catalog.length})`],
                ] as const
              ).map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => {
                    setSubTab(id);
                    setSearch("");
                    setPage(0);
                  }}
                  className={cn(
                    "px-3 py-1.5 rounded-lg text-xs font-semibold border transition-colors cursor-pointer",
                    subTab === id
                      ? "bg-indigo-500/10 text-indigo-600 dark:text-indigo-400 border-indigo-500/30"
                      : "bg-card text-muted-foreground border-border/60 hover:text-foreground"
                  )}
                >
                  {label}
                </button>
              ))}
            </div>

            {subTab === "owned" && (
              <SectionCard
                title={`Owned Skills Taxonomy (${filteredOwned.length} / ${owned.length})`}
                description="Paginated editor for fast navigation across all owned skills."
                actions={
                  <Button
                    type="button"
                    size="xs"
                    variant="outline"
                    onClick={() => {
                      const nextSkill: OwnedSkill = {
                        id: `skill_${Date.now()}`,
                        canonical: "New Skill",
                        category: categories[0]?.id ?? "general",
                        aliases: [],
                        evidence_level: "project",
                        evidence_refs: [],
                        track_tags: [],
                        is_generic_supporting: false,
                        rating_1_to_5: null,
                        rating_1_to_10: null,
                      };
                      onChange({ ...data, owned_skills: [nextSkill, ...owned] });
                      setEditingIdx(0);
                      setPage(0);
                    }}
                  >
                    <Plus className="w-3 h-3 mr-1" /> Add Skill
                  </Button>
                }
              >
                <div className="flex flex-wrap gap-2">
                  <Input
                    value={search}
                    onChange={(e) => {
                      setSearch(e.target.value);
                      setPage(0);
                    }}
                    placeholder="Search skill name, ID, alias, or track..."
                    className="h-8 text-xs flex-1 min-w-[200px]"
                  />
                  <ShadcnSelect
                    value={evFilter}
                    onValueChange={(v) => {
                      setEvFilter(v);
                      setPage(0);
                    }}
                    options={[
                      { value: "all", label: "All evidence levels" },
                      { value: "production", label: "production" },
                      { value: "project", label: "project" },
                      { value: "listed_only", label: "listed_only" },
                    ]}
                    className="min-w-[148px]"
                    ariaLabel="Filter by evidence level"
                  />
                  <ShadcnSelect
                    value={catFilter}
                    onValueChange={(v) => {
                      setCatFilter(v);
                      setPage(0);
                    }}
                    options={[
                      { value: "all", label: "All categories" },
                      ...categories.map((c) => ({ value: c.id, label: c.title })),
                    ]}
                    className="min-w-[148px]"
                    ariaLabel="Filter by category"
                  />
                  <ShadcnSelect
                    value={pageSize}
                    onValueChange={(v) => {
                      setPageSize(v);
                      setPage(0);
                    }}
                    options={[
                      { value: "25", label: "25 / page" },
                      { value: "50", label: "50 / page" },
                      { value: "100", label: "100 / page" },
                      { value: "all", label: `Show All (${filteredOwned.length})` },
                    ]}
                    className="min-w-[125px]"
                    ariaLabel="Skills per page"
                  />
                </div>

                <div className="space-y-1.5">
                  {pageSlice.map(({ sk, idx }) => {
                    const isEditing = editingIdx === idx;
                    const updateSkill = (next: OwnedSkill) => {
                      const copy = [...owned];
                      copy[idx] = next;
                      onChange({ ...data, owned_skills: copy });
                    };
                    return (
                      <div key={`${sk.id}-${idx}`} className="rounded-lg border border-border/60 bg-background/60 overflow-hidden">
                        <div className="px-3 py-2 flex flex-wrap items-center justify-between gap-2">
                          <button
                            type="button"
                            onClick={() => setEditingIdx(isEditing ? null : idx)}
                            className="flex flex-col items-start gap-1 min-w-0 text-left flex-1 cursor-pointer"
                          >
                            <div className="flex items-center gap-2 flex-wrap">
                              <span className="text-xs font-bold text-foreground break-words">{sk.canonical}</span>
                              <code className="text-[10px] font-mono text-muted-foreground">{sk.id}</code>
                              <Badge variant="outline" className="text-[10px]">{sk.evidence_level}</Badge>
                              <Badge variant="secondary" className="text-[10px]">{sk.category}</Badge>
                              {sk.is_generic_supporting && (
                                <Badge variant="outline" className="text-[10px] text-amber-600">generic</Badge>
                              )}
                              {sk.rating_1_to_5 !== null && (
                                <Badge variant="outline" className="text-[10px] font-mono">★ {sk.rating_1_to_5}/5</Badge>
                              )}
                              {sk.rating_1_to_10 !== null && (
                                <Badge variant="outline" className="text-[10px] font-mono">{sk.rating_1_to_10}/10</Badge>
                              )}
                              {(sk.track_tags ?? []).map((t) => (
                                <Badge key={t} className="text-[9px] px-1.5 py-0 bg-indigo-500/10 text-indigo-700 dark:text-indigo-300 border-indigo-500/30">{t}</Badge>
                              ))}
                            </div>
                            {!isEditing && ((sk.aliases?.length ?? 0) > 0 || (sk.evidence_refs?.length ?? 0) > 0) && (
                              <div className="text-[10px] text-muted-foreground flex flex-wrap gap-x-3 gap-y-0.5 break-words">
                                {sk.aliases?.length > 0 && (
                                  <span><strong>Aliases:</strong> {sk.aliases.join(", ")}</span>
                                )}
                                {sk.evidence_refs?.length > 0 && (
                                  <span><strong>Refs:</strong> {sk.evidence_refs.join(", ")}</span>
                                )}
                              </div>
                            )}
                          </button>
                          <div className="flex items-center gap-1.5 shrink-0">
                            <span className="text-[10px] text-muted-foreground">{sk.aliases.length} aliases</span>
                            <Button
                              type="button"
                              size="xs"
                              variant="ghost"
                              onClick={() => setEditingIdx(isEditing ? null : idx)}
                            >
                              {isEditing ? "Close" : "Edit"}
                            </Button>
                            <Button
                              type="button"
                              size="icon-xs"
                              variant="ghost"
                              className="text-destructive"
                              onClick={() => {
                                onChange({ ...data, owned_skills: owned.filter((_, i) => i !== idx) });
                                if (editingIdx === idx) setEditingIdx(null);
                              }}
                            >
                              <Trash2 className="w-3 h-3" />
                            </Button>
                          </div>
                        </div>

                        {isEditing && (
                          <div className="p-3 border-t border-border/40 bg-card space-y-3">
                            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-2.5">
                              <FormField label="Skill ID">
                                <Input value={sk.id} onChange={(e) => updateSkill({ ...sk, id: e.target.value })} className="h-8 text-xs font-mono" />
                              </FormField>
                              <FormField label="Canonical Name">
                                <Input value={sk.canonical} onChange={(e) => updateSkill({ ...sk, canonical: e.target.value })} className="h-8 text-xs" />
                              </FormField>
                              <FormField label="Category">
                                <Input
                                  list="skills-categories-datalist"
                                  value={sk.category}
                                  onChange={(e) => updateSkill({ ...sk, category: e.target.value })}
                                  className="h-8 text-xs font-mono"
                                />
                                <datalist id="skills-categories-datalist">
                                  {categories.map((c) => (
                                    <option key={c.id} value={c.id}>{c.title}</option>
                                  ))}
                                </datalist>
                              </FormField>
                              <FormField label="Evidence Level">
                                <ShadcnSelect
                                  value={sk.evidence_level}
                                  onValueChange={(v) =>
                                    updateSkill({ ...sk, evidence_level: v as OwnedSkill["evidence_level"] })
                                  }
                                  options={["production", "project", "listed_only"]}
                                  className="w-full"
                                  ariaLabel="Evidence Level"
                                />
                              </FormField>
                              <FormField label="Rating (1-5)">
                                <Input
                                  type="number"
                                  min={1}
                                  max={5}
                                  value={sk.rating_1_to_5 ?? ""}
                                  onChange={(e) =>
                                    updateSkill({
                                      ...sk,
                                      rating_1_to_5: e.target.value === "" ? null : Number(e.target.value),
                                    })
                                  }
                                  className="h-8 text-xs font-mono"
                                />
                              </FormField>
                              <FormField label="Rating (1-10)">
                                <Input
                                  type="number"
                                  min={1}
                                  max={10}
                                  value={sk.rating_1_to_10 ?? ""}
                                  onChange={(e) =>
                                    updateSkill({
                                      ...sk,
                                      rating_1_to_10: e.target.value === "" ? null : Number(e.target.value),
                                    })
                                  }
                                  className="h-8 text-xs font-mono"
                                />
                              </FormField>
                              <ToggleRow
                                label="Generic Supporting"
                                checked={sk.is_generic_supporting}
                                onChange={(v) => updateSkill({ ...sk, is_generic_supporting: Boolean(v) })}
                                className="lg:col-span-2"
                              />
                            </div>
                            <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
                              <FormField label="Aliases">
                                <TagListEditor values={sk.aliases ?? []} onChange={(v) => updateSkill({ ...sk, aliases: v })} />
                              </FormField>
                              <FormField label="Evidence Refs">
                                <TagListEditor values={sk.evidence_refs ?? []} onChange={(v) => updateSkill({ ...sk, evidence_refs: v })} />
                              </FormField>
                              <FormField label="Track Tags">
                                <TagListEditor values={sk.track_tags ?? []} onChange={(v) => updateSkill({ ...sk, track_tags: v })} />
                              </FormField>
                            </div>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>

                <div className="flex items-center justify-between pt-2 text-xs text-muted-foreground">
                  <span>
                    Page {safePage + 1} of {totalPages} ({filteredOwned.length} matching)
                  </span>
                  <div className="flex gap-1.5">
                    <Button
                      type="button"
                      size="xs"
                      variant="outline"
                      disabled={safePage === 0}
                      onClick={() => setPage((p) => Math.max(0, p - 1))}
                    >
                      <ChevronLeft className="w-3.5 h-3.5" /> Prev
                    </Button>
                    <Button
                      type="button"
                      size="xs"
                      variant="outline"
                      disabled={safePage + 1 >= totalPages}
                      onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}
                    >
                      Next <ChevronRight className="w-3.5 h-3.5" />
                    </Button>
                  </div>
                </div>
              </SectionCard>
            )}

            {subTab === "categories" && (
              <SectionCard
                title={`Skill Categories (${categories.length})`}
                actions={
                  <Button
                    type="button"
                    size="xs"
                    variant="outline"
                    onClick={() =>
                      onChange({
                        ...data,
                        categories: [...categories, { id: `cat_${Date.now()}`, title: "New Category", lines: [] }],
                      })
                    }
                  >
                    <Plus className="w-3 h-3 mr-1" /> Add Category
                  </Button>
                }
              >
                <div className="space-y-3">
                  {categories.map((cat, idx) => (
                    <div key={`${cat.id}-${idx}`} className="rounded-lg border border-border/60 bg-background/60 p-3 space-y-2.5">
                      <div className="grid grid-cols-1 md:grid-cols-3 gap-2 items-end">
                        <FormField label="Category ID">
                          <Input
                            value={cat.id}
                            onChange={(e) => {
                              const next = [...categories];
                              next[idx] = { ...cat, id: e.target.value };
                              onChange({ ...data, categories: next });
                            }}
                            className="h-8 text-xs font-mono"
                          />
                        </FormField>
                        <FormField label="Title">
                          <Input
                            value={cat.title}
                            onChange={(e) => {
                              const next = [...categories];
                              next[idx] = { ...cat, title: e.target.value };
                              onChange({ ...data, categories: next });
                            }}
                            className="h-8 text-xs"
                          />
                        </FormField>
                        <div className="flex justify-end">
                          <Button
                            type="button"
                            size="xs"
                            variant="ghost"
                            className="text-destructive"
                            onClick={() => onChange({ ...data, categories: categories.filter((_, i) => i !== idx) })}
                          >
                            <Trash2 className="w-3.5 h-3.5 mr-1" /> Remove
                          </Button>
                        </div>
                      </div>
                      <FormField label="Lines">
                        <TagListEditor
                          values={cat.lines ?? []}
                          onChange={(v) => {
                            const next = [...categories];
                            next[idx] = { ...cat, lines: v };
                            onChange({ ...data, categories: next });
                          }}
                        />
                      </FormField>
                    </div>
                  ))}
                </div>
              </SectionCard>
            )}

            {subTab === "non_owned" && (
              <>
                <SectionCard
                  title={`Known Non-Owned Skills (${data.known_non_owned_skills?.length ?? 0})`}
                  description="Skills explicitly NOT owned. Validator blocks conflicts with owned_skills."
                >
                  <TagListEditor
                    values={data.known_non_owned_skills ?? []}
                    onChange={(v) => onChange({ ...data, known_non_owned_skills: v })}
                    placeholder="Add non-owned skill (comma-separated supported)"
                  />
                </SectionCard>
                <SectionCard
                  title={`Generic Supporting Skills (${data.generic_supporting_skills?.length ?? 0})`}
                  description="Supporting skills treated as lower-signal during matching."
                >
                  <TagListEditor
                    values={data.generic_supporting_skills ?? []}
                    onChange={(v) => onChange({ ...data, generic_supporting_skills: v })}
                  />
                </SectionCard>
              </>
            )}

            {subTab === "aliases" && (
              <>
                <SectionCard title={`Skill Aliases (${Object.keys(data.skill_aliases ?? {}).length})`}>
                  <StringMapOfListsEditor
                    searchable
                    keyLabel="Canonical Skill"
                    map={data.skill_aliases ?? {}}
                    onChange={(next) => onChange({ ...data, skill_aliases: next })}
                  />
                </SectionCard>
                <SectionCard title={`Strict Synonyms (${Object.keys(data.strict_synonyms ?? {}).length})`}>
                  <StringMapOfListsEditor
                    searchable
                    keyLabel="Term"
                    map={data.strict_synonyms ?? {}}
                    onChange={(next) => onChange({ ...data, strict_synonyms: next })}
                  />
                </SectionCard>
              </>
            )}

            {subTab === "groups" && (
              <>
                <SectionCard
                  title={`Adjacent Tech Groups (${data.adjacent_tech_groups?.length ?? 0})`}
                  actions={
                    <Button
                      type="button"
                      size="xs"
                      variant="outline"
                      onClick={() => onChange({ ...data, adjacent_tech_groups: [[], ...(data.adjacent_tech_groups ?? [])] })}
                    >
                      <Plus className="w-3 h-3 mr-1" /> Add Group
                    </Button>
                  }
                >
                  <div className="space-y-2">
                    {(data.adjacent_tech_groups ?? []).map((grp, idx) => (
                      <div key={idx} className="rounded-lg border border-border/60 bg-background/60 p-2.5 flex items-start gap-2">
                        <div className="flex-1">
                          <TagListEditor
                            values={grp}
                            onChange={(v) => {
                              const copy = [...data.adjacent_tech_groups];
                              copy[idx] = v;
                              onChange({ ...data, adjacent_tech_groups: copy });
                            }}
                          />
                        </div>
                        <Button
                          type="button"
                          size="icon-xs"
                          variant="ghost"
                          className="text-destructive shrink-0"
                          onClick={() =>
                            onChange({
                              ...data,
                              adjacent_tech_groups: data.adjacent_tech_groups.filter((_, i) => i !== idx),
                            })
                          }
                        >
                          <Trash2 className="w-3 h-3" />
                        </Button>
                      </div>
                    ))}
                  </div>
                </SectionCard>

                <SectionCard title={`Umbrella Evidence Map (${Object.keys(data.umbrella_evidence_map ?? {}).length})`}>
                  <StringMapOfListsEditor
                    searchable
                    keyLabel="Umbrella Term"
                    map={data.umbrella_evidence_map ?? {}}
                    onChange={(next) => onChange({ ...data, umbrella_evidence_map: next })}
                  />
                </SectionCard>

                <SectionCard title={`Semantic Concept Clusters (${Object.keys(data.semantic_concept_clusters ?? {}).length})`}>
                  <StringMapOfListsEditor
                    searchable
                    keyLabel="Cluster"
                    map={data.semantic_concept_clusters ?? {}}
                    onChange={(next) => onChange({ ...data, semantic_concept_clusters: next })}
                  />
                </SectionCard>

                <SectionCard title={`Industry Domain Terms (${Object.keys(data.industry_domain_terms ?? {}).length})`}>
                  <StringMapOfListsEditor
                    searchable
                    keyLabel="Domain"
                    map={data.industry_domain_terms ?? {}}
                    onChange={(next) => onChange({ ...data, industry_domain_terms: next })}
                  />
                </SectionCard>

                <SectionCard
                  title={`Tech Families (${Object.keys(data.tech_families ?? {}).length})`}
                  actions={
                    <div className="flex gap-1.5">
                      <Input
                        value={newFamilyKey}
                        onChange={(e) => setNewFamilyKey(e.target.value)}
                        placeholder="family_key"
                        className="h-7 text-xs w-36 font-mono"
                      />
                      <Button
                        type="button"
                        size="xs"
                        variant="outline"
                        onClick={() => {
                          const k = newFamilyKey.trim();
                          if (!k || k in (data.tech_families ?? {})) return;
                          onChange({
                            ...data,
                            tech_families: { ...data.tech_families, [k]: { keywords: [], unrelated_label: k } },
                          });
                          setNewFamilyKey("");
                        }}
                      >
                        <Plus className="w-3 h-3 mr-1" /> Add
                      </Button>
                    </div>
                  }
                >
                  <div className="space-y-2.5">
                    {Object.entries(data.tech_families ?? {}).map(([fk, fam]) => (
                      <div key={fk} className="rounded-lg border border-border/60 bg-background/60 p-3 space-y-2">
                        <div className="flex items-center justify-between gap-2">
                          <code className="text-xs font-mono font-bold">{fk}</code>
                          <Button
                            type="button"
                            size="icon-xs"
                            variant="ghost"
                            className="text-destructive"
                            onClick={() => {
                              const next = { ...data.tech_families };
                              delete next[fk];
                              onChange({ ...data, tech_families: next });
                            }}
                          >
                            <Trash2 className="w-3 h-3" />
                          </Button>
                        </div>
                        <FormField label="Unrelated Label">
                          <Input
                            value={fam.unrelated_label}
                            onChange={(e) =>
                              onChange({
                                ...data,
                                tech_families: {
                                  ...data.tech_families,
                                  [fk]: { ...fam, unrelated_label: e.target.value },
                                },
                              })
                            }
                            className="h-8 text-xs"
                          />
                        </FormField>
                        <FormField label="Keywords">
                          <TagListEditor
                            values={fam.keywords ?? []}
                            onChange={(v) =>
                              onChange({
                                ...data,
                                tech_families: { ...data.tech_families, [fk]: { ...fam, keywords: v } },
                              })
                            }
                          />
                        </FormField>
                      </div>
                    ))}
                  </div>
                </SectionCard>
              </>
            )}

            {subTab === "catalog" && (
              <SectionCard
                title={`JD Skill Catalog (${filteredCatalog.length} / ${catalog.length})`}
                actions={
                  <>
                    <Input
                      value={search}
                      onChange={(e) => setSearch(e.target.value)}
                      placeholder="Filter catalog..."
                      className="h-7 text-xs w-44"
                    />
                    <Button
                      type="button"
                      size="xs"
                      variant="outline"
                      onClick={() =>
                        onChange({ ...data, jd_skill_catalog: [{ label: "", token: "" }, ...catalog] })
                      }
                    >
                      <Plus className="w-3 h-3 mr-1" /> Add Entry
                    </Button>
                  </>
                }
              >
                <div className="space-y-1.5">
                  {filteredCatalog.map(({ c, idx }) => (
                    <div key={idx} className="flex items-center gap-2">
                      <Input
                        value={c.label}
                        placeholder="Label"
                        onChange={(e) => {
                          const next = [...catalog];
                          next[idx] = { ...c, label: e.target.value };
                          onChange({ ...data, jd_skill_catalog: next });
                        }}
                        className="h-7 text-xs flex-1"
                      />
                      <Input
                        value={c.token}
                        placeholder="token"
                        onChange={(e) => {
                          const next = [...catalog];
                          next[idx] = { ...c, token: e.target.value };
                          onChange({ ...data, jd_skill_catalog: next });
                        }}
                        className="h-7 text-xs font-mono flex-1"
                      />
                      <Button
                        type="button"
                        size="icon-xs"
                        variant="ghost"
                        className="text-destructive"
                        onClick={() => onChange({ ...data, jd_skill_catalog: catalog.filter((_, i) => i !== idx) })}
                      >
                        <Trash2 className="w-3 h-3" />
                      </Button>
                    </div>
                  ))}
                </div>
              </SectionCard>
            )}

            <ExtraFieldsCard
              data={data}
              knownKeys={[
                "meta",
                "categories",
                "owned_skills",
                "known_non_owned_skills",
                "skill_aliases",
                "strict_synonyms",
                "adjacent_tech_groups",
                "umbrella_evidence_map",
                "semantic_concept_clusters",
                "industry_domain_terms",
                "tech_families",
                "generic_supporting_skills",
                "jd_skill_catalog",
              ]}
              onChange={(next) => onChange(next as SkillsData)}
            />

            <MetaEditor meta={data.meta} onChange={(meta) => onChange({ ...data, meta })} />
          </>
        );
      }}
    />
  );
}
