import { type Page } from "puppeteer-core";
import { ResilientBrowser } from "../../utils/resilientBrowser.ts";
import { saveJob, saveEligibleAndAppliedJob } from "../../cloud/db/index.ts";
import { checkJobDuplicate } from "../../utils/jobDuplicateChecker.ts";
import { setTimeout as delay } from "node:timers/promises";
import { addToProcessStream } from "../../cloud/redis/index.ts";
import { type DataJob, LINKEDIN_URL_JOB, isBlacklistedCompany, WAIT_TIME } from "../../utils/constants.ts";
import { incrementJobsScraped, incrementJobsAutoApplied } from "../../utils/automationState.ts";
import { handleEasyApply } from "./auto_apply/index.ts";
import { safeClosePage, closeChildTabs } from "../../utils/popupManager.ts";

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
  '[data-sdui-component*="aboutTheJob"]',
  '.jobs-description__content',
  '.show-more-less-html__markup',
  '#job-details',
  '[data-testid="expandable-text-box"]',
  'a[href*="JOB_DETAILS_SIMILAR_JOBS_CARD"]',
  'a[href*="/jobs/search-results/"]',
].join(', ');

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

export async function checkLinkedInApplyStatus(page: Page): Promise<{
  isAlreadyApplied: boolean;
  isExpired: boolean;
  hasApplyButton: boolean;
  isEasyApply: boolean;
  isExternalApply: boolean;
  externalLink: string | null;
}> {
  return await page.evaluate((excludeSelectors) => {
    const normalize = (s: string) => s.replace(/\s+/g, ' ').trim().toLowerCase();
    const textAll = (document.body.innerText || '').toLowerCase();

    const decodeExternalHref = (rawHref: string): string => {
      if (!rawHref) return rawHref;
      try {
        const urlObj = new URL(rawHref, window.location.origin);
        const encodedUrl = urlObj.searchParams.get('url');
        return encodedUrl ? decodeURIComponent(encodedUrl).trim() : rawHref.trim();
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
        aria.includes('off linkedin') ||
        aria.includes('apply to this job') ||
        aria === 'apply'
      ) {
        return true;
      }
      return (
        text === 'apply' ||
        text === 'apply now' ||
        text === 'apply on company website' ||
        text === 'apply on company site' ||
        text.includes('company website') ||
        text.includes('company site') ||
        text.includes('off linkedin')
      );
    };

    // 1. Check if already applied (exclude sidebars/similar jobs/description)
    const alreadyAppliedTexts = ['applied', 'application submitted', 'applied on'];
    const isAlreadyApplied = Array.from(document.querySelectorAll('span, button, p, div')).some(node => {
      if (node.children.length > 0 || node.closest(excludeSelectors)) return false;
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
      textAll.includes('applications are no longer being accepted') ||
      textAll.includes('this job has expired') ||
      textAll.includes('job expired') ||
      document.querySelector('[data-test-job-expired-banner], .jobs-details__top-card--closed') !== null
    );

    // 3. Look for apply buttons strictly within the job details / top card action area
    // (Explicitly exclude job descriptions, company website links, similar jobs, sidebars, footer, etc.)
    const externalLinks = Array.from(document.querySelectorAll<HTMLAnchorElement>(
      'a[aria-label="Apply on company website"], a[aria-label*="Apply on company" i], a.jobs-apply-button[target="_blank"], a[href*="/safety/go/"]'
    )).filter(el => {
      if (el.closest(excludeSelectors)) return false;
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
      const rawHref = externalLinks[0].href || externalLinks[0].getAttribute('href') || '';
      externalLink = decodeExternalHref(rawHref);
    }

    // B. Easy Apply
    let isEasyApply = false;
    const easyApplyCandidates = Array.from(document.querySelectorAll<HTMLElement>(
      '[aria-label="Easy Apply to this job"], [aria-label="LinkedIn Apply to this job"], [aria-label*="Easy Apply" i], button.jobs-apply-button, a[href*="/jobs/view/"][href*="/apply/"]'
    )).filter(el => !el.closest(excludeSelectors));

    for (const btn of easyApplyCandidates) {
      const text = normalize(btn.textContent || '');
      const aria = normalize(btn.getAttribute('aria-label') || '');
      const href = btn.getAttribute('href') || '';

      if (
        text.includes('company website') ||
        text.includes('company site') ||
        text.includes('off linkedin') ||
        aria.includes('company website') ||
        aria.includes('company site') ||
        href.includes('/safety/go/')
      ) {
        if (isApplyCta(btn)) {
          isExternalApply = true;
          if (!externalLink && href) externalLink = decodeExternalHref(href);
        }
      } else if (
        text.includes('easy apply') ||
        aria.includes('easy apply') ||
        (href.includes('/jobs/view/') && href.includes('/apply/')) ||
        btn.querySelector('svg#linkedin-bug-medium, svg[data-test-icon*="linkedin"]')
      ) {
        isEasyApply = true;
        break;
      }
    }

    // C. General apply button in the job's main header / top card
    const topCardContainer = document.querySelector(
      '.jobs-unified-top-card, .job-details-jobs-unified-top-card__container--two-pane, .jobs-details__main-content, div[data-display-contents="true"]'
    );

    let hasGeneralApply = false;
    if (topCardContainer) {
      const btns = Array.from(topCardContainer.querySelectorAll<HTMLElement>('button, a')).filter(el => !el.closest(excludeSelectors));
      for (const b of btns) {
        const t = normalize(b.textContent || '');
        const aria = normalize(b.getAttribute('aria-label') || '');
        if (
          b.classList.contains('jobs-apply-button') ||
          t === 'apply' ||
          t === 'easy apply' ||
          aria.includes('apply to this job')
        ) {
          hasGeneralApply = true;
          if (t === 'easy apply' || aria.includes('easy apply')) {
            isEasyApply = true;
          } else if (b.getAttribute('target') === '_blank' || (b as HTMLAnchorElement).href?.includes('/safety/go/')) {
            isExternalApply = true;
            if (!externalLink) externalLink = decodeExternalHref((b as HTMLAnchorElement).href);
          }
          break;
        }
      }
    }

    const hasApplyButton = (isEasyApply || isExternalApply || hasGeneralApply) && !isClosedBanner;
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

async function extractData(browser: ResilientBrowser, jobId: string) {
  const page = await browser.newPage();
  await page.evaluateOnNewDocument(() => {
    if (typeof (window as any).__name === "undefined") {
      (window as any).__name = (target: any) => target;
    }
  });
  const applicationLink = `${LINKEDIN_URL_JOB}${jobId}`;
  try {
    try {
      await page.goto(applicationLink, { waitUntil: "domcontentloaded", timeout: 45000 });
    } catch (error) {
      console.log(`[LinkedIn] Navigation timeout for job ${jobId}. Skipping.`);
      return null;
    }

    // Wait for apply controls, applied badge, or closed banner to finish hydrating under concurrent runs
    await page.waitForFunction((excluded) => {
      const textAll = (document.body.innerText || '').toLowerCase();
      if (
        textAll.includes('no longer accepting applications') ||
        textAll.includes('this job is closed') ||
        textAll.includes('applications are no longer being accepted') ||
        textAll.includes('this job has expired')
      ) {
        return true;
      }

      const applyEl = document.querySelector(
        '[aria-label="Easy Apply to this job"], [aria-label="LinkedIn Apply to this job"], [aria-label*="Easy Apply" i], a[aria-label="Apply on company website"], a[aria-label*="Apply on company" i], button.jobs-apply-button, a.jobs-apply-button, a[href*="/jobs/view/"][href*="/apply/"], [data-test-job-expired-banner], .jobs-details__top-card--closed'
      );
      if (applyEl && !applyEl.closest(excluded)) return true;

      return Array.from(document.querySelectorAll('span, button, p, div')).some(node => {
        if (node.children.length > 0 || node.closest(excluded)) return false;
        const t = (node.textContent || '').replace(/\s+/g, ' ').trim().toLowerCase();
        return t === 'applied' || t === 'application submitted' || t === 'applied on';
      });
    }, { timeout: 8000 }, EXCLUDED_LINK_CONTAINERS).catch(() => {});

    await delay(WAIT_TIME);

    // 1. Check apply status immediately before running heavier extractions
    const status = await checkLinkedInApplyStatus(page);

    if (status.isAlreadyApplied) {
      console.log(`[LinkedIn] Job ${jobId} is already applied. Skipping.`);
      return null;
    }

    // For any job without an apply button (no Easy Apply, no Apply on site), consider it expired, ignore, close tab and move on
    if (status.isExpired || !status.hasApplyButton) {
      console.log(`[LinkedIn] Job ${jobId} has no apply button / is expired or closed. Ignoring and moving on.`);
      return null;
    }

    // 2. Only if the job is active and has a valid apply option, extract details
    const companyName = (await extractCompanyName(page))?.trim();
    const description = (await extractDescription(page))?.trim();
    const role = (await extractRole(page, companyName))?.trim() || '';

    if (!companyName || !description) {
      console.log(`[LinkedIn] Missing required data for job ${jobId}. companyName=${!!companyName}, description=${!!description}, role=${!!role}`);
      return null;
    }

    if (isBlacklistedCompany(companyName)) {
      console.log(`[LinkedIn] Company ${companyName} is blacklisted for job ${jobId}. Skipping.`);
      return null;
    }

    const websiteApplyLink = status.isEasyApply
      ? null
      : status.externalLink || (await extractLink(page, jobId))?.trim() || null;

    const dupCheck = await checkJobDuplicate({
      jobId,
      portalApplyLink: applicationLink,
      websiteApplyLink,
      extraLinks: [page.url()],
    });
    if (dupCheck.exists) {
      console.log(`[LinkedIn] Skipping job ${jobId}: already in DB (${dupCheck.matchedBy}: ${dupCheck.matchedValue}, applied=${dupCheck.isApplied}).`);
      return null;
    }

    const link = websiteApplyLink || applicationLink;

    let autoApplySuccess = false;
    if (status.isEasyApply) {
      try {
        autoApplySuccess = await handleEasyApply(page, jobId);
      } catch (error) {
        console.error(`[LinkedIn] Auto apply encountered an error for job ${jobId}:`, error);
        autoApplySuccess = false;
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
    return { id: dbId, autoApplied: autoApplySuccess };

  } finally {
    await closeChildTabs(browser, page);
    await safeClosePage(page);
  }
}

export async function getJobData(browser: ResilientBrowser, jobIds: string[]) {
  const executing = new Set<Promise<void>>();

  for (const jobId of jobIds) {
    const processJob = async () => {
      try {
        const cleanJobId = jobId ? jobId.trim().toLowerCase() : "";
        if (!cleanJobId) return;
        const preDup = await checkJobDuplicate({
          jobId: cleanJobId,
          portalApplyLink: `${LINKEDIN_URL_JOB}${cleanJobId}`,
        });
        if (preDup.exists) return;

        const result = await extractData(browser, cleanJobId);
        if (result && result.id) {
          if (result.autoApplied) incrementJobsAutoApplied();
          else await addToProcessStream({ id: result.id });
          incrementJobsScraped();
        }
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
}
