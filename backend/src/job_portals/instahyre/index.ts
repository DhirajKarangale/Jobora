import { type ElementHandle, type Page } from "puppeteer-core";
import { ResilientBrowser } from "../../utils/resilientBrowser.ts";
import { setTimeout as delay } from "node:timers/promises";
import {
  extractModalJobData,
  saveInstahyreAppliedJob,
  saveInstahyreExternalJob,
} from "./jobData.ts";
import {
  checkJobDuplicate,
  withJobProcessingLock,
  type ActiveJobClaim,
} from "../../utils/jobDuplicateChecker.ts";
import { handleEasyApply } from "../linkedin/auto_apply/index.ts";
import {
  claimKeptPopupPage,
  isLinkedInUrl,
  resolveLinkedInApplyFlow,
  type LinkedInApplyFlowResult,
} from "../linkedin/jobData.ts";
import {
  INSTAHYRE_APPLY_LIMIT,
  INSTAHYRE_URL_JOB_SEARCH,
  WAIT_TIME,
  type DataJob,
} from "../../utils/constants.ts";
import { getProcessState, incrementJobsAutoApplied, incrementJobsScraped } from "../../utils/automationState.ts";
import {
  trackAndClosePopups,
  safeClosePage,
  closeChildTabs,
  type TrackPopupsResult,
} from "../../utils/popupManager.ts";

async function isAnyModalOpen(page: Page): Promise<boolean> {
  try {
    return await page.evaluate(() => {
      const modals = Array.from(
        document.querySelectorAll(
          ".modal, .modal-dialog, .application-modal-wrap, #application-modal, div[role='dialog']"
        )
      );
      return modals.some((m) => {
        const el = m as HTMLElement;
        const style = window.getComputedStyle(el);
        return (
          style.display !== "none" &&
          style.visibility !== "hidden" &&
          (el.offsetWidth > 0 || el.offsetHeight > 0)
        );
      });
    });
  } catch (e) {
    return false;
  }
}

async function forceCloseModals(page: Page): Promise<void> {
  try {
    await page.evaluate(() => {
      // 1. Remove backdrop elements
      const backdrops = document.querySelectorAll(".modal-backdrop");
      backdrops.forEach((b) => b.remove());

      // 2. Hide modals and remove 'in' / 'show' classes
      const modals = document.querySelectorAll(".modal, .application-modal-wrap, #application-modal");
      modals.forEach((m) => {
        const el = m as HTMLElement;
        el.classList.remove("in", "show");
        el.style.display = "none";
        el.setAttribute("aria-hidden", "true");
      });

      // 3. Remove modal-open class on body
      document.body.classList.remove("modal-open");
      document.body.style.removeProperty("padding-right");
      document.body.style.removeProperty("overflow");
    });
  } catch (e) {}
}

async function hasAlreadyNotInterestedBanner(page: Page): Promise<boolean> {
  try {
    return await page.evaluate(() => {
      const text = (document.body.innerText || document.body.textContent || "").toLowerCase();
      return (
        text.includes("already marked this job as not interested") ||
        text.includes("marked this job as not interested")
      );
    });
  } catch (e) {
    return false;
  }
}

async function isModalShowingApplied(page: Page): Promise<boolean> {
  try {
    return await page.evaluate(() => {
      const phrases = [
        "already applied",
        "you have applied",
        "you have already applied",
        "already marked this job as not interested",
        "marked this job as not interested",
        "application submitted",
        "applied successfully",
        "application received",
        "application sent",
        "already applied to this job"
      ];

      // 1. Check all visible modal containers
      const modals = Array.from(
        document.querySelectorAll(
          ".modal, .modal-dialog, .modal-content, [role='dialog'], .application-modal-wrap, #application-modal"
        )
      ).filter((m) => (m as HTMLElement).offsetWidth > 0 || (m as HTMLElement).offsetHeight > 0);

      for (const modal of modals) {
        const modalText = (modal.textContent || "").replace(/\s+/g, " ").trim().toLowerCase();
        if (phrases.some((p) => modalText.includes(p))) {
          return true;
        }

        const buttons = Array.from(modal.querySelectorAll("button, a, span"));
        for (const btn of buttons) {
          const txt = (btn.textContent || "").trim().toLowerCase();
          if (txt === "applied" || phrases.some((p) => txt.includes(p))) {
            return true;
          }
        }
      }

      // 2. Check primary apply button specifically
      const applyBtn = document.querySelector(".apply button, button.btn-primary.apply, .modal-footer button, #apply-btn");
      if (applyBtn) {
        const btnText = (applyBtn.textContent || "").trim().toLowerCase();
        if (btnText === "applied" || phrases.some((p) => btnText.includes(p))) {
          return true;
        }
      }

      // 3. Check body text
      const bodyText = (document.body.innerText || document.body.textContent || "").toLowerCase();
      if (
        bodyText.includes("already applied to this job") ||
        bodyText.includes("you have already applied") ||
        bodyText.includes("already marked this job as not interested")
      ) {
        return true;
      }

      return false;
    });
  } catch (e) {
    return false;
  }
}

async function handleInterferingModals(page: Page): Promise<boolean> {
  try {
    return await page.evaluate(() => {
      const modalWraps = Array.from(
        document.querySelectorAll(
          ".application-modal-wrap, .modal, .modal-dialog, [role='dialog'], .alert, .notification"
        )
      );

      for (const wrap of modalWraps) {
        const htmlWrap = wrap as HTMLElement;
        if (htmlWrap.offsetWidth <= 0 && htmlWrap.offsetHeight <= 0) continue;

        const text = (htmlWrap.textContent || "").toLowerCase();
        const isNonApplyModal =
          text.includes("follow us") ||
          text.includes("premium") ||
          text.includes("move your application to the top") ||
          text.includes("feedback") ||
          text.includes("survey") ||
          text.includes("rate your experience") ||
          text.includes("get noticed") ||
          text.includes("congratulations");

        if (isNonApplyModal) {
          // Look for close icon
          const closeBtn = htmlWrap.querySelector(
            ".close, button.close, span.close, a.close, .application-modal-close, .fa-close, [data-dismiss='modal']"
          ) as HTMLElement;
          if (closeBtn && (closeBtn.offsetWidth > 0 || closeBtn.offsetHeight > 0)) {
            closeBtn.click();
            return true;
          }

          // Look for action buttons: close, skip, continue, done, got it, no thanks, dismiss
          const buttons = Array.from(htmlWrap.querySelectorAll("button, a"));
          const dismissBtn = buttons.find((b) => {
            const t = (b.textContent || "").trim().toLowerCase();
            return (
              t === "skip" ||
              t === "close" ||
              t === "continue" ||
              t === "done" ||
              t === "got it" ||
              t === "no thanks" ||
              t === "dismiss"
            );
          }) as HTMLElement;
          if (dismissBtn) {
            dismissBtn.click();
            return true;
          }
        }
      }
      return false;
    });
  } catch (e) {
    return false;
  }
}

async function handleNoticePeriodAndQuestions(page: Page): Promise<void> {
  try {
    const { loadProfileBundle } = await import("../../profile/loader.ts");
    const { evaluateAvailabilityCheck, evaluateComfortCheck, evaluateSkillCheck, getResolvedAutoApplyRules } = await import("../../profile/resolver.ts");
    const bundle = loadProfileBundle();
    const rules = getResolvedAutoApplyRules(bundle).filter((r) => r.verificationPolicy !== "manual_review");
    const evaluated = rules.map((r) => ({ ...r }));
    // Never blindly select option[1], radios[0], or tick required checkboxes without a matching verified profile rule!
    await page.evaluate((cfgs) => {
      const findBest = (qText: string, optionTexts: string[]): number => {
        const ql = qText.toLowerCase().trim();
        if (!ql) return -1;
        const matched = cfgs.find((c: any) => {
          try { return new RegExp(c.pattern, "i").test(ql); } catch { return false; }
        });
        if (!matched || matched.verificationPolicy.startsWith("computed_")) return -1;
        const targets = [
          ...(matched.preferredOptions || []),
          matched.textValue,
          matched.numericValue,
          matched.dropdownValue,
        ].filter((x: unknown): x is string => Boolean(x && String(x).trim())).map((x: string) => x.trim().toLowerCase());
        for (const tgt of targets) {
          const exact = optionTexts.findIndex((t) => t.trim().toLowerCase() === tgt);
          if (exact !== -1) return exact;
          const esc = tgt.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
          const bRe = new RegExp(`(?:^|[\\s(,/+_-])${esc}(?=$|[\\s),/+_-])`, "i");
          const bound = optionTexts.findIndex((t) => bRe.test(t.trim().toLowerCase()));
          if (bound !== -1) return bound;
        }
        return -1;
      };
      const selects = Array.from(document.querySelectorAll("select"));
      for (const sel of selects) {
        if (sel.selectedIndex > 0) continue;
        const lbl = (sel.closest("label")?.textContent || sel.getAttribute("aria-label") || sel.name || "").trim();
        const opts = Array.from(sel.options).map((o) => o.text);
        const idx = findBest(lbl, opts);
        if (idx > 0) {
          sel.selectedIndex = idx;
          sel.dispatchEvent(new Event("change", { bubbles: true }));
        }
      }
      // Leave unverified radio groups & required checkboxes untouched for manual review.
      void evaluateAvailabilityCheck;
      void evaluateComfortCheck;
      void evaluateSkillCheck;
    }, evaluated);
  } catch (e) {}
}

interface InstahyreApplyStatus {
  hasApplyButton: boolean;
  isEasyApply: boolean;
  isExternalApply: boolean;
  isExpired: boolean;
  externalLink: string | null;
}

async function checkInstahyreApplyStatus(page: Page): Promise<InstahyreApplyStatus> {
  try {
    return await page.evaluate(() => {
      const normalize = (s: string) => s.replace(/\s+/g, " ").trim().toLowerCase();
      const isVis = (el: Element | null): boolean => {
        if (!el) return false;
        const h = el as HTMLElement;
        const style = window.getComputedStyle(h);
        if (style.display === "none" || style.visibility === "hidden") return false;
        return h.offsetParent !== null || h.offsetWidth > 0 || h.offsetHeight > 0 || h.getClientRects().length > 0;
      };
      const isDisabled = (el: Element): boolean =>
        Boolean((el as HTMLButtonElement).disabled || el.getAttribute("aria-disabled") === "true");

      const modalCandidates = Array.from(
        document.querySelectorAll(
          ".modal.in, .modal.show, .application-modal-wrap, #application-modal, div[role='dialog'], .modal-dialog"
        )
      );
      const modal = modalCandidates.find(isVis) || document;
      const modalText = normalize((modal as HTMLElement).innerText || modal.textContent || "");

      const isClosed =
        modalText.includes("no longer accepting applications") ||
        modalText.includes("this job is closed") ||
        modalText.includes("job is closed") ||
        modalText.includes("job has expired") ||
        modalText.includes("job expired") ||
        modalText.includes("position has been closed") ||
        modalText.includes("applications closed") ||
        modalText.includes("position filled");

      const dismissKeywords = new Set([
        "close",
        "cancel",
        "skip",
        "not interested",
        "no thanks",
        "decline",
        "maybe later",
        "remind me later",
        "not now",
        "back",
        "done",
        "got it",
      ]);

      const isDismissControl = (el: Element, text: string): boolean => {
        if (
          el.id === "employer-website" ||
          el.classList.contains("close") ||
          el.getAttribute("data-dismiss") === "modal" ||
          (el.getAttribute("ng-click") || "").toLowerCase().includes("close") ||
          (el.getAttribute("ng-click") || "").toLowerCase().includes("dismiss") ||
          (el.getAttribute("ng-click") || "").toLowerCase().includes("cancel")
        ) {
          return true;
        }
        return dismissKeywords.has(text) || text.includes("not interested") || text.includes("no thanks");
      };

      const resolveCandidateHref = (el: Element): string | null => {
        const raw =
          (el as HTMLAnchorElement).getAttribute("href") ||
          el.getAttribute("ng-href") ||
          (el as HTMLElement).dataset?.href ||
          (el as HTMLElement).dataset?.url ||
          "";
        const trimmed = raw.trim();
        if (!trimmed || trimmed === "#" || trimmed.startsWith("javascript:")) return null;
        try {
          return new URL(trimmed, window.location.origin).toString();
        } catch {
          return trimmed.startsWith("http") ? trimmed : null;
        }
      };

      const isExternalHost = (urlStr: string | null): boolean => {
        if (!urlStr || !/^https?:\/\//i.test(urlStr)) return false;
        try {
          const host = new URL(urlStr).hostname.toLowerCase();
          return host !== "instahyre.com" && !host.endsWith(".instahyre.com");
        } catch {
          return false;
        }
      };

      const controls = Array.from(modal.querySelectorAll<HTMLElement>("button, a, [role='button']"))
        .filter(el => isVis(el) && !isDisabled(el));

      let isExternalApply = false;
      let externalLink: string | null = null;
      let isEasyApply = false;

      const easyKeywords = new Set([
        "apply",
        "apply now",
        "easy apply",
        "submit",
        "submit application",
        "send application",
        "send",
        "confirm",
        "proceed",
        "save & continue",
        "continue",
      ]);

      for (const el of controls) {
        const text = normalize(el.innerText || el.textContent || "");
        const aria = normalize(el.getAttribute("aria-label") || "");
        if (isDismissControl(el, text)) continue;

        const href = resolveCandidateHref(el);
        const targetBlank = (el.getAttribute("target") || "").toLowerCase() === "_blank";
        const inApplyBox = Boolean(el.closest(".apply, .modal-footer") || el.id === "apply-btn" || el.classList.contains("btn"));

        const hasExternalTextHint =
          text.includes("apply on site") ||
          text.includes("apply on company") ||
          text.includes("company website") ||
          text.includes("company site") ||
          text.includes("apply externally") ||
          text.includes("external apply") ||
          text.includes("apply on linkedin") ||
          text.includes("off instahyre") ||
          text.includes("visit site") ||
          aria.includes("apply on site") ||
          aria.includes("apply on company") ||
          aria.includes("company website") ||
          aria.includes("company site") ||
          aria.includes("apply externally");

        const isApplyLikeText =
          easyKeywords.has(text) ||
          text.includes("apply") ||
          aria.includes("apply");

        if (hasExternalTextHint || (isApplyLikeText && (isExternalHost(href) || targetBlank))) {
          isExternalApply = true;
          if (!externalLink && isExternalHost(href)) {
            externalLink = href;
          }
          continue;
        }

        const matchesPrimaryApply =
          el.matches(
            ".apply button, button.btn-primary.apply, #apply-btn, .modal-footer button.btn-primary, .modal-footer button[type='submit'], .application-modal-wrap button.btn-primary, .modal-dialog button.btn-primary, button[type='submit']"
          ) ||
          (el.tagName.toLowerCase() !== "a" && easyKeywords.has(text)) ||
          (el.tagName.toLowerCase() === "a" && el.classList.contains("btn") && easyKeywords.has(text));

        if (matchesPrimaryApply) {
          isEasyApply = true;
        }
      }

      const hasApplyButton = (isEasyApply || isExternalApply) && !isClosed;
      return {
        hasApplyButton,
        isEasyApply: isEasyApply && !isExternalApply && !isClosed,
        isExternalApply: isExternalApply && !isClosed,
        isExpired: isClosed || !hasApplyButton,
        externalLink: isExternalApply ? externalLink : null,
      };
    });
  } catch {
    return {
      hasApplyButton: false,
      isEasyApply: false,
      isExternalApply: false,
      isExpired: false,
      externalLink: null,
    };
  }
}

async function findInstahyreApplyButton(
  page: Page,
  preferExternal: boolean
): Promise<ElementHandle<Element> | null> {
  const handle = await page.evaluateHandle((externalFirst) => {
    const normalize = (s: string) => s.replace(/\s+/g, " ").trim().toLowerCase();
    const isVis = (el: Element | null): boolean => {
      if (!el) return false;
      const h = el as HTMLElement;
      const style = window.getComputedStyle(h);
      if (style.display === "none" || style.visibility === "hidden") return false;
      return h.offsetParent !== null || h.offsetWidth > 0 || h.offsetHeight > 0 || h.getClientRects().length > 0;
    };
    const isDisabled = (el: Element): boolean =>
      Boolean((el as HTMLButtonElement).disabled || el.getAttribute("aria-disabled") === "true");

    const modalCandidates = Array.from(
      document.querySelectorAll(
        ".modal.in, .modal.show, .application-modal-wrap, #application-modal, div[role='dialog'], .modal-dialog"
      )
    );
    const modal = modalCandidates.find(isVis) || document;

    const dismissKeywords = new Set([
      "close",
      "cancel",
      "skip",
      "not interested",
      "no thanks",
      "decline",
      "maybe later",
      "remind me later",
      "not now",
      "back",
      "done",
      "got it",
    ]);

    const isDismissControl = (el: Element, text: string): boolean => {
      if (
        el.id === "employer-website" ||
        el.classList.contains("close") ||
        el.getAttribute("data-dismiss") === "modal" ||
        (el.getAttribute("ng-click") || "").toLowerCase().includes("close") ||
        (el.getAttribute("ng-click") || "").toLowerCase().includes("dismiss") ||
        (el.getAttribute("ng-click") || "").toLowerCase().includes("cancel")
      ) {
        return true;
      }
      return dismissKeywords.has(text) || text.includes("not interested") || text.includes("no thanks");
    };

    const resolveCandidateHref = (el: Element): string | null => {
      const raw =
        (el as HTMLAnchorElement).getAttribute("href") ||
        el.getAttribute("ng-href") ||
        (el as HTMLElement).dataset?.href ||
        (el as HTMLElement).dataset?.url ||
        "";
      const trimmed = raw.trim();
      if (!trimmed || trimmed === "#" || trimmed.startsWith("javascript:")) return null;
      try {
        return new URL(trimmed, window.location.origin).toString();
      } catch {
        return trimmed.startsWith("http") ? trimmed : null;
      }
    };

    const isExternalHost = (urlStr: string | null): boolean => {
      if (!urlStr || !/^https?:\/\//i.test(urlStr)) return false;
      try {
        const host = new URL(urlStr).hostname.toLowerCase();
        return host !== "instahyre.com" && !host.endsWith(".instahyre.com");
      } catch {
        return false;
      }
    };

    const controls = Array.from(modal.querySelectorAll<HTMLElement>("button, a, [role='button']"))
      .filter(el => isVis(el) && !isDisabled(el));

    if (externalFirst) {
      for (const el of controls) {
        const text = normalize(el.innerText || el.textContent || "");
        const aria = normalize(el.getAttribute("aria-label") || "");
        if (isDismissControl(el, text)) continue;
        const href = resolveCandidateHref(el);
        const targetBlank = (el.getAttribute("target") || "").toLowerCase() === "_blank";
        const inApplyBox = Boolean(el.closest(".apply, .modal-footer") || el.id === "apply-btn" || el.classList.contains("btn"));

        const hasExternalTextHint =
          text.includes("apply on site") ||
          text.includes("apply on company") ||
          text.includes("company website") ||
          text.includes("company site") ||
          text.includes("apply externally") ||
          text.includes("external apply") ||
          text.includes("apply on linkedin") ||
          text.includes("off instahyre") ||
          text.includes("visit site") ||
          aria.includes("apply on site") ||
          aria.includes("apply on company") ||
          aria.includes("company website") ||
          aria.includes("company site") ||
          aria.includes("apply externally");

        const isApplyLikeText = text.includes("apply") || aria.includes("apply");
        if (hasExternalTextHint || (isApplyLikeText && (isExternalHost(href) || targetBlank))) {
          return el;
        }
      }
    }

    const primarySelectors = [
      ".apply button",
      "button.btn-primary.apply",
      "#apply-btn",
      ".modal-footer button.btn-primary",
      ".modal-footer button[type='submit']",
      ".application-modal-wrap button.btn-primary",
      ".modal-dialog button.btn-primary",
      "button[type='submit']",
    ];

    for (const sel of primarySelectors) {
      const btn = modal.querySelector<HTMLElement>(sel);
      if (btn && isVis(btn) && !isDisabled(btn)) {
        const txt = normalize(btn.innerText || btn.textContent || "");
        if (!isDismissControl(btn, txt)) return btn;
      }
    }

    const targetKeywords = [
      "apply",
      "apply now",
      "easy apply",
      "submit",
      "submit application",
      "send application",
      "send",
      "confirm",
      "proceed",
      "save & continue",
      "continue",
    ];

    const btns = Array.from(modal.querySelectorAll<HTMLElement>("button, a.btn, [role='button']"))
      .filter(el => isVis(el) && !isDisabled(el));
    for (const kw of targetKeywords) {
      const found = btns.find(b => {
        const t = normalize(b.innerText || b.textContent || "");
        return !isDismissControl(b, t) && t === kw;
      });
      if (found) return found;
    }

    return null;
  }, preferExternal);

  return handle.asElement() as ElementHandle<Element> | null;
}

interface InstahyreClickResult {
  clicked: boolean;
  popupRes: TrackPopupsResult;
  navigatedUrl: string | null;
}

async function clickApplyButton(
  resilientBrowser: ResilientBrowser,
  page: Page,
  preferExternal: boolean = false
): Promise<InstahyreClickResult> {
  const emptyPopupRes: TrackPopupsResult = {
    openedNewTab: false,
    finalUrl: null,
    urls: [],
    keptPages: [],
  };

  try {
    if (!preferExternal) {
      await handleNoticePeriodAndQuestions(page);
      await delay(300);
    }

    const applyBtn = await findInstahyreApplyButton(page, preferExternal);
    if (!applyBtn) {
      return { clicked: false, popupRes: emptyPopupRes, navigatedUrl: null };
    }

    const beforeUrl = page.url();
    let clicked = false;

    const popupRes = await trackAndClosePopups(
      resilientBrowser,
      page,
      async () => {
        await applyBtn.evaluate(el => {
          const a = el.tagName.toLowerCase() === "a" ? (el as HTMLAnchorElement) : el.closest("a");
          if (a) {
            const href = a.getAttribute("href") || a.getAttribute("ng-href") || "";
            if (href && /^https?:\/\//i.test(href) && !href.toLowerCase().includes("instahyre.com")) {
              a.setAttribute("target", "_blank");
            }
          }
          (el as HTMLElement).scrollIntoView({ behavior: "instant", block: "center" });
        });
        await delay(150);

        try {
          await applyBtn.click();
        } catch {
          await applyBtn.evaluate(el => (el as HTMLElement).click());
        }
        clicked = true;
      },
      { keepPopupIf: isLinkedInUrl }
    );

    let navigatedUrl: string | null = null;
    const afterUrl = page.url();
    if (afterUrl && afterUrl !== beforeUrl) {
      const afterHost = (() => {
        try { return new URL(afterUrl).hostname.toLowerCase(); } catch { return ""; }
      })();
      if (afterHost && !afterHost.endsWith("instahyre.com")) {
        navigatedUrl = afterUrl;
        console.log(`[Instahyre] Apply click navigated tab away to ${navigatedUrl}. Restoring Instahyre opportunities page...`);
        await page.goBack({ waitUntil: "domcontentloaded", timeout: 15000 }).catch(async () => {
          await page.goto(INSTAHYRE_URL_JOB_SEARCH, { waitUntil: "domcontentloaded", timeout: 30000 }).catch(() => {});
        });
        await delay(WAIT_TIME);
      }
    }

    if (popupRes.openedNewTab && popupRes.keptPages.length === 0) {
      console.log(`[Instahyre] Apply button opened external site. Closed external tab: ${popupRes.finalUrl || "new tab"}`);
    }

    return { clicked, popupRes, navigatedUrl };
  } catch (e) {
    return { clicked: false, popupRes: emptyPopupRes, navigatedUrl: null };
  }
}

interface InstahyreSessionState {
  appliedCount: number;
}

function hasReachedApplyLimit(sessionState: InstahyreSessionState): boolean {
  return sessionState.appliedCount >= INSTAHYRE_APPLY_LIMIT;
}

function recordAutoApplied(sessionState: InstahyreSessionState): void {
  sessionState.appliedCount++;
  incrementJobsAutoApplied();
  incrementJobsScraped();
  console.log(`[Instahyre] Apply progress: ${sessionState.appliedCount}/${INSTAHYRE_APPLY_LIMIT}`);
}

async function handleInstahyreExternalApply(
  resilientBrowser: ResilientBrowser,
  instahyrePage: Page,
  jobData: DataJob,
  cleanJobId: string,
  applyStatus: InstahyreApplyStatus,
  clickRes: InstahyreClickResult,
  sessionState: InstahyreSessionState,
  claim?: ActiveJobClaim
): Promise<void> {
  const keptPagesToCleanup = new Set<Page>();

  const processOpenedLinkedInPage = async (linkedInPage: Page) => {
    const flowResult: LinkedInApplyFlowResult = await resolveLinkedInApplyFlow(
      resilientBrowser,
      linkedInPage,
      cleanJobId,
      keptPagesToCleanup,
      { protectedOriginPage: instahyrePage, checkStartPage: true }
    );

    if (flowResult.outcome === "skip") {
      console.log(`[Instahyre] Skipping ${jobData.companyName || cleanJobId} after LinkedIn apply check (${flowResult.reason}).`);
      return;
    }

    if (flowResult.outcome === "external") {
      if (claim) {
        const extDup = await claim.checkAndRegister({
          jobId: jobData.sourceJobId,
          portalApplyLink: jobData.portal_link,
          websiteApplyLink: flowResult.externalLink,
        });
        if (extDup.exists) {
          console.log(
            `[Instahyre] Skipping ${jobData.companyName || cleanJobId} after resolving external apply link: already tracked (${extDup.status || "duplicate"}, ${extDup.matchedBy}: ${extDup.matchedValue}, applied=${extDup.isApplied}).`
          );
          return;
        }
      }
      const saved = await saveInstahyreExternalJob(
        jobData,
        flowResult.externalLink,
        undefined,
        undefined,
        resilientBrowser
      );
      if (saved) incrementJobsScraped();
      return;
    }

    if (flowResult.outcome === "easy_apply") {
      const checkInput = {
        jobId: jobData.sourceJobId,
        extraIds: [flowResult.targetJobId],
        portalApplyLink: jobData.portal_link,
        websiteApplyLink: flowResult.targetUrl,
        extraLinks: [flowResult.targetUrl],
      };
      const dupCheck = claim
        ? await claim.checkAndRegister(checkInput)
        : await checkJobDuplicate(checkInput);
      if (dupCheck.exists) {
        console.log(
          `[Instahyre] Skipping ${jobData.companyName || cleanJobId} after following LinkedIn link: already tracked (${dupCheck.status || "duplicate"}, ${dupCheck.matchedBy}: ${dupCheck.matchedValue}, applied=${dupCheck.isApplied}).`
        );
        return;
      }

      let autoApplySuccess = false;
      try {
        autoApplySuccess = await handleEasyApply(flowResult.targetPage, flowResult.targetJobId);
      } catch (err) {
        console.error(`[Instahyre] LinkedIn Easy Apply error for ${jobData.companyName || cleanJobId}:`, err);
        autoApplySuccess = false;
      }

      if (autoApplySuccess) {
        jobData.link = flowResult.targetUrl || jobData.portal_link || jobData.link;
        await saveInstahyreAppliedJob(jobData, resilientBrowser);
        recordAutoApplied(sessionState);
      } else {
        const saved = await saveInstahyreExternalJob(
          jobData,
          flowResult.targetUrl,
          [flowResult.targetJobId],
          [flowResult.targetUrl],
          resilientBrowser
        );
        if (saved) incrementJobsScraped();
      }
    }
  };

  try {
    if (clickRes.popupRes.keptPages.length > 0) {
      const linkedInPage = await claimKeptPopupPage(clickRes.popupRes.keptPages, keptPagesToCleanup);
      await processOpenedLinkedInPage(linkedInPage);
      return;
    }

    if (clickRes.popupRes.finalUrl && !isLinkedInUrl(clickRes.popupRes.finalUrl)) {
      const saved = await saveInstahyreExternalJob(
        jobData,
        clickRes.popupRes.finalUrl,
        undefined,
        undefined,
        resilientBrowser
      );
      if (saved) incrementJobsScraped();
      return;
    }

    const fallbackUrl = clickRes.navigatedUrl || applyStatus.externalLink;
    if (fallbackUrl) {
      if (isLinkedInUrl(fallbackUrl)) {
        const linkedInPage = await resilientBrowser.newPage();
        keptPagesToCleanup.add(linkedInPage);
        try {
          await linkedInPage.goto(fallbackUrl, { waitUntil: "domcontentloaded", timeout: 45000 });
          await processOpenedLinkedInPage(linkedInPage);
        } catch (err) {
          console.warn(`[Instahyre] Failed to open LinkedIn apply link (${fallbackUrl}):`, err);
        }
        return;
      }

      const saved = await saveInstahyreExternalJob(
        jobData,
        fallbackUrl,
        undefined,
        undefined,
        resilientBrowser
      );
      if (saved) incrementJobsScraped();
      return;
    }

    if (clickRes.popupRes.openedNewTab) {
      const saved = await saveInstahyreExternalJob(
        jobData,
        jobData.portal_link || jobData.link,
        undefined,
        undefined,
        resilientBrowser
      );
      if (saved) incrementJobsScraped();
    }
  } finally {
    for (const keptPage of keptPagesToCleanup) {
      await closeChildTabs(resilientBrowser, keptPage);
      await safeClosePage(keptPage);
    }
  }
}

async function finishExternalApplyStep(
  resilientBrowser: ResilientBrowser,
  page: Page,
  jobData: DataJob,
  cleanJobId: string,
  companyName: string,
  applyStatus: InstahyreApplyStatus,
  clickRes: InstahyreClickResult,
  sessionState: InstahyreSessionState,
  claim?: ActiveJobClaim
): Promise<"break" | "continue"> {
  await handleInstahyreExternalApply(
    resilientBrowser,
    page,
    jobData,
    cleanJobId,
    applyStatus,
    clickRes,
    sessionState,
    claim
  );
  await delay(WAIT_TIME);

  await dismissModalAndMoveAhead(page);
  await delay(400);
  const stillSameAfterExternal = await page.evaluate((oldName) => {
    const currentName = document.querySelector("h2.company-name")?.textContent?.trim();
    return Boolean(currentName && currentName === oldName);
  }, companyName);
  if (stillSameAfterExternal) {
    await forceCloseModals(page);
    return "break";
  }
  return hasReachedApplyLimit(sessionState) ? "break" : "continue";
}

async function dismissModalAndMoveAhead(page: Page): Promise<boolean> {
  try {
    const closed = await page.evaluate(() => {
      // 1. Close button selectors
      const closeSelectors = [
        ".close",
        "button.close",
        "span.close",
        "a.close",
        "div.close",
        ".application-modal-close",
        ".modal-header .close",
        ".modal-header button",
        ".modal-dialog .close",
        ".modal-content .close",
        ".modal-close",
        '[aria-label="Close"]',
        '[aria-label="close"]',
        '[data-dismiss="modal"]',
        'button[ng-click*="close"]',
        'button[ng-click*="dismiss"]',
        'button[ng-click*="cancel"]',
        'a[ng-click*="close"]',
        'a[ng-click*="dismiss"]',
        "i.fa-close",
        "i.fa-times",
        "svg[data-icon='close']",
        ".alert .close",
        ".notification .close"
      ];

      for (const sel of closeSelectors) {
        const elements = Array.from(document.querySelectorAll(sel));
        for (const el of elements) {
          const htmlEl = el as HTMLElement;
          if (htmlEl.offsetWidth > 0 || htmlEl.offsetHeight > 0) {
            htmlEl.click();
            return true;
          }
        }
      }

      // 2. Buttons with action text: close, skip, continue, done, dismiss, got it, cancel, no thanks
      const actionKeywords = [
        "close",
        "skip",
        "continue",
        "done",
        "got it",
        "dismiss",
        "no thanks",
        "cancel",
        "maybe later",
        "remind me later",
        "not now",
        "back"
      ];

      const allButtons = Array.from(
        document.querySelectorAll(
          ".modal button, .modal a, .application-modal-wrap button, .application-modal-wrap a, [role='dialog'] button, button.btn-secondary, button.btn-default"
        )
      );

      for (const btn of allButtons) {
        const htmlBtn = btn as HTMLElement;
        if (htmlBtn.offsetWidth > 0 || htmlBtn.offsetHeight > 0) {
          const txt = (htmlBtn.innerText || htmlBtn.textContent || "").trim().toLowerCase();
          // Never click Apply button when trying to dismiss
          if (txt === "apply" || txt.includes("apply now") || txt.includes("interested")) {
            continue;
          }
          if (actionKeywords.some((kw) => txt === kw || txt.startsWith(kw) || txt.includes(kw))) {
            htmlBtn.click();
            return true;
          }
        }
      }

      return false;
    });

    try {
      await page.keyboard.press("Escape");
    } catch (e) {}

    await delay(500);

    // If modal is still open, try clicking the backdrop
    const stillOpen = await isAnyModalOpen(page);
    if (stillOpen) {
      await page.evaluate(() => {
        const backdrop = document.querySelector(".modal-backdrop") as HTMLElement;
        if (backdrop) backdrop.click();
      });
      await delay(500);
    }

    return closed;
  } catch (e) {
    return false;
  }
}

async function handleAlreadyNotInterested(
  resilientBrowser: ResilientBrowser,
  page: Page,
  companyName: string | null
): Promise<void> {
  console.log(
    `[Instahyre] Detected 'already marked this job as not interested' banner for ${
      companyName || "current job"
    }.`
  );
  console.log("[Instahyre] Considering job as applied & incrementing counters...");

  incrementJobsAutoApplied();
  incrementJobsScraped();

  console.log("[Instahyre] Hitting apply button again...");
  await clickApplyButton(resilientBrowser, page, false);
  await delay(WAIT_TIME);

  const stillSameJob = await page.evaluate((old) => {
    const applyBtnExists = !!document.querySelector(".apply button");
    if (!applyBtnExists) return false;
    if (!old) return true;
    const current = document.querySelector("h2.company-name")?.textContent?.trim();
    return current === old;
  }, companyName);

  if (stillSameJob) {
    console.log("[Instahyre] Job modal still open. Dismissing modal to move ahead...");
    await dismissModalAndMoveAhead(page);
    await delay(WAIT_TIME);
  } else {
    console.log("[Instahyre] Successfully moved ahead after re-hitting apply.");
  }
}

async function applyJobs(
  resilientBrowser: ResilientBrowser,
  page: Page,
  sessionState: InstahyreSessionState,
  onRestartNeeded?: () => Promise<void>
): Promise<void> {
  let lastStuckCompany: string | null = null;
  let loopCount = 0;
  const MAX_LOOPS_PER_MODAL = 4;

  while (loopCount++ < MAX_LOOPS_PER_MODAL) {
    if (hasReachedApplyLimit(sessionState)) {
      break;
    }

    try {
      // 0. Dismiss any non-apply interfering modals (follow us, premium, feedback)
      await handleInterferingModals(page);

      // Check if modal is currently open
      if (!await isAnyModalOpen(page)) {
        break;
      }

      // 1. If job is already applied, dismiss modal and continue
      if (await isModalShowingApplied(page)) {
        console.log("[Instahyre] Modal indicates job is already applied.");
        const modalInfo = await extractModalJobData(page);
        if (modalInfo.companyName && modalInfo.jobData && !modalInfo.isAlreadyProcessed && !modalInfo.isBlacklisted) {
          console.log(`[Instahyre] Recording ${modalInfo.companyName} as auto-applied.`);
          await saveInstahyreAppliedJob(modalInfo.jobData, resilientBrowser);
          incrementJobsAutoApplied();
          incrementJobsScraped();
        } else {
          console.log(`[Instahyre] Job for ${modalInfo.companyName || "company"} already exists in DB or skipped. Skipping duplicate count.`);
        }

        console.log("[Instahyre] Dismissing already-applied modal and moving ahead...");
        await dismissModalAndMoveAhead(page);
        await delay(WAIT_TIME);

        // Check if modal is still showing applied after dismiss attempt
        if (await isModalShowingApplied(page)) {
          console.log("[Instahyre] Modal still showing applied after first dismiss. Retrying dismiss...");
          await dismissModalAndMoveAhead(page);
          await delay(WAIT_TIME);

          if (await isModalShowingApplied(page)) {
            console.log("[Instahyre] Force closing stubborn applied modal...");
            await forceCloseModals(page);
            await delay(500);

            if (await isModalShowingApplied(page)) {
              console.log("[Instahyre] Unable to close modal. Requesting window restart...");
              if (onRestartNeeded) {
                await onRestartNeeded();
                return;
              }
              break;
            }
          }
        }
        console.log("[Instahyre] Successfully moved ahead after closing already-applied modal.");
        continue;
      }

      // 2. Check if the "already marked not interested" banner is displayed
      if (await hasAlreadyNotInterestedBanner(page)) {
        const modalInfo = await extractModalJobData(page);
        if (modalInfo.companyName && lastStuckCompany === modalInfo.companyName) {
          console.log("[Instahyre] Modal still stuck on same job. Dismissing to move ahead...");
          await dismissModalAndMoveAhead(page);
          break;
        }
        lastStuckCompany = modalInfo.companyName;
        if (modalInfo.companyName && modalInfo.jobData && !modalInfo.isAlreadyProcessed && !modalInfo.isBlacklisted) {
          await saveInstahyreAppliedJob(modalInfo.jobData, resilientBrowser);
        }
        await handleAlreadyNotInterested(resilientBrowser, page, modalInfo.companyName);
        continue;
      }

      const modalInfo = await extractModalJobData(page);
      const { companyName, cleanJobId, isAlreadyProcessed, isBlacklisted, jobData } = modalInfo;

      // 3. Skip if already processed or blacklisted
      if (isAlreadyProcessed || isBlacklisted) {
        if (await hasAlreadyNotInterestedBanner(page)) {
          if (companyName && lastStuckCompany === companyName) {
            await dismissModalAndMoveAhead(page);
            break;
          }
          lastStuckCompany = companyName;
          await handleAlreadyNotInterested(resilientBrowser, page, companyName);
          continue;
        }

        const skipped = await page.evaluate(() => {
          const btns = Array.from(document.querySelectorAll("button"));
          const skipBtn = btns.find((b) => {
            const text = (b.innerText || "").toLowerCase().trim();
            return (
              text.includes("not interested") ||
              text.includes("no thanks") ||
              text.includes("decline") ||
              text.includes("skip")
            );
          });
          if (skipBtn) {
            skipBtn.click();
            return true;
          }
          return false;
        });

        await delay(1000);

        if (await hasAlreadyNotInterestedBanner(page)) {
          if (companyName && lastStuckCompany === companyName) {
            await dismissModalAndMoveAhead(page);
            break;
          }
          lastStuckCompany = companyName;
          await handleAlreadyNotInterested(resilientBrowser, page, companyName);
          continue;
        }

        if (!skipped) {
          console.log("[Instahyre] Could not find skip/decline button. Dismissing modal...");
          await dismissModalAndMoveAhead(page);
          break;
        }

        await delay(WAIT_TIME);
        continue;
      }

      // 4. Check whether modal has Easy Apply or Apply on site button
      if (!companyName || !jobData) {
        await dismissModalAndMoveAhead(page);
        break;
      }

      let applyStatus = await checkInstahyreApplyStatus(page);
      if (!applyStatus.hasApplyButton && !applyStatus.isExpired) {
        for (let w = 0; w < 3; w++) {
          await delay(500);
          applyStatus = await checkInstahyreApplyStatus(page);
          if (applyStatus.hasApplyButton || applyStatus.isExpired) break;
        }
      }

      if (applyStatus.isExpired || !applyStatus.hasApplyButton) {
        console.log(`[Instahyre] No Easy Apply or Apply on site button found for ${companyName} (closed/expired). Dismissing modal.`);
        await dismissModalAndMoveAhead(page);
        break;
      }

      // 5. Handle Apply on site (external) vs Easy Apply under active job lock
      const lockOutcome = await withJobProcessingLock(
        {
          jobId: cleanJobId,
          portalApplyLink: jobData.portal_link,
          websiteApplyLink: applyStatus.externalLink,
        },
        async (claim): Promise<"break" | "continue"> => {
          if (applyStatus.isExternalApply) {
            console.log(`[Instahyre] Detected Apply on site for ${companyName}. Clicking to resolve external link...`);
            const clickRes = await clickApplyButton(resilientBrowser, page, true);
            return await finishExternalApplyStep(
              resilientBrowser,
              page,
              jobData,
              cleanJobId,
              companyName,
              applyStatus,
              clickRes,
              sessionState,
              claim
            );
          }

          // Easy Apply flow on Instahyre
          const clickRes = await clickApplyButton(resilientBrowser, page, false);

          // If clicking the Easy Apply button actually opened an external site / LinkedIn tab, handle as Apply on site
          if (
            clickRes.popupRes.openedNewTab ||
            clickRes.popupRes.keptPages.length > 0 ||
            Boolean(clickRes.popupRes.finalUrl) ||
            Boolean(clickRes.navigatedUrl)
          ) {
            console.log(`[Instahyre] Apply button for ${companyName} redirected externally. Handling as Apply on site...`);
            return await finishExternalApplyStep(
              resilientBrowser,
              page,
              jobData,
              cleanJobId,
              companyName,
              applyStatus,
              clickRes,
              sessionState,
              claim
            );
          }

          await delay(WAIT_TIME);

          // Check if banner or already applied message appeared after clicking Easy Apply
          if (await isModalShowingApplied(page)) {
            console.log(`[Instahyre] Application confirmed for ${companyName}.`);
            await saveInstahyreAppliedJob(jobData, resilientBrowser);
            recordAutoApplied(sessionState);
            await dismissModalAndMoveAhead(page);
            return hasReachedApplyLimit(sessionState) ? "break" : "continue";
          }

          if (await hasAlreadyNotInterestedBanner(page)) {
            if (companyName && lastStuckCompany === companyName) {
              await dismissModalAndMoveAhead(page);
              return "break";
            }
            lastStuckCompany = companyName;
            await saveInstahyreAppliedJob(jobData, resilientBrowser);
            await handleAlreadyNotInterested(resilientBrowser, page, companyName);
            return "continue";
          }

          // Dismiss any popup that appeared after applying (e.g. follow us / premium)
          await handleInterferingModals(page);
          await delay(500);

          const modalOpenNow = await isAnyModalOpen(page);
          const currentNameNow = modalOpenNow
            ? await page.evaluate(() => document.querySelector("h2.company-name")?.textContent?.trim() || null)
            : null;
          const postClickStatus = modalOpenNow && currentNameNow === companyName
            ? await checkInstahyreApplyStatus(page)
            : null;
          const isSuccess =
            !modalOpenNow ||
            currentNameNow !== companyName ||
            (postClickStatus !== null && !postClickStatus.hasApplyButton);

          if (isSuccess) {
            await saveInstahyreAppliedJob(jobData, resilientBrowser);
            recordAutoApplied(sessionState);
            return hasReachedApplyLimit(sessionState) ? "break" : "continue";
          } else {
            if (await isModalShowingApplied(page)) {
              await saveInstahyreAppliedJob(jobData, resilientBrowser);
              recordAutoApplied(sessionState);
              await dismissModalAndMoveAhead(page);
              return hasReachedApplyLimit(sessionState) ? "break" : "continue";
            }
            if (clickRes.clicked) {
              const saved = await saveInstahyreExternalJob(
                jobData,
                jobData.portal_link || jobData.link,
                undefined,
                undefined,
                resilientBrowser
              );
              if (saved) incrementJobsScraped();
            }
            // Dismiss modal to avoid getting stuck
            await dismissModalAndMoveAhead(page);
          }
          return "continue";
        }
      );

      if (lockOutcome.skipped) {
        console.log(
          `[Instahyre] Skipping ${companyName}: already tracked (${lockOutcome.duplicate.status || "duplicate"}, ${lockOutcome.duplicate.matchedBy}: ${lockOutcome.duplicate.matchedValue}, applied=${lockOutcome.duplicate.isApplied}).`
        );
        await dismissModalAndMoveAhead(page);
        break;
      }
      if (lockOutcome.result === "break") break;
      continue;
    } catch (error) {
      console.error("[Instahyre] Error in applyJobs loop:", error);
      break;
    }
  }

  // Final check: Guarantee no modal remains open after applyJobs finishes
  if (await isAnyModalOpen(page)) {
    console.log("[Instahyre] Modal still lingering after applyJobs loop. Dismissing...");
    await dismissModalAndMoveAhead(page);
    await delay(500);
    if (await isAnyModalOpen(page)) {
      console.log("[Instahyre] Force closing lingering modal...");
      await forceCloseModals(page);
    }
  }
}

async function processAllVisibleJobs(
  resilientBrowser: ResilientBrowser,
  page: Page,
  sessionState: InstahyreSessionState,
  onRestartNeeded?: () => Promise<void>
) {
  let consecutiveNoJobs = 0;
  while (consecutiveNoJobs < 2) {
    if (hasReachedApplyLimit(sessionState)) {
      break;
    }

    // 1. Dismiss any interfering modal before searching for job cards
    await handleInterferingModals(page);

    // 2. Ensure no lingering modal is covering the job list
    if (await isAnyModalOpen(page)) {
      await dismissModalAndMoveAhead(page);
      await delay(500);
      if (await isAnyModalOpen(page)) {
        await forceCloseModals(page);
      }
    }

    let clicked = false;
    try {
      clicked = await page.evaluate(() => {
        const btns = Array.from(
          document.querySelectorAll(".btn-interested")
        ) as HTMLElement[];
        const visibleBtn = btns.find(
          (b) => b.offsetWidth > 0 && b.offsetHeight > 0 && !b.hasAttribute("data-clicked")
        );
        if (visibleBtn) {
          visibleBtn.scrollIntoView({ behavior: "instant", block: "center" });
          visibleBtn.click();
          visibleBtn.setAttribute("data-clicked", "true");
          return true;
        }
        return false;
      });
    } catch (e) {}

    if (!clicked) {
      consecutiveNoJobs++;
      await delay(WAIT_TIME);
      continue;
    }

    consecutiveNoJobs = 0;

    // 3. Wait up to 4s for modal to actually open
    let modalOpened = false;
    for (let m = 0; m < 8; m++) {
      await delay(500);
      modalOpened = await isAnyModalOpen(page);
      if (modalOpened) break;
    }

    if (modalOpened) {
      await applyJobs(resilientBrowser, page, sessionState, onRestartNeeded);
      if (hasReachedApplyLimit(sessionState)) {
        break;
      }
    }

    // 4. Ensure no modal stays open before next iteration
    if (await isAnyModalOpen(page)) {
      await forceCloseModals(page);
      await delay(300);
      if (await isAnyModalOpen(page)) {
        console.log("[Instahyre] Modal completely stuck between jobs. Reloading page...");
        await page.reload({ waitUntil: "domcontentloaded" });
        await delay(WAIT_TIME);
      }
    }

    await delay(WAIT_TIME);
  }
}

export default async function instahyer(resilientBrowser: ResilientBrowser): Promise<void> {
  if (INSTAHYRE_APPLY_LIMIT <= 0) {
    console.log(`[Instahyre] Apply limit is ${INSTAHYRE_APPLY_LIMIT}. Skipping Instahyre session.`);
    return;
  }

  const MAX_RESTARTS = 3;
  const sessionState: InstahyreSessionState = { appliedCount: 0 };
  let restarts = 0;

  while (restarts < MAX_RESTARTS) {
    let page: Page | null = null;
    let shouldRestart = false;

    try {
      page = await resilientBrowser.newPage();

      const onRestartNeeded = async () => {
        shouldRestart = true;
      };

      await page.goto(INSTAHYRE_URL_JOB_SEARCH, { waitUntil: "domcontentloaded", timeout: 45000 });
      await delay(WAIT_TIME);

      // 1. Process visible jobs on root page
      try {
        await processAllVisibleJobs(resilientBrowser, page, sessionState, onRestartNeeded);
      } catch (error) {
        console.error("[Instahyre] Failed to apply on root page", error);
      }

      if (hasReachedApplyLimit(sessionState)) {
        console.log(`[Instahyre] Reached apply limit (${sessionState.appliedCount}/${INSTAHYRE_APPLY_LIMIT}). Stopping session.`);
        break;
      }

      if (shouldRestart) {
        console.log(`[Instahyre] Stuck modal restart requested. Restarting entire Instahyre session (${restarts + 1}/${MAX_RESTARTS})...`);
        restarts++;
        await safeClosePage(page);
        page = null;
        await delay(WAIT_TIME);
        continue;
      }

      // 2. Click saved search matching identity.initials from centralized profile
      const { loadProfileBundle } = await import("../../profile/loader.ts");
      const savedSearchName = loadProfileBundle().identity.initials.toLowerCase();
      const clickedDk = await page.evaluate((targetName) => {
        const searchNames = Array.from(
          document.querySelectorAll(".saved-search-name, span, div.ng-binding, a")
        );
        const dkElement = searchNames.find(
          (el) => el.textContent?.trim().toLowerCase() === targetName
        );

        if (dkElement) {
          let container = dkElement.parentElement;
          let searchBtn = null;

          for (let i = 0; i < 5 && container; i++) {
            searchBtn = container.querySelector('a[ng-click*="selectSearch"]');
            if (searchBtn) break;
            container = container.parentElement;
          }

          if (searchBtn) {
            (searchBtn as HTMLElement).click();
          } else {
            (dkElement as HTMLElement).click();
          }

          return true;
        }
        return false;
      }, savedSearchName);

      if (!clickedDk) {
        console.log(`[Instahyre] Could not find '${savedSearchName}' saved search.`);
      } else {
        await delay(WAIT_TIME * 2);

        try {
          await processAllVisibleJobs(resilientBrowser, page, sessionState, onRestartNeeded);
        } catch (e) {
          console.log("[Instahyre] No jobs found in dk search.");
        }

        if (hasReachedApplyLimit(sessionState)) {
          console.log(`[Instahyre] Reached apply limit (${sessionState.appliedCount}/${INSTAHYRE_APPLY_LIMIT}). Stopping session.`);
          break;
        }

        if (shouldRestart) {
          if (!getProcessState().isRunning) {
            break;
          }
          console.log(`[Instahyre] Stuck modal restart requested in dk search. Restarting session (${restarts + 1}/${MAX_RESTARTS})...`);
          restarts++;
          await safeClosePage(page);
          page = null;
          await delay(WAIT_TIME);
          continue;
        }
      }

      // Completed successfully without restart request
      break;
    } catch (err: any) {
      if (!getProcessState().isRunning) {
        console.log("[Instahyre] Automation stopped. Exiting session.");
        break;
      }
      if (hasReachedApplyLimit(sessionState)) {
        console.log(`[Instahyre] Reached apply limit (${sessionState.appliedCount}/${INSTAHYRE_APPLY_LIMIT}). Stopping session.`);
        break;
      }
      console.error("[Instahyre] Error during session:", err?.message || err);
      restarts++;
      if (restarts < MAX_RESTARTS) {
        console.log(`[Instahyre] Retrying Instahyre session (${restarts}/${MAX_RESTARTS})...`);
        await delay(WAIT_TIME);
      } else {
        break;
      }
    } finally {
      await closeChildTabs(resilientBrowser, page);
      await safeClosePage(page);
      page = null;
    }
  }
}
