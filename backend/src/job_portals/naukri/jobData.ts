import { type Page } from "puppeteer-core";
import { ResilientBrowser } from "../../utils/resilientBrowser.ts";
import { saveJob, saveEligibleAndAppliedJob } from "../../cloud/db/index.ts";
import {
  registerProcessingQueue,
  releaseProcessingQueue,
  withJobProcessingLock,
} from "../../utils/jobDuplicateChecker.ts";
import { setTimeout as delay } from "node:timers/promises";
import { addToProcessStream } from "../../cloud/redis/index.ts";
import { type DataJob, NAUKRI_URL_JOB, WAIT_TIME } from "../../utils/constants.ts";
import {
  detectPageAvailability,
  validateJobRules,
  verifyApplicationSubmitted,
} from "../../utils/jobValidator.ts";
import { incrementJobsScraped, incrementJobsAutoApplied } from "../../utils/automationState.ts";
import { trackAndClosePopups, safeClosePage, closeChildTabs } from "../../utils/popupManager.ts";

async function waitForNaukriJobReady(page: Page): Promise<void> {
  try {
    await page.waitForFunction(
      () => {
        const bodyLen = (document.body?.innerText || "").trim().length;
        if (bodyLen === 0) return false;

        const hasDesc = Boolean(
          document.querySelector(
            '.styles_JDC__dang-inner-html__h0K4t, [class*="dang-inner-html"], section.styles_job-desc-container__txpYf, section[class*="job-desc-container"], .job-desc'
          )
        );
        const hasStatus = Boolean(
          document.querySelector('.applied-job-content, .already-applied')
        );
        const hasTitleAndHeader = Boolean(
          document.querySelector('h1.styles_jd-header-title__rZwM1, section[class*="job-header-container"] h1, h1')
        );

        return hasDesc || hasStatus || hasTitleAndHeader;
      },
      { timeout: 12000 }
    );
  } catch {
    // Proceed to extraction anyway so existing fallback/skip logging can inspect whatever loaded
  }
}

async function extractData(page: Page, jobId: string) {
  return await page.evaluate(() => {
    const roleEl =
      document.querySelector('h1.styles_jd-header-title__rZwM1') ||
      document.querySelector('section[class*="job-header-container"] h1, h1[class*="jd-header-title"], main h1, h1');
    const role = ((roleEl as HTMLElement | null)?.innerText || roleEl?.textContent || '').trim();

    let companyName = null;
    const header =
      document.querySelector('section[class*="job-header-container"] header, .styles_job-header-container___0wLZ header') ||
      document.querySelector('header');

    let primaryCompany = null;
    if (header && header.nextElementSibling) {
      if (header.nextElementSibling.tagName.toLowerCase() === 'a') {
        primaryCompany = header.nextElementSibling.textContent?.trim() || null;
      } else {
        const primaryAnchor = header.nextElementSibling.querySelector('a');
        if (primaryAnchor) {
          primaryCompany = primaryAnchor.textContent?.trim() || null;
        } else {
          const compNode = header.nextElementSibling.querySelector('[class*="comp-name"], span, div');
          const candidate = compNode?.textContent?.trim() || '';
          if (candidate && !/^\d+(?:\.\d+)?$/.test(candidate) && !/reviews?$/i.test(candidate)) {
            primaryCompany = candidate;
          }
        }
      }
    }

    if (!primaryCompany) {
      const compEl = document.querySelector('[class*="jd-header-comp-name"] a, [class*="jd-header-comp-name"]');
      const candidate = compEl?.textContent?.trim() || '';
      if (candidate && !/^\d+(?:\.\d+)?$/.test(candidate) && !/reviews?$/i.test(candidate)) {
        primaryCompany = candidate;
      }
    }

    let consultantCompany = null;
    const consultantDiv = document.querySelector('.styles_consultant-posted-by__Vb6Hq a, [class*="consultant-posted-by"] a');
    if (consultantDiv) {
      consultantCompany = consultantDiv.textContent?.trim() || null;
    }

    const companyAnchorFallback = Array.from(document.querySelectorAll('a')).find(a => a.getAttribute('title')?.endsWith(' Careers'));
    if (!consultantCompany && companyAnchorFallback) {
      const text = companyAnchorFallback.textContent?.trim() || null;
      if (text && text !== primaryCompany) {
        consultantCompany = text;
      }
    }

    if (primaryCompany && consultantCompany && primaryCompany !== consultantCompany) {
      companyName = `${primaryCompany} ${consultantCompany}`;
    } else if (primaryCompany) {
      companyName = primaryCompany;
    } else if (consultantCompany) {
      companyName = consultantCompany;
    } else if (companyAnchorFallback) {
      companyName = companyAnchorFallback.textContent?.trim() || null;
    }

    const expNode = document.querySelector('.styles_jhc__exp__k_giM span, [class*="jhc__exp"] span, [class*="jhc__exp"]');
    const experience = ((expNode as HTMLElement | null)?.innerText || expNode?.textContent || '').trim();

    const salNode = document.querySelector('.styles_jhc__salary__jdfEC span, [class*="jhc__salary"] span, [class*="jhc__salary"]');
    const salary = ((salNode as HTMLElement | null)?.innerText || salNode?.textContent || '').trim();

    const locNode = document.querySelector('.styles_jhc__location__W_pVs, [class*="jhc__location"]');
    const location = ((locNode as HTMLElement | null)?.innerText || locNode?.textContent || '').trim();

    const descSection = document.querySelector('section.styles_job-desc-container__txpYf, section[class*="job-desc-container"]');
    const aboutHtml =
      document.querySelector('.styles_JDC__dang-inner-html__h0K4t, [class*="JDC__dang-inner-html"], [class*="dang-inner-html"], .job-desc') ||
      descSection?.querySelector('[class*="inner-html"]');
    const aboutOther = document.querySelector('.styles_other-details__oEN4O, [class*="other-details"]');
    const aboutEdu = document.querySelector('.styles_education__KXFkO, section[class*="job-desc-container"] [class*="education"]');
    const jobHighlights = document.querySelector('.styles_JDC__job-highlight-list__QZC12, ul[class*="job-highlight-list"]');

    const aboutParts: string[] = [];
    const aboutHtmlText = ((aboutHtml as HTMLElement | null)?.innerText || aboutHtml?.textContent || '').trim();
    if (aboutHtmlText) {
      aboutParts.push(aboutHtmlText);
    } else if (descSection) {
      const clone = descSection.cloneNode(true) as HTMLElement;
      clone
        .querySelectorAll(
          '[class*="MS__"], [class*="match-score"], [class*="JDC__footer"], [class*="report-job"], [class*="key-skill"], [class*="other-details"], [class*="education"]'
        )
        .forEach(el => el.remove());
      const fallbackText = (clone.innerText || clone.textContent || '').trim();
      if (fallbackText) {
        aboutParts.push(fallbackText);
      } else {
        const highlightsText = ((jobHighlights as HTMLElement | null)?.innerText || jobHighlights?.textContent || '').trim();
        if (highlightsText) aboutParts.push(highlightsText);
      }
    } else {
      const highlightsText = ((jobHighlights as HTMLElement | null)?.innerText || jobHighlights?.textContent || '').trim();
      if (highlightsText) aboutParts.push(highlightsText);
    }

    const aboutOtherText = ((aboutOther as HTMLElement | null)?.innerText || aboutOther?.textContent || '').trim();
    if (aboutOtherText) aboutParts.push(aboutOtherText);

    const aboutEduText = ((aboutEdu as HTMLElement | null)?.innerText || aboutEdu?.textContent || '').trim();
    if (aboutEduText) aboutParts.push(aboutEduText);

    const about = aboutParts.join('\n\n').trim();

    const skillsContainer = document.querySelector('.styles_key-skill__GIPn_, section[class*="job-desc-container"] [class*="key-skill"], [class*="key-skill"]');
    const skillsElements = skillsContainer ? Array.from(skillsContainer.querySelectorAll('a span, [class*="chip"] span')) : [];
    const skills = skillsElements.map(el => el.textContent?.trim()).filter(Boolean).join(', ');

    return {
      role,
      companyName,
      salary,
      experience,
      location,
      skills,
      about
    };
  });
}

async function handleApply(browser: ResilientBrowser, page: Page, currentUrl: string): Promise<{ applied: boolean, applyLink: string }> {
  try {
    await delay(WAIT_TIME);

    const companySiteBtn = await page.$('#company-site-button, a.company-site-button, button.company-site-button');
    if (companySiteBtn) {
      // 1. Try to read href or data attribute directly to avoid opening unnecessary tabs
      const directUrl = await page.evaluate((btn) => {
        const href = btn.getAttribute('href') || (btn as any).dataset?.href || (btn as any).dataset?.url;
        if (!href) return null;
        try {
          const urlObj = new URL(href, window.location.origin);
          const redirectParam = urlObj.searchParams.get('url') || urlObj.searchParams.get('target') || urlObj.searchParams.get('redirect');
          if (redirectParam && redirectParam.startsWith('http')) {
            return redirectParam;
          }
          if (href.startsWith('http') && !href.includes('naukri.com/gateway')) {
            return href;
          }
        } catch {}
        return null;
      }, companySiteBtn);

      if (directUrl) {
        return { applied: false, applyLink: directUrl };
      }

      // 2. Click button to capture redirected tab and ensure that external site is immediately closed
      const isDisabled = await page.evaluate((btn) => (btn as HTMLButtonElement).disabled, companySiteBtn);
      if (!isDisabled) {
        const popupRes = await trackAndClosePopups(browser, page, async () => {
          await page.evaluate((btn) => (btn as HTMLElement).click(), companySiteBtn);
        });

        if (popupRes.finalUrl) {
          return { applied: false, applyLink: popupRes.finalUrl };
        }
        if (popupRes.openedNewTab) {
          return { applied: false, applyLink: currentUrl };
        }
      }
    }

    const submitBtnSelector = '#apply-button';
    const applyBtn = await page.$(submitBtnSelector);

    if (!applyBtn) return { applied: false, applyLink: currentUrl };

    const isDisabled = await page.evaluate((btn) => (btn as HTMLButtonElement).disabled, applyBtn);
    if (isDisabled) return { applied: false, applyLink: currentUrl };

    // Some jobs have #apply-button that opens the company site in a new tab; track and close it immediately
    const applyPopupRes = await trackAndClosePopups(browser, page, async () => {
      await page.evaluate((btn) => (btn as HTMLButtonElement).click(), applyBtn);
    });

    if (applyPopupRes.openedNewTab) {
      console.log(`[Naukri] Apply button opened company site externally. Closed external tab: ${applyPopupRes.finalUrl || currentUrl}`);
      return { applied: false, applyLink: applyPopupRes.finalUrl || currentUrl };
    }

    await delay(WAIT_TIME);

    try {
      for (let attempt = 0; attempt < 14; attempt++) {
        const verification = await verifyApplicationSubmitted(page, {
          extraSuccessSelectors: ['.applied-job-content', '.already-applied'],
        });
        if (verification.verified) {
          await delay(WAIT_TIME);
          return { applied: true, applyLink: currentUrl };
        }
        await delay(500);
      }
      return { applied: false, applyLink: currentUrl };
    } catch {
      await delay(WAIT_TIME);
      return { applied: false, applyLink: currentUrl };
    }
  } catch (error) {
    return { applied: false, applyLink: currentUrl };
  }
  return { applied: false, applyLink: currentUrl };
}

export async function getJobData(browser: ResilientBrowser, jobIds: string[]) {
  const { queueToken, items: queuedItems } = registerProcessingQueue(
    jobIds.map(id => {
      const clean = id ? id.trim().toLowerCase() : "";
      return {
        jobId: clean,
        portalApplyLink: clean ? `${NAUKRI_URL_JOB}${clean}` : null,
      };
    })
  );

  try {
    for (let i = 0; i < jobIds.length; i++) {
      const jobId = jobIds[i];
      const queuedItem = queuedItems[i];
      const cleanJobId = jobId ? jobId.trim().toLowerCase() : "";
      if (!cleanJobId || queuedItem?.alreadyTracked) continue;

      const applicationLink = `${NAUKRI_URL_JOB}${cleanJobId}`;

      let page: Page | null = null;
      try {
        await withJobProcessingLock(
          queuedItem.input,
          { queueToken, queueItemId: queuedItem.itemId },
          async (claim) => {
            page = await browser.newPage();
            try {
              await page.goto(applicationLink, { waitUntil: "domcontentloaded", timeout: 45000 });
            } catch (navErr: any) {
              console.warn(`[Naukri] Navigation failed or timed out for job ID ${cleanJobId}:`, navErr.message);
              return;
            }
            await waitForNaukriJobReady(page);
            await delay(WAIT_TIME);

            const applyControlState = await page.evaluate(() => {
              const companyBtn = document.querySelector('#company-site-button, a.company-site-button, button.company-site-button');
              const applyBtn = document.querySelector('.apply-button, #apply-button');
              const btnText = (applyBtn?.textContent || '').trim().toLowerCase();
              const isAppliedBtn = !companyBtn && (btnText === 'already applied' || btnText === 'applied');
              const hasEnabledApply = Boolean(
                (companyBtn && !(companyBtn as HTMLButtonElement).disabled) ||
                (applyBtn && !isAppliedBtn && !(applyBtn as HTMLButtonElement).disabled)
              );
              const isDisabledApply = Boolean(
                !hasEnabledApply &&
                ((companyBtn && (companyBtn as HTMLButtonElement).disabled) ||
                 (applyBtn && (applyBtn as HTMLButtonElement).disabled))
              );
              return {
                isAlreadyAppliedSignal:
                  isAppliedBtn ||
                  (!companyBtn && (Boolean(document.querySelector('.already-applied')) || Boolean(document.querySelector('.applied-job-content')))),
                hasApplyButton: hasEnabledApply,
                isExternalApply: Boolean(companyBtn),
                isApplyButtonDisabled: isDisabledApply,
              };
            });

            const availability = await detectPageAvailability(page, {
              applyControlOverride: applyControlState,
            });
            if (availability.status !== "available") {
              console.log(`[Naukri] Job ${cleanJobId} failed availability check (${availability.status}: ${availability.reason}). Skipping.`);
              return;
            }

            let data = await extractData(page, jobId);
            if (!data.companyName || !data.about) {
              await waitForNaukriJobReady(page);
              await delay(WAIT_TIME);
              data = await extractData(page, jobId);
            }

            const { role, companyName, salary, experience, location, skills, about } = data;

            const ruleCheck = validateJobRules({
              companyName,
              role,
              description: about,
              salary,
              requireCompany: true,
              requireDescription: true,
            });
            if (!ruleCheck.passed) {
              console.log(`[Naukri] Skipping job ${cleanJobId}: ${ruleCheck.reasons.join(" ")}`);
              await delay(WAIT_TIME);
              return;
            }

            const fullDescription = [
              experience ? `Experience: ${experience}` : "",
              location ? `Location: ${location}` : "",
              salary ? `Salary: ${salary}` : "",
              skills ? `Skills: ${skills}` : "",
              about ? `About:\n${about}` : ""
            ].filter(Boolean).join("\n\n");

            const preWebsiteLink = await page.evaluate(() => {
              const btn = document.querySelector('#company-site-button, a.company-site-button, button.company-site-button');
              if (!btn) return null;
              const href = btn.getAttribute('href') || (btn as any).dataset?.href || (btn as any).dataset?.url;
              if (!href) return null;
              try {
                const u = new URL(href, window.location.origin);
                return u.searchParams.get('url') || u.searchParams.get('target') || u.searchParams.get('redirect') || href;
              } catch {
                return href;
              }
            });

            const pageDup = await claim.checkAndRegister({
              jobId: cleanJobId,
              portalApplyLink: applicationLink,
              websiteApplyLink: preWebsiteLink,
              extraLinks: [page.url()],
            });
            if (pageDup.exists) {
              console.log(`[Naukri] Skipping job ${cleanJobId}: already tracked (${pageDup.status || "duplicate"}, ${pageDup.matchedBy}: ${pageDup.matchedValue}, applied=${pageDup.isApplied}).`);
              return;
            }

            const { applied, applyLink } = await handleApply(browser, page, applicationLink);
            const resolvedWebsiteLink =
              applyLink && applyLink !== 'about:blank' && applyLink !== applicationLink ? applyLink : preWebsiteLink;

            if (!applied) {
              const postDup = await claim.checkAndRegister({
                jobId: cleanJobId,
                portalApplyLink: applicationLink,
                websiteApplyLink: resolvedWebsiteLink,
                extraLinks: [page.url()],
              });
              if (postDup.exists) {
                console.log(`[Naukri] Skipping job ${cleanJobId} after resolving apply link: already tracked (${postDup.status || "duplicate"}, ${postDup.matchedBy}: ${postDup.matchedValue}, applied=${postDup.isApplied}).`);
                return;
              }
            }

            const jobData: DataJob = {
              id: null,
              sourceName: "Naukri",
              sourceJobId: jobId,
              companyName,
              jobId: null,
              description: fullDescription,
              link: resolvedWebsiteLink || applicationLink,
              portal_link: applicationLink,
              role
            };

            if (applied) {
              const id = await saveEligibleAndAppliedJob(jobData);
              if (id) {
                await addToProcessStream(
                  { id },
                  { portal_link: jobData.portal_link, apply_link: jobData.link },
                  { browser }
                );
              }
              incrementJobsAutoApplied();
              incrementJobsScraped();
            } else {
              const id = await saveJob(jobData);
              if (id) {
                await addToProcessStream(
                  { id },
                  { portal_link: jobData.portal_link, apply_link: jobData.link },
                  { browser }
                );
                incrementJobsScraped();
              }
            }

            await delay(WAIT_TIME);
          }
        );
      } catch (err) {
        console.error(`[Naukri] Error processing job ${jobId}:`, err);
      } finally {
        await closeChildTabs(browser, page);
        await safeClosePage(page);
      }
    }
  } finally {
    releaseProcessingQueue(queueToken);
  }
}
