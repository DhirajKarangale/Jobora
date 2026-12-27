export const WAIT_TIME = 2000;
export const WAIT_TIME_AUTO_APPLY = 1000;
export const JOB_PORTAL_PAGINATATION = 3;
export const MAX_CONCURRENT_PORTALS = 5;
export const INSTAHYRE_APPLY_LIMIT = 50;

export const LINKEDIN_URL_JOB = "https://www.linkedin.com/jobs/view/";
export const LINKEDIN_URL_JOB_SEARCH = "https://www.linkedin.com/jobs/search-results/?currentJobId=4482896082&keywords=software%20engineer&origin=JOB_SEARCH_PAGE_JOB_FILTER&referralSearchId=43%2FYadmX%2BvDBa%2FqPxB4VuQ%3D%3D&f_TPR=r86400&f_SAL=f_SA_id_226001%3A272015";
// export const LINKEDIN_URL_JOB_SEARCH = "https://www.linkedin.com/jobs/search-results/?currentJobId=4474248810&keywords=software%20engineer&origin=JOB_SEARCH_PAGE_JOB_FILTER&referralSearchId=P9wi13uwVf24uQsmGd0Y%2BA%3D%3D&f_TPR=r604800&f_AL=true";
export const LINKEDIN_URL_JOB_SEARCH_EASY_APPLY = "https://www.linkedin.com/jobs/search-results/?currentJobId=4474248810&keywords=software%20engineer&origin=JOB_SEARCH_PAGE_JOB_FILTER&referralSearchId=P9wi13uwVf24uQsmGd0Y%2BA%3D%3D&f_TPR=r604800&f_AL=true";

export const INSTAHYRE_URL_JOB_SEARCH = "https://www.instahyre.com/candidate/opportunities/?matching=true";

export const WELLFOUND_URL_JOB = "https://wellfound.com/jobs?job_listing_slug=";
export const WELLFOUND_URL_JOB_SEARCH = "https://wellfound.com/jobs";

export const NAUKRI_URL_JOB = "https://www.naukri.com/job-listings-";
export const NAUKRI_URL_JOB_SEARCH = "https://www.naukri.com/software-engineer-software-developer-full-stack-developer-software-development-software-engineering-backend-developer-backend-engineer-frontend-developer-frontend-engineer-web-developer-javascript-developer-typescript-developer-react-developer-node-dot-js-developer-jobs?k=software%20engineer%2C%20software%20developer%2C%20full%20stack%20developer%2C%20software%20development%2C%20software%20engineering%2C%20backend%20developer%2C%20backend%20engineer%2C%20frontend%20developer%2C%20frontend%20engineer%2C%20web%20developer%2C%20javascript%20developer%2C%20typescript%20developer%2C%20react%20developer%2C%20node.js%20developer&nignbevent_src=jobsearchDeskGNB&experience=2&ctcFilter=100to500&ctcFilter=75to100&ctcFilter=50to75&ctcFilter=25to50&ctcFilter=15to25&ugTypeGid=12&ugTypeGid=9502&glbl_qcrc=1028&jobAge=7";

export const CURSHORT_URL_JOB = "https://cutshort.io/profile/all-jobs?matchesfor=65749e03eb780500f05b3e86&minsal=1500000&salaryCurrency=INR&minexp=0&maxexp=2&roletype=full_time";
export const CURSHORT_URL_JOB_SEARCH = "https://cutshort.io/job/"

export const blacklistedCompanies = ["infosys", "infy", "infi", "tcs", "tata consultancy services", "flexiple", "headout"];

export function isBlacklistedCompany(companyName: string | null | undefined): boolean {
  if (!companyName) return false;

  const normalized = String(companyName).toLowerCase().replace(/[-_]/g, ' ').trim();

  return blacklistedCompanies.some(blacklisted => {
    const cleanBlacklisted = blacklisted.toLowerCase().trim();
    if (!cleanBlacklisted) return false;
    const escaped = cleanBlacklisted.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    return new RegExp(`(?<![a-z0-9])${escaped}(?![a-z0-9])`, 'i').test(normalized);
  });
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

const JOB_PORTAL_HOSTS = [
  "linkedin.com",
  "lnkd.in",
  "naukri.com",
  "naukri.in",
  "wellfound.com",
  "angel.co",
  "cutshort.io",
  "instahyre.com",
] as const;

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
  return JOB_PORTAL_HOSTS.some((domain) => clean === domain || clean.endsWith(`.${domain}`));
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