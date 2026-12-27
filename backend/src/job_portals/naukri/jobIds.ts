import { type Page } from "puppeteer-core";
import { ResilientBrowser } from "../../utils/resilientBrowser.ts";
import { filterExistingJobIds } from "../../cloud/db/index.ts";
import { setTimeout as delay } from "node:timers/promises";
import { JOB_PORTAL_PAGINATATION, NAUKRI_URL_JOB_SEARCH, WAIT_TIME } from "../../utils/constants.ts";
import { safeClosePage } from "../../utils/popupManager.ts";

const JOB_LINK_SELECTOR = 'a.title';

async function extractJobIds(page: Page): Promise<string[]> {
  try {
    await page.waitForSelector(JOB_LINK_SELECTOR, { visible: true, timeout: 10000 });
    const ids = await page.$$eval(JOB_LINK_SELECTOR, links => {
      return links
        .map(link => (link as HTMLAnchorElement).href)
        .filter(href => href && href.includes("/job-listings-"))
        .map(href => {
          try {
            const url = new URL(href);
            const path = url.pathname;
            const slug = path.replace("/job-listings-", "");
            const numericMatch = slug.match(/-(\d{6,})$/);
            if (numericMatch) return numericMatch[1];
            const fallbackMatch = slug.match(/-([0-9a-zA-Z]{6,})$/);
            return fallbackMatch && /\d/.test(fallbackMatch[1]) ? fallbackMatch[1] : "";
          } catch {
            return "";
          }
        })
        .filter(id => id !== "");
    });
    return ids;
  } catch (error) {
    return [];
  }
}

export async function getJobIds(browser: ResilientBrowser): Promise<string[]> {
  const page = await browser.newPage();
  const jobIds = new Set<string>();
  try {
    try {
      await page.goto(NAUKRI_URL_JOB_SEARCH, { waitUntil: "domcontentloaded", timeout: 45000 });
    } catch (err: any) {
      console.error("[Naukri] Search page navigation timeout or error:", err.message);
      return [];
    }
    await delay(WAIT_TIME);

    let pageCount = JOB_PORTAL_PAGINATATION;

    while (pageCount-- > 0) {
      const currentJobIds = await extractJobIds(page);
      await delay(WAIT_TIME);

      if (currentJobIds.length === 0) {
        break;
      }

      const initialSize = jobIds.size;
      currentJobIds.forEach(id => {
        if (id) jobIds.add(id.trim().toLowerCase());
      });

      if (jobIds.size === initialSize) {
        break;
      }

      try {
        const prevFirstHref = await page.$eval(JOB_LINK_SELECTOR, el => (el as HTMLAnchorElement).href).catch(() => '');
        const nextBtn = await page.evaluateHandle(() => {
          const spans = Array.from(document.querySelectorAll('a.styles_btn-secondary__2AsIP span, a[class*="btn-secondary"] span'));
          const nextSpan = spans.find(span => span.textContent?.trim().toLowerCase() === 'next');
          const nextEl = nextSpan?.closest('a, button') || nextSpan?.parentElement || null;
          if (!nextEl) return null;

          const isInactive = (el: Element) => {
            const style = window.getComputedStyle(el);
            const className = typeof el.className === 'string' ? el.className.toLowerCase() : '';
            return Boolean(
              (el as HTMLButtonElement).disabled ||
              el.hasAttribute('disabled') ||
              el.getAttribute('aria-disabled') === 'true' ||
              className.includes('disabled') ||
              style.pointerEvents === 'none' ||
              style.display === 'none' ||
              style.visibility === 'hidden'
            );
          };

          const rect = nextEl.getBoundingClientRect();
          if (isInactive(nextEl) || (nextSpan && isInactive(nextSpan)) || rect.width === 0 || rect.height === 0) {
            return null;
          }

          return nextEl;
        });

        try {
          const nextEl = nextBtn.asElement();

          if (!nextEl) {
            console.log("[Naukri] Next button not found or inactive. Reached last page.");
            break;
          }

          await (nextEl as any).click();
          const pageChanged = await page.waitForFunction(
            (sel, prevHref) => {
              const first = document.querySelector(sel) as HTMLAnchorElement | null;
              return !!first && first.href !== prevHref;
            },
            { timeout: 10000 },
            JOB_LINK_SELECTOR,
            prevFirstHref
          ).then(() => true).catch(() => false);

          if (!pageChanged) {
            console.log("[Naukri] Page did not change after clicking Next. Reached last page.");
            break;
          }

          await delay(WAIT_TIME);
        } finally {
          await nextBtn.dispose().catch(() => {});
        }
      } catch (err) {
        console.log("[Naukri] Unable to navigate to next page. Reached last page.");
        break;
      }
    }

    await delay(WAIT_TIME);
  } finally {
    await safeClosePage(page);
  }
  const uniqueJobIds = await filterExistingJobIds(jobIds);
  return uniqueJobIds;
}
