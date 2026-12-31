import { type Page } from "puppeteer-core";
import { setTimeout as delay } from "node:timers/promises";
import { WAIT_TIME_AUTO_APPLY } from "../../../utils/constants.ts";
import { verifyApplicationSubmitted } from "../../../utils/jobValidator.ts";
export async function unfollowCompany(page: Page): Promise<void> {
  try {
    await page.evaluate(() => {
      const dialogs = Array.from(document.querySelectorAll('.jobs-easy-apply-modal, dialog[open], [role="dialog"]'));
      const isVis = (el: Element) => {
        const h = el as HTMLElement;
        return h.offsetParent !== null || h.offsetWidth > 0 || h.offsetHeight > 0 || h.getClientRects().length > 0;
      };
      const root =
        dialogs.find(el => el.classList.contains('jobs-easy-apply-modal') && isVis(el)) ||
        dialogs.find(el => isVis(el) && ((el as HTMLElement).innerText || el.textContent || '').toLowerCase().includes('apply to')) ||
        dialogs.find(el => isVis(el)) ||
        document;
      const oldCheckbox = root.querySelector('#follow-company-checkbox') as HTMLInputElement;
      if (oldCheckbox && oldCheckbox.checked) {
        const label = root.querySelector('label[for="follow-company-checkbox"]') as HTMLLabelElement;
        if (label) label.click();
        else oldCheckbox.click();
        return;
      }

      const divs = Array.from(root.querySelectorAll('div[role="checkbox"]'));
      const followDiv = divs.find(c => {
        const label = c.getAttribute('aria-label')?.toLowerCase() || '';
        return label.startsWith('follow ') && label.includes('stay up to date');
      });
      
      if (followDiv && followDiv.getAttribute('aria-checked') === 'true') {
        const label = followDiv.querySelector('label');
        if (label) label.click();
        else (followDiv as HTMLElement).click();
        return;
      }

      const allInputs = Array.from(root.querySelectorAll('input[type="checkbox"]')) as HTMLInputElement[];
      for (const input of allInputs) {
        if (input.checked) {
          let container = input.parentElement;
          let found = false;
          for (let i = 0; i < 5 && container; i++) {
            const text = container.textContent?.toLowerCase() || '';
            if (text.includes('follow') && text.includes('stay up to date')) {
              found = true;
              break;
            }
            container = container.parentElement;
          }
          if (found && container) {
            const label = container.querySelector('label');
            if (label) label.click();
            else input.click();
            return;
          }
        }
      }
    });
  } catch (error) {
  }
}
export async function clickNextOrSubmit(page: Page): Promise<{ success: boolean; isSubmit: boolean }> {
  try {
    const proceedBtnHandle = await page.evaluateHandle(() => {
      const dialogs = Array.from(document.querySelectorAll('.jobs-easy-apply-modal, dialog[open], [role="dialog"]'));
      const isVis = (el: Element) => {
        const h = el as HTMLElement;
        return h.offsetParent !== null || h.offsetWidth > 0 || h.offsetHeight > 0 || h.getClientRects().length > 0;
      };
      const root =
        dialogs.find(el => el.classList.contains('jobs-easy-apply-modal') && isVis(el)) ||
        dialogs.find(el => isVis(el) && ((el as HTMLElement).innerText || el.textContent || '').toLowerCase().includes('apply to')) ||
        dialogs.find(el => isVis(el)) ||
        document;
      const btns = Array.from(root.querySelectorAll('button, a')).filter(b => {
        const el = b as HTMLElement;
        return el.offsetParent !== null || el.getClientRects().length > 0;
      });
      const proceedBtn = btns.find(b => {
        const text = b.textContent?.trim()?.toLowerCase() || '';
        return (
          text === 'next' ||
          text === 'review' ||
          text === 'submit application' ||
          text === 'continue to next step' ||
          text === 'review your application' ||
          text === 'continue applying' ||
          text === 'continue apply'
        );
      });
      return proceedBtn || null;
    });
    const proceedBtn = proceedBtnHandle.asElement() as import('puppeteer-core').ElementHandle<Element> | null;
    if (proceedBtn) {
      const label = await proceedBtn.evaluate(b => b.getAttribute('aria-label') || b.textContent?.trim() || '');
      await proceedBtn.evaluate(b => {
        if (b.tagName.toLowerCase() === 'a') b.removeAttribute('target');
      });
      await proceedBtn.click();
      await delay(WAIT_TIME_AUTO_APPLY);
      if (label.toLowerCase().includes("submit")) {
        // Verify submission succeeded instead of assuming after click
        for (let attempt = 0; attempt < 6; attempt++) {
          const hasErrors = await page.evaluate(() => {
            const errEls = Array.from(
              document.querySelectorAll(
                '.artdeco-inline-feedback--error, [aria-invalid="true"], .fb-dash-form-element--error, [data-test-form-element-error]'
              )
            );
            return errEls.some((el) => {
              const h = el as HTMLElement;
              const style = window.getComputedStyle(h);
              return (
                style.display !== "none" &&
                style.visibility !== "hidden" &&
                (h.offsetParent !== null || h.getClientRects().length > 0) &&
                ((h.textContent || "").trim().length > 0 || h.getAttribute("aria-invalid") === "true")
              );
            });
          }).catch(() => false);
          if (hasErrors) {
            return { success: false, isSubmit: false };
          }

          const verified = await verifyApplicationSubmitted(page, {
            extraSuccessSelectors: ['.jobs-post-apply-confirmation', '.artdeco-modal__header'],
          });
          if (verified.verified && !verified.reason.includes(".artdeco-modal__header")) {
            return { success: true, isSubmit: true };
          }

          // Check specifically for explicit LinkedIn post-apply confirmation text
          const modalConfirmed = await page.evaluate(() => {
            const t = (document.body?.innerText || "").toLowerCase();
            return (
              t.includes("your application was sent") ||
              t.includes("application submitted") ||
              t.includes("application sent")
            );
          }).catch(() => false);
          if (modalConfirmed) {
            return { success: true, isSubmit: true };
          }

          await delay(500);
        }

        console.warn("[LinkedIn AutoApply] Clicked Submit but could not verify application confirmation.");
        return { success: false, isSubmit: false };
      }
      return { success: true, isSubmit: false };
    }
    return { success: false, isSubmit: false };
  } catch (error) {
    return { success: false, isSubmit: false };
  }
}

export async function isStepReadyToProceed(page: Page): Promise<{ ready: boolean; hasErrors: boolean }> {
  try {
    return await page.evaluate(() => {
      const dialogs = Array.from(document.querySelectorAll('.jobs-easy-apply-modal, dialog[open], [role="dialog"]'));
      const isVis = (el: Element) => {
        const h = el as HTMLElement;
        return h.offsetParent !== null || h.offsetWidth > 0 || h.offsetHeight > 0 || h.getClientRects().length > 0;
      };
      const dialog =
        dialogs.find(el => el.classList.contains('jobs-easy-apply-modal') && isVis(el)) ||
        dialogs.find(el => isVis(el) && ((el as HTMLElement).innerText || el.textContent || '').toLowerCase().includes('apply to')) ||
        dialogs.find(el => isVis(el));
      if (!dialog) return { ready: false, hasErrors: false };

      const dialogText = ((dialog as HTMLElement).innerText || dialog.textContent || '').replace(/\s+/g, ' ').trim().toLowerCase();
      if (dialogText.includes('job search safety reminder') || dialogText.includes('continue applying')) {
        return { ready: false, hasErrors: false };
      }

      const hasProceedBtn = Array.from(dialog.querySelectorAll('button, a')).some(b => {
        const el = b as HTMLElement;
        if (el.offsetParent === null && el.getClientRects().length === 0) return false;
        const text = (b.textContent || '').replace(/\s+/g, ' ').trim().toLowerCase();
        return (
          text === 'next' ||
          text === 'review' ||
          text === 'submit application' ||
          text === 'continue to next step' ||
          text === 'review your application'
        );
      });
      if (!hasProceedBtn) return { ready: false, hasErrors: false };

      const root = dialog;

      // 0. If an inline Experience/Education editor card is open (Save / Delete experience / Delete education visible), resolve first
      const hasOpenSubform = Array.from(root.querySelectorAll('button')).some(b => {
        if (!isVis(b)) return false;
        const t = (b.textContent || '').replace(/\s+/g, ' ').trim().toLowerCase();
        return t === 'save' || t === 'delete experience' || t === 'delete education';
      });
      if (hasOpenSubform) return { ready: false, hasErrors: false };

      // 1. Any visible validation errors or invalid fields (legacy + SDUI)
      const errorEls = Array.from(root.querySelectorAll(
        '.artdeco-inline-feedback--error, [aria-invalid="true"], .fb-dash-form-element--error, [data-test-form-element-error], [role="alert"]'
      ));
      let hasErrors = errorEls.some(el => isVis(el) && ((el.textContent || '').trim().length > 0 || el.getAttribute('aria-invalid') === 'true'));
      if (!hasErrors) {
        hasErrors = Array.from(root.querySelectorAll('p, span')).some(el => {
          if (!isVis(el) || el.querySelector('input, select, textarea, label')) return false;
          const t = (el.textContent || '').replace(/\s+/g, ' ').trim().toLowerCase();
          return /^(?:invalid\b|please enter\b|this field is required|enter a\b|must be\b|select a valid)/.test(t);
        });
      }
      if (hasErrors) return { ready: false, hasErrors: true };

      // 2. Any required text/number/email/tel inputs that are empty
      const inputs = Array.from(root.querySelectorAll<HTMLInputElement | HTMLTextAreaElement>(
        'input:not([type="hidden"]), textarea'
      ));

      for (const input of inputs) {
        if (input instanceof HTMLInputElement && input.type === 'radio') continue;

        const labelText = (
          input.getAttribute('aria-label') ||
          input.closest('label')?.textContent ||
          input.closest('.fb-dash-form-element, .jobs-easy-apply-form-element, [componentkey*="easyApplyFieldFocus"]')?.textContent ||
          ''
        );

        if (input instanceof HTMLInputElement && input.type === 'checkbox') {
          if (input.closest('fieldset, [role="radiogroup"], [role="group"]')) continue;
          if (/follow\s+.*stay\s+up\s+to\s+date/i.test(labelText)) continue;
          const isReqCb = (
            input.required ||
            input.getAttribute('aria-required') === 'true' ||
            labelText.includes('*') ||
            labelText.toLowerCase().includes('required')
          );
          if (isReqCb && !input.checked) {
            return { ready: false, hasErrors: false };
          }
          continue;
        }

        const isReq = (
          input.required ||
          input.getAttribute('aria-required') === 'true' ||
          labelText.includes('*') ||
          labelText.toLowerCase().includes('required')
        );

        if (isReq && !input.value?.trim()) {
          return { ready: false, hasErrors: false };
        }
      }

      // 3. Any required select elements without a valid choice
      const selects = Array.from(root.querySelectorAll<HTMLSelectElement>('select'));
      for (const sel of selects) {
        const labelText = (
          sel.getAttribute('aria-label') ||
          sel.closest('label')?.textContent ||
          sel.closest('.fb-dash-form-element, .jobs-easy-apply-form-element, [componentkey*="easyApplyFieldFocus"]')?.textContent ||
          ''
        );
        const isReq = (
          sel.required ||
          sel.getAttribute('aria-required') === 'true' ||
          labelText.includes('*') ||
          labelText.toLowerCase().includes('required')
        );
        if (isReq) {
          const val = sel.value?.trim().toLowerCase() || '';
          const txt = sel.options[sel.selectedIndex]?.text.trim().toLowerCase() || '';
          if (!val || val === 'select an option' || val === 'select' || txt === 'select an option' || txt === 'select') {
            return { ready: false, hasErrors: false };
          }
        }
      }

      // 4. Any required fieldsets or radio groups with no option selected
      const fieldsets = Array.from(root.querySelectorAll('fieldset, [role="radiogroup"]'));
      for (const fs of fieldsets) {
        const text = fs.textContent || '';
        const isReq = (
          fs.getAttribute('aria-required') === 'true' ||
          fs.querySelector('legend')?.textContent?.includes('*') ||
          text.includes('*') ||
          text.toLowerCase().includes('required')
        );
        if (isReq) {
          const checked = fs.querySelector('input[type="radio"]:checked, input[type="checkbox"]:checked');
          if (!checked) return { ready: false, hasErrors: false };
        }
      }

      // 5. Any required custom dropdowns without a valid choice
      const customDropdowns = Array.from(root.querySelectorAll<HTMLElement>(
        'button[role="combobox"], div[role="combobox"], button[aria-haspopup="listbox"]'
      ));
      for (const dd of customDropdowns) {
        if (dd.querySelector('input, select, textarea')) continue;
        const containerText = (
          dd.getAttribute('aria-label') ||
          dd.closest('.fb-dash-form-element, .jobs-easy-apply-form-element, [componentkey*="easyApplyFieldFocus"]')?.textContent ||
          ''
        );
        const isReq = (
          dd.getAttribute('aria-required') === 'true' ||
          containerText.includes('*') ||
          containerText.toLowerCase().includes('required')
        );
        if (isReq) {
          const t = (dd.textContent || '').replace(/\s+/g, ' ').trim().toLowerCase();
          if (!t || t === 'select' || t === 'select an option' || t === 'choose' || t === 'choose an option') {
            return { ready: false, hasErrors: false };
          }
        }
      }

      return { ready: true, hasErrors: false };
    });
  } catch (e) {
    return { ready: false, hasErrors: false };
  }
}

