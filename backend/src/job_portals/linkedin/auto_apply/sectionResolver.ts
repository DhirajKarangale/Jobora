import { type ElementHandle, type Page } from "puppeteer-core";
import { setTimeout as delay } from "node:timers/promises";
import { WAIT_TIME_AUTO_APPLY } from "../../../utils/constants.ts";
import { clickNextOrSubmit } from "./navigation.ts";
import { fillTextInput } from "./questions.ts";

export interface SectionConfig {
  label: string;
  headingRegexStr: string;
  deleteBtnText: string;
  addBtnKeywords: string[];
  editBtnAriaToken: string;
  fillAndSaveOpenForm: (page: Page) => Promise<boolean>;
}

export interface SectionState {
  isStep: boolean;
  hasErrors: boolean;
  hasOpenForm: boolean;
  hasDeleteBtn: boolean;
  hasSaveBtn: boolean;
  hasAddBtn: boolean;
  visibleEditCount: number;
  requiresAtLeastOne: boolean;
}

/**
 * Inspects the visible Easy Apply dialog to determine whether we are on the configured
 * profile section step (Work Experience / Education) and captures its form/error state.
 */
export async function getSectionState(page: Page, cfg: SectionConfig): Promise<SectionState> {
  const empty: SectionState = {
    isStep: false,
    hasErrors: false,
    hasOpenForm: false,
    hasDeleteBtn: false,
    hasSaveBtn: false,
    hasAddBtn: false,
    visibleEditCount: 0,
    requiresAtLeastOne: false,
  };

  try {
    return await page.evaluate((config) => {
      const normalize = (s: string) => s.replace(/\s+/g, " ").trim().toLowerCase();
      const isVis = (el: Element): boolean => {
        const h = el as HTMLElement;
        return h.offsetParent !== null || h.offsetWidth > 0 || h.offsetHeight > 0 || h.getClientRects().length > 0;
      };

      const dialogs = Array.from(document.querySelectorAll('.jobs-easy-apply-modal, dialog[open], [role="dialog"]'));
      const root =
        dialogs.find(el => el.classList.contains('jobs-easy-apply-modal') && isVis(el)) ||
        dialogs.find(el => isVis(el) && (((el as HTMLElement).innerText || el.textContent || '').toLowerCase().includes('apply to'))) ||
        dialogs.find(el => isVis(el));

      if (!root) {
        return {
          isStep: false,
          hasErrors: false,
          hasOpenForm: false,
          hasDeleteBtn: false,
          hasSaveBtn: false,
          hasAddBtn: false,
          visibleEditCount: 0,
          requiresAtLeastOne: false,
        };
      }

      const headingRe = new RegExp(config.headingRegexStr, 'i');
      const headings = Array.from(root.querySelectorAll('h1, h2, h3, h4, legend, [role="heading"]')).filter(isVis);
      const hasHeader = headings.some(el => headingRe.test(normalize(el.textContent || '')));
      const isReviewScreen = headings.some(el => normalize(el.textContent || '').includes('review your application'));

      const buttons = Array.from(root.querySelectorAll('button')).filter(isVis);
      const hasDeleteBtn = buttons.some(b => {
        const t = normalize(b.textContent || '');
        return t === config.deleteBtnText || t.includes(config.deleteBtnText);
      });
      const hasAddBtn = buttons.some(b => {
        const t = normalize(b.textContent || '');
        return config.addBtnKeywords.some(k => t === k || t.includes(k));
      });
      const hasSaveBtn = buttons.some(b => normalize(b.textContent || '') === 'save');

      const ariaEditBtns = buttons.filter(b => {
        const aria = (b.getAttribute('aria-label') || '').toLowerCase();
        return aria.includes('edit') && aria.includes(config.editBtnAriaToken);
      });

      const isStep = !isReviewScreen
        ? (hasHeader || hasDeleteBtn || hasAddBtn || ariaEditBtns.length > 0)
        : (hasDeleteBtn || hasSaveBtn);

      if (!isStep) {
        return {
          isStep: false,
          hasErrors: false,
          hasOpenForm: false,
          hasDeleteBtn: false,
          hasSaveBtn: false,
          hasAddBtn: false,
          visibleEditCount: 0,
          requiresAtLeastOne: false,
        };
      }

      let visibleEditCount = ariaEditBtns.length;
      if (visibleEditCount === 0 && !isReviewScreen) {
        const pencilBtns = buttons.filter(b => {
          const aria = (b.getAttribute('aria-label') || '').toLowerCase();
          if (aria.includes('contact') || aria.includes('resume')) return false;
          return b.querySelector('svg#pencil-outline-medium, svg[id*="pencil"]') !== null;
        });
        visibleEditCount = pencilBtns.length;
      }

      const hasOpenForm = hasDeleteBtn || hasSaveBtn;
      const allText = (((root as HTMLElement).innerText ?? root.textContent) || '').replace(/\s+/g, ' ').trim().toLowerCase();
      const requiresAtLeastOne = /\(\s*[1-9]\d*\s+required\s*\)|\(\s*required\s*\)|at\s+least\s+1|minimum\s+(?:of\s+)?1/i.test(allText);

      const errorPhrases = [
        'this field is required',
        'please enter a valid',
        'select a valid',
        'please fix the errors',
        'enter a valid date',
        'check the highlighted fields',
        'invalid input',
        'please add at least',
        'at least 1'
      ];
      const hasErrorText = errorPhrases.some(phrase => allText.includes(phrase));

      const errorEls = Array.from(root.querySelectorAll(
        '.artdeco-inline-feedback--error, [aria-invalid="true"], [role="alert"], [data-testid*="error"], .fb-dash-form-element--error, [data-test-form-element-error]'
      ));
      const hasErrorEl = errorEls.some(el => isVis(el) && (el.getAttribute('aria-invalid') === 'true' || (el.textContent || '').trim().length > 0));

      const missingRequiredWhenZero = requiresAtLeastOne && visibleEditCount === 0;
      const hasErrors = hasErrorText || hasErrorEl || hasOpenForm || missingRequiredWhenZero;

      return {
        isStep,
        hasErrors,
        hasOpenForm,
        hasDeleteBtn,
        hasSaveBtn,
        hasAddBtn,
        visibleEditCount,
        requiresAtLeastOne,
      };
    }, cfg);
  } catch {
    return empty;
  }
}

/**
 * Clicks "Add ..." or the last Edit button for the configured section so an inline form is open.
 */
async function openSectionEditor(page: Page, cfg: SectionConfig): Promise<boolean> {
  try {
    const clicked = await page.evaluate((config) => {
      const normalize = (s: string) => s.replace(/\s+/g, " ").trim().toLowerCase();
      const isVis = (el: Element): boolean => {
        const h = el as HTMLElement;
        return h.offsetParent !== null || h.offsetWidth > 0 || h.offsetHeight > 0 || h.getClientRects().length > 0;
      };
      const dialogs = Array.from(document.querySelectorAll('.jobs-easy-apply-modal, dialog[open], [role="dialog"]'));
      const root =
        dialogs.find(el => el.classList.contains('jobs-easy-apply-modal') && isVis(el)) ||
        dialogs.find(el => isVis(el) && (((el as HTMLElement).innerText || el.textContent || '').toLowerCase().includes('apply to'))) ||
        dialogs.find(el => isVis(el));
      if (!root) return false;

      const buttons = Array.from(root.querySelectorAll<HTMLElement>('button')).filter(isVis);

      // Prefer Edit button on an existing card first; fall back to Add button when no cards exist
      let editBtns = buttons.filter(b => {
        const aria = (b.getAttribute('aria-label') || '').toLowerCase();
        return aria.includes('edit') && aria.includes(config.editBtnAriaToken);
      });
      if (editBtns.length === 0) {
        editBtns = buttons.filter(b => {
          const aria = (b.getAttribute('aria-label') || '').toLowerCase();
          if (aria.includes('contact') || aria.includes('resume')) return false;
          return b.querySelector('svg#pencil-outline-medium, svg[id*="pencil"]') !== null;
        });
      }

      const targetBtn = editBtns.length > 0
        ? editBtns[editBtns.length - 1]
        : buttons.find(b => {
            const t = normalize(b.textContent || '');
            return config.addBtnKeywords.some(k => t === k || t.includes(k));
          });

      if (!targetBtn) return false;
      targetBtn.scrollIntoView({ behavior: 'instant', block: 'center' });
      targetBtn.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true }));
      targetBtn.dispatchEvent(new MouseEvent('mouseup', { bubbles: true, cancelable: true }));
      targetBtn.click();
      return true;
    }, cfg);

    if (!clicked) return false;

    for (let i = 0; i < 6; i++) {
      await delay(350);
      const state = await getSectionState(page, cfg);
      if (state.hasOpenForm) return true;
    }
    return true;
  } catch {
    return false;
  }
}

/**
 * Deletes the currently open (or last collapsed) section entry and confirms the "Remove" dialog.
 */
export async function removeLastSectionEntry(page: Page, cfg: SectionConfig): Promise<boolean> {
  try {
    const beforeState = await getSectionState(page, cfg);

    // 1. Check if the section's "Delete ..." button is already visible
    let deleteClicked = await page.evaluate((delText) => {
      const normalize = (s: string) => s.replace(/\s+/g, " ").trim().toLowerCase();
      const isVis = (el: Element): boolean => {
        const h = el as HTMLElement;
        return h.offsetParent !== null || h.offsetWidth > 0 || h.offsetHeight > 0 || h.getClientRects().length > 0;
      };
      const dialogs = Array.from(document.querySelectorAll('.jobs-easy-apply-modal, dialog[open], [role="dialog"]'));
      const root =
        dialogs.find(el => el.classList.contains('jobs-easy-apply-modal') && isVis(el)) ||
        dialogs.find(el => isVis(el) && (((el as HTMLElement).innerText || el.textContent || '').toLowerCase().includes('apply to'))) ||
        dialogs.find(el => isVis(el));
      if (!root) return false;

      const delBtn = Array.from(root.querySelectorAll<HTMLElement>('button')).find(b => {
        if (!isVis(b)) return false;
        const text = normalize(b.textContent || '');
        return text === delText || text.includes(delText);
      });
      if (!delBtn) return false;

      delBtn.scrollIntoView({ behavior: 'instant', block: 'center' });
      delBtn.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true }));
      delBtn.dispatchEvent(new MouseEvent('mouseup', { bubbles: true, cancelable: true }));
      delBtn.click();
      return true;
    }, cfg.deleteBtnText);

    // 2. If not open yet, click the last Edit button to reveal "Delete ..."
    if (!deleteClicked) {
      const opened = await openSectionEditor(page, cfg);
      if (!opened) {
        console.log(`[LinkedIn AutoApply] No ${cfg.label.toLowerCase()} edit or delete button found.`);
        return false;
      }

      for (let attempt = 0; attempt < 6; attempt++) {
        await delay(400);
        deleteClicked = await page.evaluate((delText) => {
          const normalize = (s: string) => s.replace(/\s+/g, " ").trim().toLowerCase();
          const isVis = (el: Element): boolean => {
            const h = el as HTMLElement;
            return h.offsetParent !== null || h.offsetWidth > 0 || h.offsetHeight > 0 || h.getClientRects().length > 0;
          };
          const dialogs = Array.from(document.querySelectorAll('.jobs-easy-apply-modal, dialog[open], [role="dialog"]'));
          const root =
            dialogs.find(el => el.classList.contains('jobs-easy-apply-modal') && isVis(el)) ||
            dialogs.find(el => isVis(el) && (((el as HTMLElement).innerText || el.textContent || '').toLowerCase().includes('apply to'))) ||
            dialogs.find(el => isVis(el));
          if (!root) return false;

          const delBtn = Array.from(root.querySelectorAll<HTMLElement>('button')).find(b => {
            if (!isVis(b)) return false;
            const text = normalize(b.textContent || '');
            return text === delText || text.includes(delText);
          });
          if (!delBtn) return false;

          delBtn.scrollIntoView({ behavior: 'instant', block: 'center' });
          delBtn.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true }));
          delBtn.dispatchEvent(new MouseEvent('mouseup', { bubbles: true, cancelable: true }));
          delBtn.click();
          return true;
        }, cfg.deleteBtnText);
        if (deleteClicked) break;
      }

      if (!deleteClicked) {
        console.log(`[LinkedIn AutoApply] Failed to click '${cfg.deleteBtnText}' after expanding.`);
        return false;
      }
    }

    // 3. Poll strictly inside the "Remove from your application?" dialog and click visible "Remove"
    let removeConfirmed = false;
    for (let attempt = 0; attempt < 8; attempt++) {
      await delay(450);
      removeConfirmed = await page.evaluate(() => {
        const normalize = (s: string) => s.replace(/\s+/g, " ").trim().toLowerCase();
        const isVis = (el: Element): boolean => {
          const h = el as HTMLElement;
          return h.offsetParent !== null || h.offsetWidth > 0 || h.offsetHeight > 0 || h.getClientRects().length > 0;
        };

        const confirmContainers = Array.from(
          document.querySelectorAll('dialog[open], [role="dialog"], [role="alertdialog"]')
        ).filter(d => {
          if (!isVis(d)) return false;
          const t = normalize(((d as HTMLElement).innerText ?? d.textContent) || '');
          return t.includes('remove from your application') || t.includes('will not affect your linkedin profile');
        });

        for (const modal of confirmContainers) {
          const removeBtn = Array.from(modal.querySelectorAll<HTMLElement>('button')).find(b => {
            return isVis(b) && normalize(b.textContent || '') === 'remove';
          });
          if (removeBtn) {
            removeBtn.scrollIntoView({ behavior: 'instant', block: 'center' });
            removeBtn.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true }));
            removeBtn.dispatchEvent(new MouseEvent('mouseup', { bubbles: true, cancelable: true }));
            removeBtn.click();
            return true;
          }
        }
        return false;
      });
      if (removeConfirmed) break;
    }

    if (!removeConfirmed) {
      console.log("[LinkedIn AutoApply] Remove confirmation button not found in popup.");
      return false;
    }

    await delay(WAIT_TIME_AUTO_APPLY);
    const afterState = await getSectionState(page, cfg);
    const beforeTotal = beforeState.visibleEditCount + (beforeState.hasOpenForm ? 1 : 0);
    const afterTotal = afterState.visibleEditCount + (afterState.hasOpenForm ? 1 : 0);
    console.log(`[LinkedIn AutoApply] Successfully removed ${cfg.label.toLowerCase()} entry (entries: ${beforeTotal} -> ${afterTotal}).`);
    return !afterState.isStep || afterTotal < beforeTotal || (beforeState.hasOpenForm && !afterState.hasOpenForm);
  } catch (error) {
    console.error(`[LinkedIn AutoApply] Error removing ${cfg.label.toLowerCase()}:`, error);
    return false;
  }
}

/**
 * Finds the first visible empty or errored text/textarea input matching one of the label patterns and fills it.
 */
export async function fillSectionTextField(
  page: Page,
  matcherRegexStr: string,
  value: string,
  options?: { isTypeahead?: boolean; forceOverwrite?: boolean }
): Promise<boolean> {
  const handle = await page.evaluateHandle((reStr, forceOverwrite) => {
    const normalize = (s: string) => s.replace(/\s+/g, " ").trim().toLowerCase();
    const isVis = (el: Element): boolean => {
      const h = el as HTMLElement;
      return h.offsetParent !== null || h.offsetWidth > 0 || h.offsetHeight > 0 || h.getClientRects().length > 0;
    };
    const dialogs = Array.from(document.querySelectorAll('.jobs-easy-apply-modal, dialog[open], [role="dialog"]'));
    const root =
      dialogs.find(el => el.classList.contains('jobs-easy-apply-modal') && isVis(el)) ||
      dialogs.find(el => isVis(el) && (((el as HTMLElement).innerText || el.textContent || '').toLowerCase().includes('apply to'))) ||
      dialogs.find(el => isVis(el));
    if (!root) return null;

    const re = new RegExp(reStr, 'i');
    const fields = Array.from(root.querySelectorAll<HTMLInputElement | HTMLTextAreaElement>(
      'input:not([type="hidden"]):not([type="radio"]):not([type="checkbox"]), textarea'
    )).filter(isVis);

    for (const el of fields) {
      const texts: string[] = [];
      const aria = el.getAttribute('aria-label');
      if (aria) texts.push(aria);
      if (el.id) {
        const lbl = root.querySelector(`label[for="${CSS.escape(el.id)}"]`) || document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
        if (lbl?.textContent) texts.push(lbl.textContent);
      }
      const container = el.closest('.fb-dash-form-element, .jobs-easy-apply-form-element, [data-test-form-element], [componentkey*="easyApplyFieldFocus"]');
      if (container?.textContent) texts.push(container.textContent);
      if (el.parentElement?.parentElement?.textContent) texts.push(el.parentElement.parentElement.textContent);

      const combined = normalize(texts.join(' '));
      if (!re.test(combined)) continue;

      const hasInvalid =
        el.getAttribute('aria-invalid') === 'true' ||
        Boolean(container?.querySelector('.artdeco-inline-feedback--error, [role="alert"], [data-test-form-element-error]'));

      if (forceOverwrite || hasInvalid || !el.value?.trim()) {
        return el;
      }
    }
    return null;
  }, matcherRegexStr, options?.forceOverwrite ?? false);

  const elHandle = handle.asElement() as ElementHandle<Element> | null;
  if (!elHandle) return false;

  const meta = await elHandle.evaluate(el => ({
    id: el.id || '',
    type: (el as HTMLInputElement).type || '',
    isCombobox: el.getAttribute('role') === 'combobox' || el.getAttribute('aria-autocomplete') === 'list',
  }));
  await fillTextInput(page, elHandle, value, {
    id: meta.id,
    type: meta.type,
    isCombobox: options?.isTypeahead ?? meta.isCombobox,
  });
  return true;
}

/**
 * Selects an option in a <select> inside the open section form matching labelRegexStr (if empty or errored).
 */
export async function fillSectionSelectByLabel(
  page: Page,
  matcherRegexStr: string,
  preferredValues: string[],
  forceOverwrite = false
): Promise<boolean> {
  return await page.evaluate((reStr, prefs, overwrite) => {
    const normalize = (s: string) => s.replace(/\s+/g, " ").trim().toLowerCase();
    const isVis = (el: Element): boolean => {
      const h = el as HTMLElement;
      return h.offsetParent !== null || h.offsetWidth > 0 || h.offsetHeight > 0 || h.getClientRects().length > 0;
    };
    const dialogs = Array.from(document.querySelectorAll('.jobs-easy-apply-modal, dialog[open], [role="dialog"]'));
    const root =
      dialogs.find(el => el.classList.contains('jobs-easy-apply-modal') && isVis(el)) ||
      dialogs.find(el => isVis(el) && (((el as HTMLElement).innerText || el.textContent || '').toLowerCase().includes('apply to'))) ||
      dialogs.find(el => isVis(el));
    if (!root) return false;

    const re = new RegExp(reStr, 'i');
    const selects = Array.from(root.querySelectorAll<HTMLSelectElement>('select')).filter(s => isVis(s) && !s.disabled);
    let updated = false;

    for (const sel of selects) {
      const texts: string[] = [];
      const aria = sel.getAttribute('aria-label');
      if (aria) texts.push(aria);
      if (sel.id) {
        const lbl = root.querySelector(`label[for="${CSS.escape(sel.id)}"]`) || document.querySelector(`label[for="${CSS.escape(sel.id)}"]`);
        if (lbl?.textContent) texts.push(lbl.textContent);
      }
      const container = sel.closest('.fb-dash-form-element, .jobs-easy-apply-form-element, [data-test-form-element], [componentkey*="easyApplyFieldFocus"]');
      if (container?.textContent) texts.push(container.textContent);
      if (sel.parentElement?.parentElement?.textContent) texts.push(sel.parentElement.parentElement.textContent);

      if (!re.test(normalize(texts.join(' ')))) continue;

      const curVal = sel.value?.trim().toLowerCase() || '';
      const curTxt = sel.options[sel.selectedIndex]?.text?.trim().toLowerCase() || '';
      const isEmpty = !curVal || curTxt === 'select an option' || curTxt === 'select' || curTxt === 'month' || curTxt === 'year';
      const hasInvalid =
        sel.getAttribute('aria-invalid') === 'true' ||
        Boolean(container?.querySelector('.artdeco-inline-feedback--error, [role="alert"], [data-test-form-element-error]'));
      if (!overwrite && !isEmpty && !hasInvalid) continue;

      const validOpts = Array.from(sel.options).filter(o => {
        const t = o.text.trim().toLowerCase();
        return !o.disabled && o.value.trim() !== '' && t !== 'select' && t !== 'select an option' && t !== 'choose an option';
      });
      if (validOpts.length === 0) continue;

      let chosen: HTMLOptionElement | undefined;
      for (const p of prefs) {
        const tgt = p.trim().toLowerCase();
        chosen =
          validOpts.find(o => o.text.trim().toLowerCase() === tgt || o.value.trim().toLowerCase() === tgt) ||
          validOpts.find(o => o.text.trim().toLowerCase().includes(tgt));
        if (chosen) break;
      }
      if (!chosen) chosen = validOpts[0];

      const setter = Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, 'value')?.set;
      if (setter) setter.call(sel, chosen.value);
      else sel.value = chosen.value;
      sel.dispatchEvent(new Event('input', { bubbles: true }));
      sel.dispatchEvent(new Event('change', { bubbles: true }));
      updated = true;
    }
    return updated;
  }, matcherRegexStr, preferredValues, forceOverwrite);
}

/**
 * Sets Month / Year <select> controls (identified from their options) and optionally checks "currently work/study here".
 */
export async function fillSectionDateControls(
  page: Page,
  startMonthVal: string,
  startYearVal: string,
  endMonthVal: string,
  endYearVal: string,
  checkCurrentlyHere: boolean
): Promise<void> {
  if (checkCurrentlyHere) {
    await page.evaluate(() => {
      const isVis = (el: Element): boolean => {
        const h = el as HTMLElement;
        return h.offsetParent !== null || h.offsetWidth > 0 || h.offsetHeight > 0 || h.getClientRects().length > 0;
      };
      const dialogs = Array.from(document.querySelectorAll('.jobs-easy-apply-modal, dialog[open], [role="dialog"]'));
      const root =
        dialogs.find(el => el.classList.contains('jobs-easy-apply-modal') && isVis(el)) ||
        dialogs.find(el => isVis(el) && (((el as HTMLElement).innerText || el.textContent || '').toLowerCase().includes('apply to'))) ||
        dialogs.find(el => isVis(el));
      if (!root) return;

      const cbs = Array.from(root.querySelectorAll<HTMLInputElement>('input[type="checkbox"]')).filter(isVis);
      for (const cb of cbs) {
        const aria = (cb.getAttribute('aria-label') || '').toLowerCase();
        const label = (cb.closest('label')?.textContent || cb.parentElement?.textContent || '').toLowerCase();
        if (aria.includes('currently') || label.includes('currently')) {
          if (!cb.checked) cb.click();
          break;
        }
      }
    });
    await delay(300);
  }

  await page.evaluate((sMonth, sYear, eMonth, eYear) => {
    const isVis = (el: Element): boolean => {
      const h = el as HTMLElement;
      return h.offsetParent !== null || h.offsetWidth > 0 || h.offsetHeight > 0 || h.getClientRects().length > 0;
    };
    const dialogs = Array.from(document.querySelectorAll('.jobs-easy-apply-modal, dialog[open], [role="dialog"]'));
    const root =
      dialogs.find(el => el.classList.contains('jobs-easy-apply-modal') && isVis(el)) ||
      dialogs.find(el => isVis(el) && (((el as HTMLElement).innerText || el.textContent || '').toLowerCase().includes('apply to'))) ||
      dialogs.find(el => isVis(el));
    if (!root) return;

    const selects = Array.from(root.querySelectorAll<HTMLSelectElement>('select')).filter(s => isVis(s) && !s.disabled);
    const monthSelects: HTMLSelectElement[] = [];
    const yearSelects: HTMLSelectElement[] = [];

    for (const sel of selects) {
      const optTexts = Array.from(sel.options).map(o => o.text.trim().toLowerCase());
      if (optTexts.some(t => t === 'january') && optTexts.some(t => t === 'december')) {
        monthSelects.push(sel);
      } else if (optTexts.some(t => /^(?:19|20)\d{2}$/.test(t))) {
        yearSelects.push(sel);
      }
    }

    const setSelect = (sel: HTMLSelectElement, targetVal: string) => {
      const cur = sel.value?.trim() || '';
      const hasInvalid = sel.getAttribute('aria-invalid') === 'true';
      if (cur && !hasInvalid) return;

      const opt =
        Array.from(sel.options).find(o => o.value === targetVal || o.text.trim().toLowerCase() === targetVal.toLowerCase()) ||
        Array.from(sel.options).find(o => !o.disabled && o.value.trim() !== '');
      if (!opt) return;

      const setter = Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, 'value')?.set;
      if (setter) setter.call(sel, opt.value);
      else sel.value = opt.value;
      sel.dispatchEvent(new Event('input', { bubbles: true }));
      sel.dispatchEvent(new Event('change', { bubbles: true }));
    };

    if (monthSelects[0]) setSelect(monthSelects[0], sMonth);
    if (monthSelects[1]) setSelect(monthSelects[1], eMonth);
    if (yearSelects[0]) setSelect(yearSelects[0], sYear);
    if (yearSelects[1]) setSelect(yearSelects[1], eYear);
  }, startMonthVal, startYearVal, endMonthVal, endYearVal);
}

/**
 * Clicks the visible "Save" button inside the section editor and waits briefly for the form to collapse.
 */
export async function clickSectionSave(page: Page): Promise<boolean> {
  const clicked = await page.evaluate(() => {
    const normalize = (s: string) => s.replace(/\s+/g, " ").trim().toLowerCase();
    const isVis = (el: Element): boolean => {
      const h = el as HTMLElement;
      return h.offsetParent !== null || h.offsetWidth > 0 || h.offsetHeight > 0 || h.getClientRects().length > 0;
    };
    const dialogs = Array.from(document.querySelectorAll('.jobs-easy-apply-modal, dialog[open], [role="dialog"]'));
    const root =
      dialogs.find(el => el.classList.contains('jobs-easy-apply-modal') && isVis(el)) ||
      dialogs.find(el => isVis(el) && (((el as HTMLElement).innerText || el.textContent || '').toLowerCase().includes('apply to'))) ||
      dialogs.find(el => isVis(el));
    if (!root) return false;

    const saveBtn = Array.from(root.querySelectorAll<HTMLElement>('button')).find(b => {
      return isVis(b) && normalize(b.textContent || '') === 'save';
    });
    if (!saveBtn) return false;

    saveBtn.scrollIntoView({ behavior: 'instant', block: 'center' });
    saveBtn.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true }));
    saveBtn.dispatchEvent(new MouseEvent('mouseup', { bubbles: true, cancelable: true }));
    saveBtn.click();
    return true;
  });

  if (!clicked) return false;

  for (let i = 0; i < 6; i++) {
    await delay(400);
    const saveStillVisible = await page.evaluate(() => {
      const normalize = (s: string) => s.replace(/\s+/g, " ").trim().toLowerCase();
      const isVis = (el: Element): boolean => {
        const h = el as HTMLElement;
        return h.offsetParent !== null || h.offsetWidth > 0 || h.offsetHeight > 0 || h.getClientRects().length > 0;
      };
      const dialogs = Array.from(document.querySelectorAll('.jobs-easy-apply-modal, dialog[open], [role="dialog"]'));
      const root =
        dialogs.find(el => el.classList.contains('jobs-easy-apply-modal') && isVis(el)) ||
        dialogs.find(el => isVis(el) && (((el as HTMLElement).innerText || el.textContent || '').toLowerCase().includes('apply to'))) ||
        dialogs.find(el => isVis(el));
      if (!root) return false;
      return Array.from(root.querySelectorAll<HTMLElement>('button')).some(b => isVis(b) && normalize(b.textContent || '') === 'save');
    });
    if (!saveStillVisible) return true;
  }

  return false;
}

/**
 * Resolves validation errors or open incomplete forms on Work Experience / Education steps:
 * removes duplicate/extra broken cards when >= 2 entries exist, or populates required fields & saves
 * on the remaining (or newly opened) entry so (1 required) never loops down to 0.
 */
export async function resolveSectionErrors(
  page: Page,
  cfg: SectionConfig
): Promise<{ success: boolean; isSubmit: boolean }> {
  const initialState = await getSectionState(page, cfg);
  if (!initialState.isStep || (!initialState.hasErrors && !initialState.hasOpenForm)) {
    return { success: true, isSubmit: false };
  }

  console.log(`[LinkedIn AutoApply] Detected errors in ${cfg.label} section. Resolving...`);

  const maxAttempts = 8;
  let noProgressCount = 0;

  for (let attempt = 0; attempt < maxAttempts; attempt++) {
    const state = await getSectionState(page, cfg);
    if (!state.isStep) {
      console.log(`[LinkedIn AutoApply] Navigated away from ${cfg.label} step.`);
      return { success: true, isSubmit: false };
    }

    if (!state.hasErrors && !state.hasOpenForm) {
      console.log(`[LinkedIn AutoApply] All ${cfg.label} errors resolved!`);
      return { success: true, isSubmit: false };
    }

    const totalEntries = state.visibleEditCount + (state.hasOpenForm ? 1 : 0);
    const shouldFillInsteadOfDelete =
      state.visibleEditCount === 0 ||
      totalEntries <= 1 ||
      attempt >= 5;

    let actionTaken = false;

    if (!shouldFillInsteadOfDelete && totalEntries >= 2) {
      actionTaken = await removeLastSectionEntry(page, cfg);
    }

    if (!actionTaken) {
      if (!state.hasOpenForm) {
        await openSectionEditor(page, cfg);
        await delay(WAIT_TIME_AUTO_APPLY);
      }
      actionTaken = await cfg.fillAndSaveOpenForm(page);
    }

    if (!actionTaken) {
      noProgressCount++;
      if (noProgressCount >= 2) {
        console.log(`[LinkedIn AutoApply] Unable to make further progress resolving ${cfg.label} errors.`);
        break;
      }
      await delay(WAIT_TIME_AUTO_APPLY);
      continue;
    }

    noProgressCount = 0;
    await delay(WAIT_TIME_AUTO_APPLY);

    const postState = await getSectionState(page, cfg);
    if (!postState.isStep) {
      return { success: true, isSubmit: false };
    }

    if (!postState.hasOpenForm && !postState.hasErrors) {
      const { isSubmit } = await clickNextOrSubmit(page);
      if (isSubmit) return { success: true, isSubmit: true };

      await delay(WAIT_TIME_AUTO_APPLY);
      const afterNext = await getSectionState(page, cfg);
      if (!afterNext.isStep || (!afterNext.hasErrors && !afterNext.hasOpenForm)) {
        console.log(`[LinkedIn AutoApply] ${cfg.label} step advanced successfully.`);
        return { success: true, isSubmit: false };
      }
    }
  }

  const finalState = await getSectionState(page, cfg);
  return { success: !finalState.isStep || (!finalState.hasErrors && !finalState.hasOpenForm), isSubmit: false };
}
