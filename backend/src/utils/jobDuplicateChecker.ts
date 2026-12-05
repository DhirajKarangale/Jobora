import { pool } from "../cloud/db/pool.ts";

export interface JobDuplicateCheckInput {
  jobId?: string | null;
  portalApplyLink?: string | null;
  websiteApplyLink?: string | null;
  extraIds?: (string | null | undefined)[];
  extraLinks?: (string | null | undefined)[];
}

export interface JobDuplicateCheckResult {
  exists: boolean;
  isApplied: boolean;
  matchedBy?: "jobId" | "link";
  matchedValue?: string;
  existingRowId?: string;
}

export interface AnalyzedJobUrl {
  valid: boolean;
  unwrappedUrl: string | null;
  host: string;
  canonicalKeys: string[];
  sqlPatterns: string[];
  portalJobId?: string;
}

const TRACKING_QUERY_PARAMS = new Set([
  "utm_source",
  "utm_medium",
  "utm_campaign",
  "utm_term",
  "utm_content",
  "utm_id",
  "utm_name",
  "source",
  "src",
  "ref",
  "refid",
  "reference",
  "referrer",
  "referral",
  "trk",
  "trkinfo",
  "trackingid",
  "gh_src",
  "lever-source",
  "ashby_src",
  "fbclid",
  "gclid",
  "msclkid",
  "mc_cid",
  "mc_eid",
  "_ga",
  "_gl",
  "companyname",
  "applicanttrackingsystemname",
  "ebp",
  "recommendedflavor",
  "sid",
  "vjs",
]);

const GENERIC_ROOT_SEGMENTS = new Set([
  "jobs",
  "job",
  "careers",
  "career",
  "openings",
  "positions",
  "opportunities",
  "apply",
  "search",
  "search-results",
  "work-with-us",
  "about",
  "about-us",
  "home",
  "index.html",
  "how-jobgether-works",
  "join-us",
  "hiring",
  "job-listings",
]);

const GENERIC_FULL_PATHS = new Set([
  "/candidate/opportunities",
  "/profile/all-jobs",
  "/jobs/search",
  "/jobs/search-results",
  "/careers/jobs",
  "/careers/search",
]);

const SHARED_PORTAL_HOSTS = new Set([
  "linkedin.com",
  "naukri.com",
  "wellfound.com",
  "angel.co",
  "cutshort.io",
  "instahyre.com",
  "boards.greenhouse.io",
  "job-boards.greenhouse.io",
  "jobs.lever.co",
  "jobs.ashbyhq.com",
  "jobs.smartrecruiters.com",
]);

function isGenericIdToken(val: string): boolean {
  const s = val.trim().toLowerCase();
  return !s || s === "null" || s === "undefined" || s === "none";
}

function unwrapRedirectUrl(rawUrl: string): string | null {
  let current = rawUrl.trim();
  if (!current || current === "about:blank" || current.startsWith("javascript:") || current.startsWith("mailto:") || current === "#") {
    return null;
  }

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

    const host = parsed.hostname.toLowerCase();
    const path = parsed.pathname.toLowerCase();
    const isRedirectWrapper =
      (host.includes("linkedin.com") && path.startsWith("/safety/go")) ||
      path.includes("/gateway") ||
      path.includes("/redirect");

    if (isRedirectWrapper) {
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
      if (host.includes("linkedin.com") && path.startsWith("/safety/go")) {
        return null;
      }
    }

    return parsed.toString();
  }

  return current;
}

export function extractPortalJobIdFromUrl(rawUrl: string): string | null {
  const unwrapped = unwrapRedirectUrl(rawUrl);
  if (!unwrapped) return null;

  try {
    const u = new URL(unwrapped);
    const host = u.hostname.toLowerCase().replace(/^www\./, "");
    const path = u.pathname;

    if (host.endsWith("linkedin.com")) {
      const viewMatch = path.match(/\/jobs\/view\/(?:[^/?#]*?-)?(\d{6,})(?:\/|$)/i);
      if (viewMatch) return viewMatch[1];
      const currentJobId = u.searchParams.get("currentJobId");
      if (currentJobId && /^\d{6,}$/.test(currentJobId.trim())) return currentJobId.trim();
    }

    if (host.endsWith("naukri.com")) {
      const naukriMatch = path.match(/\/job-listings-(?:.*?-)?(\d{6,})(?:\/|$)/i);
      if (naukriMatch) return naukriMatch[1];
    }

    if (host.endsWith("wellfound.com") || host.endsWith("angel.co")) {
      const slugParam = u.searchParams.get("job_listing_slug");
      if (slugParam && slugParam.trim()) return slugParam.trim().toLowerCase();
      const wfPathMatch = path.match(/\/jobs\/(\d+-[^/?#]+)/i);
      if (wfPathMatch) return wfPathMatch[1].toLowerCase();
    }

    if (host.endsWith("cutshort.io")) {
      const csMatch = path.match(/\/job\/([^/?#]+)/i);
      if (csMatch && csMatch[1]) return csMatch[1].trim().toLowerCase();
    }
  } catch {
    return null;
  }

  return null;
}

function stripLeadingLocale(pathname: string): string {
  // Strips /en-us, /en-gb, /en, /us/en when followed by another path segment
  return pathname.replace(/^\/(?:[a-z]{2}(?:-[a-z]{2})?)(?:\/[a-z]{2})?(?=\/[^/]+)/i, "");
}

function stripActionSuffix(pathname: string): string {
  const stripped = pathname.replace(/\/(?:apply|application)\/?$/i, "");
  return stripped.length > 0 && stripped !== "/" ? stripped : pathname;
}

export function analyzeJobUrl(rawUrl: string | null | undefined): AnalyzedJobUrl {
  const invalid: AnalyzedJobUrl = {
    valid: false,
    unwrappedUrl: null,
    host: "",
    canonicalKeys: [],
    sqlPatterns: [],
  };

  if (!rawUrl || typeof rawUrl !== "string") return invalid;
  const unwrapped = unwrapRedirectUrl(rawUrl);
  if (!unwrapped) return invalid;

  let parsed: URL;
  try {
    parsed = new URL(unwrapped);
  } catch {
    return invalid;
  }

  const host = parsed.hostname.toLowerCase().replace(/^www\./, "");
  if (!host || host === "about:blank" || host === "localhost") return invalid;

  const rawPath = parsed.pathname.replace(/\/+/g, "/").replace(/\/+$/, "").toLowerCase();
  const basePath = stripActionSuffix(rawPath);
  const localeFreePath = stripActionSuffix(stripLeadingLocale(basePath));

  // Filter out tracking/noise query parameters while keeping meaningful job/search params
  const hasUtmOrTracking = Array.from(parsed.searchParams.keys()).some(k => {
    const lk = k.toLowerCase();
    return lk.startsWith("utm_") || TRACKING_QUERY_PARAMS.has(lk);
  });

  const keptParams: [string, string][] = [];
  for (const [k, v] of parsed.searchParams.entries()) {
    const lk = k.toLowerCase();
    const lv = v.trim().toLowerCase();
    if (!lv) continue;
    if (lk.startsWith("utm_") || TRACKING_QUERY_PARAMS.has(lk)) continue;
    if (lk === "locations" && host.includes("myworkdayjobs.com")) continue;
    if (lk === "domain" && (hasUtmOrTracking || host.includes("microsoft.com"))) continue;
    if (lk === "currentjobid" && host.endsWith("linkedin.com") && /\/jobs\/view\//i.test(basePath)) continue;
    keptParams.push([lk, lv]);
  }
  keptParams.sort((a, b) => (a[0] === b[0] ? a[1].localeCompare(b[1]) : a[0].localeCompare(b[0])));
  const queryStr = keptParams.length > 0 ? `?${keptParams.map(([k, v]) => `${k}=${v}`).join("&")}` : "";

  const segments = basePath.split("/").filter(Boolean);
  const lastSeg = segments[segments.length - 1] || "";

  // Check if URL is non-specific (bare homepage, generic careers/listing page, ATS board root)
  const isBareHome = basePath === "" || basePath === "/";
  const isGenericPathOnly = segments.length > 0 && segments.every(s => GENERIC_ROOT_SEGMENTS.has(s));
  const isGenericFullPath = GENERIC_FULL_PATHS.has(basePath);
  const isAtsBoardRootOnly =
    ((host === "boards.greenhouse.io" ||
      host === "job-boards.greenhouse.io" ||
      host === "jobs.lever.co" ||
      host === "jobs.ashbyhq.com" ||
      host === "jobs.smartrecruiters.com") &&
      segments.length <= 1) ||
    (host.endsWith(".myworkdayjobs.com") && !basePath.includes("/job/") && !basePath.includes("/details/"));

  const isNonSpecificPath = isBareHome || isGenericPathOnly || isGenericFullPath || isAtsBoardRootOnly;

  const isJobIdentifyingParam = (key: string): boolean => {
    return /^(?:gh_jid|ashby_jid|job_listing_slug|currentjobid|jk|id|jid|code|slug|role)$|(?:job|req|requisition|opening|position|vacancy|posting|listing|opp)/i.test(
      key
    );
  };

  // Non-specific / search paths are ONLY valid if they carry a job-identifying query parameter (not search filters like ?matching=true)
  if (isNonSpecificPath && !keptParams.some(([k]) => isJobIdentifyingParam(k))) {
    return invalid;
  }

  const canonicalKeys = new Set<string>();
  const sqlPatterns = new Set<string>();
  const portalJobId = extractPortalJobIdFromUrl(unwrapped) || undefined;

  canonicalKeys.add(`${host}${basePath}${queryStr}`);
  if (localeFreePath !== basePath) {
    canonicalKeys.add(`${host}${localeFreePath}${queryStr}`);
  }

  // Portal-level canonical keys (handle slugged vs unslugged forms across portal DB records)
  if (host.endsWith("linkedin.com") && portalJobId) {
    canonicalKeys.add(`portal::linkedin::${portalJobId}`);
    sqlPatterns.add(`%${portalJobId}%`);
  } else if (host.endsWith("naukri.com") && portalJobId) {
    canonicalKeys.add(`portal::naukri::${portalJobId}`);
    sqlPatterns.add(`%${portalJobId}%`);
  } else if ((host.endsWith("wellfound.com") || host.endsWith("angel.co")) && portalJobId) {
    canonicalKeys.add(`portal::wellfound::${portalJobId}`);
    sqlPatterns.add(`%${portalJobId}%`);
  } else if (host.endsWith("cutshort.io") && portalJobId) {
    canonicalKeys.add(`portal::cutshort::${portalJobId}`);
    sqlPatterns.add(`%${portalJobId}%`);
  }

  // ATS-level canonical keys
  if (host.endsWith(".myworkdayjobs.com") && basePath.includes("/job/")) {
    const jobIdx = basePath.indexOf("/job/");
    const afterJob = basePath.slice(jobIdx);
    canonicalKeys.add(`ats::workday::${host}::${afterJob}`);
    const reqMatch = lastSeg.match(/_([a-z]+-?\d{4,}[a-z0-9-]*|\d{5,}[a-z0-9-]*)$/i);
    if (reqMatch) {
      canonicalKeys.add(`ats::workday::${host}::${reqMatch[1]}`);
      sqlPatterns.add(`%${reqMatch[1]}%`);
    }
  }

  if (host === "boards.greenhouse.io" || host === "job-boards.greenhouse.io") {
    const ghMatch = basePath.match(/^\/([^/]+)\/jobs\/(\d+)/i);
    if (ghMatch) {
      canonicalKeys.add(`ats::greenhouse::${ghMatch[1]}::${ghMatch[2]}`);
      sqlPatterns.add(`%/${ghMatch[1]}/jobs/${ghMatch[2]}%`);
      if (ghMatch[2].length >= 6) {
        canonicalKeys.add(`ats::gh_id::${ghMatch[2]}`);
        sqlPatterns.add(`%${ghMatch[2]}%`);
      }
    }
  }

  const ghJid = parsed.searchParams.get("gh_jid")?.trim().toLowerCase();
  if (ghJid && /^\d+$/.test(ghJid)) {
    canonicalKeys.add(`ats::gh_jid::${host}::${ghJid}`);
    sqlPatterns.add(`%gh_jid=${ghJid}%`);
    if (ghJid.length >= 6) {
      canonicalKeys.add(`ats::gh_id::${ghJid}`);
      sqlPatterns.add(`%${ghJid}%`);
    }
  }

  if (host === "jobs.lever.co" && segments.length >= 2) {
    canonicalKeys.add(`ats::lever::${segments[0]}::${segments[1]}`);
    sqlPatterns.add(`%${segments[0]}/${segments[1]}%`);
  }

  if (host === "jobs.ashbyhq.com" && segments.length >= 2) {
    canonicalKeys.add(`ats::ashby::${segments[0]}::${segments[1]}`);
    sqlPatterns.add(`%${segments[0]}/${segments[1]}%`);
  }

  if (host === "jobs.smartrecruiters.com" && segments.length >= 2) {
    const srId = segments[1].match(/^(\d{6,})/)?.[1] || segments[1];
    canonicalKeys.add(`ats::smartrecruiters::${segments[0]}::${srId}`);
    sqlPatterns.add(`%${segments[0]}/${srId}%`);
  }

  // SQL prefilter: narrow rows fast without dumping full table
  if (!SHARED_PORTAL_HOSTS.has(host)) {
    sqlPatterns.add(`%${host}%`);
  } else if (sqlPatterns.size === 0) {
    // Fallback for generic query/path on a shared host
    const token = keptParams[0]?.[1] || lastSeg;
    if (token.length >= 4) {
      sqlPatterns.add(`%${token}%`);
    } else {
      sqlPatterns.add(`%${host}${basePath}%`);
    }
  }

  return {
    valid: true,
    unwrappedUrl: unwrapped,
    host,
    canonicalKeys: Array.from(canonicalKeys),
    sqlPatterns: Array.from(sqlPatterns),
    portalJobId,
  };
}

/**
 * Common cross-portal duplicate / already-applied checker.
 * Extracts and compares candidate jobId(s) against DB source_job_id & external_job_id,
 * and loosely compares candidate portalApplyLink & websiteApplyLink interchangeably
 * against DB apply_link & portal_link. Generic homepages / root careers URLs are excluded
 * to prevent false positives on unapplied jobs.
 */
export async function checkJobDuplicate(input: JobDuplicateCheckInput): Promise<JobDuplicateCheckResult> {
  const candidateIds = new Set<string>();
  const candidateLinks: AnalyzedJobUrl[] = [];
  const candidateLinkKeySet = new Set<string>();
  const sqlPatterns = new Set<string>();

  const addCandidateId = (raw?: string | null) => {
    if (!raw || isGenericIdToken(raw)) return;
    candidateIds.add(raw.trim().toLowerCase());
  };

  addCandidateId(input.jobId);
  for (const id of input.extraIds || []) {
    addCandidateId(id);
  }

  const rawLinks = [input.portalApplyLink, input.websiteApplyLink, ...(input.extraLinks || [])];
  for (const link of rawLinks) {
    const analyzed = analyzeJobUrl(link);
    if (!analyzed.valid) continue;
    candidateLinks.push(analyzed);
    analyzed.canonicalKeys.forEach(k => candidateLinkKeySet.add(k));
    analyzed.sqlPatterns.forEach(p => sqlPatterns.add(p));
    if (analyzed.portalJobId) addCandidateId(analyzed.portalJobId);
  }

  if (candidateIds.size === 0 && candidateLinkKeySet.size === 0) {
    return { exists: false, isApplied: false };
  }

  const idsArr = Array.from(candidateIds);
  const patternsArr = Array.from(sqlPatterns);

  const { rows } = await pool.query<{
    id: string;
    source_job_id: string | null;
    external_job_id: string | null;
    apply_link: string | null;
    portal_link: string | null;
    applied_date: Date | null;
  }>(
    `
    SELECT id, source_job_id, external_job_id, apply_link, portal_link, applied_date
    FROM jobs
    WHERE (
      $1::text[] <> '{}'::text[]
      AND (LOWER(TRIM(source_job_id)) = ANY($1::text[]) OR LOWER(TRIM(external_job_id)) = ANY($1::text[]))
    )
    OR (
      $2::text[] <> '{}'::text[]
      AND (apply_link ILIKE ANY($2::text[]) OR portal_link ILIKE ANY($2::text[]))
    )
    LIMIT 250
    `,
    [idsArr, patternsArr]
  );

  for (const row of rows) {
    const rowSourceId = row.source_job_id ? row.source_job_id.trim().toLowerCase() : "";
    const rowExtId = row.external_job_id ? row.external_job_id.trim().toLowerCase() : "";

    if (rowSourceId && candidateIds.has(rowSourceId)) {
      return {
        exists: true,
        isApplied: Boolean(row.applied_date),
        matchedBy: "jobId",
        matchedValue: rowSourceId,
        existingRowId: String(row.id),
      };
    }

    if (rowExtId && candidateIds.has(rowExtId)) {
      return {
        exists: true,
        isApplied: Boolean(row.applied_date),
        matchedBy: "jobId",
        matchedValue: rowExtId,
        existingRowId: String(row.id),
      };
    }

    // Interchangeable loose comparison: candidate portalApplyLink / websiteApplyLink vs DB apply_link / portal_link
    const dbLinks = [row.apply_link, row.portal_link];
    for (const dbLink of dbLinks) {
      const dbAnalyzed = analyzeJobUrl(dbLink);
      if (!dbAnalyzed.valid) continue;

      if (dbAnalyzed.portalJobId && candidateIds.has(dbAnalyzed.portalJobId)) {
        return {
          exists: true,
          isApplied: Boolean(row.applied_date),
          matchedBy: "jobId",
          matchedValue: dbAnalyzed.portalJobId,
          existingRowId: String(row.id),
        };
      }

      for (const dbKey of dbAnalyzed.canonicalKeys) {
        if (candidateLinkKeySet.has(dbKey)) {
          return {
            exists: true,
            isApplied: Boolean(row.applied_date),
            matchedBy: "link",
            matchedValue: dbKey,
            existingRowId: String(row.id),
          };
        }
      }
    }
  }

  return { exists: false, isApplied: false };
}
