import { type Page } from "puppeteer-core";
import { setTimeout as delay } from "node:timers/promises";
import answersConfig from "../../../utils/auto_apply_answers.json" with { type: "json" };
import { WAIT_TIME_AUTO_APPLY } from "../../../utils/constants.ts";

const DEFAULT_HOW_MANY_YEARS_PATTERN =
  '\\bhow\\s*m(?:a?n|n?a)y\\s+(?:y(?:e+a+r+e*s{0,2}|e+r+a*s{0,2}|a+e+r+s{0,2}|r+e+a*s{0,2}|e+a+s|a+r+s{0,2})|yrs?)(?:\\s*\\(\\s*s\\s*\\)|\\/s)?(?=$|[^a-z0-9])';
const HOW_MANY_YEARS_CONFIG = answersConfig.find(
  c => c.numericValue === '2' && c.pattern.startsWith('\\bhow\\s')
);
const HOW_MANY_YEARS_RE = new RegExp(
  HOW_MANY_YEARS_CONFIG?.pattern ?? DEFAULT_HOW_MANY_YEARS_PATTERN,
  'i'
);

const COMFORT_WORD_PATTERN =
  '(?:co(?:m|n)(?:f|p)(?:o|e|i|a)?r?t(?:a|e)?b(?:le|el|al|l)|co(?:m|n)(?:f|p)or?atble|co(?:m|n)(?:f|p)ort(?:a|e)?(?:bale|lbe)|co(?:m|n)(?:f|p)o?tr(?:a|e)?ble|co(?:m|n)(?:f|p)or?able|commfortable|cormfortable|cmfortable)';
const DEFAULT_COMFORTABLE_PATTERN =
  `^(?![\\s\\S]*(?:\\bhow\\s+(?:(?:very|really|well)\\s+)?${COMFORT_WORD_PATTERN}\\b|\\bscale(?:\\s+of)?\\s*1\\s*(?:[-–—]|to)\\s*(?:5|10)\\b|\\bout\\s+of\\s+(?:5|10)\\b|(?<!\\d)1\\s*(?:[-–—]|to)\\s*(?:5|10)\\b(?!\\d|\\s*(?:years?|days?|months?|weeks?|hours?|hrs?|sentences?|words?))|\\b(?:convicted|felony|criminal)\\b))(?:[\\s\\S]*\\b(?:are|were|would|will|could|can|do|did)\\s+(?:(?:you|we)\\s+)?(?:(?:be|being|feel|feeling)\\s+)?(?:(?!not\\b)[a-z0-9'-]+[\\s/]+){0,3}${COMFORT_WORD_PATTERN}\\b|[\\s\\S]*\\b(?:you(?:'re|\\s+are|\\s+feel|\\s+would\\s+be|\\s+will\\s+be))\\s+(?:(?!not\\b)[a-z0-9'-]+[\\s/]+){0,3}${COMFORT_WORD_PATTERN}\\b|^\\s*(?:\\d+[.)]\\s*)?(?:still\\s+)?${COMFORT_WORD_PATTERN}\\s+(?:with|working|in|to|for|using|on|at|about|relocat|commut|travel|remote|hybrid|on-?site|onsite|shift|night|weekend|full-?time|part-?time|contract|joining|starting|under|handling|managing|building|developing|taking|doing|traveling|travelling|moving|attending|reporting|covering|supporting|participating|operating|learning|adopting|adapting|wearing|following)\\b)`;
const COMFORTABLE_CONFIG = answersConfig.find(
  c => c.textValue === 'Yes' && c.pattern.includes('commfortable')
);
const COMFORTABLE_RE = new RegExp(
  COMFORTABLE_CONFIG?.pattern ?? DEFAULT_COMFORTABLE_PATTERN,
  'i'
);

const DEFAULT_WORKED_ON_PATTERN =
  "^(?![\\s\\S]*(?:\\b(?:which|what|where|when|who|why|how\\s+(?:long|many|much|often|well))\\b[^.?!]{0,45}\\b(?:have|did)\\s+you\\b|\\bscale(?:\\s+of)?\\s*1\\s*(?:[-–—]|to)\\s*(?:5|10)\\b|\\bout\\s+of\\s+(?:5|10)\\b|(?<!\\d)1\\s*(?:[-–—]|to)\\s*(?:5|10)\\b(?!\\d|\\s*(?:years?|days?|months?|weeks?|hours?|hrs?|sentences?|words?))|\\b(?:convicted|felony|criminal|embargoed|sanctioned)\\b|\\b(?:worked|wokred|wroked|workd|work)\\s+(?:with|in)\\s+(?:us|(?:this|our|the)\\s+(?:company|organization|organisation|firm|employer))\\b))(?:[\\s\\S]*\\bhave\\s+you\\s+(?:(?!not\\b)[a-z0-9'-]+[\\s/]+){0,3}(?:worked|wokred|wroked|workd)\\s+(?:on|with|in|using|upon|around|across)\\b|[\\s\\S]*\\bdid\\s+you\\s+(?:(?!not\\b)[a-z0-9'-]+[\\s/]+){0,3}work\\s+(?:on|with|in|using|upon|around|across)\\b|^\\s*(?:\\d+[.)]\\s*)?(?:ever\\s+)?(?:worked|wokred|wroked|workd)\\s+(?:on|with|in|using|upon|around|across)\\b)";
const WORKED_ON_CONFIG = answersConfig.find(
  c => c.textValue === 'Yes' && c.pattern.includes('wokred')
);
const WORKED_ON_RE = new RegExp(
  WORKED_ON_CONFIG?.pattern ?? DEFAULT_WORKED_ON_PATTERN,
  'i'
);

function resolveDynamicValue(value: string | undefined): string {
  if (!value) return '';
  if (value === 'DYNAMIC_DATE_30_DAYS') {
    const date = new Date();
    date.setDate(date.getDate() + 30);
    const mm = String(date.getMonth() + 1).padStart(2, '0');
    const dd = String(date.getDate()).padStart(2, '0');
    const yyyy = date.getFullYear();
    return `${mm}/${dd}/${yyyy}`;
  }
  return value;
}

export async function handleTypeaheadSelection(
  page: Page,
  field: import('puppeteer-core').ElementHandle<Element>,
  searchTerm: string
): Promise<boolean> {
  // Wait for dropdown menu / suggestions to render
  await delay(1000);

  // Base term to match (e.g. "pune" from "Pune" or "Pune City, Maharashtra, India")
  const baseTerm = searchTerm.split(/[,/]/)[0].trim().toLowerCase();

  const selected = await page.evaluate((term) => {
    const q = term.toLowerCase().trim();

    // Strategy 1: Standard option selectors
    const standardSelectors = [
      '[role="option"]',
      '.artdeco-typeahead__result',
      '.basic-typeahead__selectable',
      '[data-test-search-result]',
      '.jobs-easy-apply-form-element__search-result',
      'li[data-test-typeahead-result]'
    ];
    const stdOptions = Array.from(document.querySelectorAll<HTMLElement>(standardSelectors.join(', ')));
    const escapedQ = q.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const boundaryRe = new RegExp(`(?:^|[\\s(,/+_-])${escapedQ}(?=$|[\\s),/+_-])`, 'i');
    const exactOpt = stdOptions.find(opt => (opt.textContent || '').toLowerCase().trim() === q);
    if (exactOpt) {
      exactOpt.click();
      return true;
    }
    const wordOpt = stdOptions.find(opt => boundaryRe.test((opt.textContent || '').toLowerCase().trim()));
    if (wordOpt) {
      wordOpt.click();
      return true;
    }
    if (q.length > 3) {
      for (const opt of stdOptions) {
        const text = (opt.textContent || '').toLowerCase().trim();
        if (text.includes(q)) {
          opt.click();
          return true;
        }
      }
    }
    if (stdOptions.length > 0) {
      stdOptions[0].click();
      return true;
    }

    // Strategy 2: Floating dropdown / listbox containers (including SDUI, excluding the form dialog itself)
    const popupContainers = Array.from(document.querySelectorAll<HTMLElement>(
      '[role="listbox"], .artdeco-typeahead__results-list, div[data-testid*="typeahead"], div[data-testid*="dropdown"], div[data-testid*="menu"]'
    ));
    for (const container of popupContainers) {
      const items = Array.from(container.querySelectorAll<HTMLElement>('div, li, p, span, button'));
      for (const item of items) {
        const text = (item.textContent || '').toLowerCase().trim();
        if (text.includes(q) && item.children.length === 0 && item.offsetParent !== null) {
          const clickable = item.closest('li, button, [role="option"]') || item;
          (clickable as HTMLElement).click();
          return true;
        }
      }
    }

    // Strategy 3: Any visible element on screen containing the location name (e.g. "Pune District, Maharashtra, India")
    const allElements = Array.from(document.querySelectorAll<HTMLElement>('div, li, p, span'));
    for (const el of allElements) {
      if (el.children.length <= 1 && el.offsetParent !== null && el.tagName.toLowerCase() !== 'input') {
        const text = (el.textContent || '').toLowerCase().trim();
        if (
          text.includes(q) &&
          (text.includes('maharashtra') || text.includes('india') || text.includes('area') || text.includes('district') || text.includes('city') || text.includes('division'))
        ) {
          if (!el.closest('label') && !el.closest('h1') && !el.closest('h2') && !el.closest('legend') && !el.closest('header')) {
            el.click();
            return true;
          }
        }
      }
    }

    return false;
  }, baseTerm);

  if (selected) {
    await delay(500);
    return true;
  }

  // Original fallback: ArrowDown to highlight first suggestion, then Enter to select
  try {
    await field.press('ArrowDown');
    await delay(300);
    await field.press('Enter');
    await delay(500);
  } catch (err) {
  }

  return false;
}

export async function fillTextInput(
  page: Page,
  field: import('puppeteer-core').ElementHandle<Element>,
  valToType: string,
  info: { isCombobox: boolean; id: string; type: string }
): Promise<void> {
  await field.evaluate((el, val) => {
    const input = el as HTMLInputElement | HTMLTextAreaElement;
    input.scrollIntoView({ behavior: 'instant', block: 'center' });
    input.focus();
    const nativeSetter = Object.getOwnPropertyDescriptor(
      input instanceof HTMLTextAreaElement ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype,
      'value'
    )?.set;
    if (nativeSetter) {
      nativeSetter.call(input, val);
    } else {
      input.value = val;
    }
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.dispatchEvent(new Event('change', { bubbles: true }));
  }, valToType);

  if (info.type !== 'date') {
    try {
      await field.focus();
      await field.evaluate(el => (el as HTMLInputElement | HTMLTextAreaElement).select());
      await field.press('Backspace');
      await field.type(valToType);
    } catch {}
  }

  await field.evaluate((el, val) => {
    const input = el as HTMLInputElement | HTMLTextAreaElement;
    if (input.value !== val) {
      const nativeSetter = Object.getOwnPropertyDescriptor(
        input instanceof HTMLTextAreaElement ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype,
        'value'
      )?.set;
      if (nativeSetter) {
        nativeSetter.call(input, val);
      } else {
        input.value = val;
      }
      input.dispatchEvent(new Event('input', { bubbles: true }));
      input.dispatchEvent(new Event('change', { bubbles: true }));
    }
  }, valToType);

  await delay(350);

  const dropdownOpened = await page.evaluate(() => {
    const popups = document.querySelectorAll(
      '[role="listbox"], [role="option"], .artdeco-typeahead__results-list, .artdeco-typeahead__result, .basic-typeahead__selectable, div[data-testid*="typeahead"]'
    );
    return Array.from(popups).some(el => (el as HTMLElement).offsetParent !== null);
  });

  if (info.isCombobox || info.id.toLowerCase().includes('typeahead') || dropdownOpened) {
    await handleTypeaheadSelection(page, field, valToType);
  }

  await field.evaluate(el => {
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
    el.dispatchEvent(new Event('blur', { bubbles: true }));
  });

  await delay(WAIT_TIME_AUTO_APPLY);
}

async function selectCustomDropdownOption(
  page: Page,
  field: import('puppeteer-core').ElementHandle<Element>,
  textToMatch: string,
  fallbackToMatch?: string,
  preferredOptions?: string[]
): Promise<void> {
  await field.evaluate(el => (el as HTMLElement).scrollIntoView({ behavior: 'instant', block: 'center' }));
  try {
    await field.click();
  } catch {
    await field.evaluate(el => (el as HTMLElement).click());
  }
  await delay(400);

  await page.evaluate((textMatch, fallbackMatch, prefs) => {
    const candidates = Array.from(document.querySelectorAll<HTMLElement>(
      '[role="option"], [role="listbox"] li, [role="listbox"] button, [role="listbox"] [role="menuitem"]'
    )).filter(opt => opt.offsetParent !== null || opt.getClientRects().length > 0);

    const matchTarget = (tgtRaw: string) => {
      const tgt = tgtRaw.trim().toLowerCase();
      if (!tgt) return undefined;
      const exact = candidates.find(o => (o.textContent || '').trim().toLowerCase() === tgt);
      if (exact) return exact;
      const escaped = tgt.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      const boundaryRe = new RegExp(`(?:^|[\\s(,/+_-])${escaped}(?=$|[\\s),/+_-])`, 'i');
      const word = candidates.find(o => boundaryRe.test((o.textContent || '').trim()));
      if (word) return word;
      if (tgt.length > 3) {
        return candidates.find(o => (o.textContent || '').trim().toLowerCase().includes(tgt));
      }
      return undefined;
    };

    let targetOpt: HTMLElement | undefined;
    if (prefs && prefs.length > 0) {
      for (const pref of prefs) {
        targetOpt = matchTarget(pref);
        if (targetOpt) break;
      }
    }
    if (!targetOpt && textMatch) targetOpt = matchTarget(textMatch);
    if (!targetOpt && fallbackMatch) targetOpt = matchTarget(fallbackMatch);
    if (!targetOpt && candidates.length > 0) targetOpt = candidates[0];
    if (targetOpt) targetOpt.click();
  }, textToMatch, fallbackToMatch, preferredOptions);

  await delay(WAIT_TIME_AUTO_APPLY);
}

export async function handleQuestions(page: Page): Promise<boolean> {
  try {
    await page.evaluate(() => {
      if (typeof (window as any).__name === "undefined") {
        (window as any).__name = (target: any) => target;
      }
    }).catch(() => {});

    const dialog = await page.$('.jobs-easy-apply-modal, [role="dialog"], dialog[open]');
    const fieldSelector = 'fieldset, [role="radiogroup"], [data-testid*="radio-group"], select, textarea, input:not([type="hidden"]), button[role="combobox"], div[role="combobox"], button[aria-haspopup="listbox"], div[aria-haspopup="listbox"], [role="button"][aria-haspopup="listbox"]';
    const formFields = dialog ? await dialog.$$(fieldSelector) : await page.$$(fieldSelector);

    for (const field of formFields) {
      // 1. Inspect control status and extract question text in a single evaluated pass
      const info = await page.evaluate(el => {
        const normalize = (s: string) => s.replace(/\s+/g, ' ').trim();
        const tagName = el.tagName.toLowerCase();
        const role = el.getAttribute('role') || '';
        const isFieldsetOrGroup = (
          tagName === 'fieldset' ||
          role === 'radiogroup' ||
          el.hasAttribute('data-test-checkbox-form-component') ||
          (el.getAttribute('data-testid') || '').includes('radio-group')
        );
        const isCustomDropdown = (
          !isFieldsetOrGroup &&
          tagName !== 'input' &&
          tagName !== 'select' &&
          tagName !== 'textarea' &&
          (role === 'combobox' || el.getAttribute('aria-haspopup') === 'listbox') &&
          !el.querySelector('input, select, textarea')
        );

        // Skip wrapper elements like div[role="combobox"] that contain an actual <input>/<select>
        const isWrapperWithInnerControl = (
          !isFieldsetOrGroup &&
          tagName !== 'input' &&
          tagName !== 'select' &&
          tagName !== 'textarea' &&
          !isCustomDropdown
        );

        // Check if field is already filled or selected
        let alreadyFilled = false;
        let currentValue = '';

        if (isFieldsetOrGroup) {
          const checkedInputs = el.querySelectorAll<HTMLInputElement>('input[type="radio"]:checked, input[type="checkbox"]:checked');
          const checkedAria = el.querySelectorAll('[role="radio"][aria-checked="true"], [role="checkbox"][aria-checked="true"]');
          alreadyFilled = checkedInputs.length > 0 || checkedAria.length > 0;
          if (alreadyFilled) currentValue = `${checkedInputs.length + checkedAria.length} option(s) checked`;
        } else if (isCustomDropdown) {
          const btnText = normalize(el.textContent || '');
          const lower = btnText.toLowerCase();
          alreadyFilled = (
            lower !== '' &&
            lower !== 'select' &&
            lower !== 'select an option' &&
            lower !== 'choose' &&
            lower !== 'choose an option'
          );
          currentValue = btnText;
        } else if (tagName === 'select') {
          const sel = el as HTMLSelectElement;
          if (sel.selectedIndex >= 0 && sel.options[sel.selectedIndex]) {
            const optText = sel.options[sel.selectedIndex].text.trim().toLowerCase();
            const optVal = sel.value.trim().toLowerCase();
            alreadyFilled = (
              optText !== '' &&
              optVal !== '' &&
              optText !== 'select an option' &&
              optText !== 'select' &&
              optText !== 'choose an option'
            );
            currentValue = sel.options[sel.selectedIndex].text.trim();
          }
        } else if (tagName === 'input' || tagName === 'textarea') {
          if (el instanceof HTMLInputElement && (el.type === 'radio' || el.type === 'checkbox')) {
            if (el.type === 'radio') {
              const parentGroup = el.closest('fieldset, [role="radiogroup"]');
              const siblingChecked = parentGroup
                ? parentGroup.querySelector('input[type="radio"]:checked') !== null
                : (el.name ? document.querySelector(`input[type="radio"][name="${CSS.escape(el.name)}"]:checked`) !== null : false);
              alreadyFilled = el.checked || siblingChecked;
            } else {
              alreadyFilled = el.checked;
            }
            currentValue = el.checked ? 'checked' : '';
          } else {
            const input = el as HTMLInputElement | HTMLTextAreaElement;
            currentValue = input.value?.trim() || '';
            alreadyFilled = currentValue.length > 0;
          }
        }

        // Extract question text strictly scoped to THIS field's immediate container
        const texts: string[] = [];

        const ariaLabel = el.getAttribute('aria-label');
        if (ariaLabel) texts.push(ariaLabel);

        const ariaLabelledby = el.getAttribute('aria-labelledby');
        if (ariaLabelledby) {
          for (const id of ariaLabelledby.split(/\s+/)) {
            const target = document.getElementById(id);
            if (target?.textContent) texts.push(target.textContent);
          }
        }

        if (el.id) {
          const labelFor = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
          if (labelFor?.textContent) texts.push(labelFor.textContent);
        }

        const parentLabel = el.closest('label');
        if (parentLabel?.textContent) texts.push(parentLabel.textContent);

        if (isFieldsetOrGroup) {
          const legend = el.querySelector('legend');
          if (legend?.textContent) texts.push(legend.textContent);
          const groupPrompts = Array.from(el.querySelectorAll<HTMLElement>('p, h1, h2, h3, h4, span'));
          for (const item of groupPrompts) {
            if (item.closest('label, [role="radio"], [data-test-radio-button]')) continue;
            const t = normalize(item.textContent || '');
            if (
              t.length > 2 &&
              !t.includes('characters') &&
              !/^\d+\/\d+/.test(t) &&
              !texts.some(existing => existing.includes(t))
            ) {
              texts.push(t);
            }
          }
        }

        // Ascend to the single question container; stop before containers with multiple inputs or dialog root
        let curr: HTMLElement | null = el.parentElement;
        while (curr) {
          const isStopBoundary = (
            curr.tagName.toLowerCase() === 'form' ||
            curr.getAttribute('role') === 'dialog' ||
            curr.getAttribute('data-testid') === 'dialog-content' ||
            curr.getAttribute('data-testid') === 'lazy-column' ||
            curr.classList.contains('jobs-easy-apply-modal')
          );
          if (isStopBoundary) break;

          const controlsInside = Array.from(curr.querySelectorAll('input:not([type="hidden"]), select, textarea'));
          const selfRadio = el as HTMLInputElement;
          const allSameRadioGroup =
            controlsInside.length > 1 &&
            selfRadio.type === 'radio' &&
            Boolean(selfRadio.name) &&
            controlsInside.every(c => c instanceof HTMLInputElement && c.type === 'radio' && c.name === selfRadio.name);
          if (controlsInside.length > 1 && !isFieldsetOrGroup && !allSameRadioGroup) {
            break;
          }
          if (isFieldsetOrGroup) {
            const groupCount = curr.querySelectorAll('fieldset, [role="radiogroup"]').length;
            const otherControls = curr.querySelectorAll('select, textarea, input[type="text"], input[type="tel"], input[type="number"], input[type="email"]').length;
            if (groupCount > 1 || otherControls > 0) {
              break;
            }
          }

          const items = Array.from(curr.querySelectorAll<HTMLElement>('p, span, label, legend, h2, h3, h4'));
          for (const item of items) {
            const t = normalize(item.textContent || '');
            if (
              t.length > 2 &&
              !t.includes('characters') &&
              !/^\d+\/\d+/.test(t) &&
              !texts.some(existing => existing.includes(t))
            ) {
              texts.push(t);
            }
          }

          if (
            curr.classList.contains('fb-dash-form-element') ||
            curr.classList.contains('jobs-easy-apply-form-element') ||
            curr.getAttribute('componentkey')?.includes('easyApplyFieldFocus')
          ) {
            break;
          }

          curr = curr.parentElement;
        }

        const inputEl = el as HTMLInputElement;
        const isRequired = (
          inputEl.required ||
          inputEl.getAttribute('aria-required') === 'true' ||
          texts.some(t => t.includes('*') || t.includes('required'))
        );

        // Check if THIS field currently has an error
        let hasError = false;
        if (
          el.getAttribute('aria-invalid') === 'true' ||
          el.classList.contains('artdeco-inline-feedback--error') ||
          el.classList.contains('error')
        ) {
          hasError = true;
        }

        if (!hasError && el.id) {
          const errEl = document.getElementById(`${el.id}-error`);
          if (errEl && (errEl.textContent || '').trim().length > 0) {
            hasError = true;
          }
        }

        if (!hasError) {
          const container = el.closest(
            '.fb-dash-form-element, .jobs-easy-apply-form-element, [data-test-form-element], [componentkey*="easyApplyFieldFocus"], .artdeco-text-input--error'
          );
          if (container) {
            const errorFeedback = container.querySelector(
              '.artdeco-inline-feedback--error, [data-test-form-element-error], [role="alert"]'
            );
            if (errorFeedback && (errorFeedback.textContent || '').trim().length > 0) {
              hasError = true;
            }
            if (!hasError) {
              const errMsg = Array.from(container.querySelectorAll('p, span, div')).find(node => {
                if (node.querySelector('input, select, textarea, label')) return false;
                const t = (node.textContent || '').replace(/\s+/g, ' ').trim().toLowerCase();
                return /^(?:invalid\b|please enter\b|this field is required|enter a\b|must be\b|select a valid)/.test(t);
              });
              if (errMsg) hasError = true;
            }
          }
        }

        return {
          tagName,
          type: inputEl.type || '',
          id: el.id || '',
          isCombobox: el.getAttribute('role') === 'combobox' || el.getAttribute('aria-autocomplete') === 'list',
          isFieldsetOrGroup,
          isCustomDropdown,
          isWrapperWithInnerControl,
          alreadyFilled,
          hasError,
          currentValue,
          questionText: texts.join(' ').toLowerCase(),
          isRequired,
          placeholder: inputEl.placeholder?.toLowerCase() || ''
        };
      }, field);

      if (info.isWrapperWithInnerControl) {
        continue;
      }

      // Rule 1: Never overwrite or re-select pre-filled fields UNLESS they have an error!
      if (info.alreadyFilled && !info.hasError) {
        continue;
      }

      if (!info.questionText) {
        continue;
      }

      if (info.questionText.includes('follow ') && info.questionText.includes('stay up to date')) {
        continue;
      }

      // Rule 2: Match against answersConfig
      const isHowManyYears = HOW_MANY_YEARS_RE.test(info.questionText);
      const matchedConfig = isHowManyYears
        ? (HOW_MANY_YEARS_CONFIG ?? {
            pattern: DEFAULT_HOW_MANY_YEARS_PATTERN,
            numericValue: '2',
            textValue: '2',
            dropdownValue: '2',
            preferredOptions: [
              '2 years and 0 month',
              '2 years and 0 months',
              '2 years',
              '2',
              '2+',
              '2-3',
              '2-4',
              '2 to 4',
              '1-3',
              '1 to 3'
            ]
          })
        : answersConfig.find(c => new RegExp(c.pattern, 'i').test(info.questionText));
      const isYesAnswerOverride =
        !isHowManyYears &&
        Boolean(matchedConfig && (matchedConfig === COMFORTABLE_CONFIG || matchedConfig === WORKED_ON_CONFIG));
      const isPreferredLocation =
        !isYesAnswerOverride &&
        /(?:which\s+location.*applying|preferred.*location|work\s+location|select.*location|choose.*location|location.*prefer|office\s+location|job\s+location)/i.test(info.questionText) &&
        !/(?:authorized|eligible|legally|sponsorship|visa|require|able\s+to\s+work|willing\s+to\s+work|relocat|comfortable|open\s+to|commut|work\s+from|ok\s+with)/i.test(info.questionText);

      if (matchedConfig) {
        if (!info.isFieldsetOrGroup) {
          if (info.tagName === 'select') {
            const selectedVal = await page.evaluate((select, textToMatch, fallbackToMatch, preferredOptions, preferIndiaLocation) => {
              const opts = Array.from((select as HTMLSelectElement).options);
              const isNegativeLocation = (raw: string): boolean => {
                const t = raw.replace(/\s+/g, ' ').trim().toLowerCase();
                if (!t || t === 'select an option' || t === 'select' || t === 'choose an option') return true;
                return (
                  t.includes('not willing') ||
                  t.includes('unwilling') ||
                  t.includes('not open') ||
                  t.includes('unable to relocate') ||
                  t.includes('cannot relocate') ||
                  t.includes("can't relocate") ||
                  t.includes('no relocation') ||
                  t.includes('do not wish') ||
                  t.includes("don't wish") ||
                  t.includes('not interested') ||
                  t.includes('none of the above') ||
                  t === 'none' ||
                  t === 'no' ||
                  t.startsWith('no,') ||
                  t.startsWith('no ') ||
                  t.includes('prefer not') ||
                  t.includes('decline')
                );
              };
              const isIndiaLocation = (raw: string): boolean => {
                const t = raw.replace(/\s+/g, ' ').trim().toLowerCase();
                return (
                  /\bindia\b/i.test(t) ||
                  /,\s*in\b|\(in\)/i.test(t) ||
                  /\b(pune|hyderabad|bengaluru|bangalore|mumbai|navi mumbai|thane|delhi|new delhi|ncr|gurgaon|gurugram|noida|greater noida|faridabad|ghaziabad|chennai|kolkata|ahmedabad|gandhinagar|kochi|ernakulam|thiruvananthapuram|trivandrum|jaipur|indore|chandigarh|mohali|panchkula|nagpur|coimbatore|mysore|mysuru|bhubaneswar|visakhapatnam|vizag|vadodara|surat|lucknow|kanpur|patna|bhopal|ludhiana|guwahati|maharashtra|karnataka|telangana|andhra pradesh|tamil nadu|haryana|uttar pradesh|kerala|gujarat|rajasthan|west bengal|madhya pradesh|odisha|punjab|pan india)\b/i.test(t)
                );
              };

              let match: HTMLOptionElement | undefined = undefined;

              if (preferIndiaLocation) {
                const validOpts = opts.filter(o => {
                  const t = o.text.trim().toLowerCase();
                  const v = o.value.trim().toLowerCase();
                  return !o.disabled && v !== '' && t !== 'select an option' && t !== 'select' && t !== 'choose an option';
                });
                const nonNegativeOpts = validOpts.filter(o => !isNegativeLocation(o.text));
                // First preference: first item in list that is a location in India
                match = nonNegativeOpts.find(o => isIndiaLocation(o.text)) || nonNegativeOpts[0] || validOpts[0];
                return match ? match.value : null;
              }

              const findBestMatch = (targets: (string | undefined)[]): HTMLOptionElement | undefined => {
                const cleanTargets = targets
                  .filter((x): x is string => Boolean(x && x.trim()))
                  .map(x => x.trim().toLowerCase());
                for (const tgt of cleanTargets) {
                  const escaped = tgt.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
                  const boundaryRe = new RegExp(`(?:^|[\\s(,/+_-])${escaped}(?=$|[\\s),/+_-])`, 'i');

                  const exact = opts.find(o => o.text.trim().toLowerCase() === tgt || o.value.trim().toLowerCase() === tgt);
                  if (exact) return exact;

                  const boundary = opts.find(o => boundaryRe.test(o.text.trim().toLowerCase()) || boundaryRe.test(o.value.trim().toLowerCase()));
                  if (boundary) return boundary;

                  if (tgt.length > 3) {
                    const partial = opts.find(o => o.text.trim().toLowerCase().includes(tgt) || o.value.trim().toLowerCase().includes(tgt));
                    if (partial) return partial;
                  }
                }
                return undefined;
              };

              match = findBestMatch([
                ...(preferredOptions || []),
                textToMatch,
                fallbackToMatch,
              ]);

              // Safe selection fallback: choose "Yes" or first option (never the last item / Zimbabwe)
              if (!match) {
                const validOpts = opts.filter(o => o.value && o.value !== 'Select an option' && o.value.trim() !== '');
                if (validOpts.length > 0) {
                  const yesOpt = validOpts.find(o => o.text.trim().toLowerCase() === 'yes');
                  match = yesOpt || validOpts[0];
                }
              }

              return match ? match.value : null;
            }, field, matchedConfig.textValue, (matchedConfig as any).dropdownValue, (matchedConfig as any).preferredOptions, isPreferredLocation);

            if (selectedVal) {
              await page.evaluate((select, val) => {
                const sel = select as HTMLSelectElement;
                const nativeSetter = Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, 'value')?.set;
                if (nativeSetter) {
                  nativeSetter.call(sel, val);
                } else {
                  sel.value = val;
                }
                sel.dispatchEvent(new Event('input', { bubbles: true }));
                sel.dispatchEvent(new Event('change', { bubbles: true }));
              }, field, selectedVal);
              await delay(WAIT_TIME_AUTO_APPLY);
            }
          } else if (info.isCustomDropdown) {
            await selectCustomDropdownOption(
              page,
              field,
              matchedConfig.textValue,
              (matchedConfig as any).dropdownValue,
              (matchedConfig as any).preferredOptions
            );
          } else if (['text', 'tel', 'number', 'email', 'url', 'date', ''].includes(info.type) || info.tagName === 'textarea') {
            let valToType = resolveDynamicValue(
              (info.id.toLowerCase().includes('numeric') || info.type === 'number')
                ? (matchedConfig.numericValue || matchedConfig.textValue)
                : (matchedConfig.textValue || matchedConfig.numericValue)
            );

            // Special date formatting for Last Working Day or date-type start inputs
            if (!isYesAnswerOverride && (matchedConfig.textValue === '03/02/2027' || /\blast\s+working\b|\blwd\b/i.test(info.questionText))) {
              if (info.type === 'date' || info.placeholder.includes('yyyy') || info.id.toLowerCase().includes('date')) {
                valToType = '2027-02-03';
              } else if (info.placeholder.includes('mm/dd') || info.placeholder.includes('mm-dd')) {
                valToType = '02/03/2027';
              } else if (info.placeholder.includes('dd/mm') || info.placeholder.includes('dd-mm')) {
                valToType = '03/02/2027';
              } else {
                valToType = '03/02/2027';
              }
            } else if (
              !isYesAnswerOverride && (
                matchedConfig.textValue === 'DYNAMIC_DATE_30_DAYS' ||
                (matchedConfig.textValue === '30 days' && (info.type === 'date' || info.placeholder.includes('yyyy') || info.placeholder.includes('mm/dd') || info.placeholder.includes('dd/mm')))
              )
            ) {
              const targetDate = new Date();
              targetDate.setDate(targetDate.getDate() + 30);
              const mm = String(targetDate.getMonth() + 1).padStart(2, '0');
              const dd = String(targetDate.getDate()).padStart(2, '0');
              const yyyy = targetDate.getFullYear();
              if (info.type === 'date' || info.placeholder.includes('yyyy')) {
                valToType = `${yyyy}-${mm}-${dd}`;
              } else if (info.placeholder.includes('dd/mm') || info.placeholder.includes('dd-mm')) {
                valToType = `${dd}/${mm}/${yyyy}`;
              } else {
                valToType = `${mm}/${dd}/${yyyy}`;
              }
            }

            // Sanity check: Ensure "how many years", months, number of days, or scale ratings do not send non-numeric values
            const qLower = info.questionText.toLowerCase();
            if (isYesAnswerOverride) {
              valToType = 'Yes';
            } else if (HOW_MANY_YEARS_RE.test(qLower)) {
              valToType = '2';
            } else if (/\bhow\s+many\s+months\b/i.test(qLower)) {
              if (!/^\d+$/.test(valToType)) {
                valToType = qLower.includes('additional') ? '1' : '24';
              }
            } else if (matchedConfig.textValue === '30 days') {
              const expectsIntegerDays =
                info.type === 'number' ||
                info.id.toLowerCase().includes('numeric') ||
                (info.hasError && info.currentValue.toLowerCase().includes('30 days')) ||
                /\b(?:how\s+many\s+days|number\s+of\s+days|no\.?\s*of\s+days|\bin\s+days\b|\(\s*days\s*\)|days\s+remaining|example:\s*\d+)\b/i.test(qLower);
              if (expectsIntegerDays) {
                valToType = '30';
              }
            } else if (
              matchedConfig.textValue !== 'Yes' &&
              !qLower.includes('a week') &&
              !qLower.includes('per week') &&
              !/\b(?:im{1,2}(?:e|i)?d(?:i|e)?a?t(?:e|ely|ly|ley|y)?|urgent(?:ly)?|joiner|\basap\b)\b/i.test(qLower) &&
              !/^(?:can|are|will|would)\s+you\b/i.test(qLower) &&
              (qLower.includes('how many days') || (qLower.includes('days') && (qLower.includes('join') || qLower.includes('start') || qLower.includes('notice'))))
            ) {
              if (!/^\d+$/.test(valToType)) {
                valToType = '30';
              }
            } else if (/\bscale\s+(?:of\s+)?1\s*(?:[-–—]|to)\s*10\b|\b1\s*(?:[-–—]|to)\s*10\b/i.test(qLower)) {
              if (!/^\d+$/.test(valToType)) {
                valToType = '8';
              }
            } else if (/\bscale\s+(?:of\s+)?1\s*(?:[-–—]|to)\s*5\b|\b1\s*(?:[-–—]|to)\s*5\b/i.test(qLower)) {
              if (!/^\d+$/.test(valToType)) {
                valToType = '4';
              }
            }

            await fillTextInput(page, field, valToType, info);
          } else if (info.type === 'radio') {
              const clickedRadio = await field.evaluate((el, textToMatch, fallbackToMatch, preferredOptions) => {
              const r = el as HTMLInputElement;
              const label = r.closest('label') || (r.id ? document.querySelector(`label[for="${CSS.escape(r.id)}"]`) : null);
              const optText = (label?.textContent || r.value || '').replace(/\s+/g, ' ').trim().toLowerCase();
              const targets = [
                ...(preferredOptions || []),
                textToMatch,
                fallbackToMatch
              ].filter(Boolean).map((s: string) => s.trim().toLowerCase());

              const matchesOption = targets.some(tgt => {
                if (optText === tgt) return true;
                const escaped = tgt.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
                if (new RegExp('\\b' + escaped + '\\b', 'i').test(optText)) return true;
                return tgt.length > 3 && optText.includes(tgt);
              });

              if (!matchesOption) return false;
              if (label) (label as HTMLElement).click();
              else r.click();
              return true;
            }, matchedConfig.textValue, (matchedConfig as any).dropdownValue, (matchedConfig as any).preferredOptions);
            if (clickedRadio) await delay(WAIT_TIME_AUTO_APPLY);
          } else if (info.type === 'checkbox') {
            const ansLower = (matchedConfig.textValue || matchedConfig.preferredOptions?.[0] || '').trim().toLowerCase();
            if (ansLower !== 'no' && ansLower !== 'false') {
              const clickedCb = await field.evaluate(el => {
                const cb = el as HTMLInputElement;
                if (cb.checked) return false;
                const label = cb.closest('label') || (cb.id ? document.querySelector(`label[for="${CSS.escape(cb.id)}"]`) : null);
                if (label) (label as HTMLElement).click();
                else cb.click();
                return true;
              });
              if (clickedCb) await delay(WAIT_TIME_AUTO_APPLY);
            }
          }
        } else {
          // Fieldset / radiogroup handling
          const clicked = await page.evaluate((fs, textToMatch, fallbackToMatch, preferredOptions, preferIndiaLocation) => {
            const radioLabels = Array.from(fs.querySelectorAll('label, [role="radio"], [data-test-radio-button]'));
            let targetLabel: HTMLElement | undefined = undefined;

            const isNegativeLocation = (raw: string): boolean => {
              const t = raw.replace(/\s+/g, ' ').trim().toLowerCase();
              if (!t) return true;
              return (
                t.includes('not willing') ||
                t.includes('unwilling') ||
                t.includes('not open') ||
                t.includes('unable to relocate') ||
                t.includes('cannot relocate') ||
                t.includes("can't relocate") ||
                t.includes('no relocation') ||
                t.includes('do not wish') ||
                t.includes("don't wish") ||
                t.includes('not interested') ||
                t.includes('none of the above') ||
                t === 'none' ||
                t === 'no' ||
                t.startsWith('no,') ||
                t.startsWith('no ') ||
                t.includes('prefer not') ||
                t.includes('decline')
              );
            };
            const isIndiaLocation = (raw: string): boolean => {
              const t = raw.replace(/\s+/g, ' ').trim().toLowerCase();
              return (
                /\bindia\b/i.test(t) ||
                /,\s*in\b|\(in\)/i.test(t) ||
                /\b(pune|hyderabad|bengaluru|bangalore|mumbai|navi mumbai|thane|delhi|new delhi|ncr|gurgaon|gurugram|noida|greater noida|faridabad|ghaziabad|chennai|kolkata|ahmedabad|gandhinagar|kochi|ernakulam|thiruvananthapuram|trivandrum|jaipur|indore|chandigarh|mohali|panchkula|nagpur|coimbatore|mysore|mysuru|bhubaneswar|visakhapatnam|vizag|vadodara|surat|lucknow|kanpur|patna|bhopal|ludhiana|guwahati|maharashtra|karnataka|telangana|andhra pradesh|tamil nadu|haryana|uttar pradesh|kerala|gujarat|rajasthan|west bengal|madhya pradesh|odisha|punjab|pan india)\b/i.test(t)
              );
            };

            if (preferIndiaLocation && radioLabels.length > 0) {
              const nonNegativeLabels = radioLabels.filter(l => !isNegativeLocation(l.textContent || ''));
              // First preference: first item in list that is a location in India
              targetLabel = (nonNegativeLabels.find(l => isIndiaLocation(l.textContent || '')) || nonNegativeLabels[0] || radioLabels[0]) as HTMLElement | undefined;
            }

            if (!targetLabel && !preferIndiaLocation) {
              const cleanTargets = [
                ...(preferredOptions || []),
                textToMatch,
                fallbackToMatch,
              ]
                .filter((x): x is string => Boolean(x && x.trim()))
                .map(x => x.trim().toLowerCase());

              for (const tgt of cleanTargets) {
                const escaped = tgt.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
                const boundaryRe = new RegExp(`(?:^|[\\s(,/+_-])${escaped}(?=$|[\\s),/+_-])`, 'i');

                targetLabel = radioLabels.find(l => (l.textContent || '').replace(/\s+/g, ' ').trim().toLowerCase() === tgt) as HTMLElement | undefined;
                if (targetLabel) break;

                targetLabel = radioLabels.find(l => boundaryRe.test((l.textContent || '').replace(/\s+/g, ' ').trim().toLowerCase())) as HTMLElement | undefined;
                if (targetLabel) break;

                if (tgt.length > 3) {
                  targetLabel = radioLabels.find(l => (l.textContent || '').replace(/\s+/g, ' ').trim().toLowerCase().includes(tgt)) as HTMLElement | undefined;
                  if (targetLabel) break;
                }
              }
            }

            if (!targetLabel && radioLabels.length > 0) {
              const yesLabel = radioLabels.find(l => {
                const t = (l.textContent || '').trim().toLowerCase();
                return t === 'yes' || t.startsWith('yes') || t.includes('yes') || t === 'agree' || t === 'i agree' || t === 'completed';
              });
              targetLabel = (yesLabel || radioLabels[0]) as HTMLElement;
            }

            if (targetLabel) {
              let input = targetLabel.querySelector('input');
              if (!input) {
                const forAttr = targetLabel.getAttribute('for');
                if (forAttr) input = document.getElementById(forAttr) as HTMLInputElement;
              }
              if (input && (input as HTMLInputElement).checked) {
                return false;
              }
              if (targetLabel.getAttribute('aria-checked') === 'true') {
                return false;
              }
              targetLabel.click();
              if (input && !(input as HTMLInputElement).checked) {
                input.click();
              }
              return true;
            }
            return false;
          }, field, matchedConfig.textValue, (matchedConfig as any).dropdownValue, (matchedConfig as any).preferredOptions, isPreferredLocation);

          if (clicked) await delay(WAIT_TIME_AUTO_APPLY);
        }
      } else if (info.isRequired) {
        // Rule 3: Single clean fallback for unmatched REQUIRED fields
        if (info.tagName === 'select') {
          await page.evaluate(select => {
            const sel = select as HTMLSelectElement;
            const validOpts = Array.from(sel.options).filter(o => o.value && o.value !== 'Select an option' && o.value.trim() !== '');
            if (validOpts.length > 0) {
              const yesOpt = validOpts.find(o => {
                const t = o.text.trim().toLowerCase();
                return t === 'yes' || t.startsWith('yes') || t.includes('yes') || t === 'agree' || t === 'i agree' || t === 'completed';
              });
              sel.value = yesOpt ? yesOpt.value : validOpts[0].value;
              sel.dispatchEvent(new Event('input', { bubbles: true }));
              sel.dispatchEvent(new Event('change', { bubbles: true }));
            }
          }, field);
          await delay(WAIT_TIME_AUTO_APPLY);
        } else if (info.isFieldsetOrGroup) {
          await page.evaluate(fs => {
            const labels = Array.from(fs.querySelectorAll('label, [role="radio"]'));
            if (labels.length > 0) {
              const yesLabel = labels.find(l => {
                const t = l.textContent?.trim().toLowerCase() || '';
                return t === 'yes' || t.startsWith('yes') || t.includes('yes') || t === 'agree' || t === 'i agree' || t === 'completed';
              });
              const target = (yesLabel || labels[0]) as HTMLElement;
              target.click();
            }
          }, field);
          await delay(WAIT_TIME_AUTO_APPLY);
        } else if (info.isCustomDropdown) {
          await selectCustomDropdownOption(page, field, 'Yes');
        } else if (info.type === 'checkbox') {
          const clickedCb = await field.evaluate(el => {
            const cb = el as HTMLInputElement;
            if (cb.checked) return false;
            const label = cb.closest('label') || (cb.id ? document.querySelector(`label[for="${CSS.escape(cb.id)}"]`) : null);
            if (label) (label as HTMLElement).click();
            else cb.click();
            return true;
          });
          if (clickedCb) await delay(WAIT_TIME_AUTO_APPLY);
        } else if (['text', 'tel', 'number', 'email', 'url', 'date', ''].includes(info.type) || info.tagName === 'textarea') {
          let fallbackVal = 'NA';
          const q = info.questionText;
          if (q.includes('last working') || q.includes('lwd')) fallbackVal = '03/02/2027';
          else if (/\b(?:im{1,2}(?:e|i)?d(?:i|e)?a?t(?:e|ely|ly|ley|y)?|urgent(?:ly)?|joiner|\basap\b)\b/i.test(q)) fallbackVal = 'Yes';
          else if (q.includes('serving') && q.includes('notice') && !q.includes('days')) fallbackVal = 'Yes';
          else if (!q.includes('a week') && !q.includes('per week') && !/^(?:can|are|will|would)\s+you\b/i.test(q) && /\b(?:how\s+many\s+days|number\s+of\s+days|no\.?\s*of\s+days|\bin\s+days\b)\b/i.test(q)) fallbackVal = '30';
          else if (!q.includes('a week') && !q.includes('per week') && !/^(?:can|are|will|would)\s+you\b/i.test(q) && (q.includes('notice') || q.includes('join') || q.includes('availab') || q.includes('avaialb') || q.includes('earliest'))) fallbackVal = '30 days';
          else if (/^(?:can|are|will|would)\s+you\b.*?\bjoin\b/i.test(q)) fallbackVal = 'Yes';
          else if (/\b1\s*(?:[-–—]|to)\s*10\b/i.test(q) || q.includes('rate') || q.includes('rating')) fallbackVal = '8';
          else if (/\b1\s*(?:[-–—]|to)\s*5\b/i.test(q)) fallbackVal = '4';
          else if (q.includes('ctc') || q.includes('salary') || q.includes('compensation') || q.includes('inr') || /\bincome\b/.test(q)) fallbackVal = '1048000';
          else if (q.includes('months')) fallbackVal = '24';
          else if (HOW_MANY_YEARS_RE.test(q) || q.includes('experience') || q.includes('years')) fallbackVal = '2';
          else if (q.includes('linkedin')) fallbackVal = 'https://www.linkedin.com/in/dhirajkarangale/';
          else if (q.includes('portfolio') || q.includes('url') || q.includes('website')) fallbackVal = 'https://dhirajkarangale.vercel.app';
          else if (q.includes('postal') || q.includes('zip') || q.includes('pin code') || q.includes('pincode')) fallbackVal = '411057';
          else if ((q.includes('address') && !q.includes('email')) || q.includes('street')) fallbackVal = 'Hinjewadi phase 1';
          else if (q.includes('state') && !q.includes('united states')) fallbackVal = 'Maharashtra';
          else if (q.includes('city') || q.includes('location')) fallbackVal = 'Pune';
          else if (info.type === 'number' || info.type === 'tel') fallbackVal = '1';

          await fillTextInput(page, field, fallbackVal, info);
        }
      }
    }

    // 4. Final verification: ensure no required text input remains empty inside the modal
    const stillEmpty = await page.evaluate(() => {
      const root = document.querySelector('.jobs-easy-apply-modal, [role="dialog"], dialog[open]') || document;
      const inputs = Array.from(root.querySelectorAll('input[type="text"][required], input[type="text"][aria-required="true"]'));
      return inputs.some(input => !(input as HTMLInputElement).value?.trim());
    });

    return !stillEmpty;
  } catch (error) {
    console.error("[LinkedIn AutoApply] Error in handleQuestions:", error);
    return false;
  }
}
