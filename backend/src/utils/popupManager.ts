import { type Browser, type Page, type Target } from "puppeteer-core";
import { ResilientBrowser } from "./resilientBrowser.ts";
import { setTimeout as delay } from "node:timers/promises";

/**
 * Known job portal domains that must NEVER be closed as external popups.
 */
const PROTECTED_PORTAL_DOMAINS = [
  "linkedin.com",
  "naukri.com",
  "wellfound.com",
  "instahyre.com",
  "cutshort.io"
];

function isProtectedPortalPage(url: string | null | undefined): boolean {
  if (!url || url === "about:blank") return false;
  try {
    const host = new URL(url).hostname.toLowerCase();
    return PROTECTED_PORTAL_DOMAINS.some(domain => host === domain || host.endsWith("." + domain));
  } catch {
    return false;
  }
}

function isExternalRedirectGateway(url: string | null | undefined): boolean {
  if (!url || url === "about:blank") return false;
  try {
    const parsed = new URL(url);
    const host = parsed.hostname.toLowerCase();
    const path = parsed.pathname.toLowerCase();
    if ((host === "linkedin.com" || host.endsWith(".linkedin.com")) && path.includes("/safety/go")) {
      return true;
    }
    if ((host === "naukri.com" || host.endsWith(".naukri.com")) && path.includes("/gateway")) {
      return true;
    }
    return false;
  } catch {
    return false;
  }
}

/**
 * Returns the underlying raw Puppeteer Browser instance.
 */
export async function getRawBrowser(browser: Browser | ResilientBrowser): Promise<Browser> {
  if (browser instanceof ResilientBrowser) {
    return await browser.getBrowser();
  }
  return browser;
}

/**
 * Safely closes a Puppeteer Page without throwing unhandled exceptions if
 * the target is already closed, detached, or unavailable.
 */
export async function safeClosePage(page: Page | null | undefined): Promise<void> {
  if (!page) return;
  try {
    if (!page.isClosed()) {
      await page.close();
    }
  } catch (err: any) {
    if (
      !err?.message?.includes("detached") &&
      !err?.message?.includes("Target closed") &&
      !err?.message?.includes("No target with given id found") &&
      !err?.message?.includes("Session closed")
    ) {
      console.warn("[PopupManager] safeClosePage error:", err.message);
    }
  }
}

/**
 * Executes a click on an "apply on site" button, catches the newly opened
 * external company site window/tab, captures its URL, and closes ONLY that
 * specific external window/tab. Never touches the main portal page or any
 * other open browser windows.
 */
export async function trackAndClosePopups(
  browser: Browser | ResilientBrowser,
  mainPage: Page,
  action: () => Promise<void>,
  options?: { timeoutMs?: number; settleDelayMs?: number }
): Promise<{ openedNewTab: boolean; finalUrl: string | null; urls: string[] }> {
  const settleDelayMs = options?.settleDelayMs ?? 2000;
  const rawBrowser = await getRawBrowser(browser);

  // 1. Snapshot existing pages and main target before the action so we never touch unrelated tabs
  let beforePages: Set<Page> = new Set();
  try {
    const pages = await rawBrowser.pages();
    beforePages = new Set(pages);
  } catch {}

  let mainTarget: Target | null = null;
  try {
    mainTarget = mainPage.target();
  } catch {}

  // 2. Register targetcreated listener to detect tabs opened during this action
  const newlyCreatedTargets: Target[] = [];
  const targetListener = (target: Target) => {
    if (target.type() === "page") {
      try {
        const opener = target.opener();
        if (opener && mainTarget && opener !== mainTarget) {
          return;
        }
      } catch {}
      newlyCreatedTargets.push(target);
    }
  };

  rawBrowser.on("targetcreated", targetListener);

  try {
    // 3. Perform the apply on site click action
    await action();

    // 4. Wait briefly for the external company site window/tab to open and settle URL
    await delay(settleDelayMs);
  } catch (actionErr) {
    console.warn("[PopupManager] Action error during popup tracking:", actionErr);
  } finally {
    rawBrowser.off("targetcreated", targetListener);
  }

  // 5. Identify newly opened candidate pages (ignoring tabs explicitly opened by other pages)
  const popupPages: Page[] = [];
  const openerByPage = new Map<Page, Target | undefined>();
  try {
    for (const target of newlyCreatedTargets) {
      try {
        const p = await target.page();
        if (p && p !== mainPage && !beforePages.has(p) && !p.isClosed()) {
          popupPages.push(p);
          openerByPage.set(p, target.opener());
        }
      } catch {}
    }

    const afterPages = await rawBrowser.pages();
    for (const p of afterPages) {
      if (!beforePages.has(p) && p !== mainPage && !popupPages.includes(p) && !p.isClosed()) {
        try {
          const t = p.target();
          const opener = t.opener();
          if (opener && mainTarget && opener !== mainTarget) {
            continue;
          }
          openerByPage.set(p, opener);
        } catch {}
        popupPages.push(p);
      }
    }
  } catch (gatherErr) {
    console.warn("[PopupManager] Error identifying popup pages:", gatherErr);
  }

  const urls: string[] = [];
  let finalUrl: string | null = null;
  let externalPopupCount = 0;

  // 6. Close ONLY genuine external company site tabs (never concurrent worker portal tabs)
  for (const popup of popupPages) {
    try {
      const opener = openerByPage.get(popup);
      const isDirectChildOfMain = Boolean(mainTarget && opener === mainTarget);

      let u = popup.url();
      if (!u || u === "about:blank" || isExternalRedirectGateway(u)) {
        await delay(1000);
        u = popup.url();
      }

      if (isProtectedPortalPage(u) && !isExternalRedirectGateway(u)) {
        console.log(`[PopupManager] Preserving portal page: ${u}`);
        continue;
      }

      if ((!u || u === "about:blank") && !isDirectChildOfMain) {
        // Likely an unrelated concurrent worker's newly created page before goto() commits
        continue;
      }

      if (isExternalRedirectGateway(u)) {
        try {
          const parsed = new URL(u);
          const targetParam = parsed.searchParams.get("url") || parsed.searchParams.get("target") || parsed.searchParams.get("redirect");
          if (targetParam) {
            u = decodeURIComponent(targetParam);
          }
        } catch {}
      }

      if (u && u !== "about:blank") {
        urls.push(u);
        if (!finalUrl) finalUrl = u;
      }

      externalPopupCount++;
      console.log(`[PopupManager] Closing external company site window opened by apply on site: ${u || 'external popup'}`);
      await safeClosePage(popup);
    } catch {}
  }

  return {
    openedNewTab: externalPopupCount > 0,
    finalUrl,
    urls
  };
}
