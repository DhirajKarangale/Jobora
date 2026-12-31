import { type ElementHandle, type Page } from "puppeteer-core";
import { ensurePageNameHelper, ResilientBrowser } from "../../utils/resilientBrowser.ts";
import { saveJob, saveEligibleAndAppliedJob } from "../../cloud/db/index.ts";
import {
  checkJobDuplicate,
  extractPortalJobIdFromUrl,
  registerProcessingQueue,
  releaseProcessingQueue,
  withJobProcessingLock,
  type ActiveJobClaim,
} from "../../utils/jobDuplicateChecker.ts";
import { setTimeout as delay } from "node:timers/promises";
import { addToProcessStream } from "../../cloud/redis/index.ts";
import { type DataJob, LINKEDIN_URL_JOB, WAIT_TIME } from "../../utils/constants.ts";
import { detectPageAvailability, validateJobRules } from "../../utils/jobValidator.ts";
import { incrementJobsScraped, incrementJobsAutoApplied } from "../../utils/automationState.ts";
import { handleEasyApply } from "./auto_apply/index.ts";
import { clickSafetyReminderContinue, isSafetyReminderModal } from "./auto_apply/safety.ts";
import { safeClosePage, closeChildTabs, trackAndClosePopups } from "../../utils/popupManager.ts";

const SELECTORS = {
  description: '[data-sdui-component="com.linkedin.sdui.generated.jobseeker.dsl.impl.aboutTheJob"], .show-more-less-html__markup, .description__text, .jobs-description__content, #job-details, div[class*="description"]',
  applyLink: 'a[href*="/jobs/view/"][href*="/apply/"], a[aria-label="Apply on company website"], a[aria-label*="Apply on company" i], a.jobs-apply-button[href*="/safety/go/"]',
  companyName: '[aria-label^="Company,"]',
  role: 'div[data-display-contents="true"] p',
};

const EXCLUDED_LINK_CONTAINERS = [
  'aside',
  '.jobs-similar-jobs',
  '.artdeco-dropdown',
  'footer',
  '#compactfooter-current-year',
  'nav',
  'header.global-nav',
  '#global-nav',
  '[class*="premium"]',
  '[class*="upsell"]',
  '[data-sdui-component*="aboutTheJob"]',
  '.jobs-description__content',
  '.show-more-less-html__markup',
  '#job-details',
  '[data-testid="expandable-text-box"]',
  'a[href*="JOB_DETAILS_SIMILAR_JOBS_CARD"]',
  'a[href*="/jobs/search-results/"]',
].join(', ');

const MAX_LINKEDIN_REDIRECT_HOPS = 5;

async function extractDescription(page: Page) {
  try {
    await page.waitForSelector('.show-more-less-html__markup, .jobs-description__content, [data-sdui-component="com.linkedin.sdui.generated.jobseeker.dsl.impl.aboutTheJob"], #job-details, div[class*="description"], [data-testid="expandable-text-box"]', {
      visible: true,
      timeout: 10000,
    });
  } catch {
  }

  return page.evaluate(() => {
    const selectors = [
      '[data-sdui-component="com.linkedin.sdui.generated.jobseeker.dsl.impl.aboutTheJob"]',
      '.show-more-less-html__markup',
      '.description__text',
      '.jobs-description__content',
      '#job-details',
      'div[class*="description"]',
      '[data-testid="expandable-text-box"]'
    ];

    for (const sel of selectors) {
      const el = document.querySelector(sel);
      if (el && el.textContent && el.textContent.trim().length > 50) {
        return el.textContent.trim();
      }
    }
    return null;
  });
}

export async function extractLink(page: Page, jobId: string) {
  const result = await page.evaluate((excludedContainers, baseJobUrl, id) => {
    const normalize = (s: string) => s.replace(/\s+/g, " ").trim().toLowerCase();
    const isApplyCta = (el: Element): boolean => {
      const text = normalize(el.textContent || "");
      const aria = normalize(el.getAttribute("aria-label") || "");
      if (el.classList.contains("jobs-apply-button")) return true;
      if (aria.includes("apply on company") || aria.includes("apply to this job") || aria === "apply") return true;
      return (
        text === "apply" ||
        text === "apply now" ||
        text === "apply on company website" ||
        text === "apply on company site" ||
        text.includes("company website") ||
        text.includes("company site")
      );
    };

    const candidates = Array.from(
      document.querySelectorAll<HTMLAnchorElement>(
        'a[href*="/jobs/view/"][href*="/apply/"], a[aria-label="Apply on company website"], a[aria-label*="Apply on company" i], a.jobs-apply-button, a[href*="/safety/go/"]'
      )
    ).filter(el => !el.closest(excludedContainers));

    for (const el of candidates) {
      const href = (el.href || el.getAttribute("href") || "").trim();
      if (!href) continue;

      if (href.includes("/jobs/view/") && href.includes("/apply/")) {
        return `${baseJobUrl}${id}/apply`;
      }

      if (href.includes("/safety/go/") && !isApplyCta(el)) {
        continue;
      }

      try {
        const urlObj = new URL(href, window.location.origin);
        const encodedUrl = urlObj.searchParams.get("url");
        return encodedUrl ? encodedUrl.trim() : href;
      } catch {
        return href;
      }
    }

    return null;
  }, EXCLUDED_LINK_CONTAINERS, LINKEDIN_URL_JOB, jobId);

  return result;
}

async function extractCompanyName(page: Page) {
  return page.evaluate(() => {
    const labelEl = document.querySelector('[aria-label^="Company,"]');
    if (labelEl) {
      const label = labelEl.getAttribute("aria-label")?.trim();
      const match = label?.match(/^Company,\s*(.+?)\.$/);
      if (match && match[1]) return match[1].trim();
    }

    const companyLinks = Array.from(document.querySelectorAll('a[href*="/company/"]'));
    for (const link of companyLinks) {
      const text = link.textContent?.trim();
      if (text && text.length > 0) return text;
    }

    return null;
  });
}

async function extractRole(page: Page, companyName?: string | null) {
  return page.evaluate((compName) => {
    const cleanComp = (compName || "").trim().toLowerCase();

    const noiseTerms = [
      "try premium",
      "premium",
      "₹0",
      "$0",
      "free trial",
      "month free",
      "free for",
      "upgrade",
      "reactivate",
      "subscription",
      "linkedin learning",
      "messaging",
      "notifications",
      "my network",
      "manage account",
      "sign in",
      "join now",
      "·",
      "ago",
      "applicant",
      "clicked apply",
      "responses managed",
      "reposted",
      "promoted",
      "easy apply",
      "apply on company website",
      "full-time",
      "part-time",
      "contract",
      "temporary",
      "internship",
      "on-site",
      "hybrid",
      "remote",
      "view job",
      "save job",
      "more options",
      "about the job",
      "company website",
      "verified job"
    ];

    const isBadRole = (text: string | null | undefined): boolean => {
      if (!text) return true;
      const lower = text.trim().toLowerCase();
      if (lower.length < 3 || lower.length > 120) return true;
      if (lower === "me" || lower === "home" || lower === "jobs") return true;
      if (cleanComp && (lower === cleanComp || cleanComp.includes(lower))) return true;
      return noiseTerms.some((term) => lower.includes(term));
    };

    // 1. JSON-LD structured data (highest fidelity, completely immune to DOM banners/ads)
    try {
      const ldScripts = Array.from(document.querySelectorAll('script[type="application/ld+json"]'));
      for (const script of ldScripts) {
        const raw = script.textContent?.trim();
        if (!raw) continue;
        const parsed = JSON.parse(raw);
        const item = Array.isArray(parsed)
          ? parsed.find((j: any) => j?.["@type"] === "JobPosting")
          : parsed?.["@type"] === "JobPosting"
            ? parsed
            : null;
        if (item && item.title && typeof item.title === "string") {
          const t = item.title.trim();
          if (!isBadRole(t)) {
            return t;
          }
        }
      }
    } catch { }

    // 2. OpenGraph Meta Tags (<meta property="og:title" content="...">)
    try {
      const ogTitle = document.querySelector('meta[property="og:title"]')?.getAttribute('content');
      if (ogTitle) {
        let clean = ogTitle.replace(/\s*\|\s*LinkedIn.*$/i, "").trim();
        if (clean.includes(" at ")) {
          const titlePart = clean.split(/\s+at\s+/i)[0]?.trim();
          if (!isBadRole(titlePart)) return titlePart;
        } else if (!isBadRole(clean)) {
          return clean;
        }
      }
    } catch { }

    // 3. Primary Job Top-Card Container Elements (scoped explicitly to main / top card)
    const primaryTitleSelectors = [
      "h1.job-details-jobs-unified-top-card__job-title",
      ".job-details-jobs-unified-top-card__job-title h1",
      ".job-details-jobs-unified-top-card__job-title a",
      ".job-details-jobs-unified-top-card__job-title",
      "[data-view-name='job-title']",
      "h1[data-view-name='job-title']",
      ".jobs-unified-top-card__job-title",
      ".top-card-layout__title",
      ".topcard__title",
      "main h1[class*='job-title']",
      "main h2[class*='job-title']",
      "main .job-view-layout h1",
      "main .jobs-details h1",
      "main [data-view-name='job-full-details'] h1",
      "main h1"
    ];

    for (const sel of primaryTitleSelectors) {
      const elements = Array.from(document.querySelectorAll(sel));
      for (const el of elements) {
        if (
          el.closest("header") ||
          el.closest("#global-nav") ||
          el.closest("nav") ||
          el.closest("aside") ||
          el.closest(".scaffold-layout__aside") ||
          el.closest("[class*='premium']") ||
          el.closest("[class*='upsell']")
        ) {
          continue;
        }
        const text = (el.textContent || "").trim();
        if (!isBadRole(text)) {
          return text;
        }
      }
    }

    // 4. New SDUI Layout: check inside main div[data-display-contents="true"]
    const mainContainer = document.querySelector("main") || document.querySelector(".job-view-layout") || document.body;
    const displayElements = Array.from(
      mainContainer.querySelectorAll(
        'div[data-display-contents="true"] p, div[data-display-contents="true"] h1, div[data-display-contents="true"] h2'
      )
    );

    for (const el of displayElements) {
      if (
        el.closest("header") ||
        el.closest("nav") ||
        el.closest("aside") ||
        el.closest('a[href*="/company/"]') ||
        el.closest('[aria-label^="Company,"]') ||
        el.closest("button") ||
        el.closest("figure") ||
        el.closest("svg") ||
        el.closest("a") ||
        el.closest("[class*='premium']") ||
        el.closest("[class*='upsell']")
      ) {
        continue;
      }

      let text = "";
      for (const node of Array.from(el.childNodes)) {
        if (node.nodeType === Node.TEXT_NODE) {
          const val = (node.textContent || "").trim();
          if (val.length >= 3) {
            text = val;
            break;
          }
        }
      }

      if (!text) {
        const clone = el.cloneNode(true) as HTMLElement;
        clone.querySelectorAll('[aria-label*="Verified"], a, svg, button, figure').forEach((n) => n.remove());
        text = (clone.textContent || "").trim();
      }

      if (!isBadRole(text)) {
        return text;
      }
    }

    // 5. Fallback: Parse document title (e.g. "Software Engineer at Google | LinkedIn")
    const docTitle = document.title || "";
    if (docTitle) {
      let clean = docTitle.replace(/\s*\|\s*LinkedIn.*$/i, "").trim();

      // Check "Company hiring Role in Location"
      if (cleanComp) {
        const hiringRegex = new RegExp(`^${cleanComp}\\s+hiring\\s+(.+?)(?:\\s+in\\s+.+)?$`, "i");
        const m = clean.match(hiringRegex);
        if (m && m[1] && !isBadRole(m[1].trim())) return m[1].trim();
      }
      const genericHiring = clean.match(/^.+?\s+hiring\s+(.+?)(?:\s+in\s+.+)?$/i);
      if (genericHiring && genericHiring[1] && !isBadRole(genericHiring[1].trim())) {
        return genericHiring[1].trim();
      }

      // Check "Role at Company"
      if (clean.includes(" at ")) {
        const p0 = clean.split(/\s+at\s+/i)[0]?.trim() || "";
        if (!isBadRole(p0)) return p0;
      }

      // Check "Role - Company" or "Role | Company"
      if (clean.includes(" - ")) {
        const p0 = clean.split(/\s+-\s+/)[0]?.trim() || "";
        if (!isBadRole(p0)) return p0;
      }
      if (clean.includes(" | ")) {
        const p0 = clean.split(/\s+\|\s+/)[0]?.trim() || "";
        if (!isBadRole(p0)) return p0;
      }

      if (!isBadRole(clean)) return clean;
    }

    return null;
  }, companyName);
}

export interface LinkedInApplyStatus {
  isAlreadyApplied: boolean;
  isExpired: boolean;
  hasApplyButton: boolean;
  isEasyApply: boolean;
  isExternalApply: boolean;
  externalLink: string | null;
}

export async function checkLinkedInApplyStatus(page: Page): Promise<LinkedInApplyStatus> {
  return await page.evaluate((excludeSelectors) => {
    const normalize = (s: string) => s.replace(/\s+/g, ' ').trim().toLowerCase();
    const isVis = (el: Element): boolean => {
      const h = el as HTMLElement;
      const style = window.getComputedStyle(h);
      if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
      if (el.getAttribute('aria-hidden') === 'true') return false;
      return h.offsetParent !== null || h.offsetWidth > 0 || h.offsetHeight > 0 || h.getClientRects().length > 0;
    };
    const isInModal = (el: Element): boolean =>
      Boolean(el.closest('[role="dialog"], [data-test-modal], .artdeco-modal'));
    const isDisabled = (el: Element): boolean =>
      Boolean((el as HTMLButtonElement).disabled || el.getAttribute('aria-disabled') === 'true');
    const textAll = (document.body?.innerText || '').toLowerCase();

    const decodeExternalHref = (rawHref: string): string => {
      if (!rawHref) return rawHref;
      try {
        const urlObj = new URL(rawHref, window.location.origin);
        const encodedUrl =
          urlObj.searchParams.get('url') ||
          urlObj.searchParams.get('target') ||
          urlObj.searchParams.get('redirect') ||
          urlObj.searchParams.get('redirect_url');
        if (encodedUrl) {
          const trimmed = encodedUrl.trim();
          if (/^https?:\/\//i.test(trimmed)) return trimmed;
          try {
            return decodeURIComponent(trimmed).trim();
          } catch {
            return trimmed;
          }
        }
        return rawHref.trim();
      } catch {
        return rawHref.trim();
      }
    };

    const isApplyCta = (el: Element): boolean => {
      const text = normalize(el.textContent || '');
      const aria = normalize(el.getAttribute('aria-label') || '');
      if (el.classList.contains('jobs-apply-button')) return true;
      if (
        aria.includes('apply on company') ||
        aria.includes('apply on site') ||
        aria.includes('off linkedin') ||
        aria.includes('apply to this job') ||
        aria.includes('apply externally') ||
        aria === 'apply'
      ) {
        return true;
      }
      return (
        text === 'apply' ||
        text === 'apply now' ||
        text === 'apply on site' ||
        text === 'apply on company website' ||
        text === 'apply on company site' ||
        text === 'apply externally' ||
        text.includes('company website') ||
        text.includes('company site') ||
        text.includes('apply on site') ||
        text.includes('off linkedin') ||
        text.includes('apply externally')
      );
    };

    // 1. Check if already applied (exclude sidebars/similar jobs/description)
    const alreadyAppliedTexts = ['applied', 'application submitted', 'applied on'];
    const isAlreadyApplied = Array.from(document.querySelectorAll('span, button, p, div')).some(node => {
      if (node.children.length > 0 || node.closest(excludeSelectors) || !isVis(node)) return false;
      const t = normalize(node.textContent || '');
      return alreadyAppliedTexts.includes(t);
    });

    if (isAlreadyApplied) {
      return {
        isAlreadyApplied: true,
        isExpired: false,
        hasApplyButton: false,
        isEasyApply: false,
        isExternalApply: false,
        externalLink: null
      };
    }

    // 2. Check if job is expired or closed
    const isClosedBanner = (
      textAll.includes('no longer accepting applications') ||
      textAll.includes('this job is closed') ||
      textAll.includes('job is closed') ||
      textAll.includes('this job has been closed') ||
      textAll.includes('this job has been removed') ||
      textAll.includes('this job is no longer available') ||
      textAll.includes('job is no longer available') ||
      textAll.includes('applications are no longer being accepted') ||
      textAll.includes('applications are closed') ||
      textAll.includes('applications closed') ||
      textAll.includes('position has been filled') ||
      textAll.includes('this posting has expired') ||
      textAll.includes('this job has expired') ||
      textAll.includes('job expired') ||
      document.querySelector('[data-test-job-expired-banner], .jobs-details__top-card--closed') !== null
    );

    // 3. Look for apply buttons strictly within the job details / top card action area
    // (Explicitly exclude job descriptions, company website links, similar jobs, sidebars, footer, etc.)
    const externalLinks = Array.from(document.querySelectorAll<HTMLElement>(
      'a[aria-label="Apply on company website"], a[aria-label*="Apply on company" i], a[aria-label*="Apply on site" i], button[aria-label="Apply on company website"], button[aria-label*="Apply on company" i], button[aria-label*="Apply on site" i], a.jobs-apply-button[target="_blank"], a[href*="/safety/go/"]'
    )).filter(el => {
      if (el.closest(excludeSelectors) || isInModal(el) || !isVis(el) || isDisabled(el)) return false;
      const href = el.getAttribute('href') || '';
      if (href.includes('/safety/go/')) {
        return isApplyCta(el);
      }
      return true;
    });

    let externalLink: string | null = null;
    let isExternalApply = false;

    if (externalLinks.length > 0) {
      isExternalApply = true;
      const firstExt = externalLinks[0] as HTMLAnchorElement;
      const rawHref = firstExt.href || firstExt.getAttribute('href') || '';
      if (rawHref) {
        externalLink = decodeExternalHref(rawHref);
      }
    }

    // B. Easy Apply
    let isEasyApply = false;
    const easyApplyCandidates = Array.from(document.querySelectorAll<HTMLElement>(
      '[aria-label="Easy Apply to this job"], [aria-label="LinkedIn Apply to this job"], [aria-label*="Easy Apply" i], button.jobs-apply-button, a[href*="/jobs/view/"][href*="/apply/"]'
    )).filter(el => !el.closest(excludeSelectors) && !isInModal(el) && isVis(el) && !isDisabled(el));

    for (const btn of easyApplyCandidates) {
      const text = normalize(btn.textContent || '');
      const aria = normalize(btn.getAttribute('aria-label') || '');
      const href = btn.getAttribute('href') || '';

      if (
        text.includes('company website') ||
        text.includes('company site') ||
        text.includes('apply on site') ||
        text.includes('off linkedin') ||
        text.includes('apply externally') ||
        aria.includes('company website') ||
        aria.includes('company site') ||
        aria.includes('apply on site') ||
        aria.includes('off linkedin') ||
        href.includes('/safety/go/')
      ) {
        if (isApplyCta(btn)) {
          isExternalApply = true;
          if (!externalLink && href) externalLink = decodeExternalHref(href);
        }
      } else if (
        text.includes('easy apply') ||
        aria.includes('easy apply') ||
        aria.includes('linkedin apply') ||
        (href.includes('/jobs/view/') && href.includes('/apply/')) ||
        btn.querySelector('svg#linkedin-bug-medium, svg[data-test-icon*="linkedin"]')
      ) {
        isEasyApply = true;
        break;
      }
    }

    // C. General apply button in the job's main header / top card / main container
    const topCardContainers = Array.from(document.querySelectorAll(
      '.jobs-unified-top-card, .job-details-jobs-unified-top-card__container--two-pane, .jobs-details__main-content, main div[data-display-contents="true"], main, .job-view-layout'
    )).filter(el => !el.closest(excludeSelectors));

    let hasGeneralApply = false;
    for (const container of topCardContainers) {
      const btns = Array.from(container.querySelectorAll<HTMLElement>('button, a, [role="button"], [role="link"]'))
        .filter(el => !el.closest(excludeSelectors) && !isInModal(el) && isVis(el) && !isDisabled(el));

      for (const b of btns) {
        const t = normalize(b.textContent || '');
        const aria = normalize(b.getAttribute('aria-label') || '');
        const href = (b as HTMLAnchorElement).href || b.getAttribute('href') || '';
        const matchesApply =
          b.classList.contains('jobs-apply-button') ||
          t === 'apply' ||
          t === 'apply now' ||
          t === 'apply on site' ||
          t === 'apply on company website' ||
          t === 'apply on company site' ||
          t === 'easy apply' ||
          aria.includes('apply to this job') ||
          aria.includes('apply on site') ||
          aria.includes('apply on company') ||
          aria === 'apply';

        if (!matchesApply) continue;

        hasGeneralApply = true;
        if (
          (t.includes('easy apply') || aria.includes('easy apply') || aria.includes('linkedin apply')) &&
          !t.includes('company') &&
          !t.includes('apply on site') &&
          !href.includes('/safety/go/')
        ) {
          isEasyApply = true;
        } else if (
          b.getAttribute('target') === '_blank' ||
          href.includes('/safety/go/') ||
          t.includes('company') ||
          t.includes('apply on site') ||
          t.includes('off linkedin') ||
          aria.includes('company') ||
          aria.includes('apply on site') ||
          b.tagName.toLowerCase() === 'button' ||
          b.tagName.toLowerCase() === 'a'
        ) {
          isExternalApply = true;
          if (!externalLink && href) externalLink = decodeExternalHref(href);
        }
        break;
      }
      if (hasGeneralApply) break;
    }

    const hasApplyButton = (isEasyApply || isExternalApply) && !isClosedBanner;
    const isExpired = isClosedBanner || !hasApplyButton;

    return {
      isAlreadyApplied,
      isExpired,
      hasApplyButton,
      isEasyApply: isEasyApply && !isClosedBanner,
      isExternalApply: isExternalApply && !isEasyApply && !isClosedBanner,
      externalLink: isEasyApply ? null : externalLink
    };
  }, EXCLUDED_LINK_CONTAINERS);
}

export function isLinkedInUrl(rawUrl: string | null | undefined): boolean {
  if (!rawUrl) return false;
  try {
    const host = new URL(rawUrl).hostname.toLowerCase();
    return host === "linkedin.com" || host.endsWith(".linkedin.com") || host === "lnkd.in" || host.endsWith(".lnkd.in");
  } catch {
    return rawUrl.toLowerCase().includes("linkedin.com");
  }
}

function isLinkedInGatewayUrl(rawUrl: string | null | undefined): boolean {
  if (!rawUrl) return false;
  try {
    const parsed = new URL(rawUrl);
    const host = parsed.hostname.toLowerCase();
    const path = parsed.pathname.toLowerCase();
    return (host === "linkedin.com" || host.endsWith(".linkedin.com")) && (path.includes("/safety/go") || path.includes("/redir/"));
  } catch {
    return false;
  }
}

function decodeRedirectUrl(rawHref: string | null | undefined, baseOrigin: string = "https://www.linkedin.com"): string | null {
  if (!rawHref) return null;
  const trimmed = rawHref.trim();
  if (!trimmed || trimmed === "about:blank" || trimmed.startsWith("javascript:") || trimmed.startsWith("mailto:") || trimmed === "#") {
    return null;
  }
  try {
    const urlObj = new URL(trimmed, baseOrigin);
    const encodedUrl =
      urlObj.searchParams.get("url") ||
      urlObj.searchParams.get("target") ||
      urlObj.searchParams.get("redirect") ||
      urlObj.searchParams.get("redirect_url") ||
      urlObj.searchParams.get("dest");
    if (encodedUrl) {
      const trimmedParam = encodedUrl.trim();
      if (/^https?:\/\//i.test(trimmedParam)) {
        return trimmedParam;
      }
      try {
        const decoded = decodeURIComponent(trimmedParam).trim();
        if (/^https?:\/\//i.test(decoded)) {
          return decoded;
        }
      } catch {}
    }
    return urlObj.toString();
  } catch {
    return trimmed;
  }
}

function normalizeUrlForLoop(rawUrl: string): string {
  try {
    const u = new URL(rawUrl);
    const trackingKeys = new Set([
      "trk",
      "trkinfo",
      "refid",
      "trackingid",
      "ebp",
      "recommendedflavor",
      "lipi",
      "lici",
    ]);
    const kept = Array.from(u.searchParams.entries())
      .filter(([k]) => {
        const lk = k.toLowerCase();
        return !lk.startsWith("utm_") && !trackingKeys.has(lk);
      })
      .sort((a, b) => (a[0] === b[0] ? a[1].localeCompare(b[1]) : a[0].localeCompare(b[0])));
    const query = kept.length > 0 ? `?${kept.map(([k, v]) => `${k}=${v}`).join("&")}` : "";
    const path = u.pathname.replace(/\/+$/, "") || "/";
    return `${u.hostname.toLowerCase()}${path.toLowerCase()}${query}`;
  } catch {
    return rawUrl.trim().toLowerCase().replace(/\/+$/, "");
  }
}

async function waitForLinkedInJobControls(page: Page): Promise<void> {
  await page.waitForFunction(
    () => document.readyState === 'interactive' || document.readyState === 'complete',
    { timeout: 10000 }
  ).catch(() => {});

  await page.waitForFunction((excluded) => {
    const textAll = (document.body?.innerText || '').toLowerCase();
    if (
      textAll.includes('no longer accepting applications') ||
      textAll.includes('this job is closed') ||
      textAll.includes('job is closed') ||
      textAll.includes('this job has been closed') ||
      textAll.includes('this job has been removed') ||
      textAll.includes('this job is no longer available') ||
      textAll.includes('job is no longer available') ||
      textAll.includes('applications are no longer being accepted') ||
      textAll.includes('applications are closed') ||
      textAll.includes('applications closed') ||
      textAll.includes('position has been filled') ||
      textAll.includes('this posting has expired') ||
      textAll.includes('this job has expired') ||
      textAll.includes('job expired')
    ) {
      return true;
    }

    const applyEl = document.querySelector(
      '[aria-label="Easy Apply to this job"], [aria-label="LinkedIn Apply to this job"], [aria-label*="Easy Apply" i], a[aria-label="Apply on company website"], a[aria-label*="Apply on company" i], a[aria-label*="Apply on site" i], button[aria-label="Apply on company website"], button[aria-label*="Apply on company" i], button[aria-label*="Apply on site" i], button.jobs-apply-button, a.jobs-apply-button, a[href*="/jobs/view/"][href*="/apply/"], [data-test-job-expired-banner], .jobs-details__top-card--closed, [data-sdui-screen*="PreApplySafetyTipsModal"]'
    );
    if (applyEl && !applyEl.closest(excluded)) return true;

    const ctaEl = Array.from(document.querySelectorAll('button, a, [role="button"]')).find(el => {
      if (el.closest(excluded)) return false;
      const t = (el.textContent || '').replace(/\s+/g, ' ').trim().toLowerCase();
      return t === 'apply' || t === 'apply now' || t === 'apply on site' || t === 'easy apply';
    });
    if (ctaEl) return true;

    return Array.from(document.querySelectorAll('span, button, p, div')).some(node => {
      if (node.children.length > 0 || node.closest(excluded)) return false;
      const t = (node.textContent || '').replace(/\s+/g, ' ').trim().toLowerCase();
      return t === 'applied' || t === 'application submitted' || t === 'applied on';
    });
  }, { timeout: 8000 }, EXCLUDED_LINK_CONTAINERS).catch(() => {});
}

async function isEasyApplyModalOpen(page: Page): Promise<boolean> {
  try {
    return await page.evaluate(() => {
      const dialogs = Array.from(document.querySelectorAll('.jobs-easy-apply-modal, [role="dialog"], dialog[open]'));
      return dialogs.some(d => {
        const t = (d.textContent || '').replace(/\s+/g, ' ').trim().toLowerCase();
        if (t.includes('job search safety reminder') && t.includes('continue applying')) return false;
        return (
          d.querySelector('input, select, textarea, fieldset') !== null ||
          Array.from(d.querySelectorAll('button, a')).some(b => {
            const bt = (b.textContent || '').trim().toLowerCase();
            return bt === 'next' || bt === 'review' || bt === 'submit application';
          })
        );
      });
    });
  } catch {
    return false;
  }
}

async function findExternalApplyButton(page: Page): Promise<ElementHandle<Element> | null> {
  const handle = await page.evaluateHandle((excluded) => {
    const normalize = (s: string) => s.replace(/\s+/g, ' ').trim().toLowerCase();
    const isVis = (el: Element): boolean => {
      const h = el as HTMLElement;
      const style = window.getComputedStyle(h);
      if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
      if (el.getAttribute('aria-hidden') === 'true') return false;
      return h.offsetParent !== null || h.offsetWidth > 0 || h.offsetHeight > 0 || h.getClientRects().length > 0;
    };
    const isInModal = (el: Element): boolean =>
      Boolean(el.closest('[role="dialog"], [data-test-modal], .artdeco-modal'));
    const isDisabled = (el: Element): boolean =>
      Boolean((el as HTMLButtonElement).disabled || el.getAttribute('aria-disabled') === 'true');

    const isEasyApplyEl = (el: Element): boolean => {
      const text = normalize(el.textContent || '');
      const aria = normalize(el.getAttribute('aria-label') || '');
      const href = el.getAttribute('href') || '';
      const isExternalHint =
        text.includes('company website') ||
        text.includes('company site') ||
        text.includes('apply on site') ||
        text.includes('off linkedin') ||
        text.includes('apply externally') ||
        aria.includes('company website') ||
        aria.includes('company site') ||
        aria.includes('apply on site') ||
        aria.includes('off linkedin') ||
        href.includes('/safety/go/');
      if (isExternalHint) return false;
      return (
        text.includes('easy apply') ||
        aria.includes('easy apply') ||
        aria.includes('linkedin apply') ||
        (href.includes('/jobs/view/') && href.includes('/apply/')) ||
        Boolean(el.querySelector('svg#linkedin-bug-medium, svg[data-test-icon*="linkedin"]'))
      );
    };

    const isApplyCta = (el: Element): boolean => {
      const text = normalize(el.textContent || '');
      const aria = normalize(el.getAttribute('aria-label') || '');
      if (el.classList.contains('jobs-apply-button')) return true;
      if (
        aria.includes('apply on company') ||
        aria.includes('apply on site') ||
        aria.includes('off linkedin') ||
        aria.includes('apply to this job') ||
        aria.includes('apply externally') ||
        aria === 'apply'
      ) {
        return true;
      }
      return (
        text === 'apply' ||
        text === 'apply now' ||
        text === 'apply on site' ||
        text === 'apply on company website' ||
        text === 'apply on company site' ||
        text === 'apply externally' ||
        text.includes('company website') ||
        text.includes('company site') ||
        text.includes('apply on site') ||
        text.includes('off linkedin') ||
        text.includes('apply externally')
      );
    };

    const allCandidates = Array.from(document.querySelectorAll<HTMLElement>('a, button, [role="button"], [role="link"]'))
      .filter(el => !el.closest(excluded) && !isInModal(el) && isVis(el) && !isDisabled(el) && !isEasyApplyEl(el));

    // Pass 1: Explicit external / "Apply on site" / "Apply on company website" / safety redirect buttons
    for (const el of allCandidates) {
      const text = normalize(el.textContent || '');
      const aria = normalize(el.getAttribute('aria-label') || '');
      const href = el.getAttribute('href') || '';
      if (
        aria.includes('apply on company') ||
        aria.includes('apply on site') ||
        aria.includes('off linkedin') ||
        aria.includes('apply externally') ||
        text === 'apply on site' ||
        text === 'apply on company website' ||
        text === 'apply on company site' ||
        text === 'apply externally' ||
        text.includes('company website') ||
        text.includes('company site') ||
        text.includes('apply on site') ||
        text.includes('off linkedin') ||
        text.includes('apply externally') ||
        (el.classList.contains('jobs-apply-button') && (el.getAttribute('target') === '_blank' || href.includes('/safety/go/'))) ||
        (href.includes('/safety/go/') && isApplyCta(el))
      ) {
        return el;
      }
    }

    // Pass 2: General Apply CTA inside main / top-card containers
    const containers = Array.from(document.querySelectorAll(
      '.jobs-unified-top-card, .job-details-jobs-unified-top-card__container--two-pane, .jobs-details__main-content, main div[data-display-contents="true"], main, .job-view-layout'
    )).filter(el => !el.closest(excluded));

    for (const container of containers) {
      const btns = Array.from(container.querySelectorAll<HTMLElement>('button, a, [role="button"], [role="link"]'))
        .filter(el => !el.closest(excluded) && !isInModal(el) && isVis(el) && !isDisabled(el) && !isEasyApplyEl(el));
      for (const b of btns) {
        const text = normalize(b.textContent || '');
        const aria = normalize(b.getAttribute('aria-label') || '');
        if (
          b.classList.contains('jobs-apply-button') ||
          b.hasAttribute('data-live-test-job-apply-button') ||
          text === 'apply' ||
          text === 'apply now' ||
          aria.includes('apply to this job') ||
          aria === 'apply' ||
          aria === 'apply now'
        ) {
          return b;
        }
      }
    }

    return null;
  }, EXCLUDED_LINK_CONTAINERS);

  return handle.asElement() as ElementHandle<Element> | null;
}

type ClickResolveResult =
  | { kind: "external_link"; url: string }
  | { kind: "linkedin_page"; page: Page; url: string }
  | { kind: "easy_apply_modal"; page: Page }
  | { kind: "no_result" };

type SafetyContinueOutcome =
  | { kind: "linkedin_page"; page: Page; url: string; openedNewTab: boolean }
  | { kind: "external_link"; url: string; openedNewTab: boolean }
  | { kind: "handled_no_tab"; openedNewTab: boolean };

async function extractGatewayDomTarget(page: Page): Promise<string | null> {
  try {
    return await page.evaluate(() => {
      const links = Array.from(document.querySelectorAll<HTMLAnchorElement>('a[href]'));
      for (const a of links) {
        if (a.closest('header, nav, footer, #global-nav')) continue;
        const href = (a.href || a.getAttribute('href') || '').trim();
        if (!/^https?:\/\//i.test(href)) continue;
        try {
          const host = new URL(href).hostname.toLowerCase();
          if (host !== 'linkedin.com' && !host.endsWith('.linkedin.com') && host !== 'lnkd.in' && !host.endsWith('.lnkd.in')) {
            return href;
          }
        } catch {}
      }
      return null;
    });
  } catch {
    return null;
  }
}

async function resolveExternalGatewayPageUrl(page: Page, waitMs: number = 0): Promise<string | null> {
  let currentUrl = (() => {
    try { return page.url(); } catch { return ""; }
  })();
  if (!currentUrl || currentUrl === "about:blank") return null;

  const deadline = Date.now() + waitMs;
  while (isLinkedInGatewayUrl(currentUrl)) {
    const decoded = decodeRedirectUrl(currentUrl);
    if (decoded && !isLinkedInGatewayUrl(decoded)) {
      currentUrl = decoded;
      break;
    }
    const domTarget = await extractGatewayDomTarget(page);
    if (domTarget && !isLinkedInGatewayUrl(domTarget)) {
      currentUrl = domTarget;
      break;
    }
    if (Date.now() >= deadline) break;
    await delay(250);
    currentUrl = (() => {
      try { return page.url(); } catch { return currentUrl; }
    })();
  }

  const resolved = decodeRedirectUrl(currentUrl) || currentUrl;
  return resolved && resolved !== "about:blank" && !isLinkedInUrl(resolved) ? resolved : null;
}

async function resolveSafetyContinueOutcome(
  activePage: Page,
  keptPagesToCleanup: Set<Page>
): Promise<SafetyContinueOutcome | null> {
  if (!(await isSafetyReminderModal(activePage))) return null;

  const safetyRes = await clickSafetyReminderContinue(activePage, isLinkedInUrl);
  if (!safetyRes.handled) return null;

  if (safetyRes.popupRes) {
    if (safetyRes.popupRes.keptPages.length > 0) {
      const nextPage = await claimKeptPopupPage(safetyRes.popupRes.keptPages, keptPagesToCleanup);
      return {
        kind: "linkedin_page",
        page: nextPage,
        url: safetyRes.popupRes.finalUrl || nextPage.url(),
        openedNewTab: safetyRes.popupRes.openedNewTab,
      };
    }

    const externalPopupUrl =
      (safetyRes.popupRes.finalUrl && !isLinkedInUrl(safetyRes.popupRes.finalUrl) ? safetyRes.popupRes.finalUrl : null) ||
      safetyRes.popupRes.urls.find(u => u && u !== "about:blank" && !isLinkedInUrl(u)) ||
      null;

    if (externalPopupUrl) {
      return {
        kind: "external_link",
        url: externalPopupUrl,
        openedNewTab: safetyRes.popupRes.openedNewTab,
      };
    }
  }

  return {
    kind: "handled_no_tab",
    openedNewTab: Boolean(safetyRes.popupRes?.openedNewTab),
  };
}

async function closeHopPage(
  browser: ResilientBrowser,
  targetPage: Page,
  initialPage: Page,
  keptPagesToCleanup: Set<Page>
): Promise<void> {
  if (targetPage === initialPage) return;
  keptPagesToCleanup.delete(targetPage);
  await closeChildTabs(browser, targetPage);
  await safeClosePage(targetPage);
}

export async function claimKeptPopupPage(
  keptPages: Page[],
  keptPagesToCleanup: Set<Page>
): Promise<Page> {
  const nextPage = keptPages[0];
  for (const extraPage of keptPages.slice(1)) {
    await safeClosePage(extraPage);
  }
  keptPagesToCleanup.add(nextPage);
  await ensurePageNameHelper(nextPage);
  return nextPage;
}

async function clickApplyButtonAndResolveNext(
  browser: ResilientBrowser,
  activePage: Page,
  applyBtn: ElementHandle<Element>,
  keptPagesToCleanup: Set<Page>
): Promise<ClickResolveResult> {
  const beforeUrl = activePage.url();
  const rawHref = await applyBtn.evaluate(el => {
    const a = el.tagName.toLowerCase() === 'a' ? (el as HTMLAnchorElement) : el.closest('a');
    return (
      a?.href ||
      el.getAttribute('href') ||
      (el as HTMLElement).dataset?.href ||
      (el as HTMLElement).dataset?.url ||
      ''
    ).trim();
  }).catch(() => "");
  const fallbackHref = decodeRedirectUrl(rawHref, beforeUrl || "https://www.linkedin.com");

  const popupRes = await trackAndClosePopups(
    browser,
    activePage,
    async () => {
      try {
        await applyBtn.evaluate(el => {
          (el as HTMLElement).scrollIntoView({ behavior: "instant", block: "center" });
        });
        await delay(200);
        await applyBtn.click();
      } catch {
        await applyBtn.evaluate(el => (el as HTMLElement).click());
      }
    },
    { keepPopupIf: isLinkedInUrl }
  );

  if (popupRes.keptPages.length > 0) {
    const nextPage = await claimKeptPopupPage(popupRes.keptPages, keptPagesToCleanup);
    return { kind: "linkedin_page", page: nextPage, url: popupRes.finalUrl || nextPage.url() };
  }

  if (popupRes.finalUrl && !isLinkedInUrl(popupRes.finalUrl)) {
    return { kind: "external_link", url: popupRes.finalUrl };
  }

  const hasPostClickState = async (): Promise<boolean> => {
    if (activePage.isClosed()) return true;
    const nowUrl = (() => {
      try { return activePage.url(); } catch { return beforeUrl; }
    })();
    if (normalizeUrlForLoop(nowUrl) !== normalizeUrlForLoop(beforeUrl)) return true;
    if (await isSafetyReminderModal(activePage)) return true;
    if (await isEasyApplyModalOpen(activePage)) return true;
    return false;
  };

  if (!popupRes.openedNewTab) {
    const reactDeadline = Date.now() + 2000;
    while (Date.now() < reactDeadline) {
      if (await hasPostClickState()) break;
      await delay(250);
    }
  }

  // Handle "Job search safety reminder" modal if clicking Apply triggered it on activePage
  let safetyOutcome = await resolveSafetyContinueOutcome(activePage, keptPagesToCleanup);
  if (safetyOutcome?.kind === "linkedin_page") {
    return { kind: "linkedin_page", page: safetyOutcome.page, url: safetyOutcome.url };
  }
  if (safetyOutcome?.kind === "external_link") {
    return { kind: "external_link", url: safetyOutcome.url };
  }

  if (await isEasyApplyModalOpen(activePage)) {
    return { kind: "easy_apply_modal", page: activePage };
  }

  // Check if clicking navigated the activePage itself (same-tab navigation)
  let currentUrl = activePage.url();
  if (normalizeUrlForLoop(currentUrl) === normalizeUrlForLoop(beforeUrl)) {
    await delay(1000);
    currentUrl = activePage.url();
    if (!safetyOutcome && normalizeUrlForLoop(currentUrl) === normalizeUrlForLoop(beforeUrl)) {
      safetyOutcome = await resolveSafetyContinueOutcome(activePage, keptPagesToCleanup);
      if (safetyOutcome?.kind === "linkedin_page") {
        return { kind: "linkedin_page", page: safetyOutcome.page, url: safetyOutcome.url };
      }
      if (safetyOutcome?.kind === "external_link") {
        return { kind: "external_link", url: safetyOutcome.url };
      }
      if (await isEasyApplyModalOpen(activePage)) {
        return { kind: "easy_apply_modal", page: activePage };
      }
      currentUrl = activePage.url();
    }
  }
  if (normalizeUrlForLoop(currentUrl) !== normalizeUrlForLoop(beforeUrl)) {
    const externalResolved = await resolveExternalGatewayPageUrl(activePage, 3500);
    if (externalResolved) {
      return { kind: "external_link", url: externalResolved };
    }
    const resolvedCurrent = decodeRedirectUrl(activePage.url()) || activePage.url();
    if (!isLinkedInUrl(resolvedCurrent)) {
      return { kind: "external_link", url: resolvedCurrent };
    }
    return { kind: "linkedin_page", page: activePage, url: resolvedCurrent };
  }

  // Fallback if a popup opened and closed/timed out at about:blank, or anchor click didn't trigger navigation
  if (!safetyOutcome?.openedNewTab && fallbackHref && normalizeUrlForLoop(fallbackHref) !== normalizeUrlForLoop(beforeUrl)) {
    if (!isLinkedInUrl(fallbackHref)) {
      return { kind: "external_link", url: fallbackHref };
    }
    const fallbackPage = await browser.newPage();
    keptPagesToCleanup.add(fallbackPage);
    await fallbackPage.goto(fallbackHref, { waitUntil: "domcontentloaded", timeout: 45000 }).catch(() => {});
    return { kind: "linkedin_page", page: fallbackPage, url: fallbackPage.url() || fallbackHref };
  }

  return { kind: "no_result" };
}

export type LinkedInApplyFlowResult =
  | { outcome: "external"; externalLink: string }
  | { outcome: "easy_apply"; targetPage: Page; targetUrl: string; targetJobId: string }
  | { outcome: "skip"; reason: string };

export interface ResolveLinkedInFlowOptions {
  protectedOriginPage?: Page;
  checkStartPage?: boolean;
}

export async function resolveLinkedInApplyFlow(
  browser: ResilientBrowser,
  startPage: Page,
  initialJobId: string,
  keptPagesToCleanup: Set<Page>,
  options?: ResolveLinkedInFlowOptions
): Promise<LinkedInApplyFlowResult> {
  const protectedPage = options?.protectedOriginPage ?? startPage;
  const checkStartPage = options?.checkStartPage ?? false;
  let activePage = startPage;
  const visitedUrls = new Set<string>();
  const protectedUrl = (() => {
    try { return protectedPage.url(); } catch { return ""; }
  })();
  if (protectedUrl) visitedUrls.add(normalizeUrlForLoop(protectedUrl));
  if (startPage !== protectedPage) {
    const startUrl = (() => {
      try { return startPage.url(); } catch { return ""; }
    })();
    if (startUrl) visitedUrls.add(normalizeUrlForLoop(startUrl));
  }

  if (checkStartPage && isLinkedInGatewayUrl(activePage.url())) {
    const unwrapped = decodeRedirectUrl(activePage.url());
    if (unwrapped && !isLinkedInGatewayUrl(unwrapped)) {
      if (!isLinkedInUrl(unwrapped)) {
        await closeHopPage(browser, activePage, protectedPage, keptPagesToCleanup);
        return { outcome: "external", externalLink: unwrapped };
      }
      await activePage.goto(unwrapped, { waitUntil: "domcontentloaded", timeout: 45000 }).catch(() => {});
    }
  }

  for (let hop = 0; hop < MAX_LINKEDIN_REDIRECT_HOPS; hop++) {
    // Verify redirected LinkedIn pages (or startPage when opened from another portal) have Easy Apply or Apply on site
    if (hop > 0 || checkStartPage) {
      const preHopExternal = await resolveExternalGatewayPageUrl(activePage, 0);
      if (preHopExternal) {
        await closeHopPage(browser, activePage, protectedPage, keptPagesToCleanup);
        return { outcome: "external", externalLink: preHopExternal };
      }

      await waitForLinkedInJobControls(activePage);
      await delay(WAIT_TIME);

      const postWaitExternal = await resolveExternalGatewayPageUrl(activePage, 1000);
      if (postWaitExternal) {
        await closeHopPage(browser, activePage, protectedPage, keptPagesToCleanup);
        return { outcome: "external", externalLink: postWaitExternal };
      }

      const hopSafety = await resolveSafetyContinueOutcome(activePage, keptPagesToCleanup);
      if (hopSafety?.kind === "external_link") {
        await closeHopPage(browser, activePage, protectedPage, keptPagesToCleanup);
        return { outcome: "external", externalLink: hopSafety.url };
      }
      if (hopSafety?.kind === "linkedin_page") {
        if (activePage !== hopSafety.page) {
          await closeHopPage(browser, activePage, protectedPage, keptPagesToCleanup);
        }
        activePage = hopSafety.page;
        await waitForLinkedInJobControls(activePage);
        await delay(WAIT_TIME);
      }
      if (hopSafety) {
        const postSafetyExternal = await resolveExternalGatewayPageUrl(activePage, 1500);
        if (postSafetyExternal) {
          await closeHopPage(browser, activePage, protectedPage, keptPagesToCleanup);
          return { outcome: "external", externalLink: postSafetyExternal };
        }
      }

      if (await isEasyApplyModalOpen(activePage)) {
        const targetUrl = activePage.url();
        return {
          outcome: "easy_apply",
          targetPage: activePage,
          targetUrl,
          targetJobId: extractPortalJobIdFromUrl(targetUrl) || initialJobId,
        };
      }

      let nextStatus: LinkedInApplyStatus;
      try {
        nextStatus = await checkLinkedInApplyStatus(activePage);
      } catch {
        await waitForLinkedInJobControls(activePage);
        await delay(WAIT_TIME);
        nextStatus = await checkLinkedInApplyStatus(activePage);
      }
      if (nextStatus.isAlreadyApplied) {
        console.log(`[LinkedIn] Redirected LinkedIn page for job ${initialJobId} is already applied. Closing and skipping.`);
        await closeHopPage(browser, activePage, protectedPage, keptPagesToCleanup);
        return { outcome: "skip", reason: "already_applied" };
      }

      if (nextStatus.isExpired || !nextStatus.hasApplyButton || (!nextStatus.isEasyApply && !nextStatus.isExternalApply)) {
        console.log(`[LinkedIn] Opened LinkedIn page (${activePage.url()}) has no Easy Apply or Apply on site button. Closing tab.`);
        await closeHopPage(browser, activePage, protectedPage, keptPagesToCleanup);
        return { outcome: "skip", reason: "no_apply_button" };
      }

      if (nextStatus.isEasyApply) {
        const targetUrl = activePage.url();
        console.log(`[LinkedIn] Opened LinkedIn page has Easy Apply (${targetUrl}). Proceeding with Easy Apply.`);
        return {
          outcome: "easy_apply",
          targetPage: activePage,
          targetUrl,
          targetJobId: extractPortalJobIdFromUrl(targetUrl) || initialJobId,
        };
      }
    } else {
      // If safety reminder popup is already open on initial page, handle it first before searching underlying apply CTA
      const preClickSafety = await resolveSafetyContinueOutcome(activePage, keptPagesToCleanup);
      if (preClickSafety?.kind === "external_link") {
        await closeHopPage(browser, activePage, protectedPage, keptPagesToCleanup);
        return { outcome: "external", externalLink: preClickSafety.url };
      }
      if (preClickSafety?.kind === "linkedin_page") {
        if (activePage !== preClickSafety.page) {
          await closeHopPage(browser, activePage, protectedPage, keptPagesToCleanup);
        }
        activePage = preClickSafety.page;
        visitedUrls.add(normalizeUrlForLoop(preClickSafety.url));
        continue;
      }
      if (preClickSafety?.kind === "handled_no_tab") {
        const postSafetyExternal = await resolveExternalGatewayPageUrl(activePage, 1500);
        if (postSafetyExternal) {
          await closeHopPage(browser, activePage, protectedPage, keptPagesToCleanup);
          return { outcome: "external", externalLink: postSafetyExternal };
        }
        if (await isEasyApplyModalOpen(activePage)) {
          const targetUrl = activePage.url();
          return {
            outcome: "easy_apply",
            targetPage: activePage,
            targetUrl,
            targetJobId: extractPortalJobIdFromUrl(targetUrl) || initialJobId,
          };
        }
      }
    }

    // Current page has an outside job link / Apply on site button -> click it and capture link
    const applyBtn = await findExternalApplyButton(activePage);
    if (!applyBtn) {
      await closeHopPage(browser, activePage, protectedPage, keptPagesToCleanup);
      return { outcome: "skip", reason: "apply_button_not_found" };
    }

    const clickRes = await clickApplyButtonAndResolveNext(browser, activePage, applyBtn, keptPagesToCleanup);

    if (clickRes.kind === "external_link") {
      await closeHopPage(browser, activePage, protectedPage, keptPagesToCleanup);
      return { outcome: "external", externalLink: clickRes.url };
    }

    if (clickRes.kind === "easy_apply_modal") {
      const targetUrl = clickRes.page.url();
      return {
        outcome: "easy_apply",
        targetPage: clickRes.page,
        targetUrl,
        targetJobId: extractPortalJobIdFromUrl(targetUrl) || initialJobId,
      };
    }

    if (clickRes.kind === "linkedin_page") {
      const nextPage = clickRes.page;
      let nextUrl = clickRes.url;

      // If popup stayed on a LinkedIn gateway with ?url= pointing to another LinkedIn URL, navigate directly to it
      if (isLinkedInGatewayUrl(nextPage.url()) && nextUrl && !isLinkedInGatewayUrl(nextUrl)) {
        await nextPage.goto(nextUrl, { waitUntil: "domcontentloaded", timeout: 45000 }).catch(() => {});
        nextUrl = nextPage.url() || nextUrl;
      }

      if (!isLinkedInUrl(nextUrl)) {
        await closeHopPage(browser, nextPage, protectedPage, keptPagesToCleanup);
        if (activePage !== nextPage) {
          await closeHopPage(browser, activePage, protectedPage, keptPagesToCleanup);
        }
        return { outcome: "external", externalLink: nextUrl };
      }

      const normNext = normalizeUrlForLoop(nextUrl);
      if (visitedUrls.has(normNext)) {
        console.log(`[LinkedIn] Detected redirect cycle back to ${nextUrl} for job ${initialJobId}. Closing and skipping.`);
        await closeHopPage(browser, nextPage, protectedPage, keptPagesToCleanup);
        if (activePage !== nextPage) {
          await closeHopPage(browser, activePage, protectedPage, keptPagesToCleanup);
        }
        return { outcome: "skip", reason: "redirect_cycle" };
      }

      visitedUrls.add(normNext);
      console.log(`[LinkedIn] Outside job link stayed on LinkedIn (${nextUrl}). Keeping page open to check apply options (hop ${hop + 1}/${MAX_LINKEDIN_REDIRECT_HOPS}).`);

      if (activePage !== nextPage) {
        await closeHopPage(browser, activePage, protectedPage, keptPagesToCleanup);
      }
      activePage = nextPage;
      continue;
    }

    // No new link or navigation happened after clicking
    await closeHopPage(browser, activePage, protectedPage, keptPagesToCleanup);
    return { outcome: "skip", reason: "no_navigation_after_click" };
  }

  console.log(`[LinkedIn] Reached max redirect hops (${MAX_LINKEDIN_REDIRECT_HOPS}) for job ${initialJobId}. Closing and skipping.`);
  await closeHopPage(browser, activePage, protectedPage, keptPagesToCleanup);
  return { outcome: "skip", reason: "max_hops_exceeded" };
}

async function extractData(browser: ResilientBrowser, jobId: string, claim?: ActiveJobClaim) {
  const page = await browser.newPage();
  const keptPagesToCleanup = new Set<Page>();
  const applicationLink = `${LINKEDIN_URL_JOB}${jobId}`;
  try {
    try {
      await page.goto(applicationLink, { waitUntil: "domcontentloaded", timeout: 45000 });
    } catch (error) {
      console.log(`[LinkedIn] Navigation timeout for job ${jobId}. Skipping.`);
      return null;
    }

    // Wait for apply controls, applied badge, or closed banner to finish hydrating under concurrent runs
    await waitForLinkedInJobControls(page);
    await delay(WAIT_TIME);

    // 1. Check apply status immediately using centralized availability/applied/closed/expired rules
    const status = await checkLinkedInApplyStatus(page);
    const availability = await detectPageAvailability(page, {
      excludeSelectors: EXCLUDED_LINK_CONTAINERS,
      applyControlOverride: {
        hasApplyButton: status.hasApplyButton,
        isEasyApply: status.isEasyApply,
        isExternalApply: status.isExternalApply,
        externalLink: status.externalLink,
        isAlreadyAppliedSignal: status.isAlreadyApplied,
        isClosedSignal: status.isExpired && !status.hasApplyButton ? undefined : false,
      },
    });

    if (availability.isAlreadyApplied) {
      console.log(`[LinkedIn] Job ${jobId} is already applied (${availability.reason}). Skipping.`);
      return null;
    }

    // For any job without an Easy Apply or Apply on site button, or closed/expired/unavailable, ignore and move on
    if (
      availability.status !== "available" ||
      !status.hasApplyButton ||
      (!status.isEasyApply && !status.isExternalApply)
    ) {
      console.log(`[LinkedIn] Job ${jobId} failed availability check (${availability.status}: ${availability.reason}). Ignoring and moving on.`);
      return null;
    }

    // 2. Only if the job is active and has a valid apply option, extract details
    const companyName = (await extractCompanyName(page))?.trim();
    const description = (await extractDescription(page))?.trim();
    const role = (await extractRole(page, companyName))?.trim() || '';

    const ruleCheck = validateJobRules({
      companyName,
      role,
      description,
      requireCompany: true,
      requireDescription: true,
    });
    if (!ruleCheck.passed || !companyName || !description) {
      console.log(`[LinkedIn] Skipping job ${jobId}: ${ruleCheck.reasons.join(" ") || "Missing required job details."}`);
      return null;
    }

    const preClickExternalLink =
      !status.isEasyApply && status.externalLink && !isLinkedInUrl(status.externalLink)
        ? status.externalLink.trim()
        : null;

    const preClickInput = {
      jobId,
      portalApplyLink: applicationLink,
      websiteApplyLink: preClickExternalLink,
      extraLinks: [page.url()],
    };
    const preClickDup = claim
      ? await claim.checkAndRegister(preClickInput)
      : await checkJobDuplicate(preClickInput);
    if (preClickDup.exists) {
      console.log(`[LinkedIn] Skipping job ${jobId}: already tracked (${preClickDup.status || "duplicate"}, ${preClickDup.matchedBy}: ${preClickDup.matchedValue}, applied=${preClickDup.isApplied}).`);
      return null;
    }

    let link = applicationLink;
    let autoApplySuccess = false;

    if (status.isEasyApply) {
      try {
        autoApplySuccess = await handleEasyApply(page, jobId);
      } catch (error) {
        console.error(`[LinkedIn] Auto apply encountered an error for job ${jobId}:`, error);
        autoApplySuccess = false;
      }

      if (!autoApplySuccess && !page.isClosed()) {
        const currentUrl = (() => {
          try { return page.url(); } catch { return ""; }
        })();
        const onApplyPage = currentUrl.includes("/apply/");
        const modalOpen = await isEasyApplyModalOpen(page);
        if (!onApplyPage && !modalOpen) {
          const recheck = await checkLinkedInApplyStatus(page);
          if (
            recheck.isAlreadyApplied ||
            recheck.isExpired ||
            !recheck.hasApplyButton ||
            (!recheck.isEasyApply && !recheck.isExternalApply)
          ) {
            console.log(`[LinkedIn] Ignoring job ${jobId}: no Easy Apply or Apply on site button available after apply attempt.`);
            return null;
          }
        }
      }
    } else {
      const flowResult = await resolveLinkedInApplyFlow(browser, page, jobId, keptPagesToCleanup);
      if (flowResult.outcome === "skip") {
        console.log(`[LinkedIn] Skipping job ${jobId} after apply flow (${flowResult.reason}).`);
        return null;
      }

      if (flowResult.outcome === "external") {
        const websiteApplyLink = flowResult.externalLink.trim();
        const postInput = {
          jobId,
          portalApplyLink: applicationLink,
          websiteApplyLink,
          extraLinks: [page.url()],
        };
        const postDup = claim
          ? await claim.checkAndRegister(postInput)
          : await checkJobDuplicate(postInput);
        if (postDup.exists) {
          console.log(`[LinkedIn] Skipping job ${jobId} after resolving external apply link: already tracked (${postDup.status || "duplicate"}, ${postDup.matchedBy}: ${postDup.matchedValue}, applied=${postDup.isApplied}).`);
          return null;
        }
        link = websiteApplyLink || applicationLink;
      } else if (flowResult.outcome === "easy_apply") {
        const postInput = {
          jobId,
          extraIds: [flowResult.targetJobId],
          portalApplyLink: applicationLink,
          websiteApplyLink: flowResult.targetUrl,
          extraLinks: [page.url(), flowResult.targetUrl],
        };
        const postDup = claim
          ? await claim.checkAndRegister(postInput)
          : await checkJobDuplicate(postInput);
        if (postDup.exists) {
          console.log(`[LinkedIn] Skipping job ${jobId} after following LinkedIn apply link: already tracked (${postDup.status || "duplicate"}, ${postDup.matchedBy}: ${postDup.matchedValue}, applied=${postDup.isApplied}).`);
          return null;
        }
        try {
          autoApplySuccess = await handleEasyApply(flowResult.targetPage, flowResult.targetJobId);
        } catch (error) {
          console.error(`[LinkedIn] Auto apply encountered an error for redirected job ${flowResult.targetJobId}:`, error);
          autoApplySuccess = false;
        }
        link = flowResult.targetUrl || applicationLink;
      }
    }

    const data: DataJob = {
      id: null,
      sourceName: "LinkedIn",
      sourceJobId: jobId,
      companyName,
      jobId: null,
      description,
      link,
      portal_link: applicationLink,
      role
    };

    let dbId: string;

    if (autoApplySuccess) dbId = await saveEligibleAndAppliedJob(data);
    else dbId = await saveJob(data);
    return {
      id: dbId,
      autoApplied: autoApplySuccess,
      portal_link: data.portal_link,
      apply_link: data.link,
    };

  } finally {
    for (const keptPage of keptPagesToCleanup) {
      await closeChildTabs(browser, keptPage);
      await safeClosePage(keptPage);
    }
    await closeChildTabs(browser, page);
    await safeClosePage(page);
  }
}

export async function getJobData(browser: ResilientBrowser, jobIds: string[]) {
  const executing = new Set<Promise<void>>();
  const { queueToken, items: queuedItems } = registerProcessingQueue(
    jobIds.map(id => {
      const clean = id ? id.trim().toLowerCase() : "";
      return {
        jobId: clean,
        portalApplyLink: clean ? `${LINKEDIN_URL_JOB}${clean}` : null,
      };
    })
  );

  try {
    for (let i = 0; i < jobIds.length; i++) {
      const jobId = jobIds[i];
      const queuedItem = queuedItems[i];
      const cleanJobId = jobId ? jobId.trim().toLowerCase() : "";
      if (!cleanJobId || queuedItem?.alreadyTracked) continue;

      const processJob = async () => {
        try {
          await withJobProcessingLock(
            queuedItem.input,
            { queueToken, queueItemId: queuedItem.itemId },
            async (claim) => {
              const result = await extractData(browser, cleanJobId, claim);
              if (result && result.id) {
                if (result.autoApplied) incrementJobsAutoApplied();
                await addToProcessStream(
                  { id: result.id },
                  { portal_link: result.portal_link, apply_link: result.apply_link },
                  { browser }
                );
                incrementJobsScraped();
              }
            }
          );
        } catch (err) {
          console.error(`Error processing job ${jobId}:`, err);
        }
      };

      const p = processJob();
      executing.add(p);
      p.finally(() => executing.delete(p));

      if (executing.size >= 3) {
        await Promise.race(executing);
      }
    }

    await Promise.all(executing);
  } finally {
    releaseProcessingQueue(queueToken);
  }
}
