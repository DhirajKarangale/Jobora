import { type Browser, type CDPSession, type Page, type Target } from "puppeteer-core";
import { setTimeout as delay } from "node:timers/promises";

export interface BrowserLike {
  getBrowser(): Promise<Browser>;
}

import { getJobPortalHosts } from "./constants.ts";

/**
 * Known job portal domains that must NEVER be closed as unrelated concurrent worker tabs.
 */
function getProtectedPortalDomains(): string[] {
  return getJobPortalHosts();
}

/**
 * Targets explicitly created by ResilientBrowser.newPage() for portal workers.
 */
const managedWorkerTargets = new WeakSet<Target>();
let pendingManagedPageCreations = 0;

export function beginManagedPageCreation(): void {
  pendingManagedPageCreations++;
}

export function endManagedPageCreation(target?: Target | null): void {
  pendingManagedPageCreations = Math.max(0, pendingManagedPageCreations - 1);
  if (target) {
    managedWorkerTargets.add(target);
  }
}

export function registerManagedTarget(target: Target | null | undefined): void {
  if (target) {
    managedWorkerTargets.add(target);
  }
}

function getTargetId(target: Target | null | undefined): string | null {
  if (!target) return null;
  return ((target as unknown as { _targetId?: string })._targetId) || null;
}

function isProtectedPortalPage(url: string | null | undefined): boolean {
  if (!url || url === "about:blank") return false;
  try {
    const host = new URL(url).hostname.toLowerCase();
    return getProtectedPortalDomains().some(domain => host === domain || host.endsWith("." + domain));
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
    if ((host === "linkedin.com" || host.endsWith(".linkedin.com")) && (path.includes("/safety/go") || path.includes("/redir/"))) {
      return true;
    }
    if ((host === "naukri.com" || host.endsWith(".naukri.com")) && (path.includes("/gateway") || path.includes("/redirect"))) {
      return true;
    }
    if (
      isProtectedPortalPage(url) &&
      (parsed.searchParams.has("url") || parsed.searchParams.has("target") || parsed.searchParams.has("redirect"))
    ) {
      return true;
    }
    return false;
  } catch {
    return false;
  }
}

function extractGatewayTargetUrl(url: string): string | null {
  try {
    const parsed = new URL(url);
    const targetParam =
      parsed.searchParams.get("url") ||
      parsed.searchParams.get("target") ||
      parsed.searchParams.get("redirect") ||
      parsed.searchParams.get("redirect_url") ||
      parsed.searchParams.get("dest");
    if (targetParam) {
      const trimmed = targetParam.trim();
      if (/^https?:\/\//i.test(trimmed)) {
        return trimmed;
      }
      try {
        const decoded = decodeURIComponent(trimmed).trim();
        if (/^https?:\/\//i.test(decoded)) {
          return decoded;
        }
      } catch {}
    }
  } catch {}
  return null;
}

/**
 * Returns the underlying raw Puppeteer Browser instance.
 */
export async function getRawBrowser(browser: Browser | BrowserLike): Promise<Browser> {
  if (typeof (browser as BrowserLike).getBrowser === "function") {
    return await (browser as BrowserLike).getBrowser();
  }
  return browser as Browser;
}

async function closeTargetViaCdp(rawBrowser: Browser, targetId: string | null, cdpSession?: CDPSession | null): Promise<boolean> {
  if (!targetId) return false;
  let ownedSession: CDPSession | null = null;
  try {
    const session = cdpSession || (ownedSession = await rawBrowser.target().createCDPSession());
    const res = await Promise.race([
      session.send("Target.closeTarget", { targetId }),
      delay(3000).then(() => ({ success: false })),
    ]);
    return Boolean((res as { success?: boolean } | undefined)?.success);
  } catch {
    return false;
  } finally {
    if (ownedSession) {
      await ownedSession.detach().catch(() => {});
    }
  }
}

function isTargetStillOpen(rawBrowser: Browser, target: Target, targetId: string | null): boolean {
  try {
    const targets = rawBrowser.targets();
    if (targetId) {
      return targets.some(t => getTargetId(t) === targetId);
    }
    return targets.includes(target);
  } catch {
    return false;
  }
}

async function forceCloseTarget(
  rawBrowser: Browser,
  target: Target,
  page: Page | null,
  cdpSession?: CDPSession | null
): Promise<boolean> {
  const targetId = getTargetId(target);

  if (page && !page.isClosed()) {
    try {
      await Promise.race([page.close({ runBeforeUnload: false }), delay(2500)]);
    } catch {}
  }

  if (!isTargetStillOpen(rawBrowser, target, targetId)) {
    return true;
  }

  // Fallback to browser-level Target.closeTarget so background/throttled/beforeunload tabs always close
  await closeTargetViaCdp(rawBrowser, targetId, cdpSession);
  await delay(150);

  if (isTargetStillOpen(rawBrowser, target, targetId)) {
    await closeTargetViaCdp(rawBrowser, targetId, cdpSession);
    await delay(150);
  }

  return !isTargetStillOpen(rawBrowser, target, targetId);
}

/**
 * Safely closes a Puppeteer Page without throwing unhandled exceptions if
 * the target is already closed, detached, or throttled in the background.
 */
export async function safeClosePage(page: Page | null | undefined): Promise<void> {
  if (!page) return;
  const target = (() => {
    try { return page.target(); } catch { return null; }
  })();
  const rawBrowser = (() => {
    try { return page.browser(); } catch { return null; }
  })();

  try {
    if (!page.isClosed()) {
      await Promise.race([page.close({ runBeforeUnload: false }), delay(3000)]);
    }
  } catch (err: any) {
    if (
      !err?.message?.includes("detached") &&
      !err?.message?.includes("Target closed") &&
      !err?.message?.includes("No target with given id found") &&
      !err?.message?.includes("Session closed") &&
      !err?.message?.includes("Connection closed")
    ) {
      console.warn("[PopupManager] safeClosePage error:", err.message);
    }
  }

  if (rawBrowser && target) {
    const targetId = getTargetId(target);
    if (isTargetStillOpen(rawBrowser, target, targetId)) {
      await closeTargetViaCdp(rawBrowser, targetId);
    }
  }
}

async function getTargetOpenerId(
  target: Target,
  cdpSession: CDPSession | null
): Promise<string | null> {
  try {
    const opener = target.opener();
    const openerId = getTargetId(opener);
    if (openerId) return openerId;
  } catch {}

  const targetId = getTargetId(target);
  if (cdpSession && targetId) {
    try {
      const info = await Promise.race([
        cdpSession.send("Target.getTargetInfo", { targetId }),
        delay(800).then(() => null),
      ]);
      const openerId = (info as { targetInfo?: { openerId?: string } } | null)?.targetInfo?.openerId;
      if (openerId) return openerId;
    } catch {}
  }

  return null;
}

async function waitForConfirmedPopupUrl(
  rawBrowser: Browser,
  target: Target,
  page: Page | null,
  isChildOfTrackedFlow: boolean,
  timeoutMs: number,
  keepPopupIf?: (url: string) => boolean
): Promise<string> {
  const targetId = getTargetId(target);
  const readUrl = (): string => {
    try {
      const pageUrl = page && !page.isClosed() ? page.url() : "";
      if (pageUrl && pageUrl !== "about:blank") return pageUrl;
    } catch {}
    try {
      return target.url() || "";
    } catch {
      return "";
    }
  };

  let lastUrl = readUrl();
  let lastChangedAt = Date.now();
  const deadline = Date.now() + timeoutMs;

  while (Date.now() < deadline) {
    if (!isTargetStillOpen(rawBrowser, target, targetId)) {
      break;
    }

    const currentUrl = readUrl();
    if (currentUrl !== lastUrl) {
      lastUrl = currentUrl;
      lastChangedAt = Date.now();
    }

    const isBlank = !currentUrl || currentUrl === "about:blank";
    const isGateway = isExternalRedirectGateway(currentUrl);
    const shouldKeepCurrent = Boolean(keepPopupIf && !isGateway && keepPopupIf(currentUrl));
    const isPortalRedirect =
      isGateway ||
      (isChildOfTrackedFlow && isProtectedPortalPage(currentUrl) && !shouldKeepCurrent);
    const requiredSettleMs = shouldKeepCurrent ? 1200 : 600;

    // Once we have reached a settled URL, wait briefly for any immediate redirect chain to complete
    if (!isBlank && !isPortalRedirect && Date.now() - lastChangedAt >= requiredSettleMs) {
      return currentUrl;
    }

    // For unrelated non-child targets already on a protected portal page, don't stall waiting for redirect
    if (!isChildOfTrackedFlow && isProtectedPortalPage(currentUrl) && !isGateway && !shouldKeepCurrent) {
      return currentUrl;
    }

    await delay(150);
  }

  return readUrl();
}

/**
 * Closes any leftover tabs whose opener matches `mainPage`'s target (useful as a
 * post-action / finally cleanup sweep if a backgrounded popup opened late).
 */
export async function closeChildTabs(
  browser: Browser | BrowserLike,
  mainPage: Page | null | undefined
): Promise<number> {
  if (!mainPage) return 0;
  let closed = 0;
  let cdp: CDPSession | null = null;
  try {
    const rawBrowser = await getRawBrowser(browser);
    let mainTarget: Target | null = null;
    try {
      mainTarget = mainPage.target();
    } catch {
      return 0;
    }
    const mainTargetId = getTargetId(mainTarget);
    cdp = await rawBrowser.target().createCDPSession().catch(() => null);

    for (const target of rawBrowser.targets()) {
      if (target.type() !== "page" || target === mainTarget || managedWorkerTargets.has(target)) {
        continue;
      }
      const openerId = await getTargetOpenerId(target, cdp);
      const isDirectChild = Boolean(
        (mainTarget && target.opener() === mainTarget) ||
        (mainTargetId && openerId === mainTargetId)
      );
      if (!isDirectChild) continue;

      const page = await target.page().catch(() => null);
      if (await forceCloseTarget(rawBrowser, target, page, cdp)) {
        closed++;
      }
    }
  } catch {} finally {
    if (cdp) {
      await cdp.detach().catch(() => {});
    }
  }
  return closed;
}

export interface TrackPopupsOptions {
  timeoutMs?: number;
  settleDelayMs?: number;
  keepPopupIf?: (url: string) => boolean;
}

export interface TrackPopupsResult {
  openedNewTab: boolean;
  finalUrl: string | null;
  urls: string[];
  keptPages: Page[];
}

/**
 * Executes a click on an "apply on site" button, waits for any newly opened
 * external company site tab/window to resolve its confirmed destination URL,
 * and closes ONLY that external tab/window (even when the browser is in the
 * background or throttled), unless `keepPopupIf` returns true for the URL.
 * Never closes unrelated concurrent portal tabs.
 */
export async function trackAndClosePopups(
  browser: Browser | BrowserLike,
  mainPage: Page,
  action: () => Promise<void>,
  options?: TrackPopupsOptions
): Promise<TrackPopupsResult> {
  const detectDelayMs = options?.settleDelayMs ?? 2500;
  const urlSettleTimeoutMs = options?.timeoutMs ?? 8000;
  const rawBrowser = await getRawBrowser(browser);

  let mainTarget: Target | null = null;
  try {
    mainTarget = mainPage.target();
  } catch {}
  const mainTargetId = getTargetId(mainTarget);

  const cdpSession = await rawBrowser.target().createCDPSession().catch(() => null);

  // 1. Snapshot existing page targets before action so we never touch existing tabs
  const beforeTargetIds = new Set<string>();
  const beforeTargets = new Set<Target>();
  try {
    for (const t of rawBrowser.targets()) {
      if (t.type() === "page") {
        beforeTargets.add(t);
        const tid = getTargetId(t);
        if (tid) beforeTargetIds.add(tid);
      }
    }
  } catch {}

  // 2. Track newly created page targets continuously until cleanup finishes
  const trackedTargets = new Set<Target>();
  const trackedTargetIds = new Set<string>();
  const confirmedPopupTargets = new Set<Target>();
  const openerByTarget = new Map<Target, Target | undefined>();
  const attachedDialogPages = new WeakSet<Page>();

  const attachDialogGuard = (p: Page | null) => {
    if (!p || attachedDialogPages.has(p)) return;
    attachedDialogPages.add(p);
    p.on("dialog", dialog => {
      dialog.dismiss().catch(() => {});
    });
  };

  const maybeTrackTarget = (target: Target) => {
    if (target.type() !== "page") return;
    if (target === mainTarget || beforeTargets.has(target) || managedWorkerTargets.has(target)) return;
    const tid = getTargetId(target);
    if (tid && beforeTargetIds.has(tid)) return;

    let isConfirmedChild = false;
    try {
      const opener = target.opener();
      const openerId = getTargetId(opener);
      if (
        opener &&
        opener !== mainTarget &&
        !trackedTargets.has(opener) &&
        (!openerId || !trackedTargetIds.has(openerId))
      ) {
        return;
      }
      isConfirmedChild = Boolean(
        (mainTarget && opener === mainTarget) ||
        (opener && trackedTargets.has(opener)) ||
        (openerId && trackedTargetIds.has(openerId))
      );
      openerByTarget.set(target, opener);
    } catch {}

    trackedTargets.add(target);
    if (tid) trackedTargetIds.add(tid);
    if (isConfirmedChild) {
      confirmedPopupTargets.add(target);
    }
    target.page().then(p => attachDialogGuard(p)).catch(() => {});
  };

  const targetListener = (target: Target) => {
    maybeTrackTarget(target);
  };

  rawBrowser.on("targetcreated", targetListener);

  const urls: string[] = [];
  const keptPages: Page[] = [];
  let finalUrl: string | null = null;
  let externalPopupCount = 0;
  const processedTargetIds = new Set<string>();
  const processedTargets = new Set<Target>();

  try {
    // 3. Perform the apply click action
    try {
      await action();
    } catch (actionErr) {
      console.warn("[PopupManager] Action error during popup tracking:", actionErr);
    }

    // 4. Wait up to detectDelayMs for an apply popup to appear (or finish early once a confirmed popup opens + brief grace period)
    const detectDeadline = Date.now() + detectDelayMs;
    let firstSeenAt: number | null = confirmedPopupTargets.size > 0 ? Date.now() : null;
    while (Date.now() < detectDeadline) {
      for (const t of rawBrowser.targets()) {
        maybeTrackTarget(t);
      }
      if (pendingManagedPageCreations === 0) {
        for (const t of trackedTargets) {
          if (!managedWorkerTargets.has(t) && !confirmedPopupTargets.has(t)) {
            const u = (() => { try { return t.url(); } catch { return ""; } })();
            if (u && u !== "about:blank" && (!isProtectedPortalPage(u) || Boolean(options?.keepPopupIf?.(u)))) {
              confirmedPopupTargets.add(t);
            }
          }
        }
      }
      if (confirmedPopupTargets.size > 0) {
        if (!firstSeenAt) firstSeenAt = Date.now();
        if (Date.now() - firstSeenAt >= 450) {
          break;
        }
      }
      await delay(150);
    }

    // 5. Sweep, confirm URL, and close tracked targets (looping once more if a popup spawned a child popup)
    for (let pass = 0; pass < 3; pass++) {
      for (const t of rawBrowser.targets()) {
        maybeTrackTarget(t);
      }

      const candidates = Array.from(trackedTargets).filter(t => {
        const tid = getTargetId(t);
        if (tid && processedTargetIds.has(tid)) return false;
        return !processedTargets.has(t);
      });

      if (candidates.length === 0) break;

      for (const target of candidates) {
        const tid = getTargetId(target);
        processedTargets.add(target);
        if (tid) processedTargetIds.add(tid);

        if (managedWorkerTargets.has(target) || beforeTargets.has(target) || (tid && beforeTargetIds.has(tid))) {
          continue;
        }
        if (!isTargetStillOpen(rawBrowser, target, tid)) {
          continue;
        }

        const cachedOpener = openerByTarget.get(target);
        const openerId = await getTargetOpenerId(target, cdpSession);
        const isChildOfTrackedFlow = Boolean(
          (mainTarget && (cachedOpener === mainTarget || target.opener() === mainTarget)) ||
          (mainTargetId && openerId === mainTargetId) ||
          (cachedOpener && trackedTargets.has(cachedOpener)) ||
          (openerId && trackedTargetIds.has(openerId))
        );

        const popupPage = await target.page().catch(() => null);
        attachDialogGuard(popupPage);

        // Give concurrent workers' browser.newPage() calls a brief window to register in managedWorkerTargets
        if (!isChildOfTrackedFlow) {
          const waitLimit = Date.now() + 800;
          do {
            await delay(150);
          } while (pendingManagedPageCreations > 0 && Date.now() < waitLimit);

          if (managedWorkerTargets.has(target)) {
            continue;
          }
        }

        let u = await waitForConfirmedPopupUrl(
          rawBrowser,
          target,
          popupPage,
          isChildOfTrackedFlow,
          urlSettleTimeoutMs,
          options?.keepPopupIf
        );

        const wasGateway = isExternalRedirectGateway(u);
        if (wasGateway) {
          const decoded = extractGatewayTargetUrl(u);
          if (decoded) {
            u = decoded;
          }
        }

        const shouldKeep = Boolean(options?.keepPopupIf && u && u !== "about:blank" && options.keepPopupIf(u));

        if (!isChildOfTrackedFlow && isProtectedPortalPage(u) && !wasGateway && !shouldKeep) {
          console.log(`[PopupManager] Preserving portal page: ${u}`);
          continue;
        }

        if ((!u || u === "about:blank") && !isChildOfTrackedFlow) {
          // Likely an unrelated concurrent worker's newly created page before goto() commits
          continue;
        }

        if (u && u !== "about:blank") {
          urls.push(u);
          if (!finalUrl) finalUrl = u;
        }

        if (shouldKeep && popupPage && !popupPage.isClosed()) {
          registerManagedTarget(target);
          keptPages.push(popupPage);
          console.log(`[PopupManager] Keeping portal popup page open for inspection: ${u}`);
          continue;
        }

        externalPopupCount++;
        console.log(`[PopupManager] Closing external company site window opened by apply on site: ${u || "external popup"}`);
        const closed = await forceCloseTarget(rawBrowser, target, popupPage, cdpSession);
        if (!closed) {
          console.warn(`[PopupManager] Warning: external target ${tid || u} did not report closed after retry.`);
        }
      }
    }
  } catch (err) {
    console.warn("[PopupManager] Error during popup tracking/cleanup:", err);
  } finally {
    rawBrowser.off("targetcreated", targetListener);
    if (cdpSession) {
      await cdpSession.detach().catch(() => {});
    }
  }

  return {
    openedNewTab: externalPopupCount > 0 || keptPages.length > 0,
    finalUrl,
    urls,
    keptPages
  };
}
