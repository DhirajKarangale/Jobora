import * as React from "react";
import { Eye, EyeOff, Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import {
  FormField,
  MetaEditor,
  SectionCard,
  TagListEditor,
  ToggleRow,
  type ProvenanceMeta,
} from "./FieldPrimitives";
import { ProfileFileEditorShell } from "./ProfileFileEditorShell";

/* ---------------- IDENTITY ---------------- */
interface IdentityLink {
  url: string;
  display: string;
  label: string;
  include_in_resume_header: boolean;
  include_in_email_signature: boolean;
}

interface IdentityData extends Record<string, unknown> {
  meta: ProvenanceMeta;
  display_name: string;
  preferred_first_name: string;
  initials: string;
  email: string;
  secondary_email: string | null;
  phone: {
    country_code: string;
    national: string;
    e164: string;
    display_hyphenated: string;
    display_spaced: string;
  };
  links: Record<string, IdentityLink>;
  current_location: {
    city: string;
    state: string;
    country: string;
    display: string;
    region_display: string;
  };
  resume_download_filename: string;
  summary: {
    master: string;
    short_neutral: string;
  };
}

export function IdentityEditor() {
  const [newLinkKey, setNewLinkKey] = React.useState("");

  return (
    <ProfileFileEditorShell<IdentityData>
      filePath="core/identity.json"
      renderForm={(data, onChange) => (
        <>
          <SectionCard title="Basic Identity" description="Public identity used in headers, emails, resumes, and UI.">
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
              <FormField label="Display Name" required>
                <Input
                  value={data.display_name ?? ""}
                  onChange={(e) => onChange({ ...data, display_name: e.target.value })}
                  className="h-8 text-xs"
                />
              </FormField>
              <FormField label="Preferred First Name" required>
                <Input
                  value={data.preferred_first_name ?? ""}
                  onChange={(e) => onChange({ ...data, preferred_first_name: e.target.value })}
                  className="h-8 text-xs"
                />
              </FormField>
              <FormField label="Initials (1-4 chars)" required>
                <Input
                  maxLength={4}
                  value={data.initials ?? ""}
                  onChange={(e) => onChange({ ...data, initials: e.target.value })}
                  className="h-8 text-xs"
                />
              </FormField>
              <FormField label="Resume Download Filename" hint="Must end with .pdf" required>
                <Input
                  value={data.resume_download_filename ?? ""}
                  onChange={(e) => onChange({ ...data, resume_download_filename: e.target.value })}
                  className="h-8 text-xs font-mono"
                />
              </FormField>
              <FormField label="Primary Email" required className="md:col-span-2">
                <Input
                  type="email"
                  value={data.email ?? ""}
                  onChange={(e) => onChange({ ...data, email: e.target.value })}
                  className="h-8 text-xs"
                />
              </FormField>
              <FormField label="Secondary Email" hint="Optional" className="md:col-span-2">
                <Input
                  type="email"
                  value={data.secondary_email ?? ""}
                  onChange={(e) => onChange({ ...data, secondary_email: e.target.value.trim() || null })}
                  className="h-8 text-xs"
                  placeholder="Optional secondary email"
                />
              </FormField>
            </div>
          </SectionCard>

          <SectionCard title="Phone Formats" description="Keep display_hyphenated matched to country_code-national.">
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-3">
              <FormField label="Country Code" required>
                <Input
                  value={data.phone?.country_code ?? ""}
                  onChange={(e) => onChange({ ...data, phone: { ...data.phone, country_code: e.target.value } })}
                  className="h-8 text-xs font-mono"
                />
              </FormField>
              <FormField label="National Number" required>
                <Input
                  value={data.phone?.national ?? ""}
                  onChange={(e) => onChange({ ...data, phone: { ...data.phone, national: e.target.value } })}
                  className="h-8 text-xs font-mono"
                />
              </FormField>
              <FormField label="E.164" required>
                <Input
                  value={data.phone?.e164 ?? ""}
                  onChange={(e) => onChange({ ...data, phone: { ...data.phone, e164: e.target.value } })}
                  className="h-8 text-xs font-mono"
                />
              </FormField>
              <FormField label="Display Hyphenated" required>
                <Input
                  value={data.phone?.display_hyphenated ?? ""}
                  onChange={(e) => onChange({ ...data, phone: { ...data.phone, display_hyphenated: e.target.value } })}
                  className="h-8 text-xs font-mono"
                />
              </FormField>
              <FormField label="Display Spaced" required>
                <Input
                  value={data.phone?.display_spaced ?? ""}
                  onChange={(e) => onChange({ ...data, phone: { ...data.phone, display_spaced: e.target.value } })}
                  className="h-8 text-xs font-mono"
                />
              </FormField>
            </div>
          </SectionCard>

          <SectionCard title="Current Location">
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-3">
              {(["city", "state", "country", "display", "region_display"] as const).map((field) => (
                <FormField key={field} label={field.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase())} required>
                  <Input
                    value={data.current_location?.[field] ?? ""}
                    onChange={(e) =>
                      onChange({
                        ...data,
                        current_location: { ...data.current_location, [field]: e.target.value },
                      })
                    }
                    className="h-8 text-xs"
                  />
                </FormField>
              ))}
            </div>
          </SectionCard>

          <SectionCard
            title={`Canonical Links (${Object.keys(data.links ?? {}).length})`}
            description="Public URLs used in resume headers, email signatures, and applications."
            actions={
              <div className="flex gap-1.5">
                <Input
                  value={newLinkKey}
                  onChange={(e) => setNewLinkKey(e.target.value)}
                  placeholder="Link key (e.g. blog)"
                  className="h-7 text-xs w-40 font-mono"
                />
                <Button
                  type="button"
                  size="xs"
                  variant="outline"
                  onClick={() => {
                    const key = newLinkKey.trim().toLowerCase().replace(/[^a-z0-9_-]/g, "_");
                    if (!key || key in (data.links ?? {})) return;
                    onChange({
                      ...data,
                      links: {
                        ...data.links,
                        [key]: {
                          url: "https://",
                          display: "",
                          label: key,
                          include_in_resume_header: false,
                          include_in_email_signature: false,
                        },
                      },
                    });
                    setNewLinkKey("");
                  }}
                >
                  <Plus className="w-3 h-3 mr-1" />
                  Add Link
                </Button>
              </div>
            }
          >
            <div className="space-y-3">
              {Object.entries(data.links ?? {}).map(([key, link]) => (
                <div key={key} className="rounded-lg border border-border/60 bg-background/60 p-3 space-y-2.5">
                  <div className="flex items-center justify-between">
                    <Badge variant="outline" className="font-mono text-[11px]">{key}</Badge>
                    <Button
                      type="button"
                      size="icon-xs"
                      variant="ghost"
                      className="text-destructive hover:bg-destructive/10"
                      onClick={() => {
                        const next = { ...data.links };
                        delete next[key];
                        onChange({ ...data, links: next });
                      }}
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </Button>
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
                    <FormField label="URL (https://...)" required>
                      <Input
                        value={link.url}
                        onChange={(e) =>
                          onChange({ ...data, links: { ...data.links, [key]: { ...link, url: e.target.value } } })
                        }
                        className="h-8 text-xs font-mono"
                      />
                    </FormField>
                    <FormField label="Display Text" required>
                      <Input
                        value={link.display}
                        onChange={(e) =>
                          onChange({ ...data, links: { ...data.links, [key]: { ...link, display: e.target.value } } })
                        }
                        className="h-8 text-xs"
                      />
                    </FormField>
                    <FormField label="Label" required>
                      <Input
                        value={link.label}
                        onChange={(e) =>
                          onChange({ ...data, links: { ...data.links, [key]: { ...link, label: e.target.value } } })
                        }
                        className="h-8 text-xs"
                      />
                    </FormField>
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    <ToggleRow
                      label="Include in resume header"
                      checked={link.include_in_resume_header}
                      onChange={(v) =>
                        onChange({
                          ...data,
                          links: { ...data.links, [key]: { ...link, include_in_resume_header: Boolean(v) } },
                        })
                      }
                    />
                    <ToggleRow
                      label="Include in email signature"
                      checked={link.include_in_email_signature}
                      onChange={(v) =>
                        onChange({
                          ...data,
                          links: { ...data.links, [key]: { ...link, include_in_email_signature: Boolean(v) } },
                        })
                      }
                    />
                  </div>
                </div>
              ))}
            </div>
          </SectionCard>

          <SectionCard title="Summaries">
            <FormField label="Master Summary" required>
              <Textarea
                value={data.summary?.master ?? ""}
                onChange={(e) => onChange({ ...data, summary: { ...data.summary, master: e.target.value } })}
                className="text-xs min-h-[100px]"
              />
            </FormField>
            <FormField label="Short Neutral Summary" required>
              <Textarea
                value={data.summary?.short_neutral ?? ""}
                onChange={(e) => onChange({ ...data, summary: { ...data.summary, short_neutral: e.target.value } })}
                className="text-xs min-h-[80px]"
              />
            </FormField>
          </SectionCard>

          <MetaEditor meta={data.meta} onChange={(meta) => onChange({ ...data, meta })} />
        </>
      )}
    />
  );
}

/* ---------------- PRIVATE DATA ---------------- */
interface EeoField {
  value: string | null;
  default_action: "answer" | "prefer_not_to_say" | "skip";
  preferred_options: string[];
}

interface PrivateData extends Record<string, unknown> {
  meta: ProvenanceMeta;
  legal_name: string | null;
  date_of_birth: string | null;
  address: {
    line1: string | null;
    city: string | null;
    state: string | null;
    postal_code: string | null;
    country: string | null;
  };
  compensation_current: {
    currency: string;
    annual_ctc_inr: number | null;
    fixed_inr: number | null;
    variable_inr: number | null;
    monthly_in_hand_inr: number | null;
  };
  availability: {
    currently_employed: boolean | null;
    serving_notice: boolean | null;
    notice_period_days: number | null;
    is_immediate_joiner: boolean | null;
    last_working_day: string | null;
  };
  eeo_demographics: Record<string, EeoField>;
  declarations: Record<string, boolean | string[] | null>;
  portal_accounts: {
    cutshort_matches_for_id: string | null;
    default_application_source: string | null;
  };
  sharing_policy: {
    expose_to_qa: Record<string, boolean>;
    expose_to_email: boolean;
    expose_to_frontend: boolean;
  };
}

export function PrivateEditor() {
  const [reveal, setReveal] = React.useState(false);

  return (
    <ProfileFileEditorShell<PrivateData>
      filePath="core/private.json"
      renderForm={(data, onChange) => {
        const comp = data.compensation_current;
        const ctcMismatch =
          comp.annual_ctc_inr !== null &&
          comp.fixed_inr !== null &&
          comp.variable_inr !== null &&
          Math.abs(comp.fixed_inr + comp.variable_inr - comp.annual_ctc_inr) > 1;

        const boolDeclarationKeys = Object.keys(data.declarations ?? {}).filter(
          (k) => k !== "work_authorized_countries"
        );

        return (
          <>
            <div className="rounded-xl border border-amber-500/35 bg-amber-500/10 px-3.5 py-2.5 flex items-center justify-between gap-2 text-xs text-amber-800 dark:text-amber-300">
              <span>
                <strong>Sensitive PII:</strong> Stored locally in gitignored <code>profile/core/private.json</code>. Sharing with LLMs/Q&amp;A/Email is governed by the sharing policy below.
              </span>
              <Button
                type="button"
                size="xs"
                variant="outline"
                onClick={() => setReveal((r) => !r)}
                className="shrink-0"
              >
                {reveal ? <EyeOff className="w-3.5 h-3.5 mr-1" /> : <Eye className="w-3.5 h-3.5 mr-1" />}
                {reveal ? "Mask Values" : "Reveal Values"}
              </Button>
            </div>

            <SectionCard title="Legal Identity & Address">
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
                <FormField label="Legal Name">
                  <Input
                    type={reveal ? "text" : "password"}
                    value={data.legal_name ?? ""}
                    onChange={(e) => onChange({ ...data, legal_name: e.target.value || null })}
                    className="h-8 text-xs"
                  />
                </FormField>
                <FormField label="Date of Birth (YYYY-MM-DD)">
                  <Input
                    type={reveal ? "date" : "password"}
                    value={data.date_of_birth ?? ""}
                    onChange={(e) => onChange({ ...data, date_of_birth: e.target.value || null })}
                    className="h-8 text-xs font-mono"
                  />
                </FormField>
                <FormField label="Address Line 1">
                  <Input
                    type={reveal ? "text" : "password"}
                    value={data.address?.line1 ?? ""}
                    onChange={(e) =>
                      onChange({ ...data, address: { ...data.address, line1: e.target.value || null } })
                    }
                    className="h-8 text-xs"
                  />
                </FormField>
                {(["city", "state", "postal_code", "country"] as const).map((field) => (
                  <FormField key={field} label={field.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase())}>
                    <Input
                      type={field === "postal_code" && !reveal ? "password" : "text"}
                      value={data.address?.[field] ?? ""}
                      onChange={(e) =>
                        onChange({ ...data, address: { ...data.address, [field]: e.target.value || null } })
                      }
                      className="h-8 text-xs"
                    />
                  </FormField>
                ))}
              </div>
            </SectionCard>

            <SectionCard
              title="Current Compensation"
              badge={
                ctcMismatch ? (
                  <Badge variant="destructive" className="text-[10px]">
                    fixed + variable != annual_ctc_inr
                  </Badge>
                ) : null
              }
            >
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-3">
                <FormField label="Currency">
                  <Input
                    value={comp.currency ?? "INR"}
                    onChange={(e) =>
                      onChange({ ...data, compensation_current: { ...comp, currency: e.target.value } })
                    }
                    className="h-8 text-xs font-mono"
                  />
                </FormField>
                {(
                  [
                    ["annual_ctc_inr", "Annual CTC (INR)"],
                    ["fixed_inr", "Fixed (INR)"],
                    ["variable_inr", "Variable (INR)"],
                    ["monthly_in_hand_inr", "Monthly In-Hand (INR)"],
                  ] as const
                ).map(([key, label]) => (
                  <FormField key={key} label={label}>
                    <Input
                      type={reveal ? "number" : "password"}
                      value={comp[key] ?? ""}
                      onChange={(e) =>
                        onChange({
                          ...data,
                          compensation_current: {
                            ...comp,
                            [key]: e.target.value === "" ? null : Number(e.target.value),
                          },
                        })
                      }
                      className="h-8 text-xs font-mono"
                    />
                  </FormField>
                ))}
              </div>
            </SectionCard>

            <SectionCard title="Availability & Notice Period">
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-3">
                <FormField label="Notice Period (Days)">
                  <Input
                    type="number"
                    min={0}
                    value={data.availability?.notice_period_days ?? ""}
                    onChange={(e) =>
                      onChange({
                        ...data,
                        availability: {
                          ...data.availability,
                          notice_period_days: e.target.value === "" ? null : Number(e.target.value),
                        },
                      })
                    }
                    className="h-8 text-xs font-mono"
                  />
                </FormField>
                <FormField label="Last Working Day (YYYY-MM-DD)">
                  <Input
                    type="date"
                    value={data.availability?.last_working_day ?? ""}
                    onChange={(e) =>
                      onChange({
                        ...data,
                        availability: {
                          ...data.availability,
                          last_working_day: e.target.value || null,
                        },
                      })
                    }
                    className="h-8 text-xs font-mono"
                  />
                </FormField>
                <ToggleRow
                  nullable
                  label="Currently Employed"
                  checked={data.availability?.currently_employed}
                  onChange={(v) => onChange({ ...data, availability: { ...data.availability, currently_employed: v } })}
                />
                <ToggleRow
                  nullable
                  label="Serving Notice"
                  checked={data.availability?.serving_notice}
                  onChange={(v) => onChange({ ...data, availability: { ...data.availability, serving_notice: v } })}
                />
                <ToggleRow
                  nullable
                  label="Immediate Joiner"
                  checked={data.availability?.is_immediate_joiner}
                  onChange={(v) => onChange({ ...data, availability: { ...data.availability, is_immediate_joiner: v } })}
                />
              </div>
            </SectionCard>

            <SectionCard title="EEO Demographics">
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
                {Object.entries(data.eeo_demographics ?? {}).map(([key, eeo]) => (
                  <div key={key} className="rounded-lg border border-border/60 bg-background/60 p-3 space-y-2">
                    <div className="text-xs font-bold capitalize">{key.replace(/_/g, " ")}</div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                      <FormField label="Value">
                        <Input
                          type={reveal ? "text" : "password"}
                          value={eeo.value ?? ""}
                          onChange={(e) =>
                            onChange({
                              ...data,
                              eeo_demographics: {
                                ...data.eeo_demographics,
                                [key]: { ...eeo, value: e.target.value || null },
                              },
                            })
                          }
                          className="h-8 text-xs"
                        />
                      </FormField>
                      <FormField label="Default Action">
                        <select
                          value={eeo.default_action}
                          onChange={(e) =>
                            onChange({
                              ...data,
                              eeo_demographics: {
                                ...data.eeo_demographics,
                                [key]: { ...eeo, default_action: e.target.value as EeoField["default_action"] },
                              },
                            })
                          }
                          className="w-full h-8 rounded-md border border-input bg-background px-2 text-xs"
                        >
                          <option value="answer">answer</option>
                          <option value="prefer_not_to_say">prefer_not_to_say</option>
                          <option value="skip">skip</option>
                        </select>
                      </FormField>
                    </div>
                    <FormField label="Preferred Options">
                      <TagListEditor
                        values={eeo.preferred_options ?? []}
                        onChange={(next) =>
                          onChange({
                            ...data,
                            eeo_demographics: {
                              ...data.eeo_demographics,
                              [key]: { ...eeo, preferred_options: next },
                            },
                          })
                        }
                      />
                    </FormField>
                  </div>
                ))}
              </div>
            </SectionCard>

            <SectionCard title="Legal & Application Declarations">
              <FormField label="Work Authorized Countries">
                <TagListEditor
                  values={(data.declarations?.work_authorized_countries as string[]) ?? []}
                  onChange={(next) =>
                    onChange({
                      ...data,
                      declarations: { ...data.declarations, work_authorized_countries: next },
                    })
                  }
                  placeholder="e.g. India"
                />
              </FormField>
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2">
                {boolDeclarationKeys.map((key) => (
                  <ToggleRow
                    key={key}
                    nullable
                    label={key.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase())}
                    checked={data.declarations?.[key] as boolean | null}
                    onChange={(v) =>
                      onChange({
                        ...data,
                        declarations: { ...data.declarations, [key]: v },
                      })
                    }
                  />
                ))}
              </div>
            </SectionCard>

            <SectionCard title="Portal Accounts">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <FormField label="Cutshort Matches-For ID">
                  <Input
                    type={reveal ? "text" : "password"}
                    value={data.portal_accounts?.cutshort_matches_for_id ?? ""}
                    onChange={(e) =>
                      onChange({
                        ...data,
                        portal_accounts: {
                          ...data.portal_accounts,
                          cutshort_matches_for_id: e.target.value || null,
                        },
                      })
                    }
                    className="h-8 text-xs font-mono"
                  />
                </FormField>
                <FormField label="Default Application Source">
                  <Input
                    value={data.portal_accounts?.default_application_source ?? ""}
                    onChange={(e) =>
                      onChange({
                        ...data,
                        portal_accounts: {
                          ...data.portal_accounts,
                          default_application_source: e.target.value || null,
                        },
                      })
                    }
                    className="h-8 text-xs"
                  />
                </FormField>
              </div>
            </SectionCard>

            <SectionCard title="Sharing Policy" description="Controls which private fields are exposed to Q&A, Email, and public frontend API.">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <ToggleRow
                  label="Expose to Email Generator"
                  checked={data.sharing_policy?.expose_to_email}
                  onChange={(v) =>
                    onChange({ ...data, sharing_policy: { ...data.sharing_policy, expose_to_email: Boolean(v) } })
                  }
                />
                <ToggleRow
                  label="Expose to Public Frontend Snapshot"
                  checked={data.sharing_policy?.expose_to_frontend}
                  onChange={(v) =>
                    onChange({ ...data, sharing_policy: { ...data.sharing_policy, expose_to_frontend: Boolean(v) } })
                  }
                />
              </div>
              <div className="text-xs font-semibold text-muted-foreground pt-1">Expose to Question Answering (Q&amp;A)</div>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2">
                {Object.entries(data.sharing_policy?.expose_to_qa ?? {}).map(([k, v]) => (
                  <ToggleRow
                    key={k}
                    label={k.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase())}
                    checked={v}
                    onChange={(next) =>
                      onChange({
                        ...data,
                        sharing_policy: {
                          ...data.sharing_policy,
                          expose_to_qa: { ...data.sharing_policy.expose_to_qa, [k]: Boolean(next) },
                        },
                      })
                    }
                  />
                ))}
              </div>
            </SectionCard>

            <MetaEditor meta={data.meta} onChange={(meta) => onChange({ ...data, meta })} />
          </>
        );
      }}
    />
  );
}

/* ---------------- EDUCATION ---------------- */
interface EducationEntry {
  id: string;
  degree_full: string;
  degree_short: string;
  degree_level: "high_school" | "diploma" | "bachelor" | "master" | "phd";
  field_of_study: string;
  field_options: string[];
  institution: string;
  university: string;
  university_aliases: string[];
  location: string;
  start_date: string;
  end_date: string;
  grade: { scale: number; value: number; display: string };
  is_premier_institute: boolean;
  degree_options: string[];
  status: "verified" | "unverified" | "draft" | "deprecated";
  last_verified: string;
  source: string;
}

interface EducationData extends Record<string, unknown> {
  meta: ProvenanceMeta;
  entries: EducationEntry[];
}

export function EducationEditor() {
  return (
    <ProfileFileEditorShell<EducationData>
      filePath="core/education.json"
      renderForm={(data, onChange) => {
        const updateEntry = (idx: number, next: EducationEntry) => {
          const entries = [...(data.entries ?? [])];
          entries[idx] = next;
          onChange({ ...data, entries });
        };

        return (
          <>
            <SectionCard
              title={`Education Entries (${data.entries?.length ?? 0})`}
              description="Locked education records rendered verbatim into resumes and auto-apply forms."
              actions={
                <Button
                  type="button"
                  size="xs"
                  variant="outline"
                  onClick={() => {
                    const today = new Date().toISOString().slice(0, 10);
                    onChange({
                      ...data,
                      entries: [
                        ...(data.entries ?? []),
                        {
                          id: `edu_${Date.now()}`,
                          degree_full: "",
                          degree_short: "",
                          degree_level: "bachelor",
                          field_of_study: "",
                          field_options: [],
                          institution: "",
                          university: "",
                          university_aliases: [],
                          location: "",
                          start_date: "2020-01",
                          end_date: "2024-01",
                          grade: { scale: 10, value: 0, display: "" },
                          is_premier_institute: false,
                          degree_options: [],
                          status: "draft",
                          last_verified: today,
                          source: "manual",
                        },
                      ],
                    });
                  }}
                >
                  <Plus className="w-3 h-3 mr-1" />
                  Add Education
                </Button>
              }
            >
              <div className="space-y-4">
                {(data.entries ?? []).map((entry, idx) => (
                  <div key={`${entry.id}-${idx}`} className="rounded-xl border border-border/70 bg-background/60 p-4 space-y-3">
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <Badge variant="outline" className="font-mono text-[11px]">{entry.id}</Badge>
                        <span className="text-sm font-bold">{entry.degree_short || entry.degree_full || "New Entry"}</span>
                      </div>
                      <Button
                        type="button"
                        size="xs"
                        variant="ghost"
                        className="text-destructive hover:bg-destructive/10"
                        disabled={(data.entries ?? []).length <= 1}
                        onClick={() =>
                          onChange({ ...data, entries: data.entries.filter((_, i) => i !== idx) })
                        }
                      >
                        <Trash2 className="w-3.5 h-3.5 mr-1" />
                        Remove
                      </Button>
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
                      <FormField label="Entry ID">
                        <Input value={entry.id} onChange={(e) => updateEntry(idx, { ...entry, id: e.target.value })} className="h-8 text-xs font-mono" />
                      </FormField>
                      <FormField label="Degree Full">
                        <Input value={entry.degree_full} onChange={(e) => updateEntry(idx, { ...entry, degree_full: e.target.value })} className="h-8 text-xs" />
                      </FormField>
                      <FormField label="Degree Short">
                        <Input value={entry.degree_short} onChange={(e) => updateEntry(idx, { ...entry, degree_short: e.target.value })} className="h-8 text-xs" />
                      </FormField>
                      <FormField label="Degree Level">
                        <select
                          value={entry.degree_level}
                          onChange={(e) =>
                            updateEntry(idx, { ...entry, degree_level: e.target.value as EducationEntry["degree_level"] })
                          }
                          className="w-full h-8 rounded-md border border-input bg-background px-2 text-xs"
                        >
                          <option value="high_school">high_school</option>
                          <option value="diploma">diploma</option>
                          <option value="bachelor">bachelor</option>
                          <option value="master">master</option>
                          <option value="phd">phd</option>
                        </select>
                      </FormField>
                      <FormField label="Field of Study">
                        <Input value={entry.field_of_study} onChange={(e) => updateEntry(idx, { ...entry, field_of_study: e.target.value })} className="h-8 text-xs" />
                      </FormField>
                      <FormField label="Institution">
                        <Input value={entry.institution} onChange={(e) => updateEntry(idx, { ...entry, institution: e.target.value })} className="h-8 text-xs" />
                      </FormField>
                      <FormField label="University">
                        <Input value={entry.university} onChange={(e) => updateEntry(idx, { ...entry, university: e.target.value })} className="h-8 text-xs" />
                      </FormField>
                      <FormField label="Location">
                        <Input value={entry.location} onChange={(e) => updateEntry(idx, { ...entry, location: e.target.value })} className="h-8 text-xs" />
                      </FormField>
                      <FormField label="Start Date (YYYY-MM)">
                        <Input value={entry.start_date} onChange={(e) => updateEntry(idx, { ...entry, start_date: e.target.value })} className="h-8 text-xs font-mono" />
                      </FormField>
                      <FormField label="End Date (YYYY-MM)">
                        <Input value={entry.end_date} onChange={(e) => updateEntry(idx, { ...entry, end_date: e.target.value })} className="h-8 text-xs font-mono" />
                      </FormField>
                      <FormField label="Grade Value / Scale">
                        <div className="flex gap-1.5">
                          <Input
                            type="number"
                            step="any"
                            value={entry.grade.value}
                            onChange={(e) =>
                              updateEntry(idx, { ...entry, grade: { ...entry.grade, value: Number(e.target.value) } })
                            }
                            className="h-8 text-xs font-mono"
                          />
                          <Input
                            type="number"
                            step="any"
                            value={entry.grade.scale}
                            onChange={(e) =>
                              updateEntry(idx, { ...entry, grade: { ...entry.grade, scale: Number(e.target.value) } })
                            }
                            className="h-8 text-xs font-mono w-20"
                          />
                        </div>
                      </FormField>
                      <FormField label="Grade Display">
                        <Input
                          value={entry.grade.display}
                          onChange={(e) =>
                            updateEntry(idx, { ...entry, grade: { ...entry.grade, display: e.target.value } })
                          }
                          className="h-8 text-xs"
                        />
                      </FormField>
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                      <FormField label="Degree Options (dropdown aliases)">
                        <TagListEditor values={entry.degree_options ?? []} onChange={(v) => updateEntry(idx, { ...entry, degree_options: v })} />
                      </FormField>
                      <FormField label="Field Options (dropdown aliases)">
                        <TagListEditor values={entry.field_options ?? []} onChange={(v) => updateEntry(idx, { ...entry, field_options: v })} />
                      </FormField>
                      <FormField label="University Aliases">
                        <TagListEditor values={entry.university_aliases ?? []} onChange={(v) => updateEntry(idx, { ...entry, university_aliases: v })} />
                      </FormField>
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-4 gap-3 pt-1">
                      <ToggleRow
                        label="Premier Institute"
                        checked={entry.is_premier_institute}
                        onChange={(v) => updateEntry(idx, { ...entry, is_premier_institute: Boolean(v) })}
                      />
                      <FormField label="Status">
                        <select
                          value={entry.status}
                          onChange={(e) =>
                            updateEntry(idx, { ...entry, status: e.target.value as EducationEntry["status"] })
                          }
                          className="w-full h-8 rounded-md border border-input bg-background px-2 text-xs"
                        >
                          <option value="verified">verified</option>
                          <option value="unverified">unverified</option>
                          <option value="draft">draft</option>
                          <option value="deprecated">deprecated</option>
                        </select>
                      </FormField>
                      <FormField label="Last Verified">
                        <Input type="date" value={entry.last_verified} onChange={(e) => updateEntry(idx, { ...entry, last_verified: e.target.value })} className="h-8 text-xs font-mono" />
                      </FormField>
                      <FormField label="Source">
                        <Input value={entry.source} onChange={(e) => updateEntry(idx, { ...entry, source: e.target.value })} className="h-8 text-xs" />
                      </FormField>
                    </div>
                  </div>
                ))}
              </div>
            </SectionCard>

            <MetaEditor meta={data.meta} onChange={(meta) => onChange({ ...data, meta })} />
          </>
        );
      }}
    />
  );
}

/* ---------------- PREFERENCES ---------------- */
interface PreferencesData extends Record<string, unknown> {
  meta: ProvenanceMeta;
  employment_types: string[];
  work_modes: {
    preferred: string;
    remote_india: boolean;
    remote_international: boolean;
    hybrid: boolean;
    onsite: boolean;
  };
  locations: {
    preferred_cities: string[];
    open_to_anywhere_in_india: boolean;
    willing_to_relocate_india: boolean;
    allowed_non_india_remote: boolean;
    explicit_no_cities: string[];
    explicit_no_states: string[];
  };
  compensation_preference: {
    accepts_unpaid: boolean;
    note: string;
  };
  willingness?: {
    willing_to_travel?: boolean;
    comfortable_fast_paced?: boolean;
    consent_background_check?: boolean;
    consent_contact_references?: boolean;
    consent_future_opportunities?: boolean;
    english_proficiency?: string;
    over_18?: boolean;
  };
  self_ratings?: {
    scale_1_to_5?: number;
    scale_1_to_10?: number;
    primary_area?: string;
    secondary_area?: string;
  };
  portal_defaults?: {
    application_source?: string;
    company_interest?: string;
    reason_for_change?: string;
    why_join?: string;
    career_goals?: string;
    cover_letter_fallback?: string;
  };
  likes: string[];
  dislikes: string[];
}

export function PreferencesEditor() {
  return (
    <ProfileFileEditorShell<PreferencesData>
      filePath="core/preferences.json"
      renderForm={(data, onChange) => (
        <>
          <SectionCard title="Employment Types & Work Modes">
            <FormField label="Preferred Employment Types" hint="Must exist in job_rules.employment_type_catalog" required>
              <TagListEditor
                values={data.employment_types ?? []}
                onChange={(next) => onChange({ ...data, employment_types: next })}
                placeholder="e.g. full-time, contract"
              />
            </FormField>
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-2.5">
              <FormField label="Preferred Mode">
                <Input
                  value={data.work_modes?.preferred ?? ""}
                  onChange={(e) =>
                    onChange({ ...data, work_modes: { ...data.work_modes, preferred: e.target.value } })
                  }
                  className="h-8 text-xs"
                />
              </FormField>
              <ToggleRow
                label="Remote (India)"
                checked={data.work_modes?.remote_india}
                onChange={(v) =>
                  onChange({ ...data, work_modes: { ...data.work_modes, remote_india: Boolean(v) } })
                }
              />
              <ToggleRow
                label="Remote (International)"
                checked={data.work_modes?.remote_international}
                onChange={(v) =>
                  onChange({ ...data, work_modes: { ...data.work_modes, remote_international: Boolean(v) } })
                }
              />
              <ToggleRow
                label="Hybrid"
                checked={data.work_modes?.hybrid}
                onChange={(v) => onChange({ ...data, work_modes: { ...data.work_modes, hybrid: Boolean(v) } })}
              />
              <ToggleRow
                label="Onsite"
                checked={data.work_modes?.onsite}
                onChange={(v) => onChange({ ...data, work_modes: { ...data.work_modes, onsite: Boolean(v) } })}
              />
            </div>
          </SectionCard>

          <SectionCard title="Locations & Relocation">
            <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
              <ToggleRow
                label="Open to Anywhere in India"
                checked={data.locations?.open_to_anywhere_in_india}
                onChange={(v) =>
                  onChange({ ...data, locations: { ...data.locations, open_to_anywhere_in_india: Boolean(v) } })
                }
              />
              <ToggleRow
                label="Willing to Relocate (India)"
                checked={data.locations?.willing_to_relocate_india}
                onChange={(v) =>
                  onChange({ ...data, locations: { ...data.locations, willing_to_relocate_india: Boolean(v) } })
                }
              />
              <ToggleRow
                label="Allowed Non-India Remote"
                checked={data.locations?.allowed_non_india_remote}
                onChange={(v) =>
                  onChange({ ...data, locations: { ...data.locations, allowed_non_india_remote: Boolean(v) } })
                }
              />
            </div>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <FormField label="Preferred Cities">
                <TagListEditor
                  values={data.locations?.preferred_cities ?? []}
                  onChange={(v) => onChange({ ...data, locations: { ...data.locations, preferred_cities: v } })}
                />
              </FormField>
              <FormField label="Explicit NO Cities">
                <TagListEditor
                  values={data.locations?.explicit_no_cities ?? []}
                  onChange={(v) => onChange({ ...data, locations: { ...data.locations, explicit_no_cities: v } })}
                />
              </FormField>
              <FormField label="Explicit NO States">
                <TagListEditor
                  values={data.locations?.explicit_no_states ?? []}
                  onChange={(v) => onChange({ ...data, locations: { ...data.locations, explicit_no_states: v } })}
                />
              </FormField>
            </div>
          </SectionCard>

          <SectionCard title="Compensation Preference">
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3 items-start">
              <ToggleRow
                label="Accepts Unpaid"
                checked={data.compensation_preference?.accepts_unpaid}
                onChange={(v) =>
                  onChange({
                    ...data,
                    compensation_preference: { ...data.compensation_preference, accepts_unpaid: Boolean(v) },
                  })
                }
              />
              <FormField label="Note" className="md:col-span-2">
                <Input
                  value={data.compensation_preference?.note ?? ""}
                  onChange={(e) =>
                    onChange({
                      ...data,
                      compensation_preference: { ...data.compensation_preference, note: e.target.value },
                    })
                  }
                  className="h-8 text-xs"
                />
              </FormField>
            </div>
          </SectionCard>

          <SectionCard title="Willingness & Consents">
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5">
              {(
                [
                  ["willing_to_travel", "Willing to Travel"],
                  ["comfortable_fast_paced", "Comfortable Fast-Paced"],
                  ["consent_background_check", "Consent Background Check"],
                  ["consent_contact_references", "Consent Contact References"],
                  ["consent_future_opportunities", "Consent Future Opportunities"],
                  ["over_18", "Over 18"],
                ] as const
              ).map(([k, label]) => (
                <ToggleRow
                  key={k}
                  label={label}
                  checked={data.willingness?.[k]}
                  onChange={(v) =>
                    onChange({ ...data, willingness: { ...(data.willingness ?? {}), [k]: Boolean(v) } })
                  }
                />
              ))}
              <FormField label="English Proficiency">
                <Input
                  value={data.willingness?.english_proficiency ?? ""}
                  onChange={(e) =>
                    onChange({
                      ...data,
                      willingness: { ...(data.willingness ?? {}), english_proficiency: e.target.value },
                    })
                  }
                  className="h-8 text-xs"
                />
              </FormField>
            </div>
          </SectionCard>

          <SectionCard title="Self Ratings">
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
              <FormField label="Scale 1 to 5">
                <Input
                  type="number"
                  min={1}
                  max={5}
                  value={data.self_ratings?.scale_1_to_5 ?? ""}
                  onChange={(e) =>
                    onChange({
                      ...data,
                      self_ratings: {
                        ...(data.self_ratings ?? {}),
                        scale_1_to_5: e.target.value === "" ? undefined : Number(e.target.value),
                      },
                    })
                  }
                  className="h-8 text-xs font-mono"
                />
              </FormField>
              <FormField label="Scale 1 to 10">
                <Input
                  type="number"
                  min={1}
                  max={10}
                  value={data.self_ratings?.scale_1_to_10 ?? ""}
                  onChange={(e) =>
                    onChange({
                      ...data,
                      self_ratings: {
                        ...(data.self_ratings ?? {}),
                        scale_1_to_10: e.target.value === "" ? undefined : Number(e.target.value),
                      },
                    })
                  }
                  className="h-8 text-xs font-mono"
                />
              </FormField>
              <FormField label="Primary Area">
                <Input
                  value={data.self_ratings?.primary_area ?? ""}
                  onChange={(e) =>
                    onChange({
                      ...data,
                      self_ratings: { ...(data.self_ratings ?? {}), primary_area: e.target.value },
                    })
                  }
                  className="h-8 text-xs"
                />
              </FormField>
              <FormField label="Secondary Area">
                <Input
                  value={data.self_ratings?.secondary_area ?? ""}
                  onChange={(e) =>
                    onChange({
                      ...data,
                      self_ratings: { ...(data.self_ratings ?? {}), secondary_area: e.target.value },
                    })
                  }
                  className="h-8 text-xs"
                />
              </FormField>
            </div>
          </SectionCard>

          <SectionCard title="Portal Default Answers">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {(
                [
                  ["application_source", "Application Source"],
                  ["company_interest", "Company Interest"],
                  ["reason_for_change", "Reason for Change"],
                  ["why_join", "Why Join"],
                  ["career_goals", "Career Goals"],
                  ["cover_letter_fallback", "Cover Letter Fallback"],
                ] as const
              ).map(([key, label]) => (
                <FormField key={key} label={label}>
                  <Textarea
                    value={data.portal_defaults?.[key] ?? ""}
                    onChange={(e) =>
                      onChange({
                        ...data,
                        portal_defaults: { ...(data.portal_defaults ?? {}), [key]: e.target.value },
                      })
                    }
                    className="text-xs min-h-[70px]"
                  />
                </FormField>
              ))}
            </div>
          </SectionCard>

          <SectionCard title="Likes & Dislikes">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <FormField label="Explicit Likes">
                <TagListEditor values={data.likes ?? []} onChange={(v) => onChange({ ...data, likes: v })} />
              </FormField>
              <FormField label="Explicit Dislikes">
                <TagListEditor values={data.dislikes ?? []} onChange={(v) => onChange({ ...data, dislikes: v })} />
              </FormField>
            </div>
          </SectionCard>

          <MetaEditor meta={data.meta} onChange={(meta) => onChange({ ...data, meta })} />
        </>
      )}
    />
  );
}
