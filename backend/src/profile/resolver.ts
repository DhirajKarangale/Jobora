import type { ProfileBundle, ResolvedAutoApplyRule } from "./types.ts";
import { loadProfileBundle } from "./loader.ts";

function inclusiveMonths(startYm: string, endYm: string | null, asOf: Date): number {
  const [sy, sm] = startYm.split("-").map(Number);
  const ey = endYm ? Number(endYm.split("-")[0]) : asOf.getFullYear();
  const em = endYm ? Number(endYm.split("-")[1]) : asOf.getMonth() + 1;
  return Math.max(0, (ey - sy) * 12 + (em - sm) + 1);
}

export function computeExperienceSummary(bundle?: ProfileBundle, asOf = new Date()) {
  const b = bundle ?? loadProfileBundle();
  let fullTimeMonths = 0;
  let internshipMonths = 0;
  let effectiveMonths = 0;

  for (const role of b.experience.roles) {
    const months = inclusiveMonths(role.start_date, role.is_current ? null : role.end_date, asOf);
    effectiveMonths += months * role.yoe_weight;
    if (role.is_internship) internshipMonths += months;
    else fullTimeMonths += months;
  }

  return {
    full_time_months: fullTimeMonths,
    full_time_years_int: Math.floor(fullTimeMonths / 12),
    additional_months: fullTimeMonths % 12,
    internship_months: internshipMonths,
    effective_years: Number((effectiveMonths / 12).toFixed(2)),
  };
}

export function expandCityAliases(terms: string[], bundle?: ProfileBundle): string[] {
  const b = bundle ?? loadProfileBundle();
  const aliasMap = b.job_rules.location_catalog?.city_aliases ?? {};
  const out: string[] = [];
  const seen = new Set<string>();
  for (const raw of terms) {
    const t = (raw || "").trim().toLowerCase();
    if (!t) continue;
    if (!seen.has(t)) {
      seen.add(t);
      out.push(t);
    }
    for (const al of aliasMap[t] ?? []) {
      const alClean = al.trim().toLowerCase();
      if (alClean && !seen.has(alClean)) {
        seen.add(alClean);
        out.push(alClean);
      }
    }
  }
  return out;
}

export function getEmploymentTypePolicy(bundle?: ProfileBundle, track?: string) {
  const b = bundle ?? loadProfileBundle();
  const catalog = b.job_rules.employment_type_catalog ?? {};
  const allowedNames = new Set(b.preferences.employment_types.map((t) => t.trim().toLowerCase()).filter(Boolean));
  const allowContract = track
    ? Boolean(b.tracks.tracks[track]?.allow_contract)
    : Object.values(b.tracks.tracks).some((t) => Boolean(t.allow_contract));

  const allowedTypes: string[] = [];
  const allowedAliases = new Set<string>(allowedNames);
  const disallowedTypes: Record<string, { category: string; aliases: string[] }> = {};
  const contractRelaxedTypes: Record<string, { category: string; aliases: string[] }> = {};

  for (const [canon, spec] of Object.entries(catalog)) {
    const cLow = canon.trim().toLowerCase();
    const aliases = Array.from(new Set([cLow, ...spec.aliases.map((a) => a.trim().toLowerCase()).filter(Boolean)]));
    const isAllowed = aliases.some((a) => allowedNames.has(a));
    if (isAllowed) {
      allowedTypes.push(canon);
      for (const a of aliases) allowedAliases.add(a);
    } else if (spec.category === "contract" && allowContract) {
      contractRelaxedTypes[canon] = { category: spec.category, aliases };
    } else {
      disallowedTypes[canon] = { category: spec.category, aliases };
    }
  }

  return {
    allowedTypes: allowedTypes.length ? allowedTypes : [...b.preferences.employment_types],
    allowedAliases: Array.from(allowedAliases),
    disallowedTypes,
    contractRelaxedTypes,
    allowContract,
  };
}

function escapeRe(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function makeAliasRegex(aliases: string[]): RegExp | null {
  const sorted = [...aliases].filter(Boolean).sort((a, b) => b.length - a.length);
  if (!sorted.length) return null;
  const alt = sorted.map((a) => escapeRe(a).replace(/\\ /g, "[\\s-]?").replace(/\\-/g, "[\\s-]?")).join("|");
  return new RegExp(`\\b(?:${alt})\\b`, "i");
}

export function evaluateEmploymentTypeFit(
  text: string | null | undefined,
  bundle?: ProfileBundle,
  track?: string,
): { allowed: boolean; matchedType: string | null; reason: string | null } {
  const raw = (text || "").trim();
  if (!raw) return { allowed: true, matchedType: null, reason: null };
  const pol = getEmploymentTypePolicy(bundle, track);
  for (const [canon, info] of Object.entries(pol.disallowedTypes)) {
    const re = makeAliasRegex(info.aliases);
    if (re && re.test(raw)) {
      return {
        allowed: false,
        matchedType: canon,
        reason: `Excluded employment type '${canon}' (allowed: ${pol.allowedTypes.join(", ")})`,
      };
    }
  }
  return { allowed: true, matchedType: null, reason: null };
}

export function isUnpaidRoleText(text: string | null | undefined, bundle?: ProfileBundle): boolean {
  const b = bundle ?? loadProfileBundle();
  if (b.preferences.compensation_preference?.accepts_unpaid) return false;
  if (!text) return false;
  return /\b(?:unpaid|no\s+pay|non[\s-]?paid|volunteer(?:ing)?|equity[\s-]?only|commission[\s-]?only)\b/i.test(text);
}

function formatDate(iso: string, fmt: "ddmmyyyy" | "mmddyyyy"): string {
  const [y, m, d] = iso.split("-");
  if (!y || !m || !d) return iso;
  return fmt === "ddmmyyyy" ? `${d}/${m}/${y}` : `${m}/${d}/${y}`;
}

function buildHumanDateOptions(iso: string): string[] {
  const parts = iso.split("-");
  if (parts.length !== 3) return [iso];
  const [y, mStr, dStr] = parts;
  const mIdx = Number(mStr) - 1;
  const dNum = Number(dStr);
  const monthsShort = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const monthsLong = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  const mShort = monthsShort[mIdx] ?? mStr;
  const mLong = monthsLong[mIdx] ?? mStr;
  const ord = (n: number) => {
    const s = ["th", "st", "nd", "rd"];
    const v = n % 100;
    return n + (s[(v - 20) % 10] || s[v] || s[0]);
  };
  return [
    `${dNum} ${mShort} ${y}`,
    `${dStr}/${mStr}/${y}`,
    `${mStr}/${dStr}/${y}`,
    `${mLong} ${dNum}, ${y}`,
    `${ord(dNum)} ${mLong} ${y}`,
    `${dStr} ${mShort} ${y}`,
    `${mShort} ${y}`,
    `${mLong} ${y}`,
    iso,
  ];
}

function getLatestEducation(b: ProfileBundle) {
  const sorted = [...b.education.entries].sort((a, bEdu) => (bEdu.end_date || "").localeCompare(a.end_date || ""));
  return sorted[0];
}

export function resolveProfileRef(ref: string, bundle?: ProfileBundle, asOf = new Date()): unknown {
  const b = bundle ?? loadProfileBundle();
  let cleanRef = ref.trim();
  if (!cleanRef) return undefined;

  if (cleanRef.startsWith("computed.")) {
    const parts = cleanRef.split(".");
    if (parts[1] === "experience") {
      const exp = computeExperienceSummary(b, asOf) as Record<string, unknown>;
      return parts[2] ? exp[parts[2]] : exp;
    }
    if (parts[1] === "current_employer") {
      return b.experience.roles.find((r) => r.is_current)?.company;
    }
    if (parts[1] === "compensation") {
      const c = b.private.compensation_current;
      const exp = b.job_rules.portal_search.expected_ctc;
      const currency = (c.currency || exp?.currency || "INR").toUpperCase();
      const isInr = currency === "INR";
      const sym = isInr ? "₹" : `${currency} `;
      const curLpa = isInr && c.annual_ctc_inr !== null ? Number((c.annual_ctc_inr / 100000).toFixed(2)) : null;
      const fixLpa = isInr && c.fixed_inr !== null ? Number((c.fixed_inr / 100000).toFixed(2)) : null;
      const varLpa = isInr && c.variable_inr !== null ? Number((c.variable_inr / 100000).toFixed(2)) : null;
      if (parts[2] === "current_lpa") return curLpa;
      if (parts[2] === "breakdown_display") {
        if (isInr && curLpa !== null && fixLpa !== null && varLpa !== null) {
          return `Total CTC: ${sym}${curLpa.toFixed(2)} LPA | Fixed: ${sym}${fixLpa.toFixed(2)} LPA | Variable: ${sym}${varLpa.toFixed(2)} LPA`;
        }
        if (c.annual_ctc_inr !== null && c.fixed_inr !== null && c.variable_inr !== null) {
          return `Total: ${sym}${c.annual_ctc_inr} | Fixed: ${sym}${c.fixed_inr} | Variable: ${sym}${c.variable_inr}`;
        }
      }
      if (parts[2] === "current_and_expected_display") {
        if (isInr && curLpa !== null && exp) {
          const expLbl = exp.lpa_max && exp.lpa_max !== exp.lpa_min ? `${exp.lpa_min}-${exp.lpa_max} LPA` : `${exp.lpa_min} LPA`;
          return `Current: ${curLpa.toFixed(2)} LPA, Expected: ${expLbl}`;
        }
        if (c.annual_ctc_inr !== null && exp?.annual_min_inr) {
          return `Current: ${sym}${c.annual_ctc_inr}, Expected: ${sym}${exp.annual_min_inr}`;
        }
      }
      return undefined;
    }
    if (parts[1] === "education") {
      const latest = getLatestEducation(b);
      const levels = new Set(b.education.entries.map((e) => e.degree_level));
      if (parts[2] === "graduation_year" && latest) return latest.end_date.split("-")[0];
      if (parts[2] === "degree_option_default" && latest) return latest.degree_options[0] ?? latest.degree_short;
      if (parts[2] === "has_bachelor") return levels.has("bachelor") || levels.has("master") || levels.has("phd");
      if (parts[2] === "has_postgrad") return levels.has("master") || levels.has("phd");
    }
    if (parts[1] === "declarations" && parts[2] === "work_authorized_home") {
      const home = b.identity.current_location.country.trim().toLowerCase();
      const auth = (b.private.declarations.work_authorized_countries as string[] | undefined) ?? [];
      return Boolean(home && auth.some((c) => c.trim().toLowerCase() === home));
    }
    if (parts[1] === "projects") {
      const projs = [...(b.projects.projects ?? [])].sort((a, bP) => a.priority - bP.priority);
      const p = projs[0];
      if (!p) return undefined;
      if (parts[2] === "featured_title") return p.title;
      if (parts[2] === "featured_short") return `${p.title}: ${p.summary} Tech: ${p.default_tech_stack}.`;
      if (parts[2] === "featured_summary") {
        const hl = (p.highlights ?? []).slice(0, 4).map((h) => h.text.replace(/\*\*/g, "")).join(" ");
        return `${p.title}: ${p.summary}${hl ? ` ${hl}` : ""}`;
      }
    }
    if (parts[1] === "skills") {
      const prod = b.skills.owned_skills.filter((s) => s.evidence_level === "production").map((s) => s.canonical);
      const seen = new Set<string>();
      const uniq: string[] = [];
      for (const name of [...prod, ...b.skills.owned_skills.map((s) => s.canonical)]) {
        const k = name.toLowerCase().trim();
        if (k && !seen.has(k)) {
          seen.add(k);
          uniq.push(name);
        }
      }
      if (!uniq.length) return undefined;
      if (parts[2] === "tech_stack_summary") return `Tech Stack: ${uniq.slice(0, 18).join(", ")}.`;
      if (parts[2] === "tech_stack_short") return uniq.slice(0, 10).join(", ");
      if (parts[2] === "tech_stack_top") return uniq[0];
    }
    return undefined;
  }

  let fmt: "ddmmyyyy" | "mmddyyyy" | null = null;
  if (cleanRef.endsWith(".ddmmyyyy")) {
    fmt = "ddmmyyyy";
    cleanRef = cleanRef.slice(0, -".ddmmyyyy".length);
  } else if (cleanRef.endsWith(".mmddyyyy")) {
    fmt = "mmddyyyy";
    cleanRef = cleanRef.slice(0, -".mmddyyyy".length);
  }

  const tokens = cleanRef.split(".");
  let cur: unknown = b as unknown as Record<string, unknown>;
  for (const tok of tokens) {
    if (cur === null || cur === undefined || typeof cur !== "object") return undefined;
    const idxMatch = tok.match(/^([a-zA-Z0-9_]+)\[(\d+)\]$/);
    if (idxMatch) {
      const arr = (cur as Record<string, unknown>)[idxMatch[1]];
      if (!Array.isArray(arr)) return undefined;
      cur = arr[Number(idxMatch[2])];
    } else {
      cur = (cur as Record<string, unknown>)[tok];
    }
  }

  if (cur === null || cur === undefined) return undefined;
  if (fmt && typeof cur === "string") return formatDate(cur, fmt);
  return cur;
}

function toAnswerString(val: unknown): string {
  if (typeof val === "boolean") return val ? "Yes" : "No";
  if (val === null || val === undefined) return "";
  return String(val);
}

export function expandRulePattern(pattern: string, bundle?: ProfileBundle): string {
  const b = bundle ?? loadProfileBundle();
  const curTerms = expandCityAliases([b.identity.current_location.city, b.identity.current_location.state], b);
  const noCities = expandCityAliases(b.preferences.locations.explicit_no_cities, b);
  const noStates = b.preferences.locations.explicit_no_states.map((s) => s.trim().toLowerCase()).filter(Boolean);
  const country = b.identity.current_location.country.trim().toLowerCase();
  const repl: Record<string, string> = {
    "{current_city_state_regex}": curTerms.map(escapeRe).join("|") || "$^",
    "{home_country_regex}": country ? escapeRe(country) : "$^",
    "{explicit_no_cities_regex}": noCities.map(escapeRe).join("|") || "$^",
    "{explicit_no_states_regex}": noStates.map(escapeRe).join("|") || "$^",
  };
  let out = pattern;
  for (const [k, v] of Object.entries(repl)) {
    if (out.includes(k)) out = out.split(k).join(v);
  }
  return out;
}

function buildDynamicPreferredOptions(
  ruleId: string,
  valueRef: string | undefined,
  valStr: string,
  b: ProfileBundle,
  asOf = new Date(),
): string[] {
  const exp = computeExperienceSummary(b, asOf);
  const avail = b.private.availability;
  const noticeDays = avail.notice_period_days;
  const monthsApprox = noticeDays !== null && noticeDays >= 25 ? Math.max(1, Math.round(noticeDays / 30)) : null;

  if (ruleId === "exp_how_many_years" || ruleId === "exp_total_professional_years") {
    const y = exp.full_time_years_int;
    return [
      `${y} years and 0 month`,
      `${y} years and 0 months`,
      `${y} years`,
      `${y}`,
      `${y}+`,
      `${y}-${y + 1}`,
      `${y}-${y + 2}`,
      `${y} to ${y + 2}`,
      ...(y > 0 ? [`${y - 1}-${y + 1}`, `${y - 1} to ${y + 1}`] : []),
    ];
  }
  if (ruleId === "exp_additional_months") {
    const m = exp.additional_months;
    return [`${m} month`, `${m}`, `${m} months`];
  }
  if (ruleId === "exp_total_months") {
    return [`${exp.full_time_months}`, `${exp.full_time_months} months`];
  }
  if (ruleId === "availability_notice_period_days" && noticeDays !== null) {
    return [
      `${noticeDays} Days`,
      `${noticeDays} days`,
      `${noticeDays}`,
      ...(monthsApprox ? [`${monthsApprox} Month`, `${monthsApprox} month`, `${monthsApprox} Months`] : []),
    ];
  }
  if (ruleId === "availability_immediate_joiner") {
    if (avail.is_immediate_joiner === true) return ["Yes", "Immediate", "Immediately"];
    return [
      "No",
      ...(noticeDays !== null ? [`${noticeDays} days`, `${noticeDays} Days`] : []),
      ...(monthsApprox ? [`${monthsApprox} Month`] : []),
    ];
  }
  if (ruleId === "availability_serving_notice") {
    if (avail.serving_notice === true) {
      return ["Yes", "Currently serving notice period", "Serving notice period", "Yes, serving notice period"];
    }
    return ["No", "Not serving notice"];
  }
  if ((ruleId === "availability_last_working_day" || ruleId === "availability_start_date") && avail.last_working_day) {
    return buildHumanDateOptions(avail.last_working_day);
  }
  if (ruleId === "rating_1_to_5" && b.preferences.self_ratings?.scale_1_to_5) {
    const v = b.preferences.self_ratings.scale_1_to_5;
    return [`${v}`, `${v}/5`, `${v} - Good`, `${v} - Advanced`, `${v} - Proficient`, `${v} out of 5`];
  }
  if (ruleId === "rating_1_to_10" && b.preferences.self_ratings?.scale_1_to_10) {
    const v = b.preferences.self_ratings.scale_1_to_10;
    return [`${v}`, `${v}/10`, `${v} - Very Good`, `${v} - Advanced`, `${v} - Proficient`, `${v}/10 - Proficient`, `${v} out of 10`];
  }
  if (valueRef?.startsWith("private.eeo_demographics.")) {
    const key = valueRef.split(".")[2];
    const entry = b.private.eeo_demographics[key];
    if (entry?.preferred_options?.length) return [...entry.preferred_options];
  }
  if (ruleId === "geo_preferred_location") {
    const loc = b.identity.current_location;
    const prefCities = b.preferences.locations.preferred_cities.map((c) => c.charAt(0).toUpperCase() + c.slice(1));
    return Array.from(new Set([
      `${loc.city} City, ${loc.state}, ${loc.country}`,
      `${loc.city} District, ${loc.state}, ${loc.country}`,
      loc.region_display,
      loc.city,
      loc.state,
      ...prefCities,
      loc.country,
    ]));
  }
  if (ruleId === "edu_highest_degree") {
    const latest = getLatestEducation(b);
    return latest?.degree_options?.length ? [...latest.degree_options] : valStr ? [valStr] : [];
  }
  if (ruleId === "geo_current_state") {
    return valStr ? [valStr] : [];
  }
  if (ruleId === "geo_current_country") {
    return valStr ? [valStr] : [];
  }
  return [];
}

/**
 * Resolves all auto-apply rules dynamically from `profile/rules/auto_apply_rules.json`.
 * Never fabricates answers for `computed_skill_check` or `manual_review` rules.
 */
export function getResolvedAutoApplyRules(bundle?: ProfileBundle): ResolvedAutoApplyRule[] {
  const b = bundle ?? loadProfileBundle();
  return b.auto_apply_rules.rules.map((r) => {
    const resolvedVal = r.value_ref ? resolveProfileRef(r.value_ref, b) : undefined;
    const resolvedFallback = r.fallback_ref ? resolveProfileRef(r.fallback_ref, b) : undefined;

    const valStr =
      resolvedVal !== undefined
        ? toAnswerString(resolvedVal)
        : !r.value_ref && r.text_value !== undefined && r.text_value !== null
          ? String(r.text_value)
          : "";
    const numStr =
      resolvedVal !== undefined
        ? toAnswerString(resolvedVal)
        : !r.value_ref && r.numeric_value !== undefined && r.numeric_value !== null
          ? String(r.numeric_value)
          : valStr;
    const fbStr =
      resolvedFallback !== undefined
        ? toAnswerString(resolvedFallback)
        : !r.fallback_ref && r.fallback_text_value !== undefined && r.fallback_text_value !== null
          ? String(r.fallback_text_value)
          : undefined;
    const fbNumStr =
      resolvedFallback !== undefined
        ? toAnswerString(resolvedFallback)
        : !r.fallback_ref && r.fallback_numeric_value !== undefined && r.fallback_numeric_value !== null
          ? String(r.fallback_numeric_value)
          : undefined;

    const isNoticeDays = r.id === "availability_notice_period_days";
    const textValue = isNoticeDays && /^\d+$/.test(valStr) ? `${valStr} days` : valStr;

    const dynamicOpts = buildDynamicPreferredOptions(r.id, r.value_ref, valStr, b);
    const mergedPreferred = Array.from(
      new Set(
        [
          ...(r.value_ref && valStr ? [textValue, valStr] : []),
          ...(r.fallback_ref && fbStr ? [fbStr] : []),
          ...dynamicOpts,
          ...(r.preferred_options ?? []),
        ].filter((x) => Boolean(x && String(x).trim())),
      ),
    );

    return {
      id: r.id,
      category: r.category,
      pattern: expandRulePattern(r.pattern, b),
      verificationPolicy: r.verification_policy,
      numericValue: numStr,
      fallbackNumericValue: fbNumStr,
      textValue,
      fallbackTextValue: fbStr,
      dropdownValue: r.dropdown_value ?? (isNoticeDays && /^\d+$/.test(valStr) ? `${valStr} Days` : valStr || undefined),
      preferredOptions: mergedPreferred.length > 0 ? mergedPreferred : r.preferred_options,
    };
  });
}

function hasToken(textLow: string, token: string): boolean {
  const clean = token.trim().toLowerCase();
  if (!clean) return false;
  return new RegExp(`(?<![a-z0-9+#.])${escapeRe(clean)}(?![a-z0-9+#])`, "i").test(textLow);
}

const STOP_WORDS = new Set([
  "a", "an", "the", "any", "this", "our", "your", "modern", "various", "such", "other", "all",
  "some", "similar", "related", "production", "enterprise", "scalable", "building", "working",
  "using", "designing", "developing", "experience", "hands", "on", "team", "teams", "code",
  "years", "year", "months", "month", "projects", "project", "systems", "system", "tools", "tool",
]);

function extractSkillTargets(questionText: string): string[] {
  const targets: string[] = [];
  const clause = questionText.match(
    /(?:hands[\s-]?on\s+experience|experience|worked|work|used|using|proficient|familiar|skilled|hands[\s-]?on|knowledge|know|comfortable\s+(?:working|building|developing)?)\s+(?:with|in|on|using|of|across)?\s*([^?.!\n]{2,120})/i,
  );
  if (!clause?.[1]) return targets;
  const cleaned = clause[1]
    .replace(/^(?:experience\s+)?(?:with|in|on|using|of|across)\s+/i, "")
    .replace(/\b(?:in\s+production|for\s+\d+\+?\s*(?:years?|yrs?|months?)|at\s+scale|before|recently|daily|regularly|etc)\b.*$/i, "")
    .trim();
  const parts = cleaned
    .split(/\s*(?:,|\/|\band\b|\bor\b|&)\s*/i)
    .map((p) => p.replace(/^[^a-z0-9+#.]+|[^a-z0-9+#.]+$/gi, "").trim().toLowerCase())
    .filter((p) => p.length >= 2 && !STOP_WORDS.has(p));
  return parts;
}

function isOwnedToken(token: string, b: ProfileBundle): boolean {
  const low = token.toLowerCase().trim();
  for (const sk of b.skills.owned_skills) {
    if (sk.canonical.toLowerCase() === low) return true;
    if (sk.aliases.some((a) => a.toLowerCase() === low)) return true;
  }
  const allMaps = [b.skills.skill_aliases ?? {}, b.skills.strict_synonyms ?? {}];
  for (const mp of allMaps) {
    for (const [canon, aliases] of Object.entries(mp)) {
      const all = [canon.toLowerCase(), ...aliases.map((a) => a.toLowerCase())];
      if (all.includes(low)) {
        return b.skills.owned_skills.some((sk) => all.includes(sk.canonical.toLowerCase()));
      }
    }
  }
  return false;
}

function isNonOwnedToken(token: string, b: ProfileBundle): boolean {
  const low = token.toLowerCase().trim();
  return b.skills.known_non_owned_skills.some((s) => s.toLowerCase().trim() === low);
}

/**
 * Evaluates a `computed_skill_check` question honestly against verified `skills.json`.
 * - Returns `"No"` if ANY explicitly non-owned skill (`known_non_owned_skills`) is asked.
 * - Returns `null` (manual_review) if ANY extracted target skill is absent from `owned_skills`.
 * - Returns `"Yes"` ONLY when at least one verified owned skill is present AND zero non-owned/unverified skills are paired with it.
 */
export function evaluateSkillCheck(questionText: string, bundle?: ProfileBundle): "Yes" | "No" | null {
  const b = bundle ?? loadProfileBundle();
  const qRaw = questionText || "";
  const qLow = qRaw.toLowerCase();

  // 1. Check ALL explicitly non-owned skills from profile/core/skills.json (case-safe for "go")
  const nonOwnedList = b.skills.known_non_owned_skills.map((s) => s.trim().toLowerCase()).filter(Boolean);
  for (const clean of nonOwnedList) {
    if (clean.length < 2) continue;
    if (clean === "go") {
      // Match Go language even when callers pass lowercased questionText, while avoiding English verb phrases.
      if (/\b(?:golang|go\s+(?:lang|language|programming|backend|service|services|developer|engineer)|(?:with|in|using|and|or)\s+go(?![\s]+(?:through|to|ahead|back|over|about|on|up|down|into|for|with|live))\b)/i.test(qRaw)) {
        return "No";
      }
      continue;
    }
    if (hasToken(qLow, clean)) {
      return "No";
    }
  }

  // 2. Verify every extracted target from "with X and Y" clauses
  const targets = extractSkillTargets(qRaw);
  let matchedOwned = false;
  let hasUnverifiedTarget = false;
  for (const tgt of targets) {
    if (isNonOwnedToken(tgt, b)) return "No";
    if (isOwnedToken(tgt, b)) {
      matchedOwned = true;
    } else if (!/^\d+$/.test(tgt) && !STOP_WORDS.has(tgt)) {
      // Any multi-word or single technical target absent from owned_skills requires manual review.
      hasUnverifiedTarget = true;
    }
  }
  if (hasUnverifiedTarget) return null;

  // 3. Fallback scan across verified owned skills (supports 2-char exact aliases like js/ts/ai/ml)
  if (!matchedOwned) {
    for (const sk of b.skills.owned_skills) {
      for (const alias of [sk.canonical, ...sk.aliases]) {
        const a = alias.trim().toLowerCase();
        if (a.length < 2) continue;
        if (hasToken(qLow, a)) {
          matchedOwned = true;
          break;
        }
      }
      if (matchedOwned) break;
    }
  }

  return matchedOwned ? "Yes" : null;
}

const WORD_NUMBERS: Record<string, number> = {
  zero: 0, one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10,
  fourteen: 14, fifteen: 15, twenty: 20, thirty: 30, forty: 40, fortyfive: 45, sixty: 60, ninety: 90, a: 1,
};

/**
 * Dynamically compares a notice-period question ("<= 30 days", "within 15 days", "within 2 months")
 * against `private.availability.notice_period_days`.
 */
export function evaluateAvailabilityCheck(questionText: string, bundle?: ProfileBundle): "Yes" | "No" | null {
  const b = bundle ?? loadProfileBundle();
  const actualDays = b.private.availability.notice_period_days;
  if (actualDays === null || actualDays === undefined) return null;

  const q = questionText || "";
  const m =
    q.match(/(?:within|in|under|up\s*to|less\s+than|at\s+most|<=|=<|≤)\s*(\d+|zero|one|two|three|four|five|six|seven|eight|nine|ten|fourteen|fifteen|twenty|thirty|forty|sixty|ninety|a)\s*(days?|weeks?|months?)\b/i) ||
    q.match(/\b(\d+|zero|one|two|three|four|five|six|seven|eight|nine|ten|fourteen|fifteen|twenty|thirty|forty|sixty|ninety|a)\s*(days?|weeks?|months?)\s*(?:or\s+less|notice)\b/i) ||
    q.match(/\b(\d+|zero|one|two|three|four|five|six|seven|eight|nine|ten|fourteen|fifteen|twenty|thirty|forty|sixty|ninety|a)\s*(days?|weeks?|months?)\b/i);
  if (!m) return null;
  const rawNum = m[1].toLowerCase().replace(/[\s-]/g, "");
  const count = /^\d+$/.test(rawNum) ? Number(rawNum) : WORD_NUMBERS[rawNum];
  if (count === undefined || Number.isNaN(count)) return null;
  if (count === 0) return b.private.availability.is_immediate_joiner ? "Yes" : "No";

  const unit = m[2].toLowerCase();
  const requestedDays = unit.startsWith("month") ? count * 30 : unit.startsWith("week") ? count * 7 : count;
  return actualDays <= requestedDays ? "Yes" : "No";
}

/**
 * Evaluates a `computed_comfort_check` prompt strictly against verified profile preferences & skills.
 */
export function evaluateComfortCheck(questionText: string, bundle?: ProfileBundle): "Yes" | "No" | null {
  const b = bundle ?? loadProfileBundle();
  const qLow = (questionText || "").toLowerCase();

  // Check explicit blocked cities / states first
  const blockedCities = expandCityAliases(b.preferences.locations.explicit_no_cities, b);
  const blockedStates = b.preferences.locations.explicit_no_states.map((s) => s.trim().toLowerCase()).filter(Boolean);
  for (const bg of [...blockedCities, ...blockedStates]) {
    if (bg && hasToken(qLow, bg)) return "No";
  }

  // Unverified shift / night / weekend preferences -> manual_review (never lie!)
  if (/\b(?:night\s*shift|rotational\s*shift|shifts?|weekends?|overtime|on[\s-]?call)\b/i.test(qLow)) {
    return null;
  }

  // Explicit employment type comfort checks come dynamically from preferences.employment_types
  const empFit = evaluateEmploymentTypeFit(qLow, b);
  if (!empFit.allowed) return "No";
  if (/\b(?:full[\s-]?time|part[\s-]?time|contract|intern(?:ship)?|freelance)\b/i.test(qLow)) {
    return "Yes";
  }

  // Work-mode & relocation & travel checks come dynamically from preferences.json
  const wm = b.preferences.work_modes;
  if (/\b(?:on[\s-]?site|onsite|in[\s-]?office|in[\s-]?person|rto|return\s+to\s+office)\b/i.test(qLow)) {
    return wm.onsite ? "Yes" : "No";
  }
  if (/\bhybrid\b/i.test(qLow)) {
    return wm.hybrid ? "Yes" : "No";
  }
  if (/\bremote\b/i.test(qLow)) {
    if (/\b(?:international|global|worldwide|us|uk|europe)\b/i.test(qLow)) {
      return wm.remote_international ? "Yes" : "No";
    }
    return wm.remote_india || wm.remote_international ? "Yes" : "No";
  }
  if (/\b(?:relocat\w*|commut\w*)\b/i.test(qLow)) {
    return b.preferences.locations.willing_to_relocate_india ? "Yes" : "No";
  }
  if (/\btravel\w*\b/i.test(qLow)) {
    const wt = b.preferences.willingness?.willing_to_travel ?? b.private.declarations.willing_to_travel;
    return typeof wt === "boolean" ? (wt ? "Yes" : "No") : null;
  }
  if (/\bfast[\s-]?paced\b/i.test(qLow)) {
    const fp = b.preferences.willingness?.comfortable_fast_paced;
    return typeof fp === "boolean" ? (fp ? "Yes" : "No") : null;
  }

  // Otherwise evaluate as a tech/skill comfort question
  const skillVerdict = evaluateSkillCheck(questionText, b);
  return skillVerdict;
}
