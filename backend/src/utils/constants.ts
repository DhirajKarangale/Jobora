import {
  getBlacklistedCompanyAliases,
  getPortalSearchUrls,
  isBlacklistedCompanyFromProfile,
  loadProfileBundle,
} from "../profile/loader.ts";

const _wfPortal = loadProfileBundle().workflow_policies.portal_automation;
const _urls = getPortalSearchUrls();

export const WAIT_TIME = _wfPortal.wait_time_ms;
export const WAIT_TIME_AUTO_APPLY = _wfPortal.wait_time_auto_apply_ms;
export const JOB_PORTAL_PAGINATATION = _wfPortal.job_portal_pagination;
export const MAX_CONCURRENT_PORTALS = _wfPortal.max_concurrent_portals;
export const INSTAHYRE_APPLY_LIMIT = _wfPortal.instahyre_apply_limit;

export const LINKEDIN_URL_JOB = _urls.linkedinJobPrefix;
export const LINKEDIN_URL_JOB_SEARCH = _urls.linkedinSearchUrl;
export const LINKEDIN_URL_JOB_SEARCH_EASY_APPLY = _urls.linkedinEasyApplySearchUrl;

export const INSTAHYRE_URL_JOB_SEARCH = _urls.instahyreSearchUrl;

export const WELLFOUND_URL_JOB = _urls.wellfoundJobPrefix;
export const WELLFOUND_URL_JOB_SEARCH = _urls.wellfoundSearchUrl;

export const NAUKRI_URL_JOB = _urls.naukriJobPrefix;
export const NAUKRI_URL_JOB_SEARCH = _urls.naukriSearchUrl;

export const CURSHORT_URL_JOB = _urls.cutshortSearchUrl;
export const CURSHORT_URL_JOB_SEARCH = _urls.cutshortJobPrefix;

export const blacklistedCompanies = getBlacklistedCompanyAliases();

export function isBlacklistedCompany(companyName: string | null | undefined): boolean {
  return isBlacklistedCompanyFromProfile(companyName);
}

export const JOB_STATUSES = [
  "review_pending",
  "open_to_apply",
  "applied",
  "expired",
  "not_eligible",
] as const;

export type JobStatus = (typeof JOB_STATUSES)[number];

export function isValidJobStatus(value: unknown): value is JobStatus {
  return typeof value === "string" && (JOB_STATUSES as readonly string[]).includes(value);
}

export function getJobPortalHosts(): string[] {
  const domains = loadProfileBundle().workflow_policies.portal_automation.portal_domains;
  return domains && domains.length > 0 ? domains : [];
}

export function unwrapJobLink(value: unknown): string | null {
  if (typeof value !== "string") return null;
  let current = value.trim();
  if (!current) return null;

  for (let hop = 0; hop < 3; hop++) {
    let parsed: URL;
    try {
      parsed = new URL(current);
    } catch {
      return null;
    }

    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
      return null;
    }

    const host = parsed.hostname.trim().toLowerCase();
    if (
      !host ||
      host === "localhost" ||
      host === "127.0.0.1" ||
      host === "0.0.0.0" ||
      host === "[::1]" ||
      host === "about:blank" ||
      !host.includes(".") ||
      host.startsWith(".") ||
      host.endsWith(".") ||
      host.includes("..")
    ) {
      return null;
    }

    const path = parsed.pathname.toLowerCase();
    if (
      (host === "linkedin.com" || host.endsWith(".linkedin.com")) &&
      path.startsWith("/safety/go")
    ) {
      const target =
        parsed.searchParams.get("url") ||
        parsed.searchParams.get("target") ||
        parsed.searchParams.get("redirect") ||
        parsed.searchParams.get("redirect_url") ||
        parsed.searchParams.get("dest");
      if (!target || !target.trim()) return null;
      current = target.trim();
      continue;
    }

    if (path.includes("/gateway") || path.includes("/redirect")) {
      const target =
        parsed.searchParams.get("url") ||
        parsed.searchParams.get("target") ||
        parsed.searchParams.get("redirect") ||
        parsed.searchParams.get("redirect_url") ||
        parsed.searchParams.get("dest");
      if (target && /^https?:\/\//i.test(target.trim())) {
        current = target.trim();
        continue;
      }
    }

    return parsed.toString();
  }

  return null;
}

export function isValidJobLink(value: unknown): boolean {
  return unwrapJobLink(value) !== null;
}

export function hasValidJobLinks(portalLink: unknown, applyLink: unknown): boolean {
  return isValidJobLink(portalLink) || isValidJobLink(applyLink);
}

function isJobPortalHostname(hostname: string): boolean {
  const clean = hostname.trim().toLowerCase().replace(/^www\./, "");
  return getJobPortalHosts().some((domain) => clean === domain || clean.endsWith(`.${domain}`));
}

export function isWebsiteApplyLink(portalLink: unknown, applyLink: unknown): boolean {
  const unwrappedApply = unwrapJobLink(applyLink);
  if (!unwrappedApply) return false;

  let applyParsed: URL;
  try {
    applyParsed = new URL(unwrappedApply);
  } catch {
    return false;
  }

  if (isJobPortalHostname(applyParsed.hostname)) {
    return false;
  }

  const unwrappedPortal = unwrapJobLink(portalLink);
  if (unwrappedPortal) {
    try {
      const portalParsed = new URL(unwrappedPortal);
      const norm = (u: URL) =>
        `${u.hostname.toLowerCase().replace(/^www\./, "")}${u.pathname.replace(/\/+$/, "").toLowerCase()}${u.search}`;
      if (norm(applyParsed) === norm(portalParsed)) {
        return false;
      }
    } catch {
      // ignore invalid portal URL during comparison
    }
  }

  return true;
}

export interface DataJob {
  id: string | null;
  sourceName: string;
  sourceJobId: string;
  companyName: string | null;
  jobId: string | null;
  description: string | null;
  link: string | null;
  portal_link: string | null;
  role: string | null;
  isEligible?: boolean;
  status?: JobStatus;
}