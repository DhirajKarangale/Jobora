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
import { type DataJob, WELLFOUND_URL_JOB, WAIT_TIME } from "../../utils/constants.ts";
import {
  detectPageAvailability,
  validateJobRules,
  verifyApplicationSubmitted,
} from "../../utils/jobValidator.ts";
import { incrementJobsScraped, incrementJobsAutoApplied } from "../../utils/automationState.ts";
import { trackAndClosePopups, safeClosePage, closeChildTabs } from "../../utils/popupManager.ts";

async function extractData(page: Page, jobId: string) {
  return await page.evaluate(() => {
    // 1. Identify the Active Job Card
    const companyHeader = document.querySelector('[data-test="JobListingCompanyHeader"]');
    const jobDescEl = document.querySelector('#job-description');
    const slideIn = document.querySelector(
      '[data-test="JobDescriptionSlideIn"], [data-test*="SlideIn"], [class*="JobDescriptionSlideIn"], [role="dialog"]'
    );

    // Find the closest card container wrapping the active job
    const activeCard: Element | Document = 
      companyHeader?.closest('div[class*="rounded-xl"]') ||
      jobDescEl?.closest('div[class*="rounded-xl"]') ||
      companyHeader?.parentElement ||
      slideIn ||
      document;

    // 2. Role Extraction
    let role = '';
    const isNoiseRole = (text: string | null | undefined): boolean => {
      if (!text) return true;
      const lower = text.trim().toLowerCase();
      return (
        lower.length < 3 ||
        lower === 'search for jobs' ||
        lower.startsWith('search for jobs') ||
        lower.includes('search for jobs') ||
        lower === 'wellfound' ||
        lower === 'jobs' ||
        lower === 'overview' ||
        lower === 'discover'
      );
    };

    const roleCandidates = Array.from(
      activeCard.querySelectorAll('h1.inline, h1.text-xl, h1.font-semibold, h1[class*="text-xl"], h1')
    ).concat(
      Array.from(document.querySelectorAll('h1.inline, h1.text-xl, h1.font-semibold, h1[class*="text-xl"], h1'))
    );

    for (const h of roleCandidates) {
      const t = h.textContent?.trim() || '';
      if (!isNoiseRole(t)) {
        role = t;
        break;
      }
    }

    // 3. Extract Company Name
    let companyName: string | null = null;

    // a. Directly from [data-test="JobListingCompanyHeader"] (Wellfound's dedicated company header)
    if (companyHeader) {
      // Check font-semibold span inside company link: <a href="/company/..."><span class="text-sm font-semibold text-black">The Ninja Studio</span></a>
      const nameSpan = companyHeader.querySelector(
        'a[href*="/company/"] span.font-semibold, a[href*="/startup/"] span.font-semibold, a[href*="/company/"] span, a[href*="/startup/"] span, span.font-semibold'
      );
      const spanText = nameSpan?.textContent?.trim();
      if (spanText && spanText.length > 1 && !spanText.toLowerCase().includes('actively hiring')) {
        companyName = spanText;
      }

      // Check avatar image alt: <img alt="Avatar for The Ninja Studio" ...>
      if (!companyName) {
        const avatarImg = companyHeader.querySelector('img[alt^="Avatar for " i], img[alt]');
        const altText = avatarImg?.getAttribute('alt')?.trim();
        if (altText) {
          const cleanAlt = altText.replace(/^Avatar for\s+/i, '').replace(/\s+logo$/i, '').trim();
          if (cleanAlt.length > 1) {
            companyName = cleanAlt;
          }
        }
      }

      // Check company anchor directly (excluding logo-only img anchors)
      if (!companyName) {
        const anchors = Array.from(companyHeader.querySelectorAll('a[href*="/company/"], a[href*="/startup/"]'));
        for (const a of anchors) {
          if (a.querySelector('img') && !a.textContent?.trim()) continue;
          const text = a.textContent?.trim();
          if (text && text.length > 1 && !text.toLowerCase().includes('actively hiring')) {
            companyName = text;
            break;
          }
        }
      }
    }

    // b. From activeCard if companyHeader was not present
    if (!companyName && activeCard !== document) {
      const companyAnchors = Array.from(activeCard.querySelectorAll('a[href*="/company/"], a[href*="/startup/"]'));
      for (const a of companyAnchors) {
        if (a.querySelector('img') && !a.textContent?.trim()) continue;
        const span = a.querySelector('span.font-semibold, span');
        const text = (span ? span.textContent : a.textContent)?.trim();
        if (
          text &&
          text.length > 1 &&
          !text.toLowerCase().includes('wellfound') &&
          !text.toLowerCase().includes('overview') &&
          !text.toLowerCase().includes('actively hiring')
        ) {
          companyName = text;
          break;
        }
      }

      if (!companyName) {
        const logoImg = activeCard.querySelector('img[alt*="Avatar for " i], img[alt*="logo" i]');
        if (logoImg) {
          const alt = logoImg.getAttribute('alt') || '';
          const cleaned = alt.replace(/^Avatar for\s+/i, '').replace(/\s+logo$/i, '').trim();
          if (cleaned.length > 1) companyName = cleaned;
        }
      }
    }

    // c. Fallback to document.title ("Role at Company | Wellfound" or "Company is hiring...")
    if (!companyName && document.title) {
      const cleanTitle = document.title.replace(/\s*\|\s*Wellfound.*$/i, '').trim();
      if (cleanTitle.includes(' at ')) {
        companyName = cleanTitle.split(/\s+at\s+/i)[1]?.trim() || null;
      } else if (cleanTitle.includes(' is hiring ')) {
        companyName = cleanTitle.split(/\s+is hiring\s+/i)[0]?.trim() || null;
      }
    }

    // 4. Top meta items: Experience, Salary, Location
    // <ul class="flex flex-wrap text-md text-black">
    //   <li>₹6L – ₹10L • No equity</li>
    //   <li>Remote (India)</li>
    //   <li>| 2 years of exp</li>
    //   <li>| Full Time</li>
    // </ul>
    const topListItems = Array.from(
      activeCard.querySelectorAll('ul.flex.flex-wrap li, ul[class*="text-md"] li')
    ).concat(
      Array.from(document.querySelectorAll('ul.flex.flex-wrap li, ul[class*="text-md"] li'))
    );

    let salary = '';
    let experience = '';
    let employmentType = '';

    for (const li of topListItems) {
      const raw = li.textContent || '';
      const text = raw.replace(/^[|•\s]+/, '').replace(/[|•\s]+$/, '').trim();
      if ((text.includes('₹') || text.includes('$') || text.includes('€') || text.includes('£')) && !salary) {
        salary = text;
      }
      if ((text.toLowerCase().includes('exp') || text.toLowerCase().includes('year')) && !experience) {
        experience = text.replace(/^\|\s*/, '').trim();
      }
      if (/\b(?:full[\s-]?time|part[\s-]?time|contract|intern(?:ship)?|freelance|temporary|trainee|apprentice|co[\s-]?op)\b/i.test(text) && !employmentType) {
        employmentType = text;
      }
    }

    // 5. Location
    let location = activeCard.querySelector('a[href*="/location/"]')?.textContent?.trim() ||
                   document.querySelector('a[href*="/location/"]')?.textContent?.trim() || '';

    if (!location) {
      location = activeCard.querySelector('a[href*="/remote"]')?.textContent?.trim() ||
                 document.querySelector('a[href*="/remote"]')?.textContent?.trim() || '';
    }

    if (!location) {
      const locationSpan = Array.from(activeCard.querySelectorAll('span'))
        .concat(Array.from(document.querySelectorAll('span')))
        .find(el => {
          const t = el.textContent?.trim() || '';
          return t === 'Job Location' || t === 'Company Location' || t === 'Location' || t === 'Hires remotely in';
        });
      if (locationSpan) {
        const parent = locationSpan.closest('div');
        const locLink = parent?.querySelector('a, div.flex, p');
        location = locLink?.textContent?.trim() || '';
      }
    }

    // 6. Skills:
    // <span class="text-md font-semibold">Skills</span>
    // <div class="flex flex-wrap"><div class="...">PHP</div>...</div>
    let skills = '';
    const skillsSpan = Array.from(activeCard.querySelectorAll('span'))
      .concat(Array.from(document.querySelectorAll('span')))
      .find(el => el.textContent?.trim() === 'Skills');

    if (skillsSpan) {
      const parentDiv = skillsSpan.closest('div');
      if (parentDiv) {
        const skillBadges = Array.from(parentDiv.querySelectorAll('div[class*="rounded"], div.flex.flex-wrap > div'));
        const filtered = skillBadges
          .map(el => el.textContent?.trim() || '')
          .filter(t => t && t !== 'Skills');
        skills = Array.from(new Set(filtered)).join(', ');
      }
    }

    // 7. About the job / Description:
    // <div class="styles_description__xjvTf inline-block text-black" id="job-description">
    let about = activeCard.querySelector('#job-description, [data-test="JobDescription"], [class*="styles_description_"], [class*="jobDescription"]')
      ?.textContent?.trim() ||
      document.querySelector('#job-description, [data-test="JobDescription"], [class*="styles_description_"], [class*="jobDescription"]')
      ?.textContent?.trim() || '';

    if (!about) {
      const aboutHeader = Array.from(activeCard.querySelectorAll('h2, h3, span'))
        .concat(Array.from(document.querySelectorAll('h2, h3, span')))
        .find(el => {
          const t = el.textContent?.trim().toLowerCase() || '';
          return t.includes('about the job') || t.includes('about the role');
        });
      if (aboutHeader && aboutHeader.parentElement) {
        about = aboutHeader.parentElement.textContent?.trim() || '';
      }
    }

    return {
      role,
      companyName,
      salary,
      experience,
      employmentType,
      location,
      skills,
      about
    };
  });
}

async function isApplicationSubmitted(page: Page): Promise<boolean> {
  try {
    return await page.evaluate(() => {
      const normalize = (str: string) => str.replace(/\s+/g, " ").trim().toLowerCase();

      // 1. Direct body text search (immune to any CSS/DOM class changes)
      const bodyText = normalize(document.body.innerText || document.body.textContent || "");
      const appliedPhrases = [
        "congrats! your application has been submitted",
        "your application has been submitted",
        "application has been submitted",
        "application submitted",
        "already applied",
        "you have applied",
        "you have already applied",
        "you've already applied",
        "you already applied",
        "you applied",
        "application received",
        "application sent",
        "your application was sent",
        "applied on",
        "applied to this job",
        "application status"
      ];

      if (appliedPhrases.some(phrase => bodyText.includes(phrase))) {
        return true;
      }

      // 2. Green / emerald confirmation banner (e.g. bg-green-600)
      const greenBanner = document.querySelector(
        'div.bg-green-600, [class*="bg-green-600"], div[class*="bg-green-"], div[class*="bg-emerald-"], [class*="bg-emerald-600"]'
      );
      if (greenBanner) {
        const text = normalize(greenBanner.textContent || "");
        if (
          text.includes("submitted") ||
          text.includes("applied") ||
          text.includes("congrats") ||
          text.includes("application")
        ) {
          return true;
        }
      }

      // 3. Status pills, badges, buttons across document
      const badgesAndButtons = Array.from(
        document.querySelectorAll(
          'button, a, [data-test], [class*="badge"], [class*="tag"], [class*="status"], [class*="pill"], span, div'
        )
      );

      for (const el of badgesAndButtons) {
        const text = normalize(el.textContent || "");
        if (
          text === "applied" ||
          text === "✓ applied" ||
          text === "applied ✓" ||
          text.startsWith("applied on") ||
          text.startsWith("applied ") ||
          text.includes("already applied") ||
          text.includes("you applied") ||
          text === "application submitted" ||
          text.includes("application has been submitted")
        ) {
          return true;
        }
      }

      // 4. Disabled buttons with applied text
      const disabledButtons = Array.from(document.querySelectorAll('button[disabled], [aria-disabled="true"]'));
      for (const btn of disabledButtons) {
        const text = normalize(btn.textContent || "");
        if (text.includes("applied") || text.includes("submitted")) {
          return true;
        }
      }

      return false;
    });
  } catch {
    return false;
  }
}

type WellfoundApplyOutcome =
  | "applied"
  | "already_applied"
  | "closed_or_unavailable"
  | "external"
  | "not_applied";

async function tryApplyJob(page: Page, resilientBrowser: ResilientBrowser, jobData: DataJob): Promise<WellfoundApplyOutcome> {
  try {
    const submitBtnSelector = 'button[data-test="JobDescriptionSlideIn--SubmitButton"]';

    // 1. Poll for either explicit application status (already applied) or the Apply button
    // Wellfound fetches user application status via GraphQL on client mount, which takes 1-3 seconds.
    let applyBtn: import('puppeteer-core').ElementHandle<Element> | null = null;
    const maxPollAttempts = 10;

    for (let attempt = 0; attempt < maxPollAttempts; attempt++) {
      if (await isApplicationSubmitted(page)) {
        console.log("[Wellfound] Application is explicitly already submitted (detected on page load/hydration).");
        return "already_applied";
      }

      applyBtn = await page.$(submitBtnSelector);
      if (!applyBtn) {
        const applyBtnHandle = await page.evaluateHandle(() => {
          const btns = Array.from(document.querySelectorAll('button[data-test*="SubmitButton"], button, a[data-test*="SubmitButton"], a'));
          return btns.find(b => {
            const t = (b.textContent || "").trim().toLowerCase();
            return (
              t === 'apply' ||
              t === 'apply now' ||
              t === 'quick apply' ||
              t === 'submit application' ||
              t.includes('apply on company') ||
              t.includes('apply externally')
            );
          }) || null;
        });
        applyBtn = applyBtnHandle.asElement() as import('puppeteer-core').ElementHandle<Element> | null;
      }

      if (applyBtn) {
        break;
      }

      await delay(500);
    }

    // Final explicit check for already applied before treating missing button as closed/unavailable
    if (await isApplicationSubmitted(page)) {
      console.log("[Wellfound] Application is explicitly already submitted.");
      return "already_applied";
    }

    if (!applyBtn) {
      const av = await detectPageAvailability(page, {
        applyControlOverride: { hasApplyButton: false },
      });
      if (av.isAlreadyApplied) {
        console.log(`[Wellfound] Verified already applied (${av.reason}).`);
        return "already_applied";
      }
      console.log(`[Wellfound] No Apply button found after polling (${av.status}: ${av.reason}). Treating as closed/unavailable — NOT marking as applied.`);
      return "closed_or_unavailable";
    }

    const isExternal = await page.evaluate((btn) => {
      const el = btn as HTMLElement;
      const href = el.getAttribute('href') || el.closest('a')?.getAttribute('href') || '';
      const target = el.getAttribute('target') || el.closest('a')?.getAttribute('target') || '';
      const text = (el.textContent || '').trim().toLowerCase();
      return (
        target === '_blank' ||
        text.includes('company website') ||
        text.includes('company site') ||
        text.includes('apply externally') ||
        text.includes('off wellfound') ||
        (href.startsWith('http') && !href.includes('wellfound.com'))
      );
    }, applyBtn);

    const isDisabled = await page.evaluate((btn) => (btn as HTMLButtonElement).disabled || btn.getAttribute('aria-disabled') === 'true', applyBtn);
    if (isDisabled) {
      const btnText = await page.evaluate((btn) => (btn.textContent || '').trim().toLowerCase(), applyBtn);
      if (btnText.includes('applied') || btnText.includes('submitted')) {
        console.log("[Wellfound] Apply button is disabled with explicit Applied label.");
        return "already_applied";
      }
      console.log("[Wellfound] Apply button is disabled without Applied confirmation. Treating as closed/unavailable — NOT marking as applied.");
      return "closed_or_unavailable";
    }

    // Scroll into view & click with real CDP mouse events, tracking and closing any newly opened popup/external site
    const popupRes = await trackAndClosePopups(resilientBrowser, page, async () => {
      try {
        await page.evaluate((btn) => {
          (btn as HTMLElement).scrollIntoView({ behavior: 'instant', block: 'center' });
        }, applyBtn);
        await delay(300);
        await applyBtn.click({ delay: 50 });
      } catch {
        await page.evaluate((btn) => (btn as HTMLElement).click(), applyBtn);
      }
    });

    if (popupRes.openedNewTab || isExternal) {
      console.log(`[Wellfound] Apply button opened external company site. Closed external tab: ${popupRes.finalUrl || 'new tab'}`);
      if (popupRes.finalUrl) {
        jobData.link = popupRes.finalUrl;
      }
      return "external"; // Not applied on Wellfound since it's an external apply
    }

    // 2. Poll for explicit confirmation banner (never assume submitted without verification)
    const maxWaitMs = 10000;
    const intervalMs = 500;
    const iterations = maxWaitMs / intervalMs;

    for (let i = 0; i < iterations; i++) {
      await delay(intervalMs);
      const verified = await verifyApplicationSubmitted(page);
      if (verified.verified || (await isApplicationSubmitted(page))) {
        console.log(`[Wellfound] Application confirmed via verification (${verified.reason})!`);
        await delay(WAIT_TIME);
        return "applied";
      }
    }

    const finalVerified = await verifyApplicationSubmitted(page);
    return finalVerified.verified || (await isApplicationSubmitted(page)) ? "applied" : "not_applied";
  } catch (error) {
    console.error("[Wellfound] Error in tryApplyJob:", error);
    return "not_applied";
  } finally {
    await closeChildTabs(resilientBrowser, page);
  }
}

export async function getJobData(resilientBrowser: ResilientBrowser, jobIds: string[]) {
  console.log(`[Wellfound] Starting to process ${jobIds.length} job(s)...`);

  const { queueToken, items: queuedItems } = registerProcessingQueue(
    jobIds.map(id => {
      const clean = id ? id.trim().toLowerCase() : "";
      return {
        jobId: clean,
        portalApplyLink: clean ? `${WELLFOUND_URL_JOB}${clean}` : null,
        extraLinks: clean ? [`https://wellfound.com/jobs/${clean}`] : [],
      };
    })
  );

  try {
    for (let i = 0; i < jobIds.length; i++) {
      const jobId = jobIds[i];
      const queuedItem = queuedItems[i];
      const cleanJobId = jobId ? jobId.trim().toLowerCase() : "";
      if (!cleanJobId) {
        console.log(`[Wellfound] Skipping ${cleanJobId}: empty job ID.`);
        continue;
      }
      if (queuedItem?.alreadyTracked) {
        console.log(`[Wellfound] Skipping ${cleanJobId}: already queued or applying.`);
        continue;
      }

      const applicationLink = `${WELLFOUND_URL_JOB}${cleanJobId}`;
      let page: Page | null = null;

      try {
        const lockOutcome = await withJobProcessingLock(
          queuedItem.input,
          { queueToken, queueItemId: queuedItem.itemId },
          async (claim) => {
            console.log(`[Wellfound] Navigating to apply for job ID: ${cleanJobId}`);

            page = await resilientBrowser.newPage();
            try {
              await page.goto(applicationLink, { waitUntil: "domcontentloaded", timeout: 45000 });
            } catch (navErr: any) {
              console.warn(`[Wellfound] Navigation timeout or error for job ID ${cleanJobId}:`, navErr.message);
              return;
            }
            try {
              await page.waitForSelector('h1, #job-description', { timeout: 10000 });
            } catch {}
            await delay(WAIT_TIME);

            const data = await extractData(page, jobId);
            await delay(WAIT_TIME);

            const { role, companyName, salary, experience, employmentType, location, skills, about } = data;
            console.log(`[Wellfound] Job ID ${cleanJobId} parsed: Role="${role}", Company="${companyName}"`);

            const ruleCheck = validateJobRules({
              companyName,
              role,
              description: about,
              salary,
              employmentType,
              requireCompany: true,
              requireDescription: true,
            });
            if (!ruleCheck.passed) {
              console.log(`[Wellfound] Skipping job ID ${cleanJobId}: ${ruleCheck.reasons.join(" ")}`);
              return;
            }

            // Check centralized availability/closed/expired signals before attempting apply
            const preAvailability = await detectPageAvailability(page, {
              applyControlOverride: {
                isAlreadyAppliedSignal: await isApplicationSubmitted(page),
              },
            });
            if (preAvailability.isExpired || preAvailability.isClosed) {
              console.log(`[Wellfound] Skipping job ID ${cleanJobId}: job is ${preAvailability.status} (${preAvailability.reason}).`);
              return;
            }
            if (preAvailability.isAlreadyApplied) {
              console.log(`[Wellfound] Job ID ${cleanJobId} is already applied. Skipping.`);
              return;
            }

            const fullDescription = [
              salary ? `Salary: ${salary}` : "",
              location ? `Location: ${location}` : "",
              experience ? `Experience: ${experience}` : "",
              skills ? `Skills: ${skills}` : "",
              about ? `About:\n${about}` : ""
            ].filter(Boolean).join("\n\n");

            const preExternalLink = await page.evaluate(() => {
              const links = Array.from(document.querySelectorAll<HTMLAnchorElement>('a[href]'));
              for (const a of links) {
                const href = (a.href || '').trim();
                const t = (a.textContent || '').trim().toLowerCase();
                if (
                  href.startsWith('http') &&
                  !href.includes('wellfound.com') &&
                  (t.includes('apply') || a.getAttribute('data-test')?.includes('SubmitButton'))
                ) {
                  return href;
                }
              }
              return null;
            });

            const pageDup = await claim.checkAndRegister({
              jobId: cleanJobId,
              portalApplyLink: applicationLink,
              websiteApplyLink: preExternalLink,
              extraLinks: [page.url()],
            });
            if (pageDup.exists) {
              console.log(`[Wellfound] Skipping ${cleanJobId}: already tracked (${pageDup.status || "duplicate"}, ${pageDup.matchedBy}: ${pageDup.matchedValue}, applied=${pageDup.isApplied}).`);
              return;
            }

            const jobData: DataJob = {
              id: null,
              sourceName: "Wellfound",
              sourceJobId: jobId,
              companyName,
              jobId: null,
              description: fullDescription,
              link: preExternalLink || applicationLink,
              portal_link: applicationLink,
              role
            };

            const applyOutcome = await tryApplyJob(page, resilientBrowser, jobData);

            if (applyOutcome === "closed_or_unavailable") {
              console.log(`[Wellfound] Skipping job ID ${cleanJobId}: job is closed or unavailable (not marked applied).`);
              return;
            }

            if (applyOutcome === "already_applied") {
              console.log(`[Wellfound] Job ID ${cleanJobId} was explicitly already applied. Recording as applied.`);
              const id = await saveEligibleAndAppliedJob(jobData);
              if (id) {
                await addToProcessStream(
                  { id },
                  { portal_link: jobData.portal_link, apply_link: jobData.link },
                  { browser: resilientBrowser }
                );
              }
              return;
            }

            if (applyOutcome === "applied") {
              console.log(`[Wellfound] Applied successfully (verified) for job ID: ${cleanJobId}`);
              const id = await saveEligibleAndAppliedJob(jobData);
              if (id) {
                await addToProcessStream(
                  { id },
                  { portal_link: jobData.portal_link, apply_link: jobData.link },
                  { browser: resilientBrowser }
                );
              }
              incrementJobsAutoApplied();
              incrementJobsScraped();
            } else {
              const postDup = await claim.checkAndRegister({
                jobId: cleanJobId,
                portalApplyLink: applicationLink,
                websiteApplyLink: jobData.link !== applicationLink ? jobData.link : preExternalLink,
                extraLinks: [page.url()],
              });
              if (postDup.exists) {
                console.log(`[Wellfound] Skipping ${cleanJobId} after resolving apply link: already tracked (${postDup.status || "duplicate"}, ${postDup.matchedBy}: ${postDup.matchedValue}, applied=${postDup.isApplied}).`);
                return;
              }
              console.log(`[Wellfound] Not auto-applied (${applyOutcome}) for job ID: ${cleanJobId}. Saving to DB and stream.`);
              const id = await saveJob(jobData);
              if (id) {
                await addToProcessStream(
                  { id },
                  { portal_link: jobData.portal_link, apply_link: jobData.link },
                  { browser: resilientBrowser }
                );
                incrementJobsScraped();
              }
            }

            await delay(WAIT_TIME);
          }
        );

        if (lockOutcome.skipped) {
          console.log(
            `[Wellfound] Skipping ${cleanJobId}: already tracked (${lockOutcome.duplicate.status || "duplicate"}, ${lockOutcome.duplicate.matchedBy}: ${lockOutcome.duplicate.matchedValue}, applied=${lockOutcome.duplicate.isApplied}).`
          );
        }
      } catch (err) {
        console.error(`[Wellfound] Error processing job ID ${jobId}:`, err);
      } finally {
        await closeChildTabs(resilientBrowser, page);
        await safeClosePage(page);
      }
    }
  } finally {
    releaseProcessingQueue(queueToken);
  }
}
