import { AsyncLocalStorage } from "node:async_hooks";
import { randomUUID } from "node:crypto";
import { pool } from "../cloud/db/pool.ts";
import { redis, connectRedis } from "../cloud/redis/config.ts";
import { loadProfileBundle } from "../profile/loader.ts";

export interface JobDuplicateCheckInput {
  jobId?: string | null;
  portalApplyLink?: string | null;
  websiteApplyLink?: string | null;
  extraIds?: (string | null | undefined)[];
  extraLinks?: (string | null | undefined)[];
}

export type JobDuplicateMatchSource =
  | "active_apply"
  | "processing_queue"
  | "redis_queue"
  | "database";

export type JobDuplicateStatus =
  | "applying"
  | "queued"
  | "applied"
  | "processed"
  | "pending";

export interface JobDuplicateCheckOptions {
  ignoreClaimToken?: string;
  ignoreQueueToken?: string;
  skipActiveApplyCheck?: boolean;
  skipQueueCheck?: boolean;
  skipRedisCheck?: boolean;
}

export interface JobDuplicateCheckResult {
  exists: boolean;
  isApplied: boolean;
  isInQueue: boolean;
  isApplying: boolean;
  status?: JobDuplicateStatus;
  existingStatus?: string | null;
  matchSource?: JobDuplicateMatchSource;
  matchedBy?: "jobId" | "link";
  matchedValue?: string;
  existingRowId?: string;
}

export interface JobLockContextOptions extends JobDuplicateCheckOptions {
  queueToken?: string;
  queueItemId?: string;
}

export interface ActiveJobClaim {
  token: string;
  checkAndRegister(extraInput: JobDuplicateCheckInput): Promise<JobDuplicateCheckResult>;
}

export type JobProcessingLockOutcome<T> =
  | { skipped: true; duplicate: JobDuplicateCheckResult }
  | { skipped: false; result: T };

export interface RegisteredQueueItem {
  itemId: string;
  input: JobDuplicateCheckInput;
  alreadyTracked: boolean;
}

export interface RegisteredProcessingQueue {
  queueToken: string;
  items: RegisteredQueueItem[];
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
  "career-listing",
  "career-listings",
  "openings",
  "all-openings",
  "current-openings",
  "open-positions",
  "positions",
  "opportunities",
  "apply",
  "search",
  "search-jobs",
  "search-results",
  "results",
  "work-with-us",
  "join-our-team",
  "we-are-hiring",
  "about",
  "about-us",
  "home",
  "index",
  "default",
  "index.html",
  "how-jobgether-works",
  "join-us",
  "hiring",
  "job-listings",
  "all",
  "overview",
  "english",
  "corp",
  "corporate",
  "global",
  "int",
  "intl",
  "international",
  "india",
  "embed",
  "job_board",
]);

const GENERIC_FULL_PATHS = new Set([
  "/candidate/opportunities",
  "/profile/all-jobs",
  "/jobs/search",
  "/jobs/search-results",
  "/jobs/results",
  "/careers/jobs",
  "/careers/search",
  "/careers/search-results",
  "/careers/career-listing",
  "/career-listing",
  "/embed/job_board",
]);

const NON_JOB_PATH_PREFIXES = [
  "/blog",
  "/news",
  "/newsroom",
  "/media/press-releases",
  "/press-release",
  "/press-releases",
  "/why",
  "/supplychain",
];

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
  "jobs.jobvite.com",
  "ats.rippling.com",
  "jobs.workable.com",
  "apply.workable.com",
  "jobs.bamboohr.com",
  "careers.icims.com",
  "usource.ripplehire.com",
  "jobs.sapphireventures.com",
  "app.dover.com",
  "jobs.gem.com",
  "recruitee.com",
  "breezy.hr",
]);

const BASE_GENERIC_ID_TOKENS = [
  "null",
  "undefined",
  "none",
  "apply",
  "search",
  "jobs",
  "job",
  "all-jobs",
  "careers",
  "career",
  "openings",
  "home",
  "index",
  "remote",
];

function isGenericIdToken(val: string): boolean {
  const s = val.trim().toLowerCase();
  if (!s || s.length < 3 || BASE_GENERIC_ID_TOKENS.includes(s)) return true;
  try {
    const b = loadProfileBundle();
    const country = b.identity.current_location.country.toLowerCase();
    if (country && s === country) return true;
    const aliasMap = b.job_rules.location_catalog?.city_aliases ?? {};
    for (const raw of b.preferences.locations.preferred_cities) {
      const c = raw.toLowerCase().trim();
      if (s === c) return true;
      if ((aliasMap[c] ?? []).some((al) => al.toLowerCase().trim() === s)) return true;
    }
  } catch {
    // ignore profile read failure in duplicate token helper
  }
  return false;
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
      if (csMatch && csMatch[1]) {
        const slug = csMatch[1].trim().toLowerCase();
        if (!isGenericIdToken(slug)) return slug;
      }
    }

    if (host.endsWith("instahyre.com")) {
      const ihJobMatch = path.match(/\/job-(\d+)(?:-[^/?#]*)?(?:\/|$)/i);
      if (ihJobMatch && ihJobMatch[1]) return ihJobMatch[1].trim().toLowerCase();
      const ihOppMatch = path.match(/\/opportunity\/([^/?#]+)/i);
      if (ihOppMatch && ihOppMatch[1]) {
        const oppId = ihOppMatch[1].trim().toLowerCase();
        if (!isGenericIdToken(oppId)) return oppId;
      }
    }
  } catch {
    return null;
  }

  return null;
}

function stripLeadingLocale(pathname: string): string {
  // Iteratively strip leading locale/region prefixes like /en-us, /in-en, /us/en, /xx/en, /en_us, /corp/en, /en/india
  let p = pathname;
  for (let i = 0; i < 3; i++) {
    const next = p.replace(
      /^\/(?:[a-z]{2}(?:[-_][a-z]{2})?|corp|global|english|india)(?=\/|$)/i,
      ""
    );
    if (next === p) break;
    p = next;
  }
  return p || "/";
}

function stripKnownFileExt(segment: string): string {
  return segment.replace(/\.(?:html?|aspx?|jsp)$/i, "");
}

function extractSpaHashRoute(rawHash: string): { route: string; idToken?: string } | null {
  if (!rawHash || rawHash.length < 3) return null;
  const h = rawHash.replace(/^#/, "").trim();
  // Only treat hashbang / SPA route / detail hashes as job routes (ignore plain anchors like #roles, #content, #openings)
  const isRouteHash =
    h.startsWith("!/") ||
    h.startsWith("/") ||
    /^detail\/job\//i.test(h) ||
    /^job[s]?[/-]\d/i.test(h);
  if (!isRouteHash) return null;

  const qIdx = h.indexOf("?");
  const hashPathPart = (qIdx >= 0 ? h.slice(0, qIdx) : h)
    .replace(/^!?\/+/, "")
    .replace(/\/+$/, "")
    .toLowerCase();
  if (!hashPathPart) return null;

  const keptHashParams: [string, string][] = [];
  if (qIdx >= 0) {
    try {
      const sp = new URLSearchParams(h.slice(qIdx + 1));
      for (const [k, v] of sp.entries()) {
        const lk = k.toLowerCase();
        const lv = v.trim().toLowerCase();
        if (!lv || lk.startsWith("utm_") || TRACKING_QUERY_PARAMS.has(lk)) continue;
        keptHashParams.push([lk, lv]);
      }
      keptHashParams.sort((a, b) => (a[0] === b[0] ? a[1].localeCompare(b[1]) : a[0].localeCompare(b[0])));
    } catch {}
  }

  const hashSegs = hashPathPart.split("/").filter(Boolean);
  const lastHashSeg = hashSegs[hashSegs.length - 1] || "";
  const idMatch = lastHashSeg.match(/(\d{5,}|[a-f0-9]{8}-[a-f0-9-]{27})$/i);
  const hashQuery = keptHashParams.length > 0 ? `?${keptHashParams.map(([k, v]) => `${k}=${v}`).join("&")}` : "";

  return {
    route: `#${hashPathPart}${hashQuery}`,
    idToken: idMatch ? idMatch[1].toLowerCase() : (lastHashSeg.length >= 6 ? lastHashSeg : undefined),
  };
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
  const spaHash = extractSpaHashRoute(parsed.hash);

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
  const localeFreeSegments = localeFreePath.split("/").filter(Boolean);
  const lastSeg = segments[segments.length - 1] || "";

  // Check generic/localized homepages and non-job paths against BOTH raw and locale-free paths
  const isBareHome =
    basePath === "" ||
    basePath === "/" ||
    localeFreePath === "" ||
    localeFreePath === "/";
  const isGenericSeg = (s: string) => {
    const clean = stripKnownFileExt(s);
    return (
      GENERIC_ROOT_SEGMENTS.has(s) ||
      GENERIC_ROOT_SEGMENTS.has(clean) ||
      /^[a-z]{2}(?:[-_][a-z]{2})?$/i.test(clean)
    );
  };
  const isGenericPathOnly =
    (segments.length > 0 && segments.every(isGenericSeg)) ||
    (localeFreeSegments.length > 0 && localeFreeSegments.every(isGenericSeg));
  const isGenericFullPath =
    GENERIC_FULL_PATHS.has(basePath) || GENERIC_FULL_PATHS.has(localeFreePath);
  const isNonJobCorporatePath =
    NON_JOB_PATH_PREFIXES.some(pref => localeFreePath === pref || localeFreePath.startsWith(pref + "/")) ||
    (host.endsWith("linkedin.com") && /^\/company\/[^/]+\/jobs\/?$/i.test(localeFreePath)) ||
    /^(?:home|index|default|en[_-]?us|en[_-]?gb|en[_-]?in|in[_-]?en)$/i.test(stripKnownFileExt(lastSeg));
  const isAtsBoardRootOnly =
    ((host === "boards.greenhouse.io" ||
      host === "job-boards.greenhouse.io" ||
      host === "jobs.lever.co" ||
      host === "jobs.ashbyhq.com" ||
      host === "jobs.smartrecruiters.com") &&
      (segments.length <= 1 || basePath === "/embed/job_board")) ||
    (host.endsWith(".myworkdayjobs.com") && !basePath.includes("/job/") && !basePath.includes("/details/"));

  const isNonSpecificPath =
    isBareHome || isGenericPathOnly || isGenericFullPath || isNonJobCorporatePath || isAtsBoardRootOnly;

  const isJobIdentifyingParam = (key: string): boolean => {
    return /^(?:gh_jid|ashby_jid|job_listing_slug|currentjobid|jk|id|jid|jobid|job_id|req|reqid|req_id|requisitionid|requisition_id|openingid|opening_id|positionid|position_id|postingid|posting_id|vacancyid|vacancy_id|listingid|listing_id|oppid|opp_id|code|slug)$/i.test(
      key
    );
  };

  // Non-specific / search paths are ONLY valid if they carry a REAL job-identifying query param OR an SPA job hash route!
  if (isNonSpecificPath && !spaHash && !keptParams.some(([k]) => isJobIdentifyingParam(k))) {
    return invalid;
  }

  const canonicalKeys = new Set<string>();
  const sqlPatterns = new Set<string>();
  const portalJobId = extractPortalJobIdFromUrl(unwrapped) || undefined;
  const hashSuffix = spaHash ? spaHash.route : "";

  canonicalKeys.add(`${host}${basePath}${queryStr}${hashSuffix}`);
  if (localeFreePath !== basePath) {
    canonicalKeys.add(`${host}${localeFreePath}${queryStr}${hashSuffix}`);
  }
  if (spaHash?.idToken) {
    sqlPatterns.add(`%${spaHash.idToken}%`);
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
  } else if (host.endsWith("instahyre.com") && portalJobId) {
    canonicalKeys.add(`portal::instahyre::${portalJobId}`);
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

interface ExtractedCandidates {
  ids: Set<string>;
  linkKeys: Set<string>;
  sqlPatterns: Set<string>;
}

interface ActiveClaimEntry {
  ids: Set<string>;
  linkKeys: Set<string>;
}

interface QueueBatchEntry {
  items: Map<string, { ids: Set<string>; linkKeys: Set<string> }>;
  idCounts: Map<string, number>;
  linkKeyCounts: Map<string, number>;
}

interface RedisQueuedJobEntry {
  messageId: string;
  dbId: string | null;
  ids: Set<string>;
  linkKeys: Set<string>;
}

interface RedisProcessQueueSnapshot {
  dbIds: Set<string>;
  rawIds: Set<string>;
  entries: RedisQueuedJobEntry[];
}

interface JobLockStore {
  claimToken?: string;
  queueToken?: string;
}

const UUID_REGEX = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const REDIS_CACHE_TTL_MS = 500;

const activeContextStorage = new AsyncLocalStorage<JobLockStore>();
const activeClaims = new Map<string, ActiveClaimEntry>();
const queuedBatches = new Map<string, QueueBatchEntry>();

let cachedRedisSnapshot: { data: RedisProcessQueueSnapshot; fetchedAt: number; epoch: number } | null = null;
let inFlightRedisFetch: { epoch: number; promise: Promise<RedisProcessQueueSnapshot> } | null = null;
let redisCacheEpoch = 0;

function emptyCheckResult(): JobDuplicateCheckResult {
  return {
    exists: false,
    isApplied: false,
    isInQueue: false,
    isApplying: false,
  };
}

function emptyRedisSnapshot(): RedisProcessQueueSnapshot {
  return {
    dbIds: new Set<string>(),
    rawIds: new Set<string>(),
    entries: [],
  };
}

function extractCandidates(input: JobDuplicateCheckInput): ExtractedCandidates {
  const ids = new Set<string>();
  const linkKeys = new Set<string>();
  const sqlPatterns = new Set<string>();

  const addCandidateId = (raw?: string | null) => {
    if (!raw || isGenericIdToken(raw)) return;
    ids.add(raw.trim().toLowerCase());
  };

  addCandidateId(input.jobId);
  for (const id of input.extraIds || []) {
    addCandidateId(id);
  }

  const rawLinks = [input.portalApplyLink, input.websiteApplyLink, ...(input.extraLinks || [])];
  for (const link of rawLinks) {
    const analyzed = analyzeJobUrl(link);
    if (!analyzed.valid) continue;
    analyzed.canonicalKeys.forEach(k => linkKeys.add(k));
    analyzed.sqlPatterns.forEach(p => sqlPatterns.add(p));
    if (analyzed.portalJobId) addCandidateId(analyzed.portalJobId);
  }

  return { ids, linkKeys, sqlPatterns };
}

function matchAgainstEntries<T extends { ids: { has(k: string): boolean }; linkKeys: { has(k: string): boolean } }>(
  candidates: ExtractedCandidates,
  entries: Iterable<[string, T]>,
  ignoreKey?: string
): { key: string; entry: T; matchedBy: "jobId" | "link"; matchedValue: string } | null {
  for (const [key, entry] of entries) {
    if (ignoreKey && key === ignoreKey) continue;

    for (const id of candidates.ids) {
      if (entry.ids.has(id)) {
        return { key, entry, matchedBy: "jobId", matchedValue: id };
      }
    }

    for (const linkKey of candidates.linkKeys) {
      if (entry.linkKeys.has(linkKey)) {
        return { key, entry, matchedBy: "link", matchedValue: linkKey };
      }
    }
  }
  return null;
}

function incrementCountMap(map: Map<string, number>, keys: Iterable<string>): void {
  for (const key of keys) {
    map.set(key, (map.get(key) ?? 0) + 1);
  }
}

function decrementCountMap(map: Map<string, number>, keys: Iterable<string>): void {
  for (const key of keys) {
    const next = (map.get(key) ?? 0) - 1;
    if (next <= 0) {
      map.delete(key);
    } else {
      map.set(key, next);
    }
  }
}

function matchInActiveClaims(
  candidates: ExtractedCandidates,
  ignoreClaimToken?: string
): JobDuplicateCheckResult | null {
  const match = matchAgainstEntries(candidates, activeClaims.entries(), ignoreClaimToken);
  if (!match) return null;

  return {
    exists: true,
    isApplied: false,
    isInQueue: false,
    isApplying: true,
    status: "applying",
    matchSource: "active_apply",
    matchedBy: match.matchedBy,
    matchedValue: match.matchedValue,
  };
}

function matchInQueuedBatches(
  candidates: ExtractedCandidates,
  ignoreQueueToken?: string
): JobDuplicateCheckResult | null {
  const entries = Array.from(queuedBatches.entries()).map(
    ([token, batch]): [string, { ids: Map<string, number>; linkKeys: Map<string, number> }] => [
      token,
      { ids: batch.idCounts, linkKeys: batch.linkKeyCounts },
    ]
  );

  const match = matchAgainstEntries(candidates, entries, ignoreQueueToken);
  if (!match) return null;

  return {
    exists: true,
    isApplied: false,
    isInQueue: true,
    isApplying: false,
    status: "queued",
    matchSource: "processing_queue",
    matchedBy: match.matchedBy,
    matchedValue: match.matchedValue,
  };
}

function parseRedisFieldEntries(fields: unknown): Record<string, string> {
  const map: Record<string, string> = {};
  if (!Array.isArray(fields)) return map;

  for (let i = 0; i + 1 < fields.length; i += 2) {
    const key = String(fields[i] ?? "").trim();
    const val = String(fields[i + 1] ?? "").trim();
    if (key && val) {
      map[key] = val;
      map[key.toLowerCase()] = val;
    }
  }
  return map;
}

export function invalidateRedisQueueCache(): void {
  redisCacheEpoch++;
  cachedRedisSnapshot = null;
  inFlightRedisFetch = null;
}

async function fetchRedisProcessQueueSnapshot(): Promise<RedisProcessQueueSnapshot> {
  const streamKey = process.env.REDIS_CONSUMER_PROCESS?.trim();
  if (!streamKey) {
    return emptyRedisSnapshot();
  }

  const now = Date.now();
  if (
    cachedRedisSnapshot &&
    cachedRedisSnapshot.epoch === redisCacheEpoch &&
    now - cachedRedisSnapshot.fetchedAt < REDIS_CACHE_TTL_MS
  ) {
    return cachedRedisSnapshot.data;
  }

  if (inFlightRedisFetch && inFlightRedisFetch.epoch === redisCacheEpoch) {
    return inFlightRedisFetch.promise;
  }

  const fetchEpoch = redisCacheEpoch;
  const fetchPromise = (async (): Promise<RedisProcessQueueSnapshot> => {
    try {
      if (redis.status === "end") {
        return emptyRedisSnapshot();
      }
      if (redis.status === "wait") {
        await connectRedis();
      }

      const items = (await redis.xrange(streamKey, "-", "+")) as unknown[];
      const snapshot = emptyRedisSnapshot();

      for (const rawItem of items) {
        if (!Array.isArray(rawItem) || rawItem.length < 2) continue;
        const messageId = String(rawItem[0] ?? "");
        const fieldMap = parseRedisFieldEntries(rawItem[1]);

        const idVal = fieldMap.id || fieldMap.dbid || fieldMap.db_id || null;
        let dbId: string | null = null;
        let nonUuidId: string | null = null;

        if (idVal) {
          if (UUID_REGEX.test(idVal)) {
            dbId = idVal.toLowerCase();
            snapshot.dbIds.add(dbId);
          } else {
            nonUuidId = idVal;
          }
        }

        const extracted = extractCandidates({
          jobId: fieldMap.jobid || fieldMap.job_id || nonUuidId,
          extraIds: [
            fieldMap.sourcejobid,
            fieldMap.source_job_id,
            fieldMap.externaljobid,
            fieldMap.external_job_id,
          ],
          portalApplyLink: fieldMap.portal_link || fieldMap.portallink || fieldMap.portalapplylink,
          websiteApplyLink:
            fieldMap.link || fieldMap.applylink || fieldMap.apply_link || fieldMap.websiteapplylink,
        });

        for (const id of extracted.ids) {
          snapshot.rawIds.add(id);
        }

        if (extracted.ids.size > 0 || extracted.linkKeys.size > 0) {
          snapshot.entries.push({
            messageId,
            dbId,
            ids: extracted.ids,
            linkKeys: extracted.linkKeys,
          });
        }
      }

      if (fetchEpoch === redisCacheEpoch) {
        cachedRedisSnapshot = { data: snapshot, fetchedAt: Date.now(), epoch: fetchEpoch };
      }
      return snapshot;
    } catch {
      return emptyRedisSnapshot();
    } finally {
      if (inFlightRedisFetch?.epoch === fetchEpoch) {
        inFlightRedisFetch = null;
      }
    }
  })();

  inFlightRedisFetch = { epoch: fetchEpoch, promise: fetchPromise };
  return fetchPromise;
}

async function checkRedisAndDbDuplicate(
  candidates: ExtractedCandidates,
  options?: JobDuplicateCheckOptions
): Promise<JobDuplicateCheckResult> {
  if (candidates.ids.size === 0 && candidates.linkKeys.size === 0) {
    return emptyCheckResult();
  }

  const redisSnapshot = options?.skipRedisCheck
    ? emptyRedisSnapshot()
    : await fetchRedisProcessQueueSnapshot();

  const idsArr = Array.from(candidates.ids);
  const patternsArr = Array.from(candidates.sqlPatterns);
  const redisDbIdsArr = Array.from(redisSnapshot.dbIds);

  const { rows } = await pool.query<{
    id: string;
    source_job_id: string | null;
    external_job_id: string | null;
    apply_link: string | null;
    portal_link: string | null;
    status: string | null;
  }>(
    `
    SELECT id, source_job_id, external_job_id, apply_link, portal_link, status
    FROM (
      (
        SELECT id, source_job_id, external_job_id, apply_link, portal_link, status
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
      )
      UNION
      (
        SELECT id, source_job_id, external_job_id, apply_link, portal_link, status
        FROM jobs
        WHERE $3::uuid[] <> '{}'::uuid[]
          AND id = ANY($3::uuid[])
      )
    ) AS matched_jobs
    `,
    [idsArr, patternsArr, redisDbIdsArr]
  );

  for (const row of rows) {
    const rowId = String(row.id).trim().toLowerCase();
    const isApplied = row.status === "applied";
    const inRedisQueue = redisSnapshot.dbIds.has(rowId);
    const isReviewed = Boolean(row.status && row.status !== "review_pending");
    const status: JobDuplicateStatus = isApplied
      ? "applied"
      : inRedisQueue
        ? "queued"
        : isReviewed
          ? "processed"
          : "pending";
    const matchSource: JobDuplicateMatchSource = inRedisQueue ? "redis_queue" : "database";

    const buildDbResult = (
      matchedBy: "jobId" | "link",
      matchedValue: string
    ): JobDuplicateCheckResult => ({
      exists: true,
      isApplied,
      isInQueue: inRedisQueue,
      isApplying: false,
      status,
      existingStatus: row.status ? String(row.status).trim().toLowerCase() : null,
      matchSource,
      matchedBy,
      matchedValue,
      existingRowId: String(row.id),
    });

    const rowSourceId = row.source_job_id ? row.source_job_id.trim().toLowerCase() : "";
    const rowExtId = row.external_job_id ? row.external_job_id.trim().toLowerCase() : "";

    if (rowSourceId && candidates.ids.has(rowSourceId)) {
      return buildDbResult("jobId", rowSourceId);
    }

    if (rowExtId && candidates.ids.has(rowExtId)) {
      return buildDbResult("jobId", rowExtId);
    }

    // Interchangeable loose comparison: candidate portalApplyLink / websiteApplyLink vs DB apply_link / portal_link
    const dbLinks = [row.apply_link, row.portal_link];
    for (const dbLink of dbLinks) {
      const dbAnalyzed = analyzeJobUrl(dbLink);
      if (!dbAnalyzed.valid) continue;

      if (dbAnalyzed.portalJobId && candidates.ids.has(dbAnalyzed.portalJobId)) {
        return buildDbResult("jobId", dbAnalyzed.portalJobId);
      }

      for (const dbKey of dbAnalyzed.canonicalKeys) {
        if (candidates.linkKeys.has(dbKey)) {
          return buildDbResult("link", dbKey);
        }
      }
    }
  }

  // Fallback: match stream entries carrying inline job IDs / links even if no DB row matched
  if (redisSnapshot.entries.length > 0) {
    const streamMatch = matchAgainstEntries(
      candidates,
      redisSnapshot.entries.map(e => [e.messageId, e] as [string, RedisQueuedJobEntry])
    );
    if (streamMatch) {
      return {
        exists: true,
        isApplied: false,
        isInQueue: true,
        isApplying: false,
        status: "queued",
        matchSource: "redis_queue",
        matchedBy: streamMatch.matchedBy,
        matchedValue: streamMatch.matchedValue,
        existingRowId: streamMatch.entry.dbId || undefined,
      };
    }
  }

  return emptyCheckResult();
}

function getEffectiveTokens(options?: JobDuplicateCheckOptions): {
  ignoreClaimToken?: string;
  ignoreQueueToken?: string;
} {
  const store = activeContextStorage.getStore();
  return {
    ignoreClaimToken: options?.ignoreClaimToken ?? store?.claimToken,
    ignoreQueueToken: options?.ignoreQueueToken ?? store?.queueToken,
  };
}

/**
 * Registers a batch of jobs into the active in-memory processing queue so concurrent
 * portals/pipelines detect jobs already queued in the current run.
 */
export function registerProcessingQueue(inputs: JobDuplicateCheckInput[]): RegisteredProcessingQueue {
  const queueToken = randomUUID();
  const batch: QueueBatchEntry = {
    items: new Map(),
    idCounts: new Map(),
    linkKeyCounts: new Map(),
  };
  queuedBatches.set(queueToken, batch);

  const items: RegisteredQueueItem[] = inputs.map((input, idx) => {
    const itemId = String(idx);
    const candidates = extractCandidates(input);
    if (candidates.ids.size === 0 && candidates.linkKeys.size === 0) {
      return { itemId, input, alreadyTracked: false };
    }

    // Check against currently applying jobs and all existing queued batches (including prior items in this batch)
    if (matchInActiveClaims(candidates) || matchInQueuedBatches(candidates)) {
      return { itemId, input, alreadyTracked: true };
    }

    batch.items.set(itemId, { ids: candidates.ids, linkKeys: candidates.linkKeys });
    incrementCountMap(batch.idCounts, candidates.ids);
    incrementCountMap(batch.linkKeyCounts, candidates.linkKeys);

    return { itemId, input, alreadyTracked: false };
  });

  return { queueToken, items };
}

export function consumeQueueItem(queueToken: string | undefined, itemId: string | undefined): void {
  if (!queueToken || !itemId) return;
  const batch = queuedBatches.get(queueToken);
  if (!batch) return;

  const entry = batch.items.get(itemId);
  if (!entry) return;

  batch.items.delete(itemId);
  decrementCountMap(batch.idCounts, entry.ids);
  decrementCountMap(batch.linkKeyCounts, entry.linkKeys);
}

export function releaseProcessingQueue(queueToken: string | undefined): void {
  if (!queueToken) return;
  queuedBatches.delete(queueToken);
}

export function resetInFlightJobTracking(): void {
  activeClaims.clear();
  queuedBatches.clear();
  invalidateRedisQueueCache();
}

export function getCurrentJobLockContext(): JobLockStore | undefined {
  return activeContextStorage.getStore();
}

export async function filterActiveAndQueuedJobIds(
  jobIds: string[],
  options?: JobDuplicateCheckOptions
): Promise<Set<string>> {
  const matched = new Set<string>();
  if (jobIds.length === 0) return matched;

  const { ignoreClaimToken, ignoreQueueToken } = getEffectiveTokens(options);
  const redisSnapshot = options?.skipRedisCheck
    ? emptyRedisSnapshot()
    : await fetchRedisProcessQueueSnapshot();

  for (const rawId of jobIds) {
    const cleanId = rawId ? rawId.trim().toLowerCase() : "";
    if (!cleanId || isGenericIdToken(cleanId)) continue;

    if (!options?.skipActiveApplyCheck) {
      for (const [token, claim] of activeClaims.entries()) {
        if (ignoreClaimToken && token === ignoreClaimToken) continue;
        if (claim.ids.has(cleanId)) {
          matched.add(cleanId);
          break;
        }
      }
      if (matched.has(cleanId)) continue;
    }

    if (!options?.skipQueueCheck) {
      for (const [token, batch] of queuedBatches.entries()) {
        if (ignoreQueueToken && token === ignoreQueueToken) continue;
        if (batch.idCounts.has(cleanId)) {
          matched.add(cleanId);
          break;
        }
      }
      if (matched.has(cleanId)) continue;
    }

    if (!options?.skipRedisCheck && redisSnapshot.rawIds.has(cleanId)) {
      matched.add(cleanId);
    }
  }

  return matched;
}

/**
 * Atomically checks for duplicates (applying now, queued for processing, Redis stream, DB)
 * and acquires an in-flight applying lock for the duration of `fn`, propagating the claim
 * context via AsyncLocalStorage so nested `checkJobDuplicate` / `saveJob` calls ignore
 * the worker's own lock while still catching duplicates from other workers/sources.
 */
export async function withJobProcessingLock<T>(
  input: JobDuplicateCheckInput,
  fn: (claim: ActiveJobClaim) => Promise<T>
): Promise<JobProcessingLockOutcome<T>>;
export async function withJobProcessingLock<T>(
  input: JobDuplicateCheckInput,
  options: JobLockContextOptions,
  fn: (claim: ActiveJobClaim) => Promise<T>
): Promise<JobProcessingLockOutcome<T>>;
export async function withJobProcessingLock<T>(
  input: JobDuplicateCheckInput,
  optionsOrFn: JobLockContextOptions | ((claim: ActiveJobClaim) => Promise<T>),
  maybeFn?: (claim: ActiveJobClaim) => Promise<T>
): Promise<JobProcessingLockOutcome<T>> {
  const options: JobLockContextOptions = typeof optionsOrFn === "function" ? {} : optionsOrFn;
  const fn = typeof optionsOrFn === "function" ? optionsOrFn : maybeFn!;

  const candidates = extractCandidates(input);
  const { ignoreQueueToken } = getEffectiveTokens(options);
  const effectiveQueueToken = options.queueToken ?? ignoreQueueToken;

  if (candidates.ids.size === 0 && candidates.linkKeys.size === 0) {
    const noopClaim: ActiveJobClaim = {
      token: "",
      checkAndRegister: extraInput => checkJobDuplicate(extraInput, options),
    };
    const result = await activeContextStorage.run({ queueToken: effectiveQueueToken }, () => fn(noopClaim));
    return { skipped: false, result };
  }

  if (!options.skipActiveApplyCheck) {
    const activeMatch = matchInActiveClaims(candidates);
    if (activeMatch) {
      consumeQueueItem(options.queueToken, options.queueItemId);
      return { skipped: true, duplicate: activeMatch };
    }
  }

  if (!options.skipQueueCheck) {
    const queueMatch = matchInQueuedBatches(candidates, effectiveQueueToken);
    if (queueMatch) {
      consumeQueueItem(options.queueToken, options.queueItemId);
      return { skipped: true, duplicate: queueMatch };
    }
  }

  const claimToken = randomUUID();
  const claimEntry: ActiveClaimEntry = {
    ids: new Set(candidates.ids),
    linkKeys: new Set(candidates.linkKeys),
  };
  activeClaims.set(claimToken, claimEntry);

  const claim: ActiveJobClaim = {
    token: claimToken,
    async checkAndRegister(extraInput: JobDuplicateCheckInput): Promise<JobDuplicateCheckResult> {
      const extraCandidates = extractCandidates(extraInput);
      if (extraCandidates.ids.size === 0 && extraCandidates.linkKeys.size === 0) {
        return emptyCheckResult();
      }

      if (!options.skipActiveApplyCheck) {
        const activeMatch = matchInActiveClaims(extraCandidates, claimToken);
        if (activeMatch) return activeMatch;
      }

      if (!options.skipQueueCheck) {
        const queueMatch = matchInQueuedBatches(extraCandidates, effectiveQueueToken);
        if (queueMatch) return queueMatch;
      }

      const addedIds: string[] = [];
      const addedLinkKeys: string[] = [];

      for (const id of extraCandidates.ids) {
        if (!claimEntry.ids.has(id)) {
          claimEntry.ids.add(id);
          addedIds.push(id);
        }
      }
      for (const key of extraCandidates.linkKeys) {
        if (!claimEntry.linkKeys.has(key)) {
          claimEntry.linkKeys.add(key);
          addedLinkKeys.push(key);
        }
      }

      try {
        const dbOrRedisDup = await checkRedisAndDbDuplicate(extraCandidates, options);
        if (dbOrRedisDup.exists) {
          for (const id of addedIds) claimEntry.ids.delete(id);
          for (const key of addedLinkKeys) claimEntry.linkKeys.delete(key);
          return dbOrRedisDup;
        }
        return emptyCheckResult();
      } catch (err) {
        for (const id of addedIds) claimEntry.ids.delete(id);
        for (const key of addedLinkKeys) claimEntry.linkKeys.delete(key);
        throw err;
      }
    },
  };

  try {
    const dbOrRedisDup = await checkRedisAndDbDuplicate(candidates, options);
    if (dbOrRedisDup.exists) {
      return { skipped: true, duplicate: dbOrRedisDup };
    }

    const result = await activeContextStorage.run(
      { claimToken, queueToken: effectiveQueueToken },
      () => fn(claim)
    );
    return { skipped: false, result };
  } finally {
    activeClaims.delete(claimToken);
    consumeQueueItem(options.queueToken, options.queueItemId);
  }
}

/**
 * Common cross-portal duplicate / already-processed checker.
 * Checks:
 *  1) Jobs currently being applied to / processed right now in active workers.
 *  2) Jobs already queued in the current automation processing queue.
 *  3) Jobs currently queued in the Redis processing stream (including AI worker in-progress items).
 *  4) Jobs already recorded in PostgreSQL `jobs` (applied, AI-processed, or pending).
 * Generic homepages / root careers URLs are excluded to prevent false positives.
 */
export async function checkJobDuplicate(
  input: JobDuplicateCheckInput,
  options?: JobDuplicateCheckOptions
): Promise<JobDuplicateCheckResult> {
  const candidates = extractCandidates(input);
  if (candidates.ids.size === 0 && candidates.linkKeys.size === 0) {
    return emptyCheckResult();
  }

  const { ignoreClaimToken, ignoreQueueToken } = getEffectiveTokens(options);

  if (!options?.skipActiveApplyCheck) {
    const activeMatch = matchInActiveClaims(candidates, ignoreClaimToken);
    if (activeMatch) return activeMatch;
  }

  if (!options?.skipQueueCheck) {
    const queueMatch = matchInQueuedBatches(candidates, ignoreQueueToken);
    if (queueMatch) return queueMatch;
  }

  return await checkRedisAndDbDuplicate(candidates, options);
}
