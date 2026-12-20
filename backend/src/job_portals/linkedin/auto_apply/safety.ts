import { type ElementHandle, type Page } from "puppeteer-core";
import { setTimeout as delay } from "node:timers/promises";
import { WAIT_TIME_AUTO_APPLY } from "../../../utils/constants.ts";
import { trackAndClosePopups, type TrackPopupsResult } from "../../../utils/popupManager.ts";

function isLinkedInHost(rawUrl: string | null | undefined): boolean {
  if (!rawUrl) return false;
  try {
    const host = new URL(rawUrl).hostname.toLowerCase();
    return host === "linkedin.com" || host.endsWith(".linkedin.com") || host === "lnkd.in" || host.endsWith(".lnkd.in");
  } catch {
    return rawUrl.toLowerCase().includes("linkedin.com");
  }
}

/**
 * Checks if the "Job search safety reminder" modal (including its loading shell) is currently open.
 */
export async function isSafetyReminderModal(page: Page): Promise<boolean> {
  try {
    return await page.evaluate(() => {
      const normalize = (s: string) => s.replace(/\s+/g, " ").trim().toLowerCase();
      const isVisible = (el: Element): boolean => {
        const h = el as HTMLElement;
        const style = window.getComputedStyle(h);
        if (style.display === "none" || style.visibility === "hidden" || style.opacity === "0") return false;
        if (el.getAttribute("aria-hidden") === "true") return false;
        return h.offsetParent !== null || h.offsetWidth > 0 || h.offsetHeight > 0 || h.getClientRects().length > 0;
      };

      const sduiModal = document.querySelector('[data-sdui-screen*="PreApplySafetyTipsModal"]');
      if (sduiModal && isVisible(sduiModal)) return true;

      const dialogs = Array.from(
        document.querySelectorAll('dialog[open], [role="dialog"], [data-test-modal], .artdeco-modal')
      ).filter(isVisible);

      for (const dialog of dialogs) {
        if (
          dialog.querySelector(
            '.job-trust-pre-apply-safety-tips-modal__content, .job-trust-pre-apply-safety-tips-modal__footer'
          ) !== null
        ) {
          return true;
        }
        const text = normalize(((dialog as HTMLElement).innerText ?? dialog.textContent) || "");
        if (text.includes("job search safety reminder") || text.includes("preapplysafetytipsmodal")) {
          return true;
        }
        const hasContinueBtn = Array.from(
          dialog.querySelectorAll('a, button, [role="button"], [role="link"]')
        ).some(el => {
          if (!isVisible(el)) return false;
          const t = normalize(el.textContent || "");
          const aria = normalize(el.getAttribute("aria-label") || "");
          return (
            t === "continue applying" ||
            t === "continue apply" ||
            t.includes("continue applying") ||
            aria.includes("continue applying") ||
            aria.includes("continue the apply process")
          );
        });
        if (hasContinueBtn) return true;
      }

      return false;
    });
  } catch {
    return false;
  }
}

async function findContinueApplyingButton(page: Page): Promise<ElementHandle<HTMLElement> | null> {
  const handle = await page.evaluateHandle(() => {
    const normalize = (s: string) => s.replace(/\s+/g, " ").trim().toLowerCase();
    const isVisible = (el: Element): boolean => {
      const h = el as HTMLElement;
      const style = window.getComputedStyle(h);
      if (style.display === "none" || style.visibility === "hidden" || style.opacity === "0") return false;
      if (el.getAttribute("aria-hidden") === "true") return false;
      return h.offsetParent !== null || h.offsetWidth > 0 || h.offsetHeight > 0 || h.getClientRects().length > 0;
    };
    const isEnabled = (el: HTMLElement): boolean =>
      !(el as HTMLButtonElement).disabled &&
      el.getAttribute("aria-disabled") !== "true" &&
      !el.classList.contains("artdeco-button--disabled");

    const allDialogs = Array.from(
      document.querySelectorAll(
        'dialog[open], [role="dialog"], [data-test-modal], .artdeco-modal, [data-sdui-screen*="PreApplySafetyTipsModal"]'
      )
    ).filter(isVisible);

    const safetyDialogs = allDialogs.filter(d => {
      if (
        d.matches('[data-sdui-screen*="PreApplySafetyTipsModal"]') ||
        d.querySelector('.job-trust-pre-apply-safety-tips-modal__content, .job-trust-pre-apply-safety-tips-modal__footer')
      ) {
        return true;
      }
      const text = normalize(((d as HTMLElement).innerText ?? d.textContent) || "");
      return text.includes("job search safety reminder") || text.includes("continue applying");
    });

    const scopes: ParentNode[] = safetyDialogs.length > 0 ? safetyDialogs : allDialogs.length > 0 ? allDialogs : [document];
    for (const scope of scopes) {
      const candidates = Array.from(
        scope.querySelectorAll<HTMLElement>('a, button, [role="button"], [role="link"]')
      ).filter(el => isVisible(el) && isEnabled(el));

      const exactMatch = candidates.find(el => {
        const text = normalize(el.textContent || "");
        return text === "continue applying" || text === "continue apply";
      });
      if (exactMatch) return exactMatch;

      const fuzzyMatch = candidates.find(el => {
        const text = normalize(el.textContent || "");
        const ariaLabel = normalize(el.getAttribute("aria-label") || "");
        return (
          text.includes("continue applying") ||
          ariaLabel.includes("continue applying") ||
          ariaLabel.includes("continue the apply process")
        );
      });
      if (fuzzyMatch) return fuzzyMatch;
    }

    return null;
  });

  return handle.asElement() as ElementHandle<HTMLElement> | null;
}

/**
 * Waits after clicking "Continue applying" for either external navigation,
 * modal dismissal, or the Easy Apply modal to mount.
 */
async function waitAfterSafetyContinue(page: Page, beforeUrl: string, timeoutMs: number = 6000): Promise<void> {
  const deadline = Date.now() + timeoutMs;
  let modalGoneAt: number | null = null;

  while (Date.now() < deadline) {
    if (page.isClosed()) return;

    const currentUrl = (() => {
      try {
        return page.url();
      } catch {
        return "";
      }
    })();

    if (currentUrl && currentUrl !== beforeUrl) {
      if (!isLinkedInHost(currentUrl)) return;
      if (currentUrl.includes("/safety/go") || currentUrl.includes("/redir/")) return;
    }

    try {
      const state = await page.evaluate(() => {
        const normalize = (s: string) => s.replace(/\s+/g, " ").trim().toLowerCase();
        const isVisible = (el: Element): boolean => {
          const h = el as HTMLElement;
          const style = window.getComputedStyle(h);
          if (style.display === "none" || style.visibility === "hidden" || style.opacity === "0") return false;
          return h.offsetParent !== null || h.offsetWidth > 0 || h.offsetHeight > 0 || h.getClientRects().length > 0;
        };

        const dialogs = Array.from(
          document.querySelectorAll('.jobs-easy-apply-modal, [role="dialog"], dialog[open], [data-test-modal]')
        ).filter(isVisible);

        let safetyStillOpen = false;
        for (const d of dialogs) {
          const text = normalize(((d as HTMLElement).innerText ?? d.textContent) || "");
          if (
            text.includes("job search safety reminder") ||
            text.includes("continue applying") ||
            d.querySelector('.job-trust-pre-apply-safety-tips-modal__content') !== null
          ) {
            safetyStillOpen = true;
            continue;
          }
          const hasFormOrProceed =
            d.querySelector("input, select, textarea, fieldset") !== null ||
            Array.from(d.querySelectorAll("button, a")).some(b => {
              const bt = normalize(b.textContent || "");
              return (
                bt === "next" ||
                bt === "review" ||
                bt === "submit application" ||
                bt === "continue to next step" ||
                bt === "review your application"
              );
            });
          if (hasFormOrProceed) return { safetyStillOpen: false, easyApplyOpen: true };
        }

        return { safetyStillOpen, easyApplyOpen: false };
      });

      if (state.easyApplyOpen) return;

      if (!state.safetyStillOpen) {
        if (currentUrl && currentUrl !== beforeUrl) return;
        if (!modalGoneAt) modalGoneAt = Date.now();
        if (Date.now() - modalGoneAt >= 1200) return;
      } else {
        modalGoneAt = null;
      }
    } catch {
      // Navigation or context swap in progress; retry until timeout
    }

    await delay(250);
  }
}

async function performSafetyContinueClick(
  page: Page,
  continueEl: ElementHandle<HTMLElement>,
  keepPopupIf: ((url: string) => boolean) | undefined,
  useDomClickOnly: boolean
): Promise<TrackPopupsResult> {
  return await trackAndClosePopups(
    page.browser(),
    page,
    async () => {
      try {
        const href = await continueEl.evaluate(el => el.getAttribute("href") || "").catch(() => "");
        const isExternalHref =
          href.includes("/safety/go/") || (href.startsWith("http") && !isLinkedInHost(href));

        await continueEl.evaluate((el, keepSameTab) => {
          if (keepSameTab && el.tagName.toLowerCase() === "a") {
            el.removeAttribute("target");
          }
          const rect = el.getBoundingClientRect();
          const inView =
            rect.top >= 0 &&
            rect.left >= 0 &&
            rect.bottom <= window.innerHeight &&
            rect.right <= window.innerWidth;
          if (!inView) {
            el.scrollIntoView({ behavior: "instant", block: "nearest", inline: "nearest" });
          }
        }, !isExternalHref && !keepPopupIf);

        if (useDomClickOnly) {
          await continueEl.evaluate(el => {
            el.focus();
            el.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }));
            el.dispatchEvent(new MouseEvent("mouseup", { bubbles: true, cancelable: true }));
            el.click();
          });
        } else {
          try {
            await continueEl.click();
          } catch {
            await continueEl.evaluate(el => {
              el.focus();
              el.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }));
              el.dispatchEvent(new MouseEvent("mouseup", { bubbles: true, cancelable: true }));
              el.click();
            });
          }
        }
      } catch {
        // Button detached or navigation started right as click fired
      }
    },
    { ...(keepPopupIf ? { keepPopupIf } : {}), settleDelayMs: 4000 }
  );
}

/**
 * Clicks the "Continue applying" button or link on the "Job search safety reminder" modal,
 * tracking and closing any external company site tab that gets opened (unless `keepPopupIf` keeps it open).
 */
export async function clickSafetyReminderContinue(
  page: Page,
  keepPopupIf?: (url: string) => boolean
): Promise<{ handled: boolean; popupRes?: TrackPopupsResult }> {
  try {
    const isPresent = await isSafetyReminderModal(page);
    if (!isPresent) return { handled: false };

    console.log("[LinkedIn AutoApply] Detected 'Job search safety reminder' modal. Waiting for 'Continue applying'...");

    // Wait up to 5s for the "Continue applying" button/link to finish hydrating inside the modal
    let continueEl: ElementHandle<HTMLElement> | null = null;
    const deadline = Date.now() + 5000;
    while (Date.now() < deadline) {
      continueEl = await findContinueApplyingButton(page);
      if (continueEl) break;
      await delay(250);
    }

    if (!continueEl) return { handled: false };

    // Allow Ember/artdeco modal fade-in transition to settle before clicking coordinates
    await delay(150);

    const beforeUrl = page.url();
    let popupRes = await performSafetyContinueClick(page, continueEl, keepPopupIf, false);

    if (popupRes.openedNewTab) {
      if (popupRes.keptPages.length === 0) {
        console.log(`[LinkedIn AutoApply] Safety reminder opened external site. Closed external tab: ${popupRes.finalUrl || "new tab"}`);
      }
      return { handled: true, popupRes };
    }

    // If modal is still visible and nothing navigated/opened, retry using direct DOM click
    if (!page.isClosed() && page.url() === beforeUrl && (await isSafetyReminderModal(page))) {
      const retryEl = await findContinueApplyingButton(page);
      if (retryEl) {
        console.log("[LinkedIn AutoApply] Safety reminder modal still open after click. Retrying 'Continue applying' via DOM click...");
        const retryRes = await performSafetyContinueClick(page, retryEl, keepPopupIf, true);
        if (retryRes.openedNewTab) {
          if (retryRes.keptPages.length === 0) {
            console.log(`[LinkedIn AutoApply] Safety reminder opened external site. Closed external tab: ${retryRes.finalUrl || "new tab"}`);
          }
          return { handled: true, popupRes: retryRes };
        }
        popupRes = retryRes;
      }
    }

    await waitAfterSafetyContinue(page, beforeUrl);
    if (!page.isClosed() && isLinkedInHost(page.url())) {
      await delay(WAIT_TIME_AUTO_APPLY);
    }
    return { handled: true, popupRes };
  } catch (error) {
    console.error("[LinkedIn AutoApply] Error handling safety reminder modal:", error);
    return { handled: false };
  }
}

/**
 * Clicks the "Continue applying" button or link on the "Job search safety reminder" modal,
 * tracking and closing any external company site tab that gets opened.
 */
export async function handleSafetyReminderModal(page: Page): Promise<boolean> {
  const { handled } = await clickSafetyReminderContinue(page);
  return handled;
}
