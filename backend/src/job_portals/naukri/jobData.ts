import { type Page } from "puppeteer-core";
import { ResilientBrowser } from "../../utils/resilientBrowser.ts";
import { saveJob, saveEligibleAndAppliedJob } from "../../cloud/db/index.ts";
import { checkJobDuplicate } from "../../utils/jobDuplicateChecker.ts";
import { setTimeout as delay } from "node:timers/promises";
import { addToProcessStream } from "../../cloud/redis/index.ts";
import { type DataJob, NAUKRI_URL_JOB, isBlacklistedCompany, WAIT_TIME } from "../../utils/constants.ts";
import { incrementJobsScraped, incrementJobsAutoApplied } from "../../utils/automationState.ts";
import { trackAndClosePopups, safeClosePage } from "../../utils/popupManager.ts";

async function extractData(page: Page, jobId: string) {
  return await page.evaluate(() => {
    const role = document.querySelector('h1.styles_jd-header-title__rZwM1')?.textContent?.trim() || '';

    let companyName = null;
    const header = document.querySelector('header');

    let primaryCompany = null;
    if (header && header.nextElementSibling) {
      if (header.nextElementSibling.tagName.toLowerCase() === 'a') {
        primaryCompany = header.nextElementSibling.textContent?.trim() || null;
      } else {
        const primaryAnchor = header.nextElementSibling.querySelector('a');
        if (primaryAnchor) {
          primaryCompany = primaryAnchor.textContent?.trim() || null;
        }
      }
    }

    let consultantCompany = null;
    const consultantDiv = document.querySelector('.styles_consultant-posted-by__Vb6Hq a');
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

    const expNode = document.querySelector('.styles_jhc__exp__k_giM span');
    const experience = expNode ? expNode.textContent?.trim() || '' : '';

    const salNode = document.querySelector('.styles_jhc__salary__jdfEC span');
    const salary = salNode ? salNode.textContent?.trim() || '' : '';

    const locNode = document.querySelector('.styles_jhc__location__W_pVs');
    const location = locNode ? locNode.textContent?.trim() || '' : '';

    const aboutHtml = document.querySelector('.styles_JDC__dang-inner-html__h0K4t');
    const aboutOther = document.querySelector('.styles_other-details__oEN4O');
    const aboutEdu = document.querySelector('.styles_education__KXFkO');

    let about = '';
    if (aboutHtml) about += aboutHtml.textContent?.trim() + '\n';
    if (aboutOther) about += aboutOther.textContent?.trim() + '\n';
    if (aboutEdu) about += aboutEdu.textContent?.trim() + '\n';

    const skillsContainer = document.querySelector('.styles_key-skill__GIPn_');
    const skillsElements = skillsContainer ? Array.from(skillsContainer.querySelectorAll('a span')) : [];
    const skills = skillsElements.map(el => el.textContent?.trim()).filter(Boolean).join(', ');

    return {
      role,
      companyName,
      salary,
      experience,
      location,
      skills,
      about: about.trim()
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

    if (applyPopupRes.openedNewTab && applyPopupRes.finalUrl) {
      console.log(`[Naukri] Apply button opened company site externally. Closed external tab: ${applyPopupRes.finalUrl}`);
      return { applied: false, applyLink: applyPopupRes.finalUrl };
    }

    await delay(WAIT_TIME);

    try {
      const isApplied = await page.waitForFunction(() => {
        const successDiv = document.querySelector('.applied-job-content');
        if (successDiv) {
          return true;
        }
        return document.body.textContent?.includes('Applied to') || false;
      }, { timeout: 7000 });

      if (isApplied) {
        await delay(WAIT_TIME);
        return { applied: true, applyLink: currentUrl };
      }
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
  for (const jobId of jobIds) {
    let page: Page | null = null;
    try {
      const cleanJobId = jobId ? jobId.trim().toLowerCase() : "";
      if (!cleanJobId) continue;

      const applicationLink = `${NAUKRI_URL_JOB}${cleanJobId}`;
      const preDup = await checkJobDuplicate({
        jobId: cleanJobId,
        portalApplyLink: applicationLink,
      });
      if (preDup.exists) continue;

      page = await browser.newPage();
      try {
        await page.goto(applicationLink, { waitUntil: "domcontentloaded", timeout: 45000 });
      } catch (navErr: any) {
        console.warn(`[Naukri] Navigation failed or timed out for job ID ${cleanJobId}:`, navErr.message);
        continue;
      }
      await delay(WAIT_TIME);

      const isAlreadyApplied = await page.evaluate(() => {
        const companyBtn = document.querySelector('#company-site-button');
        if (companyBtn) return false;

        const btn = document.querySelector('.apply-button, #apply-button');
        if (btn) {
          const text = btn.textContent?.trim().toLowerCase() || '';
          if (text === 'already applied' || text === 'applied') return true;
        }
        return !!document.querySelector('.already-applied') || !!document.querySelector('.applied-job-content');
      });

      if (isAlreadyApplied) {
        console.log(`[Naukri] Job ${cleanJobId} is already applied. Skipping.`);
        continue;
      }

      const data = await extractData(page, jobId);
      await delay(WAIT_TIME);

      const { role, companyName, salary, experience, location, skills, about } = data;

      if (!companyName || !about) {
        await delay(WAIT_TIME);
        continue;
      }

      if (isBlacklistedCompany(companyName)) {
        await delay(WAIT_TIME);
        continue;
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

      const pageDup = await checkJobDuplicate({
        jobId: cleanJobId,
        portalApplyLink: applicationLink,
        websiteApplyLink: preWebsiteLink,
        extraLinks: [page.url()],
      });
      if (pageDup.exists) {
        console.log(`[Naukri] Skipping job ${cleanJobId}: already in DB (${pageDup.matchedBy}: ${pageDup.matchedValue}, applied=${pageDup.isApplied}).`);
        continue;
      }

      const { applied, applyLink } = await handleApply(browser, page, applicationLink);
      const resolvedWebsiteLink =
        applyLink && applyLink !== 'about:blank' && applyLink !== applicationLink ? applyLink : preWebsiteLink;

      if (!applied) {
        const postDup = await checkJobDuplicate({
          jobId: cleanJobId,
          portalApplyLink: applicationLink,
          websiteApplyLink: resolvedWebsiteLink,
          extraLinks: [page.url()],
        });
        if (postDup.exists) {
          console.log(`[Naukri] Skipping job ${cleanJobId} after resolving apply link: already in DB (${postDup.matchedBy}: ${postDup.matchedValue}, applied=${postDup.isApplied}).`);
          continue;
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
        await saveEligibleAndAppliedJob(jobData);
        incrementJobsAutoApplied();
        incrementJobsScraped();
      } else {
        const id = await saveJob(jobData);
        if (id) {
          await addToProcessStream({ id });
          incrementJobsScraped();
        }
      }

      await delay(WAIT_TIME);
    } catch (err) {
      console.error(`[Naukri] Error processing job ${jobId}:`, err);
    } finally {
      await safeClosePage(page);
    }
  }
}
