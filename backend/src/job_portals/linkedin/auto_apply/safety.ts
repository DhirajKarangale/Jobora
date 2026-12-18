import { type Page } from "puppeteer-core";
import { setTimeout as delay } from "node:timers/promises";
import { WAIT_TIME_AUTO_APPLY } from "../../../utils/constants.ts";
import { trackAndClosePopups, type TrackPopupsResult } from "../../../utils/popupManager.ts";

/**
 * Checks if the "Job search safety reminder" modal (including its loading shell) is currently open.
 */
export async function isSafetyReminderModal(page: Page): Promise<boolean> {
  try {
    return await page.evaluate(() => {
      const normalize = (s: string) => s.replace(/\s+/g, " ").trim().toLowerCase();
      const isVisible = (el: Element) => {
        const h = el as HTMLElement;
        return h.offsetParent !== null || h.offsetWidth > 0 || h.offsetHeight > 0 || h.getClientRects().length > 0;
      };

      const sduiModal = document.querySelector('[data-sdui-screen*="PreApplySafetyTipsModal"]');
      if (sduiModal && isVisible(sduiModal)) return true;

      const dialogs = Array.from(document.querySelectorAll('dialog[open], [role="dialog"]')).filter(isVisible);
      for (const dialog of dialogs) {
        const text = normalize(((dialog as HTMLElement).innerText ?? dialog.textContent) || '');
        if (text.includes('job search safety reminder') || text.includes('preapplysafetytipsmodal')) {
          return true;
        }
        const hasContinueBtn = Array.from(dialog.querySelectorAll('a, button, [role="button"]')).some(el => {
          if (!isVisible(el)) return false;
          const t = normalize(el.textContent || '');
          const aria = normalize(el.getAttribute('aria-label') || '');
          return t === 'continue applying' || t === 'continue apply' || t.includes('continue applying') || aria.includes('continue applying');
        });
        if (hasContinueBtn) return true;
      }

      return false;
    });
  } catch {
    return false;
  }
}

/**
 * Waits after clicking "Continue applying" for either navigation/transition to complete
 * and the Easy Apply modal to mount (or the safety modal to close).
 */
async function waitAfterSafetyContinue(page: Page, timeoutMs: number = 8000): Promise<void> {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (page.isClosed()) return;
    try {
      const ready = await page.evaluate(() => {
        const normalize = (s: string) => s.replace(/\s+/g, " ").trim().toLowerCase();
        const dialogs = Array.from(document.querySelectorAll('.jobs-easy-apply-modal, [role="dialog"], dialog[open]'));
        for (const d of dialogs) {
          const text = normalize(d.textContent || '');
          if (text.includes('job search safety reminder') || text.includes('continue applying')) {
            return false;
          }
          const hasFormOrProceed =
            d.querySelector('input, select, textarea, fieldset') !== null ||
            Array.from(d.querySelectorAll('button, a')).some(b => {
              const bt = normalize(b.textContent || '');
              return bt === 'next' || bt === 'review' || bt === 'submit application' || bt === 'continue to next step' || bt === 'review your application';
            });
          if (hasFormOrProceed) return true;
        }
        return false;
      });
      if (ready) return;
    } catch {
      // Navigation or context swap in progress; retry until timeout
    }
    await delay(300);
  }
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
    let continueEl: import('puppeteer-core').ElementHandle<HTMLElement> | null = null;
    const deadline = Date.now() + 5000;
    while (Date.now() < deadline) {
      const continueHandle = await page.evaluateHandle(() => {
        const normalize = (s: string) => s.replace(/\s+/g, " ").trim().toLowerCase();
        const isVisible = (el: Element) => {
          const h = el as HTMLElement;
          return h.offsetParent !== null || h.offsetWidth > 0 || h.offsetHeight > 0 || h.getClientRects().length > 0;
        };

        const dialogs = Array.from(document.querySelectorAll('dialog[open], [role="dialog"], [data-sdui-screen*="PreApplySafetyTipsModal"]')).filter(isVisible);
        const scopes = dialogs.length > 0 ? dialogs : [document];
        for (const scope of scopes) {
          const candidates = Array.from(scope.querySelectorAll<HTMLElement>('a, button, [role="button"]'));
          const found = candidates.find(el => {
            if (!isVisible(el) || el.getAttribute('aria-disabled') === 'true') return false;
            const text = normalize(el.textContent || '');
            const ariaLabel = normalize(el.getAttribute('aria-label') || '');
            return (
              text === 'continue applying' ||
              text === 'continue apply' ||
              text.includes('continue applying') ||
              ariaLabel.includes('continue applying')
            );
          });
          if (found) return found;
        }
        return null;
      });
      continueEl = continueHandle.asElement() as import('puppeteer-core').ElementHandle<HTMLElement> | null;
      if (continueEl) break;
      await delay(250);
    }

    if (!continueEl) return { handled: false };

    const popupRes = await trackAndClosePopups(
      page.browser(),
      page,
      async () => {
        const href = await continueEl.evaluate(el => el.getAttribute('href') || '');
        const isExternalHref = href.includes('/safety/go/') || (href.startsWith('http') && !href.includes('linkedin.com'));

        await continueEl.evaluate((el, keepSameTab) => {
          if (keepSameTab && el.tagName.toLowerCase() === 'a') {
            el.removeAttribute('target');
          }
          el.scrollIntoView({ behavior: 'instant', block: 'center' });
        }, !isExternalHref && !keepPopupIf);

        try {
          await continueEl.click();
        } catch {
          await continueEl.evaluate(el => {
            el.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true }));
            el.dispatchEvent(new MouseEvent('mouseup', { bubbles: true, cancelable: true }));
            el.click();
          });
        }
      },
      keepPopupIf ? { keepPopupIf } : undefined
    );

    if (popupRes.openedNewTab) {
      if (popupRes.keptPages.length === 0) {
        console.log(`[LinkedIn AutoApply] Safety reminder opened external site. Closed external tab: ${popupRes.finalUrl || 'new tab'}`);
      }
      return { handled: true, popupRes };
    }

    await waitAfterSafetyContinue(page);
    await delay(WAIT_TIME_AUTO_APPLY);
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
