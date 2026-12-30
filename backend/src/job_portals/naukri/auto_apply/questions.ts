import { type Page } from "puppeteer-core";
import { setTimeout as delay } from "node:timers/promises";
import { WAIT_TIME_AUTO_APPLY } from "../../../utils/constants.ts";
import { loadProfileBundle } from "../../../profile/loader.ts";
import {
  evaluateAvailabilityCheck,
  evaluateComfortCheck,
  evaluateSkillCheck,
  getResolvedAutoApplyRules,
} from "../../../profile/resolver.ts";

function resolveDynamicValue(value: string | undefined, noticeDays?: number | null): string {
  if (!value) return '';
  if (value === 'DYNAMIC_NOTICE_DATE' && typeof noticeDays === 'number') {
    const date = new Date();
    date.setDate(date.getDate() + noticeDays);
    const mm = String(date.getMonth() + 1).padStart(2, '0');
    const dd = String(date.getDate()).padStart(2, '0');
    const yyyy = date.getFullYear();
    return `${dd}/${mm}/${yyyy}`;
  }
  return value === 'DYNAMIC_NOTICE_DATE' ? '' : value;
}

export async function handleNaukriQuestions(page: Page): Promise<boolean> {
  let previousQuestion = "";
  let stuckCount = 0;

  while (true) {
    try {
      const isChatbotVisible = await page.evaluate(() => {
        const drawer = document.querySelector('.chatbot_DrawerContentWrapper');
        return drawer && window.getComputedStyle(drawer).display !== 'none';
      });

      if (!isChatbotVisible) {
        return true;
      }

      await delay(WAIT_TIME_AUTO_APPLY);

      const questionText = await page.evaluate(() => {
        const botItems = Array.from(document.querySelectorAll('.botItem .botMsg span'));
        if (botItems.length === 0) return '';
        for (let i = botItems.length - 1; i >= 0; i--) {
           const txt = botItems[i].textContent?.trim();
           if (txt) return txt.toLowerCase();
        }
        return '';
      });

      console.log("[Naukri Bot] Question:", questionText);

      if (!questionText) {
         await delay(1000);
         stuckCount++;
         if (stuckCount > 5) return false;
         continue;
      }

      if (questionText === previousQuestion) {
         stuckCount++;
         if (stuckCount > 3) return false;
      } else {
         stuckCount = 0;
         previousQuestion = questionText;
      }
      
      const bundle = loadProfileBundle();
      const resolvedRules = getResolvedAutoApplyRules(bundle).filter(
        (r) => r.verificationPolicy !== "manual_review",
      );
      const answeredConfigs = resolvedRules.map((r) => {
        if (r.verificationPolicy === "computed_skill_check") {
          const check = evaluateSkillCheck(questionText, bundle);
          return check ? { ...r, textValue: check, numericValue: check, dropdownValue: check, preferredOptions: [check] } : null;
        }
        if (r.verificationPolicy === "computed_availability_check") {
          const check = evaluateAvailabilityCheck(questionText, bundle);
          return check ? { ...r, textValue: check, numericValue: check, dropdownValue: check, preferredOptions: [check] } : null;
        }
        if (r.verificationPolicy === "computed_comfort_check") {
          const check = evaluateComfortCheck(questionText, bundle);
          return check ? { ...r, textValue: check, numericValue: check, dropdownValue: check, preferredOptions: [check] } : null;
        }
        return r;
      }).filter((x): x is NonNullable<typeof x> => x !== null);

      const inputHandle = await page.$('.chatbot_InputContainer .textArea[contenteditable="true"]');
      if (!inputHandle) {
         const handledRadioOrSelect = await page.evaluate((qText, configs) => {
             const drawer = document.querySelector('.chatbot_DrawerContentWrapper');
             if (!drawer) return false;

             // Check if the question matches any config in answers.json
             let matchedConfig: any = null;
             for (const config of configs) {
                 try {
                     const regex = new RegExp(config.pattern, 'i');
                     if (regex.test(qText)) {
                         matchedConfig = config;
                         break;
                     }
                 } catch(e) {}
             }

             const pickBestOption = (items: string[]): number => {
                 if (!matchedConfig) return -1;
                 const targets = [
                   ...(matchedConfig.preferredOptions || []),
                   matchedConfig.textValue,
                   matchedConfig.numericValue,
                   matchedConfig.dropdownValue,
                 ].filter((x: unknown): x is string => Boolean(x && String(x).trim())).map((x: string) => x.trim().toLowerCase());
                 for (const tgt of targets) {
                   const esc = tgt.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
                   const boundaryRe = new RegExp(`(?:^|[\\s(,/+_-])${esc}(?=$|[\\s),/+_-])`, 'i');
                   const exactIdx = items.findIndex((t) => t.trim().toLowerCase() === tgt);
                   if (exactIdx !== -1) return exactIdx;
                   const boundIdx = items.findIndex((t) => boundaryRe.test(t.trim().toLowerCase()));
                   if (boundIdx !== -1) return boundIdx;
                 }
                 return -1;
             };

             // Check for <select> elements
             const selects = Array.from(drawer.querySelectorAll('select'));
             if (selects.length > 0) {
                 for (const select of selects) {
                     const opts = Array.from(select.options);
                     const idx = pickBestOption(opts.map((o) => o.text));
                     if (idx === -1) return false;
                     select.value = opts[idx].value;
                     select.dispatchEvent(new Event('change', { bubbles: true }));
                 }
                 return true;
             }

             // Gather all likely clickable radio option elements in the active drawer
             const options = Array.from(drawer.querySelectorAll('.ssrc__radio-btn-container, button, li, div')).filter(el => {
                 const classList = el.className || '';
                 const isRadioContainer = classList.includes('ssrc__radio-btn-container') || classList.includes('radio') || classList.includes('chip') || classList.includes('option');
                 const hasRadioRole = el.getAttribute('role') === 'radio';
                 const hasInputRadio = el.querySelector('input[type="radio"]');
                 const isLabel = el.tagName.toLowerCase() === 'label';
                 
                 const text = el.textContent?.trim() || '';
                 return (isRadioContainer || hasRadioRole || hasInputRadio || isLabel) && text.length > 0 && text.length < 50;
             }) as HTMLElement[];

             // Filter out nested duplicates
             const uniqueOptions = options.filter(opt => !options.some(other => other !== opt && other.contains(opt)));

             if (uniqueOptions.length > 0) {
                 const idx = pickBestOption(uniqueOptions.map((o) => o.textContent || ''));
                 if (idx === -1) return false;
                 const target = uniqueOptions[idx];

                 if (target) {
                     const radioInput = target.querySelector('input[type="radio"]') as HTMLInputElement;
                     if (radioInput) radioInput.click();
                     else target.click();
                     return true;
                 }
             }
             return false;
         }, questionText, answeredConfigs);

         if (handledRadioOrSelect) {
             await delay(WAIT_TIME_AUTO_APPLY);
             // Try to click save if it's required for radios
             const saveBtn = await page.$('.sendMsgbtn_container .send:not(.disabled) .sendMsg');
             if (saveBtn) await saveBtn.click();
             await delay(WAIT_TIME_AUTO_APPLY);
             stuckCount = 0;
             continue;
         }

         await delay(1000);
         continue;
      }

      let answerTyped = false;

      for (const config of answeredConfigs) {
        const regex = new RegExp(config.pattern, 'i');
        if (regex.test(questionText)) {
           const answer = resolveDynamicValue(config.textValue, bundle.private.availability.notice_period_days) || resolveDynamicValue(config.numericValue, bundle.private.availability.notice_period_days);
           if (!answer) {
             console.log("[Naukri Bot] Rule matched but value missing/empty — skipping question:", questionText);
             return false;
           }
           await inputHandle.click();
           await inputHandle.evaluate((el, text) => {
               const elem = el as HTMLElement;
               elem.focus();
               document.execCommand('selectAll', false, undefined);
               document.execCommand('insertText', false, text);
               elem.dispatchEvent(new Event('input', { bubbles: true }));
               elem.dispatchEvent(new Event('change', { bubbles: true }));
               elem.dispatchEvent(new Event('blur', { bubbles: true }));
           }, answer);
           answerTyped = true;
           console.log("[Naukri Bot] Typed answer:", answer);
           break;
        }
      }

      if (!answerTyped) {
         console.log("[Naukri Bot] No verified rule matched — flagging for manual review instead of guessing:", questionText);
         return false;
      }

      await delay(WAIT_TIME_AUTO_APPLY);

      const saveBtn = await page.$('.sendMsgbtn_container .send:not(.disabled) .sendMsg');
      if (saveBtn) {
         await saveBtn.click();
         await delay(WAIT_TIME_AUTO_APPLY);
      } else {
         stuckCount++;
         if (stuckCount > 5) return false;
      }

    } catch (e) {
      stuckCount++;
      if (stuckCount > 5) return false;
      await delay(1000);
    }
  }
}
