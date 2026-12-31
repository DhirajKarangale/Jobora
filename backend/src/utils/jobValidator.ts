import { type Page } from "puppeteer-core";
import {
  isBlacklistedCompany,
  isWebsiteApplyLink,
  unwrapJobLink,
} from "./constants.ts";
import {
  analyzeJobUrl,
  checkJobDuplicate,
  extractPortalJobIdFromUrl,
  type JobDuplicateCheckOptions,
  type JobDuplicateCheckResult,
} from "./jobDuplicateChecker.ts";
import {
  inspectWebsiteContent,
  validateWebsiteApplyPage,
  type WebsiteLinkCheckResult,
} from "./websiteLinkValidator.ts";
import { type ResilientBrowser } from "./resilientBrowser.ts";
import { evaluateEmploymentTypeFit, isUnpaidRoleText } from "../profile/resolver.ts";

export type JobAvailabilityStatus =
  | "available"
  | "already_applied"
  | "expired"
  | "closed"
  | "unavailable"
  | "unverified";

export type JobValidationOverallStatus =
  | "valid"
  | "already_applied"
  | "duplicate"
  | "expired"
  | "closed"
  | "unavailable"
  | "ineligible"
  | "blocked_by_rules"
  | "unverified";

export type ValidationCheckState = "pass" | "fail" | "warn" | "skipped";

export interface ValidationCheckItem {
  key:
    | "availability"
    | "already_applied"
    | "duplicate"
    | "rules"
    | "eligibility"
    | "jd_match";
  label: string;
  status: ValidationCheckState;
  detail: string;
}

export interface PortalPageStateSnapshot {
  url?: string | null;
  title?: string | null;
  headingText?: string | null;
  bodyText?: string | null;
  httpStatus?: number | null;
  hasApplyButton?: boolean;
  isEasyApply?: boolean;
  isExternalApply?: boolean;
  externalLink?: string | null;
  isApplyButtonDisabled?: boolean;
  isAlreadyAppliedSignal?: boolean;
  isClosedSignal?: boolean;
  isExpiredSignal?: boolean;
  isNotFoundSignal?: boolean;
  isStaticHtml?: boolean;
  hasSpaShell?: boolean;
  /** Optional platform-scoped text from the active job card/modal rather than the entire document. */
  scopedText?: string | null;
}

export interface AvailabilityEvaluation {
  status: JobAvailabilityStatus;
  /** True only when explicitly verified open and accepting applications. Null when unverified. */
  isAvailable: boolean | null;
  /** True only when explicitly verified already applied. */
  isAlreadyApplied: boolean;
  isExpired: boolean;
  isClosed: boolean;
  isUnavailable: boolean;
  checked: boolean;
  skipped?: boolean;
  reason: string;
  finalUrl?: string | null;
  httpStatus?: number | null;
  hasApplyButton?: boolean;
  isEasyApply?: boolean;
  isExternalApply?: boolean;
  externalLink?: string | null;
}

export interface JobRuleCheckResult {
  passed: boolean;
  isBlacklisted: boolean;
  employmentTypeAllowed: boolean;
  matchedDisallowedType: string | null;
  isUnpaid: boolean;
  missingFields: string[];
  reasons: string[];
}

export interface JobAiValidationSummary {
  checked: boolean;
  error?: string | null;
  isEligible: boolean | null;
  matchTier: string | null;
  roleCategory: string | null;
  selectedProfile: string | null;
  secondaryProfile: string | null;
  eligibilityReasoning: string | null;
  selectionReasoning: string | null;
  jdMatchScore: number | null;
  selectionProbability: number | null;
  shortlistingChances: string | null;
  matchedRole: string | null;
  matchedKeywords: string[];
  missingKeywords: string[];
  missingMandatory: string[];
  criticalBlockers: string[];
  appliedCaps: string[];
  dimensionScores: Record<string, number> | null;
  scoreExplanation: Record<string, unknown> | null;
  validationFlags: string[];
  scoringVersion?: string | null;
  probabilityCalibrationStatus?: string | null;
}

export interface JobValidationResult {
  overallStatus: JobValidationOverallStatus;
  canProceed: boolean;
  portalName: string;
  normalizedUrl: string | null;
  portalJobId: string | null;
  availability: AvailabilityEvaluation;
  duplicate: {
    checked: boolean;
    exists: boolean;
    isApplied: boolean;
    isInQueue: boolean;
    isApplying: boolean;
    status?: string | null;
    existingStatus?: string | null;
    matchSource?: string | null;
    matchedBy?: "jobId" | "link" | null;
    matchedValue?: string | null;
    existingRowId?: string | null;
  };
  rules: JobRuleCheckResult;
  aiEvaluation: JobAiValidationSummary | null;
  checks: ValidationCheckItem[];
  blockingReasons: string[];
  warnings: string[];
  verifiedAt: string;
}

export type JobAiEvaluatorFn = (payload: {
  jdText: string;
  company?: string | null;
  role?: string | null;
  jobUrl?: string | null;
  externalJobId?: string | null;
  portalName?: string | null;
}) => Promise<JobAiValidationSummary>;

export interface ValidateJobRulesInput {
  companyName?: string | null;
  role?: string | null;
  description?: string | null;
  salary?: string | null;
  employmentType?: string | null;
  requireCompany?: boolean;
  requireDescription?: boolean;
}

export interface ValidateJobCandidateInput {
  sourceName?: string | null;
  jobId?: string | null;
  extraIds?: (string | null | undefined)[];
  jobUrl?: string | null;
  portalApplyLink?: string | null;
  websiteApplyLink?: string | null;
  extraLinks?: (string | null | undefined)[];
  companyName?: string | null;
  role?: string | null;
  description?: string | null;
  jdText?: string | null;
  salary?: string | null;
  employmentType?: string | null;
  page?: Page | null;
  browser?: ResilientBrowser;
  pageState?: PortalPageStateSnapshot | null;
  requireLiveCheck?: boolean;
  requireCompany?: boolean;
  requireDescription?: boolean;
  runAiEvaluation?: boolean;
  aiEvaluator?: JobAiEvaluatorFn;
  duplicateOptions?: JobDuplicateCheckOptions;
  /** Optional DB record status when validating an already-stored job record. */
  knownRecordStatus?: string | null;
  excludeRecordId?: string | null;
  /** Optional DOM selector exclusions passed when inspecting a Puppeteer page. */
  excludeSelectors?: string;
}

// ---------------------------------------------------------------------------
// Centralized Text Patterns (Single Source of Truth Across All Portals)
// ---------------------------------------------------------------------------

export const EXPIRED_SIGNAL_REGEX =
  /\b(?:this\s+(?:job|posting|listing|position|role)\s+has\s+expired|job\s+(?:has\s+)?expired|posting\s+(?:has\s+)?expired|listing\s+(?:has\s+)?expired|position\s+(?:has\s+)?expired|expired\s+(?:job|posting|listing))\b/i;

export const CLOSED_SIGNAL_REGEX =
  /\b(?:no\s+longer\s+accepting\s+applications|applications?\s+(?:are|have|is)\s+(?:now\s+)?(?:closed|no\s+longer\s+accepted|no\s+longer\s+being\s+accepted)|applications?\s+closed|this\s+(?:job|position|role|posting|requisition)\s+(?:is|has\s+been)\s+(?:closed|filled|paused|withdrawn|cancelled|canceled)|job\s+(?:is\s+)?closed|position\s+(?:has\s+been\s+)?filled|role\s+(?:has\s+been\s+)?filled|hiring\s+(?:has\s+)?(?:closed|ended|paused)|deadline\s+(?:has\s+)?passed)\b/i;

export const UNAVAILABLE_SIGNAL_REGEX =
  /\b(?:this\s+(?:job|position|role|posting|page|listing)\s+(?:is\s+no\s+longer\s+available|has\s+been\s+removed|has\s+been\s+deleted|is\s+unavailable|does\s+not\s+exist|doesn'?t\s+exist|cannot\s+be\s+found|could\s+not\s+be\s+found)|job\s+is\s+no\s+longer\s+available|job\s+not\s+found|posting\s+not\s+found|position\s+not\s+found|page\s+not\s+found|we\s+couldn'?t\s+find\s+(?:this|the)\s+(?:job|page|posting|position)|error\s*404|410\s+gone|the\s+job\s+you\s+are\s+looking\s+for\s+(?:is\s+no\s+longer\s+available|does\s+not\s+exist|doesn'?t\s+exist|has\s+expired|has\s+been\s+removed))\b/i;

export const ALREADY_APPLIED_PHRASE_REGEX =
  /\b(?:you\s+have\s+already\s+applied|you(?:'ve)?\s+already\s+applied|already\s+applied\s+(?:to|for)\s+this\s+(?:job|role|position)|your\s+application\s+(?:has\s+been|was)\s+(?:submitted|sent|received)|congrats!?\s+your\s+application\s+has\s+been\s+submitted|applied\s+successfully|application\s+submitted\s+successfully)\b/i;

export const ALREADY_APPLIED_EXACT_TOKENS = new Set([
  "applied",
  "already applied",
  "✓ applied",
  "applied ✓",
  "application submitted",
  "application sent",
  "application received",
  "applied on",
  "view conversation",
]);

export const SUBMISSION_CONFIRMED_PHRASES = [
  "application submitted",
  "your application was sent",
  "your application has been submitted",
  "congrats! your application has been submitted",
  "application received",
  "applied successfully",
  "applied to this job",
  "applied to ",
  "already applied",
  "you have applied",
  "you've applied",
  "you applied",
];

function normalizeText(value: string | null | undefined): string {
  return (value || "").replace(/\s+/g, " ").trim();
}

export function inferPortalNameFromUrl(rawUrl: string | null | undefined): string {
  const unwrapped = unwrapJobLink(rawUrl);
  if (!unwrapped) return "External";
  try {
    const host = new URL(unwrapped).hostname.toLowerCase().replace(/^www\./, "");
    if (host === "linkedin.com" || host.endsWith(".linkedin.com") || host === "lnkd.in") return "LinkedIn";
    if (host === "naukri.com" || host.endsWith(".naukri.com") || host === "naukri.in") return "Naukri";
    if (host === "instahyre.com" || host.endsWith(".instahyre.com")) return "Instahyre";
    if (host === "wellfound.com" || host.endsWith(".wellfound.com") || host === "angel.co") return "Wellfound";
    if (host === "cutshort.io" || host.endsWith(".cutshort.io")) return "Cutshort";
    if (host.includes("indeed.")) return "Indeed";
    if (host.includes("glassdoor.")) return "Glassdoor";
    if (host.includes("greenhouse.io")) return "Greenhouse";
    if (host.includes("lever.co")) return "Lever";
    if (host.includes("ashbyhq.com")) return "Ashby";
    if (host.includes("myworkdayjobs.com")) return "Workday";
    if (host.includes("smartrecruiters.com")) return "SmartRecruiters";
    if (host.includes("foundit.in")) return "Foundit";
    if (host.includes("hirist.")) return "Hirist";
    if (host.includes("internshala.com")) return "Internshala";
    if (host.includes("shine.com")) return "Shine";
    if (host.includes("timesjobs.com")) return "TimesJobs";
    if (host.includes("dice.com")) return "Dice";
    return "External";
  } catch {
    return "External";
  }
}

export function isKnownPortalUrl(rawUrl: string | null | undefined): boolean {
  const name = inferPortalNameFromUrl(rawUrl);
  return (
    name === "LinkedIn" ||
    name === "Naukri" ||
    name === "Instahyre" ||
    name === "Wellfound" ||
    name === "Cutshort"
  );
}

// ---------------------------------------------------------------------------
// 1. Centralized Job Rules Validation (Blacklist, Employment Type, Unpaid)
// ---------------------------------------------------------------------------

export function validateJobRules(input: ValidateJobRulesInput): JobRuleCheckResult {
  const reasons: string[] = [];
  const missingFields: string[] = [];

  const companyName = normalizeText(input.companyName);
  const role = normalizeText(input.role);
  const description = normalizeText(input.description);
  const salary = normalizeText(input.salary);
  const employmentType = normalizeText(input.employmentType);

  if (input.requireCompany && !companyName) {
    missingFields.push("company");
    reasons.push("Missing company name.");
  }
  if (input.requireDescription && !description) {
    missingFields.push("description");
    reasons.push("Missing job description.");
  }

  const isBlacklisted = companyName ? isBlacklistedCompany(companyName) : false;
  if (isBlacklisted) {
    reasons.push(`Company '${companyName}' is blacklisted in profile job rules.`);
  }

  const empTarget = [employmentType, role].filter(Boolean).join(" ");
  const empFit = evaluateEmploymentTypeFit(empTarget);
  if (!empFit.allowed) {
    reasons.push(empFit.reason || `Excluded employment type '${empFit.matchedType}'.`);
  }

  const unpaidTarget = [salary, role, employmentType].filter(Boolean).join(" ");
  const isUnpaid = isUnpaidRoleText(unpaidTarget);
  if (isUnpaid) {
    reasons.push("Unpaid, volunteer, equity-only, or commission-only role excluded by profile preferences.");
  }

  return {
    passed: reasons.length === 0,
    isBlacklisted,
    employmentTypeAllowed: empFit.allowed,
    matchedDisallowedType: empFit.matchedType,
    isUnpaid,
    missingFields,
    reasons,
  };
}

// ---------------------------------------------------------------------------
// 2. Centralized Availability / Closed / Expired / Already-Applied Inspection
// ---------------------------------------------------------------------------

export function inspectPortalPageSnapshot(snapshot: PortalPageStateSnapshot): AvailabilityEvaluation {
  const title = normalizeText(snapshot.title);
  const headingText = normalizeText(snapshot.headingText);
  const bodyText = normalizeText(snapshot.scopedText || snapshot.bodyText);
  const httpStatus = snapshot.httpStatus ?? null;
  const finalUrl = snapshot.url ?? null;

  // Step 1: Never bypass anti-bot/CAPTCHA/auth walls; classify as unverified rather than available or dead.
  const webInspection = inspectWebsiteContent({
    title,
    headingText,
    text: bodyText,
    httpStatus,
    isStaticHtml: snapshot.isStaticHtml,
    hasSpaShell: snapshot.hasSpaShell,
  });

  if (webInspection.skipped) {
    return {
      status: "unverified",
      isAvailable: null,
      isAlreadyApplied: false,
      isExpired: false,
      isClosed: false,
      isUnavailable: false,
      checked: true,
      skipped: true,
      reason: webInspection.reason,
      finalUrl,
      httpStatus,
      hasApplyButton: snapshot.hasApplyButton,
      isEasyApply: snapshot.isEasyApply,
      isExternalApply: snapshot.isExternalApply,
      externalLink: snapshot.externalLink ?? null,
    };
  }

  // Step 2: Explicitly verified already-applied state takes precedence over missing apply button.
  if (snapshot.isAlreadyAppliedSignal || ALREADY_APPLIED_PHRASE_REGEX.test(bodyText)) {
    return {
      status: "already_applied",
      isAvailable: false,
      isAlreadyApplied: true,
      isExpired: false,
      isClosed: false,
      isUnavailable: false,
      checked: true,
      reason: "already_applied_detected",
      finalUrl,
      httpStatus,
      hasApplyButton: false,
      isEasyApply: false,
      isExternalApply: false,
      externalLink: null,
    };
  }

  // Step 3: HTTP dead / removed / unavailable signals.
  if (
    snapshot.isNotFoundSignal ||
    (httpStatus !== null && (httpStatus === 400 || httpStatus === 404 || httpStatus === 410 || httpStatus === 451 || httpStatus >= 500))
  ) {
    return {
      status: "unavailable",
      isAvailable: false,
      isAlreadyApplied: false,
      isExpired: false,
      isClosed: false,
      isUnavailable: true,
      checked: true,
      reason: httpStatus ? `http_status_${httpStatus}` : "not_found_or_removed",
      finalUrl,
      httpStatus,
      hasApplyButton: false,
      isEasyApply: false,
      isExternalApply: false,
      externalLink: null,
    };
  }

  const combinedMeta = `${title} ${headingText}`.trim();

  // Step 4: Expired vs Closed vs Unavailable textual signals.
  if (
    snapshot.isExpiredSignal ||
    EXPIRED_SIGNAL_REGEX.test(combinedMeta) ||
    EXPIRED_SIGNAL_REGEX.test(bodyText)
  ) {
    return {
      status: "expired",
      isAvailable: false,
      isAlreadyApplied: false,
      isExpired: true,
      isClosed: false,
      isUnavailable: false,
      checked: true,
      reason: "job_expired_detected",
      finalUrl,
      httpStatus,
      hasApplyButton: false,
      isEasyApply: false,
      isExternalApply: false,
      externalLink: null,
    };
  }

  if (
    snapshot.isClosedSignal ||
    CLOSED_SIGNAL_REGEX.test(combinedMeta) ||
    CLOSED_SIGNAL_REGEX.test(bodyText)
  ) {
    return {
      status: "closed",
      isAvailable: false,
      isAlreadyApplied: false,
      isExpired: false,
      isClosed: true,
      isUnavailable: false,
      checked: true,
      reason: "job_closed_detected",
      finalUrl,
      httpStatus,
      hasApplyButton: false,
      isEasyApply: false,
      isExternalApply: false,
      externalLink: null,
    };
  }

  if (
    UNAVAILABLE_SIGNAL_REGEX.test(combinedMeta) ||
    (bodyText.length < 3500 && UNAVAILABLE_SIGNAL_REGEX.test(bodyText)) ||
    !webInspection.valid
  ) {
    const reason = webInspection.valid ? "job_unavailable_detected" : webInspection.reason;
    const isClosedReason = reason.includes("closed");
    return {
      status: isClosedReason ? "closed" : "unavailable",
      isAvailable: false,
      isAlreadyApplied: false,
      isExpired: false,
      isClosed: isClosedReason,
      isUnavailable: !isClosedReason,
      checked: true,
      reason,
      finalUrl,
      httpStatus,
      hasApplyButton: false,
      isEasyApply: false,
      isExternalApply: false,
      externalLink: null,
    };
  }

  // Step 5: Apply button checks when caller inspected interactive controls.
  if (snapshot.hasApplyButton === false) {
    if (snapshot.isApplyButtonDisabled) {
      return {
        status: "closed",
        isAvailable: false,
        isAlreadyApplied: false,
        isExpired: false,
        isClosed: true,
        isUnavailable: false,
        checked: true,
        reason: "apply_button_disabled",
        finalUrl,
        httpStatus,
        hasApplyButton: false,
        isEasyApply: false,
        isExternalApply: false,
        externalLink: null,
      };
    }
    return {
      status: "unavailable",
      isAvailable: false,
      isAlreadyApplied: false,
      isExpired: false,
      isClosed: false,
      isUnavailable: true,
      checked: true,
      reason: "no_apply_button_found",
      finalUrl,
      httpStatus,
      hasApplyButton: false,
      isEasyApply: false,
      isExternalApply: false,
      externalLink: null,
    };
  }

  // Step 6: Only mark as "available" when we have either an active apply button OR a verified healthy page check.
  if (snapshot.hasApplyButton === true) {
    return {
      status: "available",
      isAvailable: true,
      isAlreadyApplied: false,
      isExpired: false,
      isClosed: false,
      isUnavailable: false,
      checked: true,
      reason: "active_apply_control_verified",
      finalUrl,
      httpStatus,
      hasApplyButton: true,
      isEasyApply: snapshot.isEasyApply,
      isExternalApply: snapshot.isExternalApply,
      externalLink: snapshot.externalLink ?? null,
    };
  }

  // Non-interactive static HTML fetch passed dead/challenge checks, but apply control was NOT explicitly verified.
  // Be honest: do NOT falsely assume accepting applications without verifying interactive apply control.
  return {
    status: "unverified",
    isAvailable: null,
    isAlreadyApplied: false,
    isExpired: false,
    isClosed: false,
    isUnavailable: false,
    checked: true,
    skipped: true,
    reason: "page_reachable_apply_control_unverified",
    finalUrl,
    httpStatus,
  };
}

function websiteCheckToAvailability(
  check: WebsiteLinkCheckResult,
  rawUrl: string
): AvailabilityEvaluation {
  const finalUrl = check.finalUrl || rawUrl;
  const httpStatus = check.status ?? null;
  if (check.skipped) {
    return {
      status: "unverified",
      isAvailable: null,
      isAlreadyApplied: false,
      isExpired: false,
      isClosed: false,
      isUnavailable: false,
      checked: check.checked,
      skipped: true,
      reason: check.reason,
      finalUrl,
      httpStatus,
    };
  }

  if (!check.valid) {
    const r = check.reason.toLowerCase();
    const isClosed = r.includes("closed");
    const isExpired = r.includes("expired");
    return {
      status: isExpired ? "expired" : isClosed ? "closed" : "unavailable",
      isAvailable: false,
      isAlreadyApplied: false,
      isExpired,
      isClosed,
      isUnavailable: !isClosed && !isExpired,
      checked: check.checked,
      reason: check.reason,
      finalUrl,
      httpStatus,
    };
  }

  // For plain HTTP fetch without DOM apply-button verification, report unverified rather than falsely claiming "accepting applications".
  return {
    status: "unverified",
    isAvailable: null,
    isAlreadyApplied: false,
    isExpired: false,
    isClosed: false,
    isUnavailable: false,
    checked: check.checked,
    skipped: true,
    reason: check.reason === "ok" ? "page_reachable_apply_control_unverified" : check.reason,
    finalUrl,
    httpStatus,
  };
}

export interface DetectPageAvailabilityOptions {
  excludeSelectors?: string;
  rootSelector?: string;
  /** Optional platform-supplied apply-button inspection to combine with centralized text/status checks. */
  applyControlOverride?: {
    hasApplyButton?: boolean;
    isEasyApply?: boolean;
    isExternalApply?: boolean;
    externalLink?: string | null;
    isApplyButtonDisabled?: boolean;
    isAlreadyAppliedSignal?: boolean;
    isClosedSignal?: boolean;
    isExpiredSignal?: boolean;
  };
}

export async function detectPageAvailability(
  page: Page,
  options?: DetectPageAvailabilityOptions
): Promise<AvailabilityEvaluation> {
  try {
    const excludeSel = options?.excludeSelectors || "aside, nav, footer, #global-nav, .jobs-similar-jobs";
    const rootSel = options?.rootSelector || "";

    const domSnapshot = await page.evaluate(
      (excl, rootSelector) => {
        const normalize = (s: string) => s.replace(/\s+/g, " ").trim();
        const isVis = (el: Element | null): boolean => {
          if (!el) return false;
          const h = el as HTMLElement;
          const style = window.getComputedStyle(h);
          if (style.display === "none" || style.visibility === "hidden" || style.opacity === "0") {
            return false;
          }
          if (el.getAttribute("aria-hidden") === "true") return false;
          return h.offsetParent !== null || h.offsetWidth > 0 || h.offsetHeight > 0 || h.getClientRects().length > 0;
        };

        const root = (rootSelector ? document.querySelector(rootSelector) : null) || document;
        const title = normalize(document.title || "");
        const headingEls = Array.from(root.querySelectorAll('h1, h2, [role="heading"]'))
          .filter((el) => !el.closest(excl) && isVis(el))
          .slice(0, 12);
        const headingText = normalize(
          headingEls.map((el) => (el as HTMLElement).innerText || el.textContent || "").join(" ")
        );

        const bodyText = normalize(
          ((root as HTMLElement).innerText || document.body?.innerText || document.body?.textContent || "").slice(0, 20000)
        );

        // Scan short status badges / buttons / banners for exact "applied" / "already applied" / "view conversation"
        const exactApplied = new Set([
          "applied",
          "already applied",
          "✓ applied",
          "applied ✓",
          "application submitted",
          "application sent",
          "application received",
          "view conversation",
        ]);
        const isAlreadyAppliedSignal = Array.from(
          root.querySelectorAll("span, button, a, p, div")
        ).some((el) => {
          if (el.closest(excl) || !isVis(el)) return false;
          if (el.tagName === "DIV" && el.children.length > 0) return false;
          const txt = normalize(el.textContent || "").toLowerCase();
          return exactApplied.has(txt) || txt.startsWith("applied on ");
        });

        // Generic active apply CTA check (used when caller doesn't pass applyControlOverride)
        const applyControls = Array.from(
          root.querySelectorAll<HTMLElement>("button, a, [role='button'], [role='link']")
        ).filter((el) => !el.closest(excl) && isVis(el));

        let hasEnabledApply = false;
        let hasDisabledApply = false;
        let detectedExternalLink: string | null = null;
        for (const el of applyControls) {
          const t = normalize(el.innerText || el.textContent || "").toLowerCase();
          const aria = normalize(el.getAttribute("aria-label") || "").toLowerCase();
          const isApplyLabel =
            el.classList.contains("jobs-apply-button") ||
            el.id === "apply-button" ||
            el.id === "apply-btn" ||
            el.id === "company-site-button" ||
            t === "apply" ||
            t === "apply now" ||
            t === "quick apply" ||
            t === "easy apply" ||
            t === "submit application" ||
            t.includes("apply on company") ||
            t.includes("apply on site") ||
            t.includes("apply externally") ||
            aria.includes("apply to this job") ||
            aria.includes("easy apply") ||
            aria.includes("apply on company") ||
            aria.includes("apply on site");

          if (!isApplyLabel) continue;
          const disabled = Boolean(
            (el as HTMLButtonElement).disabled || el.getAttribute("aria-disabled") === "true"
          );
          if (disabled) {
            hasDisabledApply = true;
            continue;
          }
          hasEnabledApply = true;
          const href = (el as HTMLAnchorElement).href || el.getAttribute("href") || "";
          if (href && /^https?:\/\//i.test(href) && !detectedExternalLink) {
            try {
              const targetHost = new URL(href).hostname.toLowerCase();
              if (targetHost !== window.location.hostname.toLowerCase()) {
                detectedExternalLink = href;
              }
            } catch {
              // ignore malformed href
            }
          }
        }

        const hasClosedBanner = Boolean(
          root.querySelector(
            '[data-test-job-expired-banner], .jobs-details__top-card--closed, [class*="job-expired"], [class*="job-closed"]'
          )
        );

        return {
          url: window.location.href,
          title,
          headingText,
          bodyText,
          isAlreadyAppliedSignal,
          hasClosedBanner,
          hasEnabledApply,
          hasDisabledApply,
          detectedExternalLink,
        };
      },
      excludeSel,
      rootSel
    );

    const ov = options?.applyControlOverride;
    return inspectPortalPageSnapshot({
      url: domSnapshot.url,
      title: domSnapshot.title,
      headingText: domSnapshot.headingText,
      bodyText: domSnapshot.bodyText,
      isAlreadyAppliedSignal: ov?.isAlreadyAppliedSignal ?? domSnapshot.isAlreadyAppliedSignal,
      isClosedSignal: ov?.isClosedSignal ?? domSnapshot.hasClosedBanner,
      isExpiredSignal: ov?.isExpiredSignal ?? false,
      hasApplyButton: ov?.hasApplyButton ?? (domSnapshot.hasEnabledApply ? true : false),
      isEasyApply: ov?.isEasyApply,
      isExternalApply: ov?.isExternalApply ?? Boolean(domSnapshot.detectedExternalLink),
      externalLink: ov?.externalLink ?? domSnapshot.detectedExternalLink,
      isApplyButtonDisabled: ov?.isApplyButtonDisabled ?? (!domSnapshot.hasEnabledApply && domSnapshot.hasDisabledApply),
    });
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    return {
      status: "unverified",
      isAvailable: null,
      isAlreadyApplied: false,
      isExpired: false,
      isClosed: false,
      isUnavailable: false,
      checked: false,
      skipped: true,
      reason: `page_inspection_failed: ${msg.slice(0, 160)}`,
    };
  }
}

/**
 * Verifies that an application was actually submitted on the page after clicking Submit/Apply.
 * NEVER assumes submission succeeded solely because a button was clicked or a modal closed.
 */
export async function verifyApplicationSubmitted(
  page: Page,
  options?: { extraSuccessSelectors?: string[]; excludeSelectors?: string }
): Promise<{ verified: boolean; reason: string }> {
  try {
    return await page.evaluate(
      (phrases, selectors, excl) => {
        const normalize = (s: string) => s.replace(/\s+/g, " ").trim().toLowerCase();
        const isVis = (el: Element | null): boolean => {
          if (!el) return false;
          const h = el as HTMLElement;
          const style = window.getComputedStyle(h);
          if (style.display === "none" || style.visibility === "hidden" || style.opacity === "0") {
            return false;
          }
          return h.offsetParent !== null || h.offsetWidth > 0 || h.offsetHeight > 0 || h.getClientRects().length > 0;
        };

        for (const sel of selectors) {
          const el = document.querySelector(sel);
          if (el && isVis(el)) {
            return { verified: true, reason: `matched_selector:${sel}` };
          }
        }

        const bodyText = normalize(document.body?.innerText || document.body?.textContent || "");
        for (const phrase of phrases) {
          if (bodyText.includes(phrase)) {
            return { verified: true, reason: `matched_phrase:${phrase}` };
          }
        }

        const exactTokens = new Set([
          "applied",
          "✓ applied",
          "applied ✓",
          "already applied",
          "application submitted",
          "application sent",
          "view conversation",
        ]);
        const badgeHit = Array.from(document.querySelectorAll("button, span, a, p, div")).find((el) => {
          if (el.closest(excl) || !isVis(el)) return false;
          if (el.tagName === "DIV" && el.children.length > 0) return false;
          const txt = normalize(el.textContent || "");
          return exactTokens.has(txt) || txt.startsWith("applied on ");
        });
        if (badgeHit) {
          return { verified: true, reason: "matched_applied_badge" };
        }

        return { verified: false, reason: "no_confirmation_detected" };
      },
      SUBMISSION_CONFIRMED_PHRASES,
      options?.extraSuccessSelectors || [],
      options?.excludeSelectors || "aside, nav, footer, .jobs-similar-jobs"
    );
  } catch (err) {
    return {
      verified: false,
      reason: `verification_error:${err instanceof Error ? err.message : String(err)}`,
    };
  }
}

// ---------------------------------------------------------------------------
// 3. Centralized Full Job Validator (Used by ALL Portals & API Endpoint)
// ---------------------------------------------------------------------------

function buildAvailabilityCheckItem(av: AvailabilityEvaluation): ValidationCheckItem {
  if (av.status === "available") {
    return {
      key: "availability",
      label: "Availability & Accepting Applications",
      status: "pass",
      detail: "Verified active job listing accepting applications.",
    };
  }
  if (av.status === "already_applied") {
    return {
      key: "availability",
      label: "Availability & Accepting Applications",
      status: "warn",
      detail: "Listing indicates you have already applied.",
    };
  }
  if (av.status === "expired") {
    return {
      key: "availability",
      label: "Availability & Accepting Applications",
      status: "fail",
      detail: `Job listing has expired (${av.reason}).`,
    };
  }
  if (av.status === "closed") {
    return {
      key: "availability",
      label: "Availability & Accepting Applications",
      status: "fail",
      detail: `Job is closed / no longer accepting applications (${av.reason}).`,
    };
  }
  if (av.status === "unavailable") {
    return {
      key: "availability",
      label: "Availability & Accepting Applications",
      status: "fail",
      detail: `Job listing is unavailable or removed (${av.reason}).`,
    };
  }
  return {
    key: "availability",
    label: "Availability & Accepting Applications",
    status: "warn",
    detail: `Could not confirm live availability (${av.reason}). Verify manually before proceeding.`,
  };
}

export async function validateJobCandidate(
  input: ValidateJobCandidateInput
): Promise<JobValidationResult> {
  const verifiedAt = new Date().toISOString();
  const blockingReasons: string[] = [];
  const warnings: string[] = [];
  const checks: ValidationCheckItem[] = [];

  const rawPrimaryUrl = input.jobUrl || input.portalApplyLink || input.websiteApplyLink || null;
  const unwrappedPrimary = rawPrimaryUrl ? unwrapJobLink(rawPrimaryUrl) : null;
  const analyzed = rawPrimaryUrl ? analyzeJobUrl(rawPrimaryUrl) : null;
  const portalName =
    normalizeText(input.sourceName) ||
    inferPortalNameFromUrl(unwrappedPrimary || input.portalApplyLink || input.websiteApplyLink);

  const portalJobId =
    normalizeText(input.jobId) ||
    analyzed?.portalJobId ||
    (unwrappedPrimary ? extractPortalJobIdFromUrl(unwrappedPrimary) : null) ||
    null;

  const portalApplyLink =
    input.portalApplyLink ||
    (unwrappedPrimary && isKnownPortalUrl(unwrappedPrimary) ? unwrappedPrimary : null);
  const websiteApplyLink =
    input.websiteApplyLink ||
    (unwrappedPrimary && !isKnownPortalUrl(unwrappedPrimary) ? unwrappedPrimary : null);

  // 1. Cross-Portal Duplicate & Already-Applied Check (Database + Redis + Active/Queue Locks)
  let dupResult: JobDuplicateCheckResult = {
    exists: false,
    isApplied: false,
    isInQueue: false,
    isApplying: false,
  };
  let dupChecked = false;

  const hasDupKeys = Boolean(
    portalJobId ||
      input.jobId ||
      portalApplyLink ||
      websiteApplyLink ||
      input.extraIds?.some(Boolean) ||
      input.extraLinks?.some(Boolean)
  );

  if (hasDupKeys) {
    dupChecked = true;
    dupResult = await checkJobDuplicate(
      {
        jobId: portalJobId || input.jobId,
        extraIds: input.extraIds,
        portalApplyLink,
        websiteApplyLink,
        extraLinks: input.extraLinks,
      },
      input.duplicateOptions
    );

    // Ignore self-match when user explicitly validates an existing job record in JobDetailModal.
    if (
      dupResult.exists &&
      input.excludeRecordId &&
      dupResult.existingRowId &&
      dupResult.existingRowId.toLowerCase() === input.excludeRecordId.trim().toLowerCase()
    ) {
      dupResult = {
        exists: false,
        isApplied: false,
        isInQueue: false,
        isApplying: false,
      };
    }
  }

  // 2. Live Availability Verification (DOM snapshot / live page / HTTP fetch)
  let availability: AvailabilityEvaluation;
  if (input.pageState) {
    availability = inspectPortalPageSnapshot(input.pageState);
  } else if (input.page) {
    availability = await detectPageAvailability(input.page, {
      excludeSelectors: input.excludeSelectors,
    });
  } else if (input.requireLiveCheck !== false && (websiteApplyLink || portalApplyLink || unwrappedPrimary)) {
    const targetUrl =
      (websiteApplyLink && isWebsiteApplyLink(portalApplyLink, websiteApplyLink)
        ? websiteApplyLink
        : null) ||
      unwrappedPrimary ||
      portalApplyLink ||
      websiteApplyLink;
    if (targetUrl) {
      const linkCheck = await validateWebsiteApplyPage(targetUrl, input.browser);
      availability = websiteCheckToAvailability(linkCheck, targetUrl);
    } else {
      availability = {
        status: "unverified",
        isAvailable: null,
        isAlreadyApplied: false,
        isExpired: false,
        isClosed: false,
        isUnavailable: false,
        checked: false,
        skipped: true,
        reason: "no_valid_url_provided",
      };
    }
  } else {
    availability = {
      status: "unverified",
      isAvailable: null,
      isAlreadyApplied: false,
      isExpired: false,
      isClosed: false,
      isUnavailable: false,
      checked: false,
      skipped: true,
      reason: unwrappedPrimary ? "live_check_skipped" : "no_url_provided",
      finalUrl: unwrappedPrimary,
    };
  }

  // Respect known DB record terminal statuses (`applied` / `expired`) if live check didn't override.
  const knownStatus = (input.knownRecordStatus || dupResult.existingStatus || "").trim().toLowerCase();
  const isAlreadyApplied =
    availability.isAlreadyApplied || dupResult.isApplied || knownStatus === "applied";

  if (isAlreadyApplied && !availability.isAlreadyApplied) {
    availability = {
      ...availability,
      isAlreadyApplied: true,
    };
  }

  if (availability.status === "unverified" && knownStatus === "expired") {
    availability = {
      ...availability,
      status: "expired",
      isAvailable: false,
      isExpired: true,
      reason: "recorded_expired_in_db",
    };
  }

  checks.push(buildAvailabilityCheckItem(availability));

  if (availability.status === "expired") {
    blockingReasons.push(`Job is expired (${availability.reason}).`);
  } else if (availability.status === "closed") {
    blockingReasons.push(`Job is closed and no longer accepting applications (${availability.reason}).`);
  } else if (availability.status === "unavailable") {
    blockingReasons.push(`Job listing is unavailable or removed (${availability.reason}).`);
  } else if (availability.status === "unverified") {
    warnings.push(`Live availability could not be verified (${availability.reason}). Do not assume this job is open.`);
  }

  // Already Applied check item
  if (isAlreadyApplied) {
    const src = availability.isAlreadyApplied
      ? "Detected directly on job portal page."
      : dupResult.isApplied
        ? `Recorded as applied in database (matched by ${dupResult.matchedBy}: ${dupResult.matchedValue}).`
        : "Job record is marked as applied.";
    checks.push({
      key: "already_applied",
      label: "Already Applied Check",
      status: "fail",
      detail: src,
    });
    blockingReasons.push(`Already applied: ${src}`);
  } else if (availability.status === "unverified" && !dupChecked) {
    checks.push({
      key: "already_applied",
      label: "Already Applied Check",
      status: "warn",
      detail: "No Job URL or Job ID provided; cannot verify prior application in database.",
    });
    warnings.push("Provide a Job URL or Job ID to verify whether you have already applied.");
  } else {
    checks.push({
      key: "already_applied",
      label: "Already Applied Check",
      status: "pass",
      detail: "No prior application detected across database or portal view.",
    });
  }

  // Duplicate check item
  if (dupResult.exists) {
    const desc = dupResult.isApplying
      ? `Currently being processed in an active worker (${dupResult.matchedBy}: ${dupResult.matchedValue}).`
      : dupResult.isInQueue
        ? `Already queued for processing (${dupResult.matchSource}, ${dupResult.matchedBy}: ${dupResult.matchedValue}).`
        : `Duplicate found in database (${dupResult.existingStatus || dupResult.status || "tracked"}, ${dupResult.matchedBy}: ${dupResult.matchedValue}).`;
    checks.push({
      key: "duplicate",
      label: "Cross-Portal Duplicate Check",
      status: "fail",
      detail: desc,
    });
    if (!isAlreadyApplied) {
      blockingReasons.push(desc);
    }
  } else if (dupChecked) {
    checks.push({
      key: "duplicate",
      label: "Cross-Portal Duplicate Check",
      status: "pass",
      detail: "No matching job found across LinkedIn, Naukri, Instahyre, Wellfound, Cutshort, or external records.",
    });
  } else {
    checks.push({
      key: "duplicate",
      label: "Cross-Portal Duplicate Check",
      status: "warn",
      detail: "Skipped: no Job URL or Job ID provided for cross-portal deduplication.",
    });
  }

  // 3. Centralized Job Rules & Restrictions Check
  const effectiveDescription = input.jdText || input.description || "";
  const rules = validateJobRules({
    companyName: input.companyName,
    role: input.role,
    description: effectiveDescription,
    salary: input.salary,
    employmentType: input.employmentType,
    requireCompany: input.requireCompany,
    requireDescription: input.requireDescription,
  });

  if (rules.passed) {
    checks.push({
      key: "rules",
      label: "Job Rules & Restrictions",
      status: "pass",
      detail: "Company, employment type, and compensation pass profile rules.",
    });
  } else {
    checks.push({
      key: "rules",
      label: "Job Rules & Restrictions",
      status: "fail",
      detail: rules.reasons.join(" "),
    });
    blockingReasons.push(...rules.reasons);
  }

  // 4. Optional AI Eligibility & JD Match Score (via existing discovery coordinator!)
  let aiEvaluation: JobAiValidationSummary | null = null;
  if (input.runAiEvaluation && input.aiEvaluator) {
    if (!effectiveDescription.trim()) {
      aiEvaluation = {
        checked: false,
        error: "No job description text available for eligibility & JD Match Score calculation.",
        isEligible: null,
        matchTier: null,
        roleCategory: null,
        selectedProfile: null,
        secondaryProfile: null,
        eligibilityReasoning: null,
        selectionReasoning: null,
        jdMatchScore: null,
        selectionProbability: null,
        shortlistingChances: null,
        matchedRole: null,
        matchedKeywords: [],
        missingKeywords: [],
        missingMandatory: [],
        criticalBlockers: [],
        appliedCaps: [],
        dimensionScores: null,
        scoreExplanation: null,
        validationFlags: [],
      };
      checks.push({
        key: "eligibility",
        label: "Profile Eligibility",
        status: "warn",
        detail: "Skipped: provide the job description to run eligibility validation.",
      });
      checks.push({
        key: "jd_match",
        label: "JD Match Score",
        status: "warn",
        detail: "Skipped: provide the job description to calculate the JD Match Score.",
      });
    } else {
      try {
        aiEvaluation = await input.aiEvaluator({
          jdText: effectiveDescription,
          company: input.companyName,
          role: input.role,
          jobUrl: unwrappedPrimary,
          externalJobId: portalJobId,
          portalName,
        });

        if (aiEvaluation.checked) {
          if (aiEvaluation.isEligible === true) {
            checks.push({
              key: "eligibility",
              label: "Profile Eligibility",
              status: "pass",
              detail: `${aiEvaluation.matchTier || "HIGH"} · ${aiEvaluation.roleCategory || "Track matched"}${
                aiEvaluation.selectedProfile ? ` (${aiEvaluation.selectedProfile} resume)` : ""
              }. ${aiEvaluation.eligibilityReasoning || ""}`.trim(),
            });
          } else if (aiEvaluation.isEligible === false) {
            checks.push({
              key: "eligibility",
              label: "Profile Eligibility",
              status: "fail",
              detail: aiEvaluation.eligibilityReasoning || "Candidate marked ineligible by discovery rules.",
            });
            blockingReasons.push(
              `Ineligible: ${aiEvaluation.eligibilityReasoning || "Does not meet profile eligibility requirements."}`
            );
          } else {
            checks.push({
              key: "eligibility",
              label: "Profile Eligibility",
              status: "warn",
              detail: aiEvaluation.error || "Eligibility could not be determined.",
            });
          }

          if (typeof aiEvaluation.jdMatchScore === "number") {
            const scoreStatus: ValidationCheckState =
              aiEvaluation.jdMatchScore >= 70 ? "pass" : aiEvaluation.jdMatchScore >= 45 ? "warn" : "fail";
            checks.push({
              key: "jd_match",
              label: "JD Match Score",
              status: scoreStatus,
              detail: `${aiEvaluation.jdMatchScore.toFixed(1)}% JD Match${
                typeof aiEvaluation.selectionProbability === "number"
                  ? ` · ~${aiEvaluation.selectionProbability.toFixed(1)}% est. selection fit (uncalibrated)`
                  : ""
              }${aiEvaluation.shortlistingChances ? ` · ${aiEvaluation.shortlistingChances.replace(/_/g, " ")}` : ""}.`,
            });
          } else {
            checks.push({
              key: "jd_match",
              label: "JD Match Score",
              status: "warn",
              detail: "JD Match Score was not returned.",
            });
          }
        } else {
          const errMsg = aiEvaluation.error || "AI eligibility/scoring service unavailable.";
          checks.push({
            key: "eligibility",
            label: "Profile Eligibility",
            status: "warn",
            detail: errMsg,
          });
          checks.push({
            key: "jd_match",
            label: "JD Match Score",
            status: "warn",
            detail: errMsg,
          });
          warnings.push(`AI eligibility/scoring could not complete: ${errMsg}`);
        }
      } catch (err) {
        const errMsg = err instanceof Error ? err.message : String(err);
        aiEvaluation = {
          checked: false,
          error: errMsg,
          isEligible: null,
          matchTier: null,
          roleCategory: null,
          selectedProfile: null,
          secondaryProfile: null,
          eligibilityReasoning: null,
          selectionReasoning: null,
          jdMatchScore: null,
          selectionProbability: null,
          shortlistingChances: null,
          matchedRole: null,
          matchedKeywords: [],
          missingKeywords: [],
          missingMandatory: [],
          criticalBlockers: [],
          appliedCaps: [],
          dimensionScores: null,
          scoreExplanation: null,
          validationFlags: [],
        };
        checks.push({
          key: "eligibility",
          label: "Profile Eligibility",
          status: "warn",
          detail: errMsg,
        });
        checks.push({
          key: "jd_match",
          label: "JD Match Score",
          status: "warn",
          detail: errMsg,
        });
        warnings.push(`AI eligibility/scoring failed: ${errMsg}`);
      }
    }
  }

  // 5. Compute Authoritative Overall Status & `canProceed`
  let overallStatus: JobValidationOverallStatus;
  if (isAlreadyApplied) {
    overallStatus = "already_applied";
  } else if (availability.status === "expired") {
    overallStatus = "expired";
  } else if (availability.status === "closed") {
    overallStatus = "closed";
  } else if (availability.status === "unavailable") {
    overallStatus = "unavailable";
  } else if (dupResult.exists) {
    overallStatus = "duplicate";
  } else if (!rules.passed) {
    overallStatus = "blocked_by_rules";
  } else if (aiEvaluation?.checked && aiEvaluation.isEligible === false) {
    overallStatus = "ineligible";
  } else if (availability.status === "unverified" || (input.runAiEvaluation && !aiEvaluation?.checked)) {
    overallStatus = "unverified";
  } else {
    overallStatus = "valid";
  }

  const canProceed = overallStatus === "valid";

  return {
    overallStatus,
    canProceed,
    portalName,
    normalizedUrl: unwrappedPrimary,
    portalJobId,
    availability,
    duplicate: {
      checked: dupChecked,
      exists: dupResult.exists,
      isApplied: dupResult.isApplied,
      isInQueue: dupResult.isInQueue,
      isApplying: dupResult.isApplying,
      status: dupResult.status ?? null,
      existingStatus: dupResult.existingStatus ?? null,
      matchSource: dupResult.matchSource ?? null,
      matchedBy: dupResult.matchedBy ?? null,
      matchedValue: dupResult.matchedValue ?? null,
      existingRowId: dupResult.existingRowId ?? null,
    },
    rules,
    aiEvaluation,
    checks,
    blockingReasons,
    warnings,
    verifiedAt,
  };
}
