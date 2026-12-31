import * as React from "react";
import { ExternalLink, Eye, EyeOff, Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import {
  ExtraFieldsCard,
  FormField,
  MetaEditor,
  SectionCard,
  SensitiveInput,
  ShadcnSelect,
  TagListEditor,
  ToggleRow,
  type ProvenanceMeta,
} from "./FieldPrimitives";
import { useRevealMap } from "./useRevealMap";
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

const IDENTITY_KNOWN_KEYS = [
  "meta",
  "display_name",
  "preferred_first_name",
  "initials",
  "email",
  "secondary_email",
  "phone",
  "links",
  "current_location",
  "resume_download_filename",
  "summary",
] as const;

export function IdentityEditor() {
  const [newLinkKey, setNewLinkKey] = React.useState("");
  const reveal = useRevealMap();

  return (
    <ProfileFileEditorShell<IdentityData>
      filePath="core/identity.json"
      renderForm={(data, onChange) => (
        <>
          <SectionCard
            title="Basic Identity"
            description="Public identity used in headers, emails, resumes, and UI. Contact emails and phone numbers are masked by default."
            actions={
              <Button type="button" size="xs" variant="outline" onClick={reveal.toggleAll}>
                {reveal.globalRevealed ? <EyeOff className="w-3.5 h-3.5 mr-1" /> : <Eye className="w-3.5 h-3.5 mr-1" />}
                {reveal.globalRevealed ? "Hide Contact Info" : "Show All Contact Info"}
              </Button>
            }
          >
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
                <SensitiveInput
                  inputType="email"
                  value={data.email ?? ""}
                  revealed={reveal.isRevealed("email")}
                  onToggleReveal={() => reveal.toggle("email")}
                  onChange={(val) => onChange({ ...data, email: val })}
                  ariaLabel="Primary Email"
                />
              </FormField>
              <FormField label="Secondary Email" hint="Optional" className="md:col-span-2">
                <SensitiveInput
                  inputType="email"
                  value={data.secondary_email ?? ""}
                  revealed={reveal.isRevealed("secondary_email")}
                  onToggleReveal={() => reveal.toggle("secondary_email")}
                  onChange={(val) => onChange({ ...data, secondary_email: val.trim() || null })}
                  placeholder="Not set"
                  ariaLabel="Secondary Email"
                />
              </FormField>
            </div>
          </SectionCard>

          <SectionCard title="Phone Formats" description="Keep display_hyphenated matched to country_code-national.">
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
              <FormField label="Country Code" required>
                <Input
                  value={data.phone?.country_code ?? ""}
                  onChange={(e) => onChange({ ...data, phone: { ...data.phone, country_code: e.target.value } })}
                  className="h-8 text-xs font-mono"
                />
              </FormField>
              <FormField label="National Number" required>
                <SensitiveInput
                  inputType="tel"
                  mono
                  value={data.phone?.national ?? ""}
                  revealed={reveal.isRevealed("phone.national")}
                  onToggleReveal={() => reveal.toggle("phone.national")}
                  onChange={(val) => onChange({ ...data, phone: { ...data.phone, national: val } })}
                  ariaLabel="National Number"
                />
              </FormField>
              <FormField label="E.164" required>
                <SensitiveInput
                  inputType="tel"
                  mono
                  value={data.phone?.e164 ?? ""}
                  revealed={reveal.isRevealed("phone.e164")}
                  onToggleReveal={() => reveal.toggle("phone.e164")}
                  onChange={(val) => onChange({ ...data, phone: { ...data.phone, e164: val } })}
                  ariaLabel="E.164 Phone"
                />
              </FormField>
              <FormField label="Display Hyphenated" required>
                <SensitiveInput
                  inputType="tel"
                  mono
                  value={data.phone?.display_hyphenated ?? ""}
                  revealed={reveal.isRevealed("phone.display_hyphenated")}
                  onToggleReveal={() => reveal.toggle("phone.display_hyphenated")}
                  onChange={(val) => onChange({ ...data, phone: { ...data.phone, display_hyphenated: val } })}
                  ariaLabel="Display Hyphenated Phone"
                />
              </FormField>
              <FormField label="Display Spaced" required>
                <SensitiveInput
                  inputType="tel"
                  mono
                  value={data.phone?.display_spaced ?? ""}
                  revealed={reveal.isRevealed("phone.display_spaced")}
                  onToggleReveal={() => reveal.toggle("phone.display_spaced")}
                  onChange={(val) => onChange({ ...data, phone: { ...data.phone, display_spaced: val } })}
                  ariaLabel="Display Spaced Phone"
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
                      <div className="flex items-center gap-1.5">
                        <Input
                          value={link.url}
                          onChange={(e) =>
                            onChange({ ...data, links: { ...data.links, [key]: { ...link, url: e.target.value } } })
                          }
                          className="h-8 text-xs font-mono flex-1 min-w-0"
                        />
                        {link.url && link.url.startsWith("http") && (
                          <a
                            href={link.url}
                            target="_blank"
                            rel="noreferrer"
                            title="Open link"
                            className="inline-flex items-center justify-center h-8 w-8 rounded-md border border-input bg-background hover:bg-muted shrink-0"
                          >
                            <ExternalLink className="w-3.5 h-3.5 text-indigo-500" />
                          </a>
                        )}
                      </div>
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

          <ExtraFieldsCard
            data={data}
            knownKeys={IDENTITY_KNOWN_KEYS}
            onChange={(next) => onChange(next as IdentityData)}
          />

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

const PRIVATE_KNOWN_KEYS = [
  "meta",
  "legal_name",
  "date_of_birth",
  "address",
  "compensation_current",
  "availability",
  "eeo_demographics",
  "declarations",
  "portal_accounts",
  "sharing_policy",
] as const;

export function PrivateEditor() {
  const reveal = useRevealMap();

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
          (k) => !Array.isArray(data.declarations?.[k])
        );
        const arrayDeclarationKeys = Object.keys(data.declarations ?? {}).filter((k) =>
          Array.isArray(data.declarations?.[k])
        );

        return (
          <>
            <div className="rounded-xl border border-amber-500/35 bg-amber-500/10 px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs text-amber-800 dark:text-amber-300">
              <span className="min-w-0">
                <strong>Sensitive PII:</strong> Stored locally in gitignored <code>profile/core/private.json</code>. All sensitive values are masked by default — use the eye icon beside each field to show/hide individually.
              </span>
              <Button
                type="button"
                size="xs"
                variant="outline"
                onClick={reveal.toggleAll}
                className="shrink-0"
              >
                {reveal.globalRevealed ? <EyeOff className="w-3.5 h-3.5 mr-1" /> : <Eye className="w-3.5 h-3.5 mr-1" />}
                {reveal.globalRevealed ? "Hide All Values" : "Show All Values"}
              </Button>
            </div>

            <SectionCard title="Legal Identity & Address">
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
                <FormField label="Legal Name">
                  <SensitiveInput
                    value={data.legal_name ?? ""}
                    revealed={reveal.isRevealed("legal_name")}
                    onToggleReveal={() => reveal.toggle("legal_name")}
                    onChange={(val) => onChange({ ...data, legal_name: val || null })}
                    ariaLabel="Legal Name"
                  />
                </FormField>
                <FormField label="Date of Birth (YYYY-MM-DD)">
                  <SensitiveInput
                    inputType="date"
                    mono
                    value={data.date_of_birth ?? ""}
                    revealed={reveal.isRevealed("date_of_birth")}
                    onToggleReveal={() => reveal.toggle("date_of_birth")}
                    onChange={(val) => onChange({ ...data, date_of_birth: val || null })}
                    ariaLabel="Date of Birth"
                  />
                </FormField>
                <FormField label="Address Line 1">
                  <SensitiveInput
                    value={data.address?.line1 ?? ""}
                    revealed={reveal.isRevealed("address.line1")}
                    onToggleReveal={() => reveal.toggle("address.line1")}
                    onChange={(val) =>
                      onChange({ ...data, address: { ...data.address, line1: val || null } })
                    }
                    ariaLabel="Address Line 1"
                  />
                </FormField>
                {(["city", "state", "postal_code", "country"] as const).map((field) => (
                  <FormField key={field} label={field.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase())}>
                    <SensitiveInput
                      mono={field === "postal_code"}
                      value={data.address?.[field] ?? ""}
                      revealed={reveal.isRevealed(`address.${field}`)}
                      onToggleReveal={() => reveal.toggle(`address.${field}`)}
                      onChange={(val) =>
                        onChange({ ...data, address: { ...data.address, [field]: val || null } })
                      }
                      ariaLabel={`Address ${field}`}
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
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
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
                    <SensitiveInput
                      inputType="number"
                      mono
                      value={comp[key] ?? ""}
                      revealed={reveal.isRevealed(`comp.${key}`)}
                      onToggleReveal={() => reveal.toggle(`comp.${key}`)}
                      onChange={(val) =>
                        onChange({
                          ...data,
                          compensation_current: {
                            ...comp,
                            [key]: val === "" ? null : Number(val),
                          },
                        })
                      }
                      ariaLabel={label}
                    />
                  </FormField>
                ))}
              </div>
            </SectionCard>

            <SectionCard title="Availability & Notice Period">
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
                <FormField
                  label="Notice Period (Days)"
                  hint={
                    data.availability?.is_immediate_joiner === true
                      ? "Set to 0 (immediate joiner)"
                      : undefined
                  }
                >
                  <SensitiveInput
                    inputType="number"
                    min={0}
                    mono
                    disabled={data.availability?.is_immediate_joiner === true}
                    value={
                      data.availability?.is_immediate_joiner === true
                        ? 0
                        : (data.availability?.notice_period_days ?? "")
                    }
                    revealed={reveal.isRevealed("availability.notice_period_days")}
                    onToggleReveal={() => reveal.toggle("availability.notice_period_days")}
                    onChange={(val) =>
                      onChange({
                        ...data,
                        availability: {
                          ...data.availability,
                          notice_period_days: val === "" ? null : Number(val),
                        },
                      })
                    }
                    ariaLabel="Notice Period Days"
                  />
                </FormField>
                <FormField label="Last Working Day (YYYY-MM-DD)">
                  <SensitiveInput
                    inputType="date"
                    mono
                    value={data.availability?.last_working_day ?? ""}
                    revealed={reveal.isRevealed("availability.last_working_day")}
                    onToggleReveal={() => reveal.toggle("availability.last_working_day")}
                    onChange={(val) =>
                      onChange({
                        ...data,
                        availability: {
                          ...data.availability,
                          last_working_day: val || null,
                        },
                      })
                    }
                    ariaLabel="Last Working Day"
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
                  onChange={(v) =>
                    onChange({
                      ...data,
                      availability: {
                        ...data.availability,
                        is_immediate_joiner: v,
                        notice_period_days: v === true ? 0 : data.availability?.notice_period_days,
                      },
                    })
                  }
                />
              </div>
            </SectionCard>

            <SectionCard title={`EEO Demographics (${Object.keys(data.eeo_demographics ?? {}).length})`}>
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
                {Object.entries(data.eeo_demographics ?? {}).map(([key, eeo]) => (
                  <div key={key} className="rounded-lg border border-border/60 bg-background/60 p-3 space-y-2">
                    <div className="text-xs font-bold capitalize">{key.replace(/_/g, " ")}</div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                      <FormField label="Value">
                        <SensitiveInput
                          value={eeo.value ?? ""}
                          revealed={reveal.isRevealed(`eeo.${key}`)}
                          onToggleReveal={() => reveal.toggle(`eeo.${key}`)}
                          onChange={(val) =>
                            onChange({
                              ...data,
                              eeo_demographics: {
                                ...data.eeo_demographics,
                                [key]: { ...eeo, value: val || null },
                              },
                            })
                          }
                          ariaLabel={`EEO ${key}`}
                        />
                      </FormField>
                      <FormField label="Default Action">
                        <ShadcnSelect
                          value={eeo.default_action}
                          onValueChange={(v) =>
                            onChange({
                              ...data,
                              eeo_demographics: {
                                ...data.eeo_demographics,
                                [key]: { ...eeo, default_action: v as EeoField["default_action"] },
                              },
                            })
                          }
                          options={["answer", "prefer_not_to_say", "skip"]}
                          className="w-full"
                          ariaLabel="Default Action"
                        />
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

            <SectionCard title={`Legal & Application Declarations (${Object.keys(data.declarations ?? {}).length})`}>
              {arrayDeclarationKeys.map((key) => (
                <FormField key={key} label={key.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase())}>
                  <TagListEditor
                    values={(data.declarations?.[key] as string[]) ?? []}
                    onChange={(next) =>
                      onChange({
                        ...data,
                        declarations: { ...data.declarations, [key]: next },
                      })
                    }
                    placeholder="e.g. India"
                  />
                </FormField>
              ))}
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
                  <SensitiveInput
                    mono
                    value={data.portal_accounts?.cutshort_matches_for_id ?? ""}
                    revealed={reveal.isRevealed("portal.cutshort_matches_for_id")}
                    onToggleReveal={() => reveal.toggle("portal.cutshort_matches_for_id")}
                    onChange={(val) =>
                      onChange({
                        ...data,
                        portal_accounts: {
                          ...data.portal_accounts,
                          cutshort_matches_for_id: val || null,
                        },
                      })
                    }
                    ariaLabel="Cutshort Matches-For ID"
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

            <ExtraFieldsCard
              data={data}
              knownKeys={PRIVATE_KNOWN_KEYS}
              onChange={(next) => onChange(next as PrivateData)}
            />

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
                        <ShadcnSelect
                          value={entry.degree_level}
                          onValueChange={(v) =>
                            updateEntry(idx, { ...entry, degree_level: v as EducationEntry["degree_level"] })
                          }
                          options={["high_school", "diploma", "bachelor", "master", "phd"]}
                          className="w-full"
                          ariaLabel="Degree Level"
                        />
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
                        <ShadcnSelect
                          value={entry.status}
                          onValueChange={(v) =>
                            updateEntry(idx, { ...entry, status: v as EducationEntry["status"] })
                          }
                          options={["verified", "unverified", "draft", "deprecated"]}
                          className="w-full"
                          ariaLabel="Status"
                        />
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

            <ExtraFieldsCard
              data={data}
              knownKeys={["meta", "entries"]}
              onChange={(next) => onChange(next as EducationData)}
            />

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
              {Array.from(
                new Set([
                  "application_source",
                  "company_interest",
                  "reason_for_change",
                  "why_join",
                  "career_goals",
                  "cover_letter_fallback",
                  ...Object.keys(data.portal_defaults ?? {}),
                ])
              ).map((key) => (
                <FormField
                  key={key}
                  label={key.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase())}
                >
                  <Textarea
                    value={String((data.portal_defaults as Record<string, unknown>)?.[key] ?? "")}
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
                <TagListEditor
                  splitOnComma={false}
                  values={data.likes ?? []}
                  onChange={(v) => onChange({ ...data, likes: v })}
                />
              </FormField>
              <FormField label="Explicit Dislikes">
                <TagListEditor
                  splitOnComma={false}
                  values={data.dislikes ?? []}
                  onChange={(v) => onChange({ ...data, dislikes: v })}
                />
              </FormField>
            </div>
          </SectionCard>

          <ExtraFieldsCard
            data={data}
            knownKeys={[
              "meta",
              "employment_types",
              "work_modes",
              "locations",
              "compensation_preference",
              "willingness",
              "self_ratings",
              "portal_defaults",
              "likes",
              "dislikes",
            ]}
            onChange={(next) => onChange(next as PreferencesData)}
          />

          <MetaEditor meta={data.meta} onChange={(meta) => onChange({ ...data, meta })} />
        </>
      )}
    />
  );
}
