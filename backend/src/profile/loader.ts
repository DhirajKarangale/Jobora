import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import type {
  EducationEntry,
  ExperienceRole,
  ProfileBundle,
  PublicProfileSnapshot,
  TrackSpec,
} from "./types.ts";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, "../../..");

let cachedSig = "";
let cachedBundle: ProfileBundle | null = null;

export function getProfileRoot(): string {
  const envOverride = process.env.JOBORA_PROFILE_DIR?.trim();
  if (envOverride) return path.resolve(envOverride);
  return path.join(REPO_ROOT, "profile");
}

function readJson<T>(filePath: string): T {
  if (!fs.existsSync(filePath)) {
    throw new Error(`Centralized profile file missing: ${filePath}`);
  }
  return JSON.parse(fs.readFileSync(filePath, "utf-8")) as T;
}

function getTrackedPaths(root: string, manifest: ProfileBundle["manifest"]): Array<{ rel: string; abs: string }> {
  const entries: Array<{ rel: string; abs: string }> = [
    { rel: "manifest.json", abs: path.join(root, "manifest.json") },
  ];
  for (const rel of Object.values(manifest.files.core)) {
    entries.push({ rel: rel.replace(/\\/g, "/"), abs: path.join(root, rel) });
  }
  for (const rel of Object.values(manifest.files.rules)) {
    entries.push({ rel: rel.replace(/\\/g, "/"), abs: path.join(root, rel) });
  }
  for (const rel of Object.values(manifest.files.templates?.resume ?? {})) {
    entries.push({ rel: rel.replace(/\\/g, "/"), abs: path.join(root, rel) });
  }
  return entries.sort((a, b) => (a.rel < b.rel ? -1 : a.rel > b.rel ? 1 : 0));
}

function computeSigAndHash(entries: Array<{ rel: string; abs: string }>): { sig: string; hash: string } {
  const sigParts: string[] = [];
  const hasher = crypto.createHash("sha256");
  for (const { rel, abs } of entries) {
    hasher.update(rel, "utf-8");
    hasher.update("\n", "utf-8");
    if (fs.existsSync(abs)) {
      const st = fs.statSync(abs);
      sigParts.push(`${rel}:${st.mtimeMs}:${st.size}`);
      hasher.update(fs.readFileSync(abs));
    } else {
      sigParts.push(`${rel}:missing`);
      hasher.update("<MISSING>", "utf-8");
    }
    hasher.update("\n", "utf-8");
  }
  return { sig: sigParts.join("|"), hash: hasher.digest("hex") };
}

export function loadProfileBundle(forceReload = false): ProfileBundle {
  const root = getProfileRoot();
  const manifestPath = path.join(root, "manifest.json");
  const manifest = readJson<ProfileBundle["manifest"]>(manifestPath);
  const tracked = getTrackedPaths(root, manifest);
  const { sig, hash } = computeSigAndHash(tracked);

  if (!forceReload && cachedBundle && cachedSig === sig) {
    return cachedBundle;
  }

  const core = manifest.files.core;
  const rules = manifest.files.rules;

  const bundle: ProfileBundle = {
    root,
    profileHash: hash,
    manifest,
    identity: readJson(path.join(root, core.identity)),
    private: readJson(path.join(root, core.private)),
    experience: readJson(path.join(root, core.experience)),
    projects: readJson(path.join(root, core.projects)),
    skills: readJson(path.join(root, core.skills)),
    education: readJson(path.join(root, core.education)),
    achievements: readJson(path.join(root, core.achievements)),
    preferences: readJson(path.join(root, core.preferences)),
    job_rules: readJson(path.join(root, rules.job_rules)),
    tracks: readJson(path.join(root, rules.tracks)),
    auto_apply_rules: readJson(path.join(root, rules.auto_apply_rules)),
    communication_rules: readJson(path.join(root, rules.communication_rules)),
    resume_layout_rules: readJson(path.join(root, rules.resume_layout_rules)),
    workflow_policies: readJson(path.join(root, rules.workflow_policies)),
  };

  cachedSig = sig;
  cachedBundle = bundle;
  return bundle;
}

export function getTracksOrdered(bundle?: ProfileBundle): TrackSpec[] {
  const b = bundle ?? loadProfileBundle();
  return Object.values(b.tracks.tracks).sort((a, bTrack) => a.priority - bTrack.priority);
}

export function getFallbackTrack(bundle?: ProfileBundle): string {
  return (bundle ?? loadProfileBundle()).tracks.fallback_track;
}

export function getResumeDownloadFilename(bundle?: ProfileBundle): string {
  return (bundle ?? loadProfileBundle()).identity.resume_download_filename;
}

export function getEducationEntry(bundle?: ProfileBundle): EducationEntry {
  const b = bundle ?? loadProfileBundle();
  if (!b.education.entries.length) {
    throw new Error("profile/core/education.json has no education entries.");
  }
  return b.education.entries[0];
}

export function getExperienceRoles(bundle?: ProfileBundle): ExperienceRole[] {
  return (bundle ?? loadProfileBundle()).experience.roles;
}

export function getPrimaryRole(bundle?: ProfileBundle): ExperienceRole {
  const roles = getExperienceRoles(bundle);
  return roles.find((r) => !r.is_internship) ?? roles[0];
}

export function getBlacklistedCompanyAliases(bundle?: ProfileBundle): string[] {
  const b = bundle ?? loadProfileBundle();
  return b.job_rules.blacklisted_companies.flatMap((c) => c.aliases);
}

export function isBlacklistedCompanyFromProfile(
  companyName: string | null | undefined,
  bundle?: ProfileBundle,
): boolean {
  if (!companyName) return false;
  const normalized = String(companyName).toLowerCase().replace(/[-_]/g, " ").trim();
  const aliases = getBlacklistedCompanyAliases(bundle);
  return aliases.some((alias) => {
    const clean = alias.toLowerCase().trim();
    if (!clean) return false;
    const escaped = clean.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    return new RegExp(`(?<![a-z0-9])${escaped}(?![a-z0-9])`, "i").test(normalized);
  });
}

export function getPortalSearchUrls(bundle?: ProfileBundle) {
  const b = bundle ?? loadProfileBundle();
  const ps = b.job_rules.portal_search;
  const cs = ps.cutshort;
  const matchesFor = b.private.portal_accounts.cutshort_matches_for_id;
  const cutshortUrl = cs
    ? `https://cutshort.io/profile/all-jobs?${matchesFor ? `matchesfor=${encodeURIComponent(matchesFor)}&` : ""}minsal=${cs.min_salary_inr}&salaryCurrency=${cs.salary_currency}&minexp=${cs.min_exp}&maxexp=${cs.max_exp}&roletype=${cs.role_type}`
    : "https://cutshort.io/profile/all-jobs";

  return {
    linkedinJobPrefix: ps.linkedin?.job_url_prefix ?? "https://www.linkedin.com/jobs/view/",
    linkedinSearchUrl: ps.linkedin?.search_url ?? "",
    linkedinEasyApplySearchUrl: ps.linkedin?.easy_apply_search_url ?? "",
    instahyreSearchUrl: ps.instahyre?.search_url ?? "",
    wellfoundJobPrefix: ps.wellfound?.job_url_prefix ?? "https://wellfound.com/jobs?job_listing_slug=",
    wellfoundSearchUrl: ps.wellfound?.search_url ?? "",
    naukriJobPrefix: ps.naukri?.job_url_prefix ?? "https://www.naukri.com/job-listings-",
    naukriSearchUrl: ps.naukri?.search_url_template ?? "",
    cutshortSearchUrl: cutshortUrl,
    cutshortJobPrefix: cs?.job_url_prefix ?? "https://cutshort.io/job/",
  };
}

export function getPublicProfileSnapshot(bundle?: ProfileBundle): PublicProfileSnapshot {
  const b = bundle ?? loadProfileBundle();
  const links: PublicProfileSnapshot["links"] = {};
  for (const [k, entry] of Object.entries(b.identity.links)) {
    if (entry.include_in_resume_header || entry.include_in_email_signature) {
      links[k] = { url: entry.url, display: entry.display, label: entry.label };
    }
  }
  return {
    display_name: b.identity.display_name,
    preferred_first_name: b.identity.preferred_first_name,
    initials: b.identity.initials,
    current_location: b.identity.current_location.display,
    resume_download_filename: b.identity.resume_download_filename,
    links,
    tracks: getTracksOrdered(b).map((t) => ({
      id: t.id,
      display_name: t.display_name,
      priority: t.priority,
      is_fallback: t.id === b.tracks.fallback_track,
    })),
    fallback_track: b.tracks.fallback_track,
    profile_hash: b.profileHash,
  };
}

export function getProfileHealth(bundle?: ProfileBundle): {
  ok: boolean;
  profile_hash: string | null;
  errors: string[];
  warnings: string[];
  missing_private_fields: string[];
} {
  const errors: string[] = [];
  const warnings: string[] = [];
  const missingPrivate: string[] = [];

  let b: ProfileBundle;
  try {
    b = bundle ?? loadProfileBundle();
  } catch (err) {
    return {
      ok: false,
      profile_hash: null,
      errors: [err instanceof Error ? err.message : String(err)],
      warnings,
      missing_private_fields: missingPrivate,
    };
  }

  // Verify ALL manifest-declared core, rules, and resume template files exist and parse cleanly
  const allJsonChecks: Array<[string, string]> = [];
  for (const [k, rel] of Object.entries(b.manifest.files.core)) {
    if (rel.endsWith(".json")) allJsonChecks.push([k, rel]);
  }
  for (const [k, rel] of Object.entries(b.manifest.files.rules)) {
    if (rel.endsWith(".json")) allJsonChecks.push([k, rel]);
  }
  for (const [k, rel] of Object.entries(b.manifest.files.templates?.resume ?? {})) {
    const abs = path.join(b.root, rel);
    if (!fs.existsSync(abs)) {
      errors.push(`Missing resume template for track '${k}': ${rel}`);
    }
  }

  const maxAgeDays = b.workflow_policies.staleness_thresholds.max_verified_age_days;
  const now = Date.now();
  for (const [name, rel] of allJsonChecks) {
    const abs = path.join(b.root, rel);
    if (!fs.existsSync(abs)) {
      errors.push(`Missing profile JSON '${name}': ${rel}`);
      continue;
    }
    try {
      const parsed = JSON.parse(fs.readFileSync(abs, "utf-8")) as { meta?: { last_verified?: string } };
      const dateStr = parsed?.meta?.last_verified;
      if (dateStr) {
        const ms = Date.parse(dateStr);
        if (!Number.isNaN(ms)) {
          const ageDays = Math.floor((now - ms) / 86_400_000);
          if (ageDays > maxAgeDays) {
            warnings.push(`${name} last_verified ${dateStr} is ${ageDays} days old (> ${maxAgeDays}).`);
          }
        }
      }
    } catch (err) {
      errors.push(`Invalid JSON in '${rel}': ${err instanceof Error ? err.message : String(err)}`);
    }
  }

  if (!b.tracks.tracks[b.tracks.fallback_track]) {
    errors.push(`tracks.fallback_track '${b.tracks.fallback_track}' missing from tracks.tracks.`);
  }

  // Cross-file integrity: proof links, project URLs, skill_ids, metric_refs
  const projectIds = new Set(b.projects.projects.map((p) => p.id));
  const metricKeys = new Set(Object.keys(b.achievements.metrics ?? {}));
  const ownedSkillIds = new Set(b.skills.owned_skills.map((s) => s.id));

  for (const [tid, spec] of Object.entries(b.tracks.tracks)) {
    for (const pid of spec.default_proof_link_ids ?? []) {
      if (!projectIds.has(pid)) errors.push(`Track '${tid}' references unknown default_proof_link_id '${pid}'.`);
    }
  }
  for (const p of b.projects.projects) {
    if (!p.urls?.[p.primary_url_key]) {
      errors.push(`Project '${p.id}' primary_url_key '${p.primary_url_key}' missing from urls.`);
    }
    for (const mk of p.metric_refs ?? []) {
      if (!metricKeys.has(mk)) errors.push(`Project '${p.id}' references unknown metric '${mk}'.`);
    }
    for (const sid of p.skill_ids ?? []) {
      if (!ownedSkillIds.has(sid)) errors.push(`Project '${p.id}' references unknown skill_id '${sid}'.`);
    }
    for (const h of p.highlights ?? []) {
      for (const sid of h.skill_ids ?? []) {
        if (!ownedSkillIds.has(sid)) errors.push(`Project highlight '${h.id}' references unknown skill_id '${sid}'.`);
      }
    }
  }
  for (const ach of b.achievements.items ?? []) {
    for (const mk of ach.metric_refs ?? []) {
      if (!metricKeys.has(mk)) errors.push(`Achievement '${ach.id}' references unknown metric '${mk}'.`);
    }
  }
  for (const role of b.experience.roles) {
    for (const sysItem of role.systems ?? []) {
      for (const sid of sysItem.skill_ids ?? []) {
        if (!ownedSkillIds.has(sid)) errors.push(`Experience system '${sysItem.id}' references unknown skill_id '${sid}'.`);
      }
      for (const bl of sysItem.bullets ?? []) {
        for (const sid of bl.skill_ids ?? []) {
          if (!ownedSkillIds.has(sid)) errors.push(`Experience bullet '${bl.id}' references unknown skill_id '${sid}'.`);
        }
        for (const mk of bl.metric_refs ?? []) {
          if (!metricKeys.has(mk)) errors.push(`Experience bullet '${bl.id}' references unknown metric '${mk}'.`);
        }
      }
      for (const eb of sysItem.evidence_blocks ?? []) {
        for (const mk of eb.metric_refs ?? []) {
          if (!metricKeys.has(mk)) errors.push(`Evidence block '${eb.id}' references unknown metric '${mk}'.`);
        }
      }
    }
  }

  // Owned vs non-owned skill conflict check + parser-artifact guard
  const ownedTokens = new Set<string>();
  for (const sk of b.skills.owned_skills) {
    ownedTokens.add(sk.canonical.trim().toLowerCase());
    for (const a of sk.aliases) ownedTokens.add(a.trim().toLowerCase());
    const canon = sk.canonical.trim();
    if (/^\d+$/.test(canon) || canon === "17 / 21" || canon.startsWith("100+ LeetCode")) {
      errors.push(`Suspicious parser-artifact owned_skill detected: id='${sk.id}', canonical='${canon}'.`);
    }
  }
  const skillConflicts = b.skills.known_non_owned_skills.filter((s) => ownedTokens.has(s.trim().toLowerCase()));
  if (skillConflicts.length > 0) {
    errors.push(`Owned skills conflict with known_non_owned_skills: ${skillConflicts.join(", ")}`);
  }

  // Stale superseded metric scan & template character bounds check
  const staleMetrics = b.achievements.superseded_metrics ?? [];
  for (const [k, rel] of Object.entries(b.manifest.files.core)) {
    if (k === "achievements" || !rel.endsWith(".json")) continue;
    const abs = path.join(b.root, rel);
    if (!fs.existsSync(abs)) continue;
    const raw = fs.readFileSync(abs, "utf-8");
    for (const stale of staleMetrics) {
      if (raw.includes(stale)) errors.push(`Stale superseded metric '${stale}' found in ${rel}.`);
    }
  }
  const layoutBounds = (b.resume_layout_rules as { bounds?: Record<string, number> }).bounds ?? {};
  const summaryMax = layoutBounds.summary_max_chars;
  const techMax = layoutBounds.tech_stack_max_chars;
  const achMax = layoutBounds.achievement_max_chars;
  for (const [, rel] of Object.entries(b.manifest.files.templates?.resume ?? {})) {
    const abs = path.join(b.root, rel);
    if (!fs.existsSync(abs)) continue;
    const tex = fs.readFileSync(abs, "utf-8");
    for (const stale of staleMetrics) {
      if (tex.includes(stale)) errors.push(`Stale metric '${stale}' found in template ${rel}.`);
    }
    if (summaryMax) {
      for (const m of tex.matchAll(/Summary:\s*(.*?)\}/g)) {
        const s = `Summary: ${m[1]}`;
        if (s.length > summaryMax) errors.push(`Template ${rel} Summary exceeds ${summaryMax} chars (${s.length}).`);
      }
    }
    if (techMax) {
      for (const m of tex.matchAll(/\\subsection\{\\href\{[^}]+\}\{\\underLine\{([^}]+)\}\}\s*\\normalfont\\small\s*\((\d{4})\)\s*-\s*([^}]+)\}/g)) {
        if (m[3].trim().length > techMax) errors.push(`Template ${rel} project '${m[1]}' tech_stack exceeds ${techMax} chars.`);
      }
    }
    if (achMax) {
      const am = tex.match(/\\section\{ACHIEVEMENTS\}([\s\S]*?)\\section\{/);
      if (am) {
        for (const m of am[1].matchAll(/\\item\s+(.*)/g)) {
          const vis = m[1]
            .replace(/\\href\{[^}]+\}\{([^}]+)\}/g, "$1")
            .replace(/\\(?:textbf|underLine|emph|textit)\{([^}]+)\}/g, "$1")
            .replace(/\\(?:textbf|underLine|emph|textit)\{([^}]+)\}/g, "$1")
            .replace(/\\%/g, "%")
            .replace(/\\&/g, "&")
            .trim();
          if (vis.length > achMax) errors.push(`Template ${rel} achievement exceeds ${achMax} chars (${vis.length}).`);
        }
      }
    }
  }

  // Lightweight schema required-key & root-object verification across all 14 schemas
  for (const [k, rel] of allJsonChecks) {
    const schemaPath = path.join(b.root, "schemas", `${k}.schema.json`);
    const dataPath = path.join(b.root, rel);
    if (!fs.existsSync(schemaPath) || !fs.existsSync(dataPath)) continue;
    try {
      const schema = JSON.parse(fs.readFileSync(schemaPath, "utf-8")) as { required?: string[]; type?: string };
      const data = JSON.parse(fs.readFileSync(dataPath, "utf-8")) as Record<string, unknown>;
      if (schema.type === "object" && (typeof data !== "object" || data === null || Array.isArray(data))) {
        errors.push(`Schema violation (${rel}): root must be an object.`);
      } else if (Array.isArray(schema.required)) {
        for (const reqKey of schema.required) {
          if (!(reqKey in data)) errors.push(`Schema violation (${rel}): missing required key '${reqKey}'.`);
        }
      }
    } catch {
      // JSON parse errors already reported above
    }
  }

  // Check *.example.json templates contain no real PII
  const coreDir = path.join(b.root, "core");
  if (fs.existsSync(coreDir)) {
    for (const fname of fs.readdirSync(coreDir).filter((f) => f.endsWith(".example.json"))) {
      const raw = fs.readFileSync(path.join(coreDir, fname), "utf-8");
      if (b.identity.email && raw.includes(b.identity.email)) errors.push(`PII leak in ${fname}: real email.`);
      if (b.identity.phone.national && raw.includes(b.identity.phone.national)) errors.push(`PII leak in ${fname}: real phone.`);
      if (b.private.date_of_birth && raw.includes(b.private.date_of_birth)) errors.push(`PII leak in ${fname}: real DOB.`);
      if (b.private.address.postal_code && raw.includes(b.private.address.postal_code)) errors.push(`PII leak in ${fname}: real postal_code.`);
    }
  }

  // Geo consistency & current-location alignment check
  const curLocRule = b.auto_apply_rules.rules.find((r) => r.id === "geo_current_pune_mh");
  if (curLocRule && !curLocRule.pattern.toLowerCase().includes(b.identity.current_location.city.toLowerCase())) {
    warnings.push(`geo_current_pune_mh pattern does not mention identity.current_location.city ('${b.identity.current_location.city}').`);
  }

  // Compensation, availability & role-date consistency
  const avail = b.private.availability;
  if (avail.is_immediate_joiner === true && (avail.notice_period_days ?? 0) > 0) {
    errors.push("Contradiction: is_immediate_joiner=true while notice_period_days > 0.");
  }
  const comp = b.private.compensation_current;
  if (
    comp.annual_ctc_inr !== null &&
    comp.fixed_inr !== null &&
    comp.variable_inr !== null &&
    Math.abs(comp.fixed_inr + comp.variable_inr - comp.annual_ctc_inr) > 1
  ) {
    errors.push("Compensation mismatch: fixed_inr + variable_inr != annual_ctc_inr.");
  }
  for (const role of b.experience.roles) {
    if (!role.is_current && role.end_date && role.end_date < role.start_date) {
      errors.push(`Role '${role.id}' end_date precedes start_date.`);
    }
  }

  // Geo consistency & canonical phone/URL checks
  const prefCities = new Set(b.preferences.locations.preferred_cities.map((c) => c.toLowerCase()));
  const noCities = b.preferences.locations.explicit_no_cities.map((c) => c.toLowerCase()).filter((c) => prefCities.has(c));
  if (noCities.length > 0) {
    errors.push(`Geo contradiction: cities in both preferred_cities and explicit_no_cities: ${noCities.join(", ")}`);
  }
  const kochiRule = b.auto_apply_rules.rules.find((r) => r.id === "geo_kochi_ernakulam");
  const keralaRule = b.auto_apply_rules.rules.find((r) => r.id === "geo_kerala");
  if (kochiRule && keralaRule && kochiRule.text_value !== keralaRule.text_value) {
    errors.push("Geo rule contradiction: geo_kochi_ernakulam != geo_kerala.");
  }
  if (b.identity.phone.display_hyphenated !== `${b.identity.phone.country_code}-${b.identity.phone.national}`) {
    errors.push("identity.phone.display_hyphenated does not match country_code-national.");
  }
  const linkedin = b.identity.links.linkedin;
  if (linkedin && linkedin.url !== linkedin.url.toLowerCase()) {
    warnings.push(`LinkedIn URL is not lowercase canonical: ${linkedin.url}`);
  }
  const portfolio = b.identity.links.portfolio;
  if (portfolio && portfolio.url.endsWith("/")) {
    warnings.push(`Portfolio URL has trailing slash: ${portfolio.url}`);
  }

  // Auto-apply regex compilation, rule ordering, notice options & blind-Yes honesty guard
  const blindYesSubs = [
    "bayesian",
    "rare-event",
    "sparse",
    "have\\s+you\\s+(?:worked|used|developed",
    "do\\s+you\\s+(?:know|possess",
    "hands-on\\s+experience",
    "external\\s+help",
    "qualification|requirement|criteria",
  ];
  const ruleIds = b.auto_apply_rules.rules.map((r) => r.id);
  const comfortIdx = ruleIds.indexOf("pref_comfortable_generic");
  if (comfortIdx !== -1) {
    for (const mustPrecede of ["geo_kochi_ernakulam", "geo_kerala", "geo_willing_to_relocate", "ctc_within_budget_range"]) {
      const mIdx = ruleIds.indexOf(mustPrecede);
      if (mIdx > comfortIdx) {
        errors.push(`Auto-apply ordering bug: pref_comfortable_generic shadows ${mustPrecede}.`);
      }
    }
  }
  const noticeRule = b.auto_apply_rules.rules.find((r) => r.id === "availability_notice_period_days");
  if (noticeRule && avail.is_immediate_joiner === false) {
    if ((noticeRule.preferred_options ?? []).some((o) => /immediate/i.test(o))) {
      errors.push("availability_notice_period_days.preferred_options must not include Immediate when is_immediate_joiner=false.");
    }
  }
  for (const rule of b.auto_apply_rules.rules) {
    try {
      new RegExp(rule.pattern, "i");
    } catch (err) {
      errors.push(`auto_apply rule '${rule.id}' has invalid regex: ${err instanceof Error ? err.message : String(err)}`);
    }
    if ((rule.verification_policy === "static_policy" || rule.verification_policy === "verified_fact") && String(rule.text_value ?? "").trim().toLowerCase() === "yes") {
      const patLow = rule.pattern.toLowerCase();
      for (const bad of blindYesSubs) {
        if (patLow.includes(bad)) {
          errors.push(`Auto-apply honesty violation: rule '${rule.id}' blindly returns Yes for '${bad}'.`);
        }
      }
    }
  }

  if (!b.private.legal_name) missingPrivate.push("legal_name");
  if (!b.private.date_of_birth) missingPrivate.push("date_of_birth");
  if (!b.private.address.line1) missingPrivate.push("address.line1");
  if (!b.private.address.postal_code) missingPrivate.push("address.postal_code");
  if (b.private.compensation_current.annual_ctc_inr === null) missingPrivate.push("compensation_current.annual_ctc_inr");
  if (b.private.compensation_current.fixed_inr === null) missingPrivate.push("compensation_current.fixed_inr");
  if (b.private.compensation_current.variable_inr === null) missingPrivate.push("compensation_current.variable_inr");
  if (b.private.compensation_current.monthly_in_hand_inr === null) missingPrivate.push("compensation_current.monthly_in_hand_inr");
  if (b.private.availability.notice_period_days === null) missingPrivate.push("availability.notice_period_days");
  if (!b.private.availability.last_working_day) missingPrivate.push("availability.last_working_day");
  if (!b.job_rules.portal_search.expected_ctc) missingPrivate.push("expected_ctc");
  const hasMissingEeo = Object.values(b.private.eeo_demographics ?? {}).some((e) => !e?.value);
  if (hasMissingEeo) missingPrivate.push("eeo_demographics");

  if (b.private.availability.last_working_day) {
    const lwdMs = Date.parse(b.private.availability.last_working_day);
    if (!Number.isNaN(lwdMs)) {
      const daysLeft = Math.floor((lwdMs - now) / 86_400_000);
      if (daysLeft < 0) {
        warnings.push(`last_working_day (${b.private.availability.last_working_day}) has passed.`);
      } else if (daysLeft <= b.workflow_policies.staleness_thresholds.warn_lwd_days_before) {
        warnings.push(`last_working_day (${b.private.availability.last_working_day}) is in ${daysLeft} days.`);
      }
    }
  }

  return {
    ok: errors.length === 0,
    profile_hash: b.profileHash,
    errors,
    warnings,
    missing_private_fields: missingPrivate,
  };
}
