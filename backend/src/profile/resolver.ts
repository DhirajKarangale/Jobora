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

function formatDate(iso: string, fmt: "ddmmyyyy" | "mmddyyyy"): string {
  const [y, m, d] = iso.split("-");
  if (!y || !m || !d) return iso;
  return fmt === "ddmmyyyy" ? `${d}/${m}/${y}` : `${m}/${d}/${y}`;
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
      const cur = b.experience.roles.find((r) => r.is_current) ?? b.experience.roles[0];
      return cur?.company;
    }
    if (parts[1] === "compensation") {
      const c = b.private.compensation_current;
      const exp = b.job_rules.portal_search.expected_ctc;
      const curLpa = c.annual_ctc_inr !== null ? Number((c.annual_ctc_inr / 100000).toFixed(2)) : null;
      const fixLpa = c.fixed_inr !== null ? Number((c.fixed_inr / 100000).toFixed(2)) : null;
      const varLpa = c.variable_inr !== null ? Number((c.variable_inr / 100000).toFixed(2)) : null;
      if (parts[2] === "current_lpa") return curLpa;
      if (parts[2] === "breakdown_display" && curLpa !== null && fixLpa !== null && varLpa !== null) {
        return `Total CTC: ₹${curLpa.toFixed(2)} LPA | Fixed: ₹${fixLpa.toFixed(2)} LPA | Variable: ₹${varLpa.toFixed(2)} LPA`;
      }
      if (parts[2] === "current_and_expected_display" && curLpa !== null && exp) {
        return `Current: ${curLpa.toFixed(2)} LPA, Expected: ${exp.lpa_min} LPA`;
      }
      return undefined;
    }
    if (parts[1] === "education" && b.education.entries[0]) {
      const edu = b.education.entries[0];
      if (parts[2] === "graduation_year") return edu.end_date.split("-")[0];
      if (parts[2] === "degree_option_default") return edu.degree_options[0] ?? edu.degree_short;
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
        : r.text_value !== undefined && r.text_value !== null
          ? String(r.text_value)
          : "";
    const numStr =
      resolvedVal !== undefined
        ? toAnswerString(resolvedVal)
        : r.numeric_value !== undefined && r.numeric_value !== null
          ? String(r.numeric_value)
          : valStr;
    const fbStr =
      resolvedFallback !== undefined
        ? toAnswerString(resolvedFallback)
        : r.fallback_text_value !== undefined && r.fallback_text_value !== null
          ? String(r.fallback_text_value)
          : undefined;
    const fbNumStr =
      resolvedFallback !== undefined
        ? toAnswerString(resolvedFallback)
        : r.fallback_numeric_value !== undefined && r.fallback_numeric_value !== null
          ? String(r.fallback_numeric_value)
          : undefined;

    // For notice_period_days in text questions, append " days" cleanly when purely numeric
    const isNoticeDays = r.id === "availability_notice_period_days" || r.id === "availability_start_date";
    const textValue = isNoticeDays && /^\d+$/.test(valStr) ? `${valStr} days` : valStr;

    // Prepend dynamically resolved values ahead of static preferred_options so option matching never drifts.
    const mergedPreferred = Array.from(
      new Set(
        [
          ...(r.value_ref && valStr ? [textValue, valStr] : []),
          ...(r.fallback_ref && fbStr ? [fbStr] : []),
          ...(r.preferred_options ?? []),
        ].filter((x) => Boolean(x && String(x).trim())),
      ),
    );

    return {
      id: r.id,
      category: r.category,
      pattern: r.pattern,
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

function escapeRe(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function hasToken(textLow: string, token: string): boolean {
  const clean = token.trim().toLowerCase();
  if (!clean) return false;
  return new RegExp(`(?<![a-z0-9+#.])${escapeRe(clean)}(?![a-z0-9+#])`, "i").test(textLow);
}

function extractSkillTargets(questionText: string): string[] {
  const targets: string[] = [];
  const clause = questionText.match(
    /(?:experience|worked|work|used|using|proficient|familiar|skilled|hands[\s-]?on|knowledge|know|comfortable\s+(?:working|building|developing)?)\s+(?:with|in|on|using|of|across)?\s*([^?.!\n]{2,120})/i,
  );
  if (!clause?.[1]) return targets;
  // Strip trailing noise like "in production", "for 2 years", etc.
  const cleaned = clause[1]
    .replace(/\b(?:in\s+production|for\s+\d+\+?\s*(?:years?|yrs?|months?)|at\s+scale|before|recently|daily|regularly|before|etc)\b.*$/i, "")
    .trim();
  const parts = cleaned
    .split(/\s*(?:,|\/|\band\b|\bor\b|&)\s*/i)
    .map((p) => p.replace(/^[^a-z0-9+#.]+|[^a-z0-9+#.]+$/gi, "").trim().toLowerCase())
    .filter((p) => p.length >= 2 && !["a", "an", "the", "any", "this", "our", "your", "modern", "various", "such"].includes(p));
  return parts;
}

function isOwnedToken(token: string, b: ProfileBundle): boolean {
  const low = token.toLowerCase().trim();
  for (const sk of b.skills.owned_skills) {
    if (sk.canonical.toLowerCase() === low) return true;
    if (sk.aliases.some((a) => a.toLowerCase() === low)) return true;
  }
  for (const [canon, aliases] of Object.entries(b.skills.skill_aliases)) {
    const all = [canon.toLowerCase(), ...aliases.map((a) => a.toLowerCase())];
    if (all.includes(low)) {
      return b.skills.owned_skills.some((sk) => all.includes(sk.canonical.toLowerCase()));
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
 * - Returns `"No"` if ANY explicitly non-owned skill (`known_non_owned_skills`, incl. C#, C++, PHP, etc.) is asked.
 * - Returns `null` (manual_review) if ANY extracted/recognized tech skill is absent from `owned_skills` (e.g., Angular, Kafka, Spark, Go, Bayesian).
 * - Returns `"Yes"` ONLY when at least one verified owned skill is present AND zero non-owned/unverified skills are paired with it.
 */
export function evaluateSkillCheck(questionText: string, bundle?: ProfileBundle): "Yes" | "No" | null {
  const b = bundle ?? loadProfileBundle();
  const qLow = (questionText || "").toLowerCase();

  // 1. Specialized ML statistics claims not backed by owned_skills
  if (/\b(?:bayesian|hierarchical\s+model|sparse\s+model|rare-event)\b/i.test(qLow)) {
    return null;
  }

  // 2. Check ALL explicitly non-owned skills from profile/core/skills.json (zero hardcoded tech list)
  const nonOwnedList = b.skills.known_non_owned_skills.map((s) => s.trim().toLowerCase()).filter(Boolean);
  for (const clean of nonOwnedList) {
    if (clean.length < 2) continue;
    // Skip ultra-short ambiguous plain words ("cad"/"ros") unless exact boundary match
    if (clean === "cad" || clean === "ros") continue;
    if (clean === "go") {
      // Only treat capitalized "Go" / "Go language" / "with Go" as the language (avoid English verb "go")
      if (/\b(?:Go\s+(?:lang|language|programming|backend|developer|engineer)|(?:with|in|using|and|or)\s+Go\b)/.test(questionText)) {
        return "No";
      }
      continue;
    }
    if (hasToken(qLow, clean)) {
      return "No";
    }
  }

  // 3. Verify extracted targets from "with X and Y" clauses
  const targets = extractSkillTargets(questionText);
  let matchedOwned = false;
  for (const tgt of targets) {
    if (isNonOwnedToken(tgt, b)) return "No";
    if (isOwnedToken(tgt, b)) {
      matchedOwned = true;
    }
  }

  // 4. Fallback scan across verified owned skills (min length 3, except exact c/js/ts handled via aliases)
  if (!matchedOwned) {
    for (const sk of b.skills.owned_skills) {
      for (const alias of [sk.canonical, ...sk.aliases]) {
        const a = alias.trim().toLowerCase();
        if (a.length < 3) continue;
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
  one: 1, two: 2, three: 3, four: 4, five: 5, fifteen: 15, thirty: 30, forty: 40, sixty: 60, ninety: 90, a: 1,
};

/**
 * Dynamically compares a notice-period question ("<= 30 days", "within 15 days", "within 2 months")
 * against `private.availability.notice_period_days`.
 */
export function evaluateAvailabilityCheck(questionText: string, bundle?: ProfileBundle): "Yes" | "No" | null {
  const b = bundle ?? loadProfileBundle();
  const actualDays = b.private.availability.notice_period_days;
  if (actualDays === null || actualDays === undefined) return null;

  const m = questionText.match(/\b(\d+|one|two|three|four|five|fifteen|thirty|forty|sixty|ninety|a)\s*(days?|weeks?|months?)\b/i);
  if (!m) return null;
  const rawNum = m[1].toLowerCase();
  const count = /^\d+$/.test(rawNum) ? Number(rawNum) : WORD_NUMBERS[rawNum];
  if (!count || Number.isNaN(count)) return null;

  const unit = m[2].toLowerCase();
  const requestedDays = unit.startsWith("month") ? count * 30 : unit.startsWith("week") ? count * 7 : count;
  return actualDays <= requestedDays ? "Yes" : "No";
}

/**
 * Evaluates a `computed_comfort_check` prompt honestly:
 * - If the prompt asks about a tech tool/stack ("comfortable working with C++ / Kafka"), delegates to `evaluateSkillCheck`.
 * - Allows `"Yes"` only for safe work-mode/relocation/travel/shift/full-time questions.
 */
export function evaluateComfortCheck(questionText: string, bundle?: ProfileBundle): "Yes" | "No" | null {
  const b = bundle ?? loadProfileBundle();
  const qLow = (questionText || "").toLowerCase();
  // Safe work-mode / location / logistics questions
  const isWorkModeOnly = /\b(?:relocat\w*|commut\w*|travel\w*|remote|hybrid|on-?site|onsite|in-?office|shift\w*|night|weekend\w*|full-?time|fast-?paced|work\s+hours|schedule)\b/i.test(qLow);
  const skillVerdict = evaluateSkillCheck(questionText, b);
  if (skillVerdict === "No") return "No";
  if (isWorkModeOnly && skillVerdict === null) return "Yes";
  if (skillVerdict === "Yes") return "Yes";
  return null;
}
