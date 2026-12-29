import { type Page } from "puppeteer-core";
import { setTimeout as delay } from "node:timers/promises";
import { WAIT_TIME_AUTO_APPLY } from "../../../utils/constants.ts";
import { getResumeDownloadFilename } from "../../../profile/loader.ts";
export async function handleResume(page: Page, targetResumeName: string = getResumeDownloadFilename()): Promise<boolean> {
  try {
    const showMoreBtn = await page.$('.jobs-document-upload__show-more-less-button');
    if (showMoreBtn) {
      const ariaLabel = await page.evaluate(el => el.getAttribute('aria-label') || '', showMoreBtn);
      if (ariaLabel.toLowerCase().includes('show') && ariaLabel.toLowerCase().includes('more resumes')) {
        await showMoreBtn.click();
        await delay(WAIT_TIME_AUTO_APPLY);
      }
    }

    const genericShowMore = await page.evaluateHandle(() => {
      const root = document.querySelector('.jobs-easy-apply-modal, [role="dialog"], dialog[open]') || document;
      const btns = Array.from(root.querySelectorAll('button'));
      return btns.find(b => b.textContent?.toLowerCase().includes('show more resumes')) || null;
    });
    const genericShowMoreEl = genericShowMore.asElement() as import('puppeteer-core').ElementHandle<Element> | null;
    if (genericShowMoreEl) {
      await genericShowMoreEl.click();
      await delay(WAIT_TIME_AUTO_APPLY);
    }
  } catch (error) {
  }

  const isSelected = await page.evaluate((targetName) => {
    const root = document.querySelector('.jobs-easy-apply-modal, [role="dialog"], dialog[open]') || document;
    const target = targetName.toLowerCase();
    const targetNoExt = target.replace(/\.pdf$/, '').replace(/\.docx$/, '');

    // Old UI approach
    const containers = Array.from(root.querySelectorAll('.jobs-document-upload-redesign-card__container'));
    for (const container of containers) {
      const fileNameEl = container.querySelector('.jobs-document-upload-redesign-card__file-name');
      if (fileNameEl) {
        const text = fileNameEl.textContent?.trim().toLowerCase() || '';
        if (text === target || text.includes(targetNoExt)) {
          const input = container.querySelector('input') as HTMLInputElement;
          if (input && input.checked) return true;
          const label = container.querySelector('label.jobs-document-upload-redesign-card__toggle-label') as HTMLLabelElement;
          if (label) {
            label.click();
            return true;
          }
          (container as HTMLElement).click();
          return true;
        }
      }
    }

    // SDUI native <input type="radio"> approach (matches targetResumeName)
    const inputRadios = Array.from(root.querySelectorAll<HTMLInputElement>('input[type="radio"]'));
    const getRadioCandidateTexts = (radio: HTMLInputElement): string[] => {
      const texts: string[] = [];
      const aria = (radio.getAttribute('aria-label') || '').trim().toLowerCase();
      if (aria) texts.push(aria);
      if (radio.id) {
        const labelFor = document.querySelector(`label[for="${radio.id}"]`);
        const lblText = (labelFor?.textContent || '').trim().toLowerCase();
        if (lblText) texts.push(lblText);
      }
      const parentLabel = radio.closest('label');
      const parentLblText = (parentLabel?.textContent || '').trim().toLowerCase();
      if (parentLblText) texts.push(parentLblText);
      return texts;
    };

    const clickInputRadio = (radio: HTMLInputElement): boolean => {
      if (radio.checked) return true;
      const label = (radio.id ? document.querySelector(`label[for="${radio.id}"]`) : null) || radio.closest('label');
      if (label) (label as HTMLElement).click();
      if (!radio.checked) radio.click();
      return radio.checked;
    };

    // First pass: exact match on native <input type="radio">
    for (const radio of inputRadios) {
      const texts = getRadioCandidateTexts(radio);
      if (texts.some(t => t === target || t === targetNoExt)) {
        return clickInputRadio(radio);
      }
    }

    // Second pass: partial match on native <input type="radio">
    for (const radio of inputRadios) {
      const texts = getRadioCandidateTexts(radio);
      if (texts.some(t => t.includes(target) || t.includes(targetNoExt))) {
        return clickInputRadio(radio);
      }
    }

    // New UI approach using div[role="radio"]
    const radios = Array.from(root.querySelectorAll('div[role="radio"]'));
    
    // First pass: exact match avoids selecting a suffixed variant when looking for the default resume filename
    for (const radio of radios) {
      const ariaLabel = radio.getAttribute('aria-label')?.toLowerCase() || '';
      const textContent = radio.textContent?.toLowerCase() || '';
      
      if (ariaLabel === target || textContent === target || ariaLabel === targetNoExt || textContent === targetNoExt) {
        if (radio.getAttribute('aria-checked') === 'true') return true;
        
        const label = radio.querySelector('label');
        if (label) label.click();
        else (radio as HTMLElement).click();
        return true;
      }
    }

    // Second pass: fallback to partial match
    for (const radio of radios) {
      const ariaLabel = radio.getAttribute('aria-label')?.toLowerCase() || '';
      const textContent = radio.textContent?.toLowerCase() || '';
      
      if (ariaLabel.includes(targetNoExt) || textContent.includes(targetNoExt)) {
        if (radio.getAttribute('aria-checked') === 'true') return true;
        
        const label = radio.querySelector('label');
        if (label) label.click();
        else (radio as HTMLElement).click();
        return true;
      }
    }

    return false;
  }, targetResumeName);

  return isSelected;
}
