import * as React from "react";
import {
  Briefcase,
  CalendarClock,
  CheckCircle2,
  ExternalLink,
  Eye,
  EyeOff,
  FileText,
  Globe,
  GraduationCap,
  Heart,
  IndianRupee,
  Link2,
  Lock,
  MapPin,
  Phone,
  Plus,
  Shield,
  Sliders,
  Trash2,
  User,
  UserCircle2,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import { AccordionGroup, AccordionItem } from "./AccordionGroup";
import {
  ExtraFieldsAccordion,
  FormField,
  MetaEditorAccordion,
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

  return (
    <ProfileFileEditorShell<IdentityData>
      filePath="core/identity.json"
      renderForm={(data, onChange) => (
        <AccordionGroup>
          <AccordionItem
            id="basic"
            icon={UserCircle2}
            title="Basic Identity & Contact"
            description={[data.display_name, data.email, data.resume_download_filename].filter(Boolean).join(" · ") || "Name, email, initials, and resume filename"}
          >
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3.5">
              <FormField label="Display Name" required>
                <Input
                  value={data.display_name ?? ""}
                  onChange={(e) => onChange({ ...data, display_name: e.target.value })}
                  className="h-9 text-xs"
                />
              </FormField>
              <FormField label="Preferred First Name" required>
                <Input
                  value={data.preferred_first_name ?? ""}
                  onChange={(e) => onChange({ ...data, preferred_first_name: e.target.value })}
                  className="h-9 text-xs"
                />
              </FormField>
              <FormField label="Initials (1-4 chars)" required>
                <Input
                  maxLength={4}
                  value={data.initials ?? ""}
                  onChange={(e) => onChange({ ...data, initials: e.target.value })}
                  className="h-9 text-xs"
                />
              </FormField>
              <FormField label="Resume Download Filename" hint="Must end with .pdf" required>
                <Input
                  value={data.resume_download_filename ?? ""}
                  onChange={(e) => onChange({ ...data, resume_download_filename: e.target.value })}
                  className="h-9 text-xs font-mono"
                />
              </FormField>
              <FormField label="Primary Email" required className="md:col-span-2">
                <Input
                  type="email"
                  value={data.email ?? ""}
                  onChange={(e) => onChange({ ...data, email: e.target.value })}
                  className="h-9 text-xs"
                />
              </FormField>
              <FormField label="Secondary Email" hint="Optional" className="md:col-span-2">
                <Input
                  type="email"
                  value={data.secondary_email ?? ""}
                  onChange={(e) => onChange({ ...data, secondary_email: e.target.value.trim() || null })}
                  placeholder="Not set"
                  className="h-9 text-xs"
                />
              </FormField>
            </div>
          </AccordionItem>

          <AccordionItem
            id="phone"
            icon={Phone}
            title="Phone Formats"
            description={data.phone?.display_spaced || data.phone?.e164 || "Phone formats used across resumes and forms"}
          >
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3.5">
              <FormField label="Country Code" required>
                <Input
                  value={data.phone?.country_code ?? ""}
                  onChange={(e) => onChange({ ...data, phone: { ...data.phone, country_code: e.target.value } })}
                  className="h-9 text-xs font-mono"
                />
              </FormField>
              <FormField label="National Number" required>
                <Input
                  type="tel"
                  value={data.phone?.national ?? ""}
                  onChange={(e) => onChange({ ...data, phone: { ...data.phone, national: e.target.value } })}
                  className="h-9 text-xs font-mono"
                />
              </FormField>
              <FormField label="E.164" required>
                <Input
                  type="tel"
                  value={data.phone?.e164 ?? ""}
                  onChange={(e) => onChange({ ...data, phone: { ...data.phone, e164: e.target.value } })}
                  className="h-9 text-xs font-mono"
                />
              </FormField>
              <FormField label="Display Hyphenated" required>
                <Input
                  type="tel"
                  value={data.phone?.display_hyphenated ?? ""}
                  onChange={(e) => onChange({ ...data, phone: { ...data.phone, display_hyphenated: e.target.value } })}
                  className="h-9 text-xs font-mono"
                />
              </FormField>
              <FormField label="Display Spaced" required>
                <Input
                  type="tel"
                  value={data.phone?.display_spaced ?? ""}
                  onChange={(e) => onChange({ ...data, phone: { ...data.phone, display_spaced: e.target.value } })}
                  className="h-9 text-xs font-mono"
                />
              </FormField>
            </div>
          </AccordionItem>

          <AccordionItem
            id="location"
            icon={MapPin}
            title="Current Location"
            description={data.current_location?.display || data.current_location?.city || "City, state, and country display labels"}
          >
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-3.5">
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
                    className="h-9 text-xs"
                  />
                </FormField>
              ))}
            </div>
          </AccordionItem>

          <AccordionItem
            id="links"
            icon={Link2}
            title="Canonical Links"
            description={Object.keys(data.links ?? {}).join(", ") || "Public profile URLs"}
            badge={<Badge variant="secondary" className="text-[10px]">{Object.keys(data.links ?? {}).length}</Badge>}
          >
            <div className="flex flex-wrap items-center justify-end gap-1.5 pb-1">
              <Input
                value={newLinkKey}
                onChange={(e) => setNewLinkKey(e.target.value)}
                placeholder="New link key (e.g. blog)"
                className="h-8 text-xs w-44 font-mono"
              />
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="h-8 text-xs"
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
                <Plus className="w-3.5 h-3.5 mr-1" />
                Add Link
              </Button>
            </div>
            <div className="grid grid-cols-1 gap-3">
              {Object.entries(data.links ?? {}).map(([key, link]) => (
                <div key={key} className="rounded-xl border border-border/60 bg-background/60 p-3.5 space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2 min-w-0">
                      <span className="text-xs font-bold capitalize">{link.label || key}</span>
                      <code className="text-[10px] font-mono text-muted-foreground">{key}</code>
                    </div>
                    <div className="flex items-center gap-1">
                      {link.url && link.url.startsWith("http") && (
                        <a
                          href={link.url}
                          target="_blank"
                          rel="noreferrer"
                          title="Open link"
                          className="inline-flex items-center gap-1 px-2 h-7 rounded-md border border-border bg-background hover:bg-muted text-[11px] text-indigo-600 dark:text-indigo-400"
                        >
                          Open <ExternalLink className="w-3 h-3" />
                        </a>
                      )}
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
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
                    <FormField label="URL" required>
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
          </AccordionItem>

          <AccordionItem
            id="summaries"
            icon={FileText}
            title="Professional Summaries"
            description={data.summary?.short_neutral ? `${data.summary.short_neutral.slice(0, 95)}${data.summary.short_neutral.length > 95 ? "…" : ""}` : "Master and short neutral bios"}
          >
            <FormField label="Master Summary" required>
              <Textarea
                value={data.summary?.master ?? ""}
                onChange={(e) => onChange({ ...data, summary: { ...data.summary, master: e.target.value } })}
                className="text-xs min-h-[110px] leading-relaxed"
              />
            </FormField>
            <FormField label="Short Neutral Summary" required>
              <Textarea
                value={data.summary?.short_neutral ?? ""}
                onChange={(e) => onChange({ ...data, summary: { ...data.summary, short_neutral: e.target.value } })}
                className="text-xs min-h-[85px] leading-relaxed"
              />
            </FormField>
          </AccordionItem>

          <ExtraFieldsAccordion
            data={data}
            knownKeys={IDENTITY_KNOWN_KEYS}
            onChange={(next) => onChange(next as IdentityData)}
          />

          <MetaEditorAccordion meta={data.meta} onChange={(meta) => onChange({ ...data, meta })} />
        </AccordionGroup>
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

        const addressSummary = [data.address?.city, data.address?.state, data.address?.country]
          .filter(Boolean)
          .join(", ");

        return (
          <div className="space-y-3">
            <div className="rounded-xl border border-border/70 bg-muted/30 px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
              <span className="flex items-center gap-2 min-w-0">
                <Lock className="w-3.5 h-3.5 text-indigo-500 shrink-0" />
                <span>
                  Salary and notice period are hidden by default. All other private information is shown normally.
                </span>
              </span>
              <Button type="button" size="xs" variant="outline" onClick={reveal.toggleAll} className="shrink-0">
                {reveal.globalRevealed ? <EyeOff className="w-3.5 h-3.5 mr-1" /> : <Eye className="w-3.5 h-3.5 mr-1" />}
                {reveal.globalRevealed ? "Hide Salary & Notice" : "Reveal Salary & Notice"}
              </Button>
            </div>

            <AccordionGroup>
              <AccordionItem
                id="compensation"
                icon={IndianRupee}
                title="Current Compensation (Salary)"
                description={`Currency: ${comp.currency || "INR"} · Values hidden by default`}
                badge={
                  ctcMismatch ? (
                    <Badge variant="destructive" className="text-[10px]">
                      Fixed + Variable mismatch
                    </Badge>
                  ) : (
                    <Badge variant="outline" className="text-[10px]">Hidden</Badge>
                  )
                }
              >
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3.5">
                  <FormField label="Currency">
                    <Input
                      value={comp.currency ?? "INR"}
                      onChange={(e) =>
                        onChange({ ...data, compensation_current: { ...comp, currency: e.target.value } })
                      }
                      className="h-9 text-xs font-mono"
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
                    <FormField key={key} label={label} hint="Click eye icon to view/edit">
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
              </AccordionItem>

              <AccordionItem
                id="availability"
                icon={CalendarClock}
                title="Availability & Notice Period"
                description={
                  [
                    data.availability?.is_immediate_joiner === true ? "Immediate Joiner" : null,
                    data.availability?.currently_employed === true
                      ? "Currently Employed"
                      : data.availability?.currently_employed === false
                        ? "Not Currently Employed"
                        : null,
                    "Notice period hidden by default",
                  ]
                    .filter(Boolean)
                    .join(" · ")
                }
                badge={
                  data.availability?.is_immediate_joiner === true ? (
                    <Badge className="text-[10px] bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30">
                      Immediate
                    </Badge>
                  ) : null
                }
              >
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3.5">
                  <FormField
                    label="Notice Period (Days)"
                    hint={
                      data.availability?.is_immediate_joiner === true
                        ? "Set to 0 (immediate joiner)"
                        : "Click eye icon to view/edit"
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
                  <FormField label="Last Working Day">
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
                      className="h-9 text-xs font-mono"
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
              </AccordionItem>

              <AccordionItem
                id="legal_address"
                icon={User}
                title="Legal Identity & Address"
                description={[data.legal_name, addressSummary].filter(Boolean).join(" · ") || "Legal name, date of birth, and address"}
              >
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3.5">
                  <FormField label="Legal Name">
                    <Input
                      value={data.legal_name ?? ""}
                      onChange={(e) => onChange({ ...data, legal_name: e.target.value || null })}
                      className="h-9 text-xs"
                    />
                  </FormField>
                  <FormField label="Date of Birth">
                    <Input
                      type="date"
                      value={data.date_of_birth ?? ""}
                      onChange={(e) => onChange({ ...data, date_of_birth: e.target.value || null })}
                      className="h-9 text-xs font-mono"
                    />
                  </FormField>
                  <FormField label="Address Line 1">
                    <Input
                      value={data.address?.line1 ?? ""}
                      onChange={(e) =>
                        onChange({ ...data, address: { ...data.address, line1: e.target.value || null } })
                      }
                      className="h-9 text-xs"
                    />
                  </FormField>
                  {(["city", "state", "postal_code", "country"] as const).map((field) => (
                    <FormField key={field} label={field.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase())}>
                      <Input
                        value={data.address?.[field] ?? ""}
                        onChange={(e) =>
                          onChange({ ...data, address: { ...data.address, [field]: e.target.value || null } })
                        }
                        className={field === "postal_code" ? "h-9 text-xs font-mono" : "h-9 text-xs"}
                      />
                    </FormField>
                  ))}
                </div>
              </AccordionItem>

              <AccordionItem
                id="eeo"
                icon={Globe}
                title="EEO Demographics"
                description="Voluntary demographic defaults for job application forms"
                badge={<Badge variant="secondary" className="text-[10px]">{Object.keys(data.eeo_demographics ?? {}).length}</Badge>}
              >
                <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
                  {Object.entries(data.eeo_demographics ?? {}).map(([key, eeo]) => (
                    <div key={key} className="rounded-xl border border-border/60 bg-background/60 p-3.5 space-y-2.5">
                      <div className="text-xs font-bold capitalize">{key.replace(/_/g, " ")}</div>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                        <FormField label="Value">
                          <Input
                            value={eeo.value ?? ""}
                            placeholder="Not set"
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
              </AccordionItem>

              <AccordionItem
                id="declarations"
                icon={CheckCircle2}
                title="Legal & Application Declarations"
                description="Work authorization, sponsorship, background checks, and standard compliance answers"
                badge={<Badge variant="secondary" className="text-[10px]">{Object.keys(data.declarations ?? {}).length}</Badge>}
              >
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
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5">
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
              </AccordionItem>

              <AccordionItem
                id="portal_accounts"
                icon={Briefcase}
                title="Portal Accounts"
                description={data.portal_accounts?.default_application_source || "Portal identifiers and default application source"}
              >
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
                  <FormField label="Cutshort Matches-For ID">
                    <Input
                      value={data.portal_accounts?.cutshort_matches_for_id ?? ""}
                      placeholder="Not set"
                      onChange={(e) =>
                        onChange({
                          ...data,
                          portal_accounts: {
                            ...data.portal_accounts,
                            cutshort_matches_for_id: e.target.value || null,
                          },
                        })
                      }
                      className="h-9 text-xs font-mono"
                    />
                  </FormField>
                  <FormField label="Default Application Source">
                    <Input
                      value={data.portal_accounts?.default_application_source ?? ""}
                      placeholder="Not set"
                      onChange={(e) =>
                        onChange({
                          ...data,
                          portal_accounts: {
                            ...data.portal_accounts,
                            default_application_source: e.target.value || null,
                          },
                        })
                      }
                      className="h-9 text-xs"
                    />
                  </FormField>
                </div>
              </AccordionItem>

              <AccordionItem
                id="sharing_policy"
                icon={Shield}
                title="Sharing Policy"
                description="Controls which private fields can be shared with Q&A, Email, and the frontend"
              >
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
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
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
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
              </AccordionItem>

              <ExtraFieldsAccordion
                data={data}
                knownKeys={PRIVATE_KNOWN_KEYS}
                onChange={(next) => onChange(next as PrivateData)}
              />

              <MetaEditorAccordion meta={data.meta} onChange={(meta) => onChange({ ...data, meta })} />
            </AccordionGroup>
          </div>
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
        const entries = data.entries ?? [];
        const updateEntry = (idx: number, next: EducationEntry) => {
          const copy = [...entries];
          copy[idx] = next;
          onChange({ ...data, entries: copy });
        };

        return (
          <div className="space-y-3">
            <div className="flex items-center justify-between gap-2">
              <div className="text-xs text-muted-foreground">
                {entries.length} education {entries.length === 1 ? "record" : "records"} · click an entry to expand and edit
              </div>
              <Button
                type="button"
                size="xs"
                variant="outline"
                onClick={() => {
                  const today = new Date().toISOString().slice(0, 10);
                  onChange({
                    ...data,
                    entries: [
                      ...entries,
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
            </div>

            <AccordionGroup>
              {entries.map((entry, idx) => (
                <AccordionItem
                  key={`${entry.id}-${idx}`}
                  id={`edu_${idx}_${entry.id}`}
                  icon={GraduationCap}
                  title={entry.degree_full || entry.degree_short || "New Education Entry"}
                  description={[entry.university || entry.institution, `${entry.start_date} – ${entry.end_date}`, entry.grade?.display].filter(Boolean).join(" · ")}
                  badge={<Badge variant={entry.status === "verified" ? "secondary" : "outline"} className="text-[10px]">{entry.status}</Badge>}
                  actions={
                    <Button
                      type="button"
                      size="icon-xs"
                      variant="ghost"
                      className="text-destructive hover:bg-destructive/10"
                      disabled={entries.length <= 1}
                      onClick={() => onChange({ ...data, entries: entries.filter((_, i) => i !== idx) })}
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </Button>
                  }
                >
                  <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
                    <FormField label="Degree Full">
                      <Input value={entry.degree_full} onChange={(e) => updateEntry(idx, { ...entry, degree_full: e.target.value })} className="h-9 text-xs" />
                    </FormField>
                    <FormField label="Degree Short">
                      <Input value={entry.degree_short} onChange={(e) => updateEntry(idx, { ...entry, degree_short: e.target.value })} className="h-9 text-xs" />
                    </FormField>
                    <FormField label="Degree Level">
                      <ShadcnSelect
                        value={entry.degree_level}
                        onValueChange={(v) => updateEntry(idx, { ...entry, degree_level: v as EducationEntry["degree_level"] })}
                        options={["high_school", "diploma", "bachelor", "master", "phd"]}
                        className="w-full"
                        ariaLabel="Degree Level"
                      />
                    </FormField>
                    <FormField label="Field of Study">
                      <Input value={entry.field_of_study} onChange={(e) => updateEntry(idx, { ...entry, field_of_study: e.target.value })} className="h-9 text-xs" />
                    </FormField>
                    <FormField label="Institution">
                      <Input value={entry.institution} onChange={(e) => updateEntry(idx, { ...entry, institution: e.target.value })} className="h-9 text-xs" />
                    </FormField>
                    <FormField label="University">
                      <Input value={entry.university} onChange={(e) => updateEntry(idx, { ...entry, university: e.target.value })} className="h-9 text-xs" />
                    </FormField>
                    <FormField label="Location">
                      <Input value={entry.location} onChange={(e) => updateEntry(idx, { ...entry, location: e.target.value })} className="h-9 text-xs" />
                    </FormField>
                    <FormField label="Entry ID">
                      <Input value={entry.id} onChange={(e) => updateEntry(idx, { ...entry, id: e.target.value })} className="h-9 text-xs font-mono" />
                    </FormField>
                    <FormField label="Start Date (YYYY-MM)">
                      <Input value={entry.start_date} onChange={(e) => updateEntry(idx, { ...entry, start_date: e.target.value })} className="h-9 text-xs font-mono" />
                    </FormField>
                    <FormField label="End Date (YYYY-MM)">
                      <Input value={entry.end_date} onChange={(e) => updateEntry(idx, { ...entry, end_date: e.target.value })} className="h-9 text-xs font-mono" />
                    </FormField>
                    <FormField label="Grade Value / Scale">
                      <div className="flex gap-1.5">
                        <Input
                          type="number"
                          step="any"
                          value={entry.grade.value}
                          onChange={(e) => updateEntry(idx, { ...entry, grade: { ...entry.grade, value: Number(e.target.value) } })}
                          className="h-9 text-xs font-mono"
                        />
                        <Input
                          type="number"
                          step="any"
                          value={entry.grade.scale}
                          onChange={(e) => updateEntry(idx, { ...entry, grade: { ...entry.grade, scale: Number(e.target.value) } })}
                          className="h-9 text-xs font-mono w-20"
                        />
                      </div>
                    </FormField>
                    <FormField label="Grade Display">
                      <Input
                        value={entry.grade.display}
                        onChange={(e) => updateEntry(idx, { ...entry, grade: { ...entry.grade, display: e.target.value } })}
                        className="h-9 text-xs"
                      />
                    </FormField>
                  </div>

                  <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                    <FormField label="Degree Options (form aliases)">
                      <TagListEditor values={entry.degree_options ?? []} onChange={(v) => updateEntry(idx, { ...entry, degree_options: v })} />
                    </FormField>
                    <FormField label="Field Options (form aliases)">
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
                        onValueChange={(v) => updateEntry(idx, { ...entry, status: v as EducationEntry["status"] })}
                        options={["verified", "unverified", "draft", "deprecated"]}
                        className="w-full"
                        ariaLabel="Status"
                      />
                    </FormField>
                    <FormField label="Last Verified">
                      <Input type="date" value={entry.last_verified} onChange={(e) => updateEntry(idx, { ...entry, last_verified: e.target.value })} className="h-9 text-xs font-mono" />
                    </FormField>
                    <FormField label="Source">
                      <Input value={entry.source} onChange={(e) => updateEntry(idx, { ...entry, source: e.target.value })} className="h-9 text-xs" />
                    </FormField>
                  </div>
                </AccordionItem>
              ))}

              <ExtraFieldsAccordion
                data={data}
                knownKeys={["meta", "entries"]}
                onChange={(next) => onChange(next as EducationData)}
              />

              <MetaEditorAccordion meta={data.meta} onChange={(meta) => onChange({ ...data, meta })} />
            </AccordionGroup>
          </div>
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
        <AccordionGroup>
          <AccordionItem
            id="work_modes"
            icon={Briefcase}
            title="Employment Types & Work Modes"
            description={[
              (data.employment_types ?? []).join(", "),
              data.work_modes?.preferred ? `Preferred: ${data.work_modes.preferred}` : null,
            ]
              .filter(Boolean)
              .join(" · ")}
          >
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
                  onChange={(e) => onChange({ ...data, work_modes: { ...data.work_modes, preferred: e.target.value } })}
                  className="h-9 text-xs"
                />
              </FormField>
              <ToggleRow
                label="Remote (India)"
                checked={data.work_modes?.remote_india}
                onChange={(v) => onChange({ ...data, work_modes: { ...data.work_modes, remote_india: Boolean(v) } })}
              />
              <ToggleRow
                label="Remote (International)"
                checked={data.work_modes?.remote_international}
                onChange={(v) => onChange({ ...data, work_modes: { ...data.work_modes, remote_international: Boolean(v) } })}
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
          </AccordionItem>

          <AccordionItem
            id="locations"
            icon={MapPin}
            title="Locations & Relocation"
            description={(data.locations?.preferred_cities ?? []).join(", ") || "Preferred cities and relocation options"}
          >
            <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
              <ToggleRow
                label="Open to Anywhere in India"
                checked={data.locations?.open_to_anywhere_in_india}
                onChange={(v) => onChange({ ...data, locations: { ...data.locations, open_to_anywhere_in_india: Boolean(v) } })}
              />
              <ToggleRow
                label="Willing to Relocate (India)"
                checked={data.locations?.willing_to_relocate_india}
                onChange={(v) => onChange({ ...data, locations: { ...data.locations, willing_to_relocate_india: Boolean(v) } })}
              />
              <ToggleRow
                label="Allowed Non-India Remote"
                checked={data.locations?.allowed_non_india_remote}
                onChange={(v) => onChange({ ...data, locations: { ...data.locations, allowed_non_india_remote: Boolean(v) } })}
              />
            </div>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <FormField label="Preferred Cities">
                <TagListEditor
                  values={data.locations?.preferred_cities ?? []}
                  onChange={(v) => onChange({ ...data, locations: { ...data.locations, preferred_cities: v } })}
                />
              </FormField>
              <FormField label="Excluded Cities">
                <TagListEditor
                  values={data.locations?.explicit_no_cities ?? []}
                  onChange={(v) => onChange({ ...data, locations: { ...data.locations, explicit_no_cities: v } })}
                />
              </FormField>
              <FormField label="Excluded States">
                <TagListEditor
                  values={data.locations?.explicit_no_states ?? []}
                  onChange={(v) => onChange({ ...data, locations: { ...data.locations, explicit_no_states: v } })}
                />
              </FormField>
            </div>
          </AccordionItem>

          <AccordionItem
            id="comp_pref"
            icon={IndianRupee}
            title="Compensation Preference"
            description={data.compensation_preference?.accepts_unpaid ? "Open to unpaid roles" : "Paid roles only"}
          >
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
                  className="h-9 text-xs"
                />
              </FormField>
            </div>
          </AccordionItem>

          <AccordionItem
            id="willingness"
            icon={CheckCircle2}
            title="Willingness & Consents"
            description={data.willingness?.english_proficiency ? `English: ${data.willingness.english_proficiency}` : "Travel, background check, and consent defaults"}
          >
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
                  onChange={(v) => onChange({ ...data, willingness: { ...(data.willingness ?? {}), [k]: Boolean(v) } })}
                />
              ))}
              <FormField label="English Proficiency">
                <Input
                  value={data.willingness?.english_proficiency ?? ""}
                  onChange={(e) =>
                    onChange({ ...data, willingness: { ...(data.willingness ?? {}), english_proficiency: e.target.value } })
                  }
                  className="h-9 text-xs"
                />
              </FormField>
            </div>
          </AccordionItem>

          <AccordionItem
            id="ratings"
            icon={Sliders}
            title="Self Ratings"
            description={[
              data.self_ratings?.primary_area,
              data.self_ratings?.scale_1_to_10 ? `${data.self_ratings.scale_1_to_10}/10` : null,
            ]
              .filter(Boolean)
              .join(" · ") || "Default ratings for application forms"}
          >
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
                  className="h-9 text-xs font-mono"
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
                  className="h-9 text-xs font-mono"
                />
              </FormField>
              <FormField label="Primary Area">
                <Input
                  value={data.self_ratings?.primary_area ?? ""}
                  onChange={(e) => onChange({ ...data, self_ratings: { ...(data.self_ratings ?? {}), primary_area: e.target.value } })}
                  className="h-9 text-xs"
                />
              </FormField>
              <FormField label="Secondary Area">
                <Input
                  value={data.self_ratings?.secondary_area ?? ""}
                  onChange={(e) => onChange({ ...data, self_ratings: { ...(data.self_ratings ?? {}), secondary_area: e.target.value } })}
                  className="h-9 text-xs"
                />
              </FormField>
            </div>
          </AccordionItem>

          <AccordionItem
            id="portal_defaults"
            icon={FileText}
            title="Portal Default Answers"
            description="Reusable answers for common application questions"
          >
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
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
                <FormField key={key} label={key.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase())}>
                  <Textarea
                    value={String((data.portal_defaults as Record<string, unknown>)?.[key] ?? "")}
                    onChange={(e) =>
                      onChange({ ...data, portal_defaults: { ...(data.portal_defaults ?? {}), [key]: e.target.value } })
                    }
                    className="text-xs min-h-[75px] leading-relaxed"
                  />
                </FormField>
              ))}
            </div>
          </AccordionItem>

          <AccordionItem
            id="likes_dislikes"
            icon={Heart}
            title="Likes & Dislikes"
            description={`${data.likes?.length ?? 0} likes · ${data.dislikes?.length ?? 0} dislikes`}
          >
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
              <FormField label="Explicit Likes">
                <TagListEditor splitOnComma={false} values={data.likes ?? []} onChange={(v) => onChange({ ...data, likes: v })} />
              </FormField>
              <FormField label="Explicit Dislikes">
                <TagListEditor splitOnComma={false} values={data.dislikes ?? []} onChange={(v) => onChange({ ...data, dislikes: v })} />
              </FormField>
            </div>
          </AccordionItem>

          <ExtraFieldsAccordion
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

          <MetaEditorAccordion meta={data.meta} onChange={(meta) => onChange({ ...data, meta })} />
        </AccordionGroup>
      )}
    />
  );
}
