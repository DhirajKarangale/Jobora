import { type Page } from "puppeteer-core";
import { setTimeout as delay } from "node:timers/promises";
import { type ResilientBrowser } from "./resilientBrowser.ts";
import { closeChildTabs, safeClosePage } from "./popupManager.ts";
import { unwrapJobLink } from "./constants.ts";

const WEBSITE_CHECK_TIMEOUT_MS = 20000;
const WEBSITE_CONTENT_WAIT_MS = 5000;
const WEBSITE_POLL_INTERVAL_MS = 500;
const FETCH_CHECK_TIMEOUT_MS = 10000;
const MAX_FETCH_BODY_CHARS = 200_000;
const MIN_PAGE_TEXT_LENGTH = 50;

const CHALLENGE_TITLE_REGEX =
  /just a moment|attention required|checking your browser|security check|access denied|ddos-guard|are you a robot|verify you are human|captcha/i;

const CHALLENGE_TEXT_REGEX =
  /verify you are human|checking your browser before accessing|cf-browser-verification|enable javascript and cookies to continue|are you a robot|please complete the security check|ddos-guard|attention required\s*\|\s*cloudflare|perimeterx|datadome|incapsula incident/i;

const DEAD_TITLE_REGEX =
  /\b404\b|page not found|job not found|position not found|posting not found|error 404|410 gone|page unavailable|site not found|domain not found|not found\s*[|\-–—]|this domain is for sale/i;

const DEAD_HEADING_REGEX =
  /\b404\b|page not found|job not found|position not found|posting not found|no longer available|no longer accepting applications|job has (?:been )?(?:closed|expired|removed)|position (?:has been )?(?:closed|filled|removed)|posting has (?:expired|been removed)|applications? (?:are |have )?closed|this page (?:isn'?t|is not) available|this page (?:doesn'?t|does not) exist|we couldn'?t find (?:this|the) (?:page|job)|site can'?t be reached|domain is for sale|sorry,? this job/i;

const DEAD_BODY_STRONG_REGEX =
  /no longer accepting applications|this job (?:is no longer available|has expired|has been closed|has been removed|is no longer active)|this position (?:is no longer available|has been filled|has been closed|has expired|has been removed)|this role (?:is no longer available|has been filled|has been closed|has expired)|this job posting (?:is no longer available|has expired|has been removed|has been closed|is no longer active)|this requisition (?:is closed|is no longer open)|the job you are looking for (?:is no longer available|does not exist|doesn'?t exist|has expired|has been removed|cannot be found)|this page (?:isn'?t|is not) available|this page (?:doesn'?t|does not) exist|we couldn'?t find the page you(?:'re| are) looking for|this domain is for sale|buy this domain|parked domain/i;

const DEAD_BODY_SHORT_REGEX =
  /\b404\b|page not found|job not found|position not found|posting not found|sorry,? we couldn'?t find|doesn'?t exist|could not be found|cannot be found|not accepting applications|position filled|job closed|applications? closed|error 404|410 gone|nothing here/i;

const LOADING_ONLY_REGEX =
  /^(?:loading|please wait|redirecting|one moment)[\s.…!]*$/i;

const FATAL_NAV_ERROR_CODES = [
  "ERR_NAME_NOT_RESOLVED",
  "ERR_CONNECTION_REFUSED",
  "ERR_ADDRESS_UNREACHABLE",
  "ERR_EMPTY_RESPONSE",
  "ERR_TOO_MANY_REDIRECTS",
  "ERR_INVALID_URL",
  "ERR_CERT_",
  "ERR_SSL_",
  "ERR_BAD_SSL_CLIENT_AUTH_CERT",
  "ERR_HTTP_RESPONSE_CODE_FAILURE",
  "ERR_CONNECTION_CLOSED",
];

const FATAL_FETCH_ERROR_CODES = [
  "ENOTFOUND",
  "ECONNREFUSED",
  "ERR_TLS",
  "CERT_",
  "UNABLE_TO_VERIFY_LEAF_SIGNATURE",
  "DEPTH_ZERO_SELF_SIGNED_CERT",
];

export interface WebsitePageSnapshot {
  title: string;
  text: string;
  headingText: string;
  httpStatus: number | null;
  isStaticHtml?: boolean;
  hasSpaShell?: boolean;
}

export interface WebsiteLinkCheckResult {
  valid: boolean;
  checked: boolean;
  skipped?: boolean;
  status?: number | null;
  finalUrl?: string | null;
  reason: string;
}

function normalizeText(value: string): string {
  return value.replace(/\s+/g, " ").trim();
}

function isChallengeSnapshot(title: string, text: string, httpStatus: number | null): boolean {
  if (httpStatus === 401 || httpStatus === 403 || httpStatus === 429) {
    return true;
  }
  if (CHALLENGE_TITLE_REGEX.test(title)) {
    return true;
  }
  if (text.length < 2500 && CHALLENGE_TEXT_REGEX.test(text)) {
    return true;
  }
  if (
    text.length < 1500 &&
    /\b(?:cloudflare|captcha|access denied|bot verification)\b/i.test(text)
  ) {
    return true;
  }
  return false;
}

export function inspectWebsiteContent(snapshot: WebsitePageSnapshot): {
  valid: boolean;
  skipped?: boolean;
  reason: string;
} {
  const title = normalizeText(snapshot.title || "");
  const text = normalizeText(snapshot.text || "");
  const headingText = normalizeText(snapshot.headingText || "");
  const httpStatus = snapshot.httpStatus;

  // Never attempt to bypass anti-bot/auth challenges; treat as unverifiable rather than dead.
  if (isChallengeSnapshot(title, text, httpStatus)) {
    return {
      valid: true,
      skipped: true,
      reason: httpStatus
        ? `access_restricted_or_challenge_http_${httpStatus}`
        : "access_restricted_or_challenge",
    };
  }

  if (
    httpStatus !== null &&
    (httpStatus === 400 ||
      httpStatus === 404 ||
      httpStatus === 410 ||
      httpStatus === 451 ||
      httpStatus >= 500)
  ) {
    return { valid: false, reason: `http_status_${httpStatus}` };
  }

  if (DEAD_TITLE_REGEX.test(title)) {
    return { valid: false, reason: "dead_or_not_found_title" };
  }

  if (headingText && DEAD_HEADING_REGEX.test(headingText)) {
    return { valid: false, reason: "dead_or_closed_heading" };
  }

  if (text && DEAD_BODY_STRONG_REGEX.test(text)) {
    return { valid: false, reason: "dead_or_closed_page_text" };
  }

  if (text && text.length < 1200 && DEAD_BODY_SHORT_REGEX.test(text)) {
    return { valid: false, reason: "dead_or_not_found_short_page" };
  }

  if (text.length < MIN_PAGE_TEXT_LENGTH || LOADING_ONLY_REGEX.test(text)) {
    if (snapshot.isStaticHtml && snapshot.hasSpaShell) {
      return { valid: true, skipped: true, reason: "spa_shell_unrendered_in_fetch" };
    }
    return {
      valid: false,
      reason: LOADING_ONLY_REGEX.test(text)
        ? "loading_placeholder_only"
        : `insufficient_page_content_${text.length}_chars`,
    };
  }

  return { valid: true, reason: "ok" };
}

function isErrorOrBlankUrl(url: string): boolean {
  const lower = url.trim().toLowerCase();
  return (
    !lower ||
    lower === "about:blank" ||
    lower.startsWith("chrome-error://") ||
    lower.startsWith("edge://")
  );
}

function stripHtmlToText(html: string): { title: string; headingText: string; text: string; hasSpaShell: boolean } {
  const titleMatch = html.match(/<title[^>]*>([\s\S]*?)<\/title>/i);
  const decodeBasic = (s: string) =>
    s
      .replace(/&nbsp;/gi, " ")
      .replace(/&amp;/gi, "&")
      .replace(/&lt;/gi, "<")
      .replace(/&gt;/gi, ">")
      .replace(/&quot;/gi, '"')
      .replace(/&#39;|&apos;/gi, "'");

  const title = titleMatch ? normalizeText(decodeBasic(titleMatch[1].replace(/<[^>]+>/g, " "))) : "";

  const headingMatches = Array.from(html.matchAll(/<h[12][^>]*>([\s\S]*?)<\/h[12]>/gi));
  const headingText = normalizeText(
    decodeBasic(headingMatches.map((m) => m[1].replace(/<[^>]+>/g, " ")).join(" "))
  );

  const withoutNoise = html
    .replace(/<script[\s\S]*?<\/script>/gi, " ")
    .replace(/<style[\s\S]*?<\/style>/gi, " ")
    .replace(/<noscript[\s\S]*?<\/noscript>/gi, " ")
    .replace(/<!--[\s\S]*?-->/g, " ");

  const text = normalizeText(decodeBasic(withoutNoise.replace(/<[^>]+>/g, " ")));
  const hasSpaShell =
    /<script\b/i.test(html) &&
    /id=["'](?:root|app|__next|nuxt|svelte)["']|__NEXT_DATA__|data-reactroot|window\.__NUXT__|ng-app/i.test(
      html
    );

  return { title, headingText, text, hasSpaShell };
}

async function readPageSnapshot(page: Page): Promise<{ title: string; headingText: string; text: string }> {
  return await page.evaluate(() => {
    const title = (document.title || "").trim();
    const headingEls = Array.from(document.querySelectorAll('h1, h2, [role="heading"]')).slice(0, 12);
    const headingText = headingEls
      .map((el) => ((el as HTMLElement).innerText || el.textContent || "").trim())
      .filter(Boolean)
      .join(" ");
    const text = (document.body?.innerText || document.body?.textContent || "").trim();
    return { title, headingText, text };
  });
}

async function validateWithBrowser(url: string, browser: ResilientBrowser): Promise<WebsiteLinkCheckResult> {
  let page: Page | null = null;
  try {
    page = await browser.newPage();
    page.on("dialog", (dialog) => {
      dialog.dismiss().catch(() => {});
    });

    let response;
    try {
      response = await page.goto(url, {
        waitUntil: "domcontentloaded",
        timeout: WEBSITE_CHECK_TIMEOUT_MS,
      });
    } catch (navErr: any) {
      const msg = String(navErr?.message || navErr || "");
      const matchedFatal = FATAL_NAV_ERROR_CODES.find((code) => msg.includes(code));
      if (matchedFatal) {
        return {
          valid: false,
          checked: true,
          finalUrl: null,
          reason: `navigation_error_${matchedFatal}`,
        };
      }
      console.warn(`[WebsiteCheck] Transient navigation issue for ${url}: ${msg}`);
      return {
        valid: true,
        checked: false,
        skipped: true,
        reason: `navigation_inconclusive`,
      };
    }

    const finalUrl = (() => {
      try {
        return page.url() || url;
      } catch {
        return url;
      }
    })();

    if (isErrorOrBlankUrl(finalUrl)) {
      return {
        valid: false,
        checked: true,
        status: response?.status() ?? null,
        finalUrl,
        reason: "error_or_blank_page",
      };
    }

    const httpStatus = response?.status() ?? null;
    const deadline = Date.now() + WEBSITE_CONTENT_WAIT_MS;
    let snapshot = { title: "", headingText: "", text: "" };

    while (true) {
      try {
        snapshot = await readPageSnapshot(page);
      } catch (evalErr: any) {
        const msg = String(evalErr?.message || "");
        if (
          Date.now() < deadline &&
          (msg.includes("Execution context was destroyed") || msg.includes("Cannot find context"))
        ) {
          await delay(WEBSITE_POLL_INTERVAL_MS);
          continue;
        }
        if (Date.now() >= deadline) break;
      }

      const normText = normalizeText(snapshot.text);
      const interim = inspectWebsiteContent({ ...snapshot, httpStatus });
      if (
        interim.skipped ||
        interim.reason.startsWith("http_status_") ||
        normText.length >= MIN_PAGE_TEXT_LENGTH ||
        (normText.length > 0 && !interim.valid && !LOADING_ONLY_REGEX.test(normText))
      ) {
        break;
      }

      if (Date.now() >= deadline) break;
      await delay(WEBSITE_POLL_INTERVAL_MS);
    }

    const settledUrl = (() => {
      try {
        return page.url() || finalUrl;
      } catch {
        return finalUrl;
      }
    })();

    if (isErrorOrBlankUrl(settledUrl)) {
      return {
        valid: false,
        checked: true,
        status: httpStatus,
        finalUrl: settledUrl,
        reason: "error_or_blank_page",
      };
    }

    const inspection = inspectWebsiteContent({ ...snapshot, httpStatus });
    if (inspection.skipped) {
      console.warn(`[WebsiteCheck] Skipping strict content check for ${settledUrl} (${inspection.reason}).`);
    }

    return {
      valid: inspection.valid,
      checked: true,
      skipped: inspection.skipped,
      status: httpStatus,
      finalUrl: settledUrl,
      reason: inspection.reason,
    };
  } catch (err: any) {
    console.warn(`[WebsiteCheck] Unexpected browser check failure for ${url}:`, err?.message || err);
    return {
      valid: true,
      checked: false,
      skipped: true,
      reason: "browser_check_unavailable",
    };
  } finally {
    await closeChildTabs(browser, page);
    await safeClosePage(page);
  }
}

async function validateWithFetch(url: string): Promise<WebsiteLinkCheckResult> {
  try {
    const response = await fetch(url, {
      method: "GET",
      redirect: "follow",
      signal: AbortSignal.timeout(FETCH_CHECK_TIMEOUT_MS),
      headers: {
        "User-Agent":
          "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
        Accept: "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
      },
    });

    const httpStatus = response.status;
    const finalUrl = response.url || url;
    const contentType = (response.headers.get("content-type") || "").toLowerCase();

    if (httpStatus >= 200 && httpStatus < 300 && contentType && !contentType.includes("text/") && !contentType.includes("html") && !contentType.includes("xml")) {
      return {
        valid: true,
        checked: true,
        status: httpStatus,
        finalUrl,
        reason: "ok_non_html_resource",
      };
    }

    const rawBody = (await response.text()).slice(0, MAX_FETCH_BODY_CHARS);
    const parsed = stripHtmlToText(rawBody);
    const inspection = inspectWebsiteContent({
      title: parsed.title,
      headingText: parsed.headingText,
      text: parsed.text,
      httpStatus,
      isStaticHtml: true,
      hasSpaShell: parsed.hasSpaShell,
    });

    if (inspection.skipped) {
      console.warn(`[WebsiteCheck] Skipping strict fetch check for ${finalUrl} (${inspection.reason}).`);
    }

    return {
      valid: inspection.valid,
      checked: true,
      skipped: inspection.skipped,
      status: httpStatus,
      finalUrl,
      reason: inspection.reason,
    };
  } catch (err: any) {
    const code = String(err?.cause?.code || err?.code || "");
    const msg = String(err?.message || "");
    const fatal = FATAL_FETCH_ERROR_CODES.find(
      (token) => code.includes(token) || msg.includes(token)
    );
    if (fatal) {
      return {
        valid: false,
        checked: true,
        finalUrl: null,
        reason: `fetch_error_${fatal}`,
      };
    }
    console.warn(`[WebsiteCheck] Transient fetch issue for ${url}: ${msg}`);
    return {
      valid: true,
      checked: false,
      skipped: true,
      reason: "fetch_inconclusive",
    };
  }
}

export async function validateWebsiteApplyPage(
  rawUrl: string,
  browser?: ResilientBrowser
): Promise<WebsiteLinkCheckResult> {
  const unwrapped = unwrapJobLink(rawUrl);
  if (!unwrapped) {
    return { valid: false, checked: false, reason: "invalid_url" };
  }

  if (browser) {
    return await validateWithBrowser(unwrapped, browser);
  }

  return await validateWithFetch(unwrapped);
}
