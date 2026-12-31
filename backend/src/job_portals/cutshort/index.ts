import { type Page } from "puppeteer-core";
import { ResilientBrowser } from "../../utils/resilientBrowser.ts";
import { saveJob, saveEligibleAndAppliedJob } from "../../cloud/db/index.ts";
import { withJobProcessingLock } from "../../utils/jobDuplicateChecker.ts";
import { addToProcessStream } from "../../cloud/redis/index.ts";
import { setTimeout as delay } from "node:timers/promises";
import { type DataJob, CURSHORT_URL_JOB, CURSHORT_URL_JOB_SEARCH, WAIT_TIME } from "../../utils/constants.ts";
import { inspectPortalPageSnapshot, validateJobRules } from "../../utils/jobValidator.ts";
import { incrementJobsScraped, incrementJobsAutoApplied } from "../../utils/automationState.ts";
import { trackAndClosePopups, safeClosePage, closeChildTabs } from "../../utils/popupManager.ts";

async function dismissInterferingModals(page: Page): Promise<boolean> {
  try {
    const dismissed = await page.evaluate(() => {
      const modalSelectors = [
        "#modal__content",
        "div[role='dialog']",
        "div[aria-modal='true']",
        ".modal",
        "div[class*='modal__']",
        "div[class*='Modal_']",
        "div[class*='dialog_']",
        "div[class*='Dialog_']"
      ];

      const allModals = Array.from(
        document.querySelectorAll(modalSelectors.join(", "))
      ).filter((m) => {
        const el = m as HTMLElement;
        return el.offsetWidth > 0 || el.offsetHeight > 0;
      });

      const actionKeywords = [
        "skip",
        "close",
        "continue",
        "done",
        "got it",
        "dismiss",
        "no thanks",
        "cancel",
        "maybe later",
        "remind me later",
        "not now"
      ];

      for (const modal of allModals) {
        const buttons = Array.from(modal.querySelectorAll("button, a"));
        const hasSendButton = buttons.some((b) => {
          const t = (b.textContent || "").trim().toLowerCase();
          return t === "send" || t === "send application";
        });

        // Do not dismiss active apply/send modal
        if (hasSendButton) {
          continue;
        }

        // 1. Search for buttons with action keywords: close, skip, continue, etc.
        const actionBtn = buttons.find((b) => {
          const t = (b.textContent || "").trim().toLowerCase();
          return actionKeywords.some((kw) => t === kw || t.startsWith(kw) || t.includes(kw));
        }) as HTMLElement;

        if (actionBtn && (actionBtn.offsetWidth > 0 || actionBtn.offsetHeight > 0)) {
          actionBtn.click();
          return true;
        }

        // 2. Look for explicit close icon buttons
        const closeIconBtn = modal.querySelector(
          'button[aria-label="Close"], button[aria-label="close"], .close, button.close, [data-dismiss="modal"], svg[data-icon="close"], i.fa-close, i.fa-times'
        ) as HTMLElement;

        if (closeIconBtn && (closeIconBtn.offsetWidth > 0 || closeIconBtn.offsetHeight > 0)) {
          closeIconBtn.click();
          return true;
        }

        // 3. Check for standalone icon/SVG buttons without text
        const svgBtn = buttons.find((b) => {
          const hasSvg = b.querySelector("svg");
          const text = (b.textContent || "").trim();
          return hasSvg && text.length === 0;
        }) as HTMLElement;

        if (svgBtn && (svgBtn.offsetWidth > 0 || svgBtn.offsetHeight > 0)) {
          svgBtn.click();
          return true;
        }
      }

      // Check feedback modal specifically
      const feedbackModal = document.getElementById("modal__content");
      if (feedbackModal) {
        const btns = Array.from(feedbackModal.querySelectorAll("button, a"));
        const skip = btns.find((b) => {
          const t = (b.textContent || "").trim().toLowerCase();
          return actionKeywords.some((kw) => t === kw || t.includes(kw));
        }) as HTMLElement;
        if (skip) {
          skip.click();
          return true;
        }
      }

      return false;
    });

    if (dismissed) {
      console.log("[Cutshort] Dismissed interfering modal.");
      await delay(1000);
      return true;
    }

    return false;
  } catch (err) {
    return false;
  }
}

export default async function cutshort(resilientBrowser: ResilientBrowser): Promise<void> {
  const page = await resilientBrowser.newPage();
  try {
    await page.goto(CURSHORT_URL_JOB, { waitUntil: "networkidle2", timeout: 60000 });
    await delay(WAIT_TIME);

    // Dismiss any initial modal (feedback, survey, update prompt, etc.)
    await dismissInterferingModals(page);

    const jobContainersCount = await page.evaluate(() => {
      return document.querySelectorAll('h3 a[href*="/job/"]').length;
    });

    for (let i = 0; i < jobContainersCount; i++) {
      // Check and dismiss any non-apply modal that may have popped up
      await dismissInterferingModals(page);

      const jobData = await page.evaluate(async (index) => {
        const titleLinks = document.querySelectorAll('h3 a[href*="/job/"]');
        const titleLink = titleLinks[index];
        if (!titleLink) return null;

        const container = titleLink.closest('div[display="flex"]') || titleLink.parentElement?.parentElement?.parentElement?.parentElement;
        if (!container) return null;

        const moreBtn = Array.from(container.querySelectorAll('div')).find(el => el.textContent?.trim().match(/^\+\d+\s+more$/i));
        if (moreBtn) {
          (moreBtn as HTMLElement).click();
          await new Promise(r => setTimeout(r, 500));

          const lessBtn = Array.from(container.querySelectorAll('div')).find(el => el.textContent?.trim() === 'Show less');
          if (lessBtn) {
            (lessBtn as HTMLElement).click();
            await new Promise(r => setTimeout(r, 500));
          }
        }

        const role = titleLink.textContent?.trim() || '';
        const href = titleLink.getAttribute('href') || '';
        const jobIdMatch = href.match(/\/job\/([^?]+)/);
        const jobId = jobIdMatch ? jobIdMatch[1] : '';

        const companyNode = container.querySelector('a[href^="/company/"]');
        const company = companyNode ? companyNode.textContent?.trim() : '';

        let location = '';
        let experience = '';
        let salary = '';

        const allTextDivs = Array.from(container.querySelectorAll('div'));
        for (const div of allTextDivs) {
          const text = div.textContent?.trim() || '';
          if (text.includes('yrs') && text.length < 20) {
            experience = text;
          }
          if ((text.includes('₹') || text.includes('$') || text.toLowerCase().includes('industry')) && text.length < 30 && !text.includes('yrs')) {
            salary = text;
          }
          if ((text.toLowerCase().includes('remote') || text.toLowerCase().includes('hybrid') || text.toLowerCase().includes('on-site')) && text.length < 30) {
            location = text;
          }
        }

        let skills = '';
        const skillContainer = Array.from(container.querySelectorAll('div')).find(el => Array.from(el.querySelectorAll('img[alt="skill icon"]')).length > 0);
        if (skillContainer) {
          skills = Array.from(skillContainer.querySelectorAll('span')).map(s => s.textContent?.trim()).filter(Boolean).join(', ');
        } else {
          const allSkillSpans = Array.from(container.querySelectorAll('div > span')).filter(s => s.parentElement?.querySelectorAll('img[alt="skill icon"]').length);
          skills = allSkillSpans.map(s => s.textContent?.trim()).filter(Boolean).join(', ');
        }

        const aboutContainer = container.querySelector('.prose');
        const about = aboutContainer ? aboutContainer.textContent?.trim() : '';

        const links = Array.from(container.querySelectorAll('a'));
        const buttons = Array.from(container.querySelectorAll('button'));
        const alreadyApplied = links.some(l => l.textContent?.trim() === 'View conversation');
        const hasApplyButton = buttons.some(b => {
          const t = (b.textContent || '').trim().toLowerCase();
          return (t === 'apply now' || t === 'apply') && !(b as HTMLButtonElement).disabled;
        });
        const cardText = ((container as HTMLElement).innerText || container.textContent || '').trim();
        const externalLinkEl = links.find(l => {
          const h = (l.getAttribute('href') || '').trim();
          const t = (l.textContent || '').trim().toLowerCase();
          return h.startsWith('http') && !h.includes('cutshort.io') && (t.includes('apply') || t.includes('company') || l.target === '_blank');
        });
        const externalHref = externalLinkEl ? (externalLinkEl.getAttribute('href') || '').trim() : null;

        return { jobId, role, company, location, experience, salary, skills, about, alreadyApplied, hasApplyButton, cardText, externalHref };
      }, i);

      if (!jobData || !jobData.jobId) continue;

      const cleanJobId = jobData.jobId.trim().toLowerCase();
      if (!cleanJobId) continue;

      const portalLink = `${CURSHORT_URL_JOB_SEARCH}${jobData.jobId}`;

      // Centralized job rules validation (blacklist, employment type, unpaid)
      const ruleCheck = validateJobRules({
        companyName: jobData.company,
        role: jobData.role,
        description: jobData.about,
        salary: jobData.salary,
      });
      if (!ruleCheck.passed) {
        console.log(`[Cutshort] Skipping job ${cleanJobId}: ${ruleCheck.reasons.join(" ")}`);
        continue;
      }

      // Centralized availability/closed/expired/already-applied validation
      const cardAvailability = inspectPortalPageSnapshot({
        url: portalLink,
        scopedText: jobData.cardText,
        isAlreadyAppliedSignal: jobData.alreadyApplied,
        hasApplyButton: jobData.alreadyApplied ? false : (jobData.hasApplyButton || Boolean(jobData.externalHref)),
      });
      if (cardAvailability.isExpired || cardAvailability.isClosed || cardAvailability.isUnavailable) {
        console.log(`[Cutshort] Skipping job ${cleanJobId}: ${cardAvailability.status} (${cardAvailability.reason}).`);
        continue;
      }

      await withJobProcessingLock(
        {
          jobId: cleanJobId,
          portalApplyLink: portalLink,
          websiteApplyLink: jobData.externalHref,
        },
        async (claim) => {
          const applyLink = jobData.externalHref || portalLink;

          const fullDescription = [
            jobData.location ? `Location: ${jobData.location}` : "",
            jobData.experience ? `Experience: ${jobData.experience}` : "",
            jobData.salary ? `Salary: ${jobData.salary}` : "",
            jobData.skills ? `Skills: ${jobData.skills}` : "",
            jobData.about ? `About:\n${jobData.about}` : ""
          ].filter(Boolean).join("\n\n");

          const dataToSave: DataJob = {
            id: null,
            sourceName: "Cutshort",
            sourceJobId: cleanJobId,
            companyName: jobData.company || null,
            jobId: cleanJobId,
            description: fullDescription,
            link: applyLink,
            portal_link: portalLink,
            role: jobData.role
          };

          let applyStatus = jobData.alreadyApplied ? 'applied' : 'failed';
          let websiteApplyLink = jobData.externalHref || null;

          if (!jobData.alreadyApplied) {
            const popupRes = await trackAndClosePopups(resilientBrowser, page, async () => {
              applyStatus = await page.evaluate(async (index) => {
                const titleLinks = document.querySelectorAll('h3 a[href*="/job/"]');
                const titleLink = titleLinks[index];
                const container = titleLink.closest('div[display="flex"]') || titleLink.parentElement?.parentElement?.parentElement?.parentElement;

                if (!container) return 'failed';

                const buttons = Array.from(container.querySelectorAll('button'));
                const applyBtn = buttons.find(b => b.textContent?.trim() === 'Apply now');
                if (!applyBtn) return 'not_found';

                applyBtn.click();
                await new Promise(r => setTimeout(r, 2000));

                const sendBtns = Array.from(document.querySelectorAll('button'));
                const sendBtn = sendBtns.find(b => b.textContent?.trim() === 'Send');
                if (sendBtn) {
                  sendBtn.click();
                  await new Promise(r => setTimeout(r, 3000));
                }

                const links = Array.from(container.querySelectorAll('a'));
                const viewConvLink = links.find(l => l.textContent?.trim() === 'View conversation');
                return viewConvLink ? 'applied' : 'failed';
              }, i);
            });

            if (popupRes.openedNewTab) {
              console.log(`[Cutshort] Apply button opened external site. Closed external tab: ${popupRes.finalUrl || 'new tab'}`);
              if (popupRes.finalUrl && popupRes.finalUrl !== 'about:blank') {
                websiteApplyLink = popupRes.finalUrl;
                dataToSave.link = popupRes.finalUrl;
              }
            }
          }

          await delay(WAIT_TIME);

          // Dismiss any feedback or rating modal that appeared after applying
          await dismissInterferingModals(page);

          if (applyStatus === 'applied') {
            const id = await saveEligibleAndAppliedJob(dataToSave);
            if (id) {
              await addToProcessStream(
                { id },
                { portal_link: dataToSave.portal_link, apply_link: dataToSave.link },
                { browser: resilientBrowser }
              );
            }
            incrementJobsAutoApplied();
            incrementJobsScraped();
          } else {
            const postDup = await claim.checkAndRegister({
              jobId: cleanJobId,
              portalApplyLink: portalLink,
              websiteApplyLink,
            });
            if (postDup.exists) return;
            const id = await saveJob(dataToSave);
            if (id) {
              await addToProcessStream(
                { id },
                { portal_link: dataToSave.portal_link, apply_link: dataToSave.link },
                { browser: resilientBrowser }
              );
              incrementJobsScraped();
            }
          }
        }
      );
    }
  } catch (error) {
    console.error("[Cutshort] Automation error:", error);
  } finally {
    await closeChildTabs(resilientBrowser, page);
    await safeClosePage(page);
  }
}
