import { type Page } from "puppeteer-core";
import { ResilientBrowser } from "../../utils/resilientBrowser.ts";
import { filterExistingJobIds } from "../../cloud/db/index.ts";
import { setTimeout as delay } from "node:timers/promises";
import { WAIT_TIME } from "../../utils/constants.ts";
import { JOB_PORTAL_PAGINATATION } from "../../utils/constants.ts";
import { safeClosePage } from "../../utils/popupManager.ts";
import { getProcessState } from "../../utils/automationState.ts";

const MAX_RETRIES = 3;
const JOB_SELECTOR = 'div[componentkey^="job-card-component-ref-"]';
const NEXT_BUTTON_SELECTOR = '[data-testid="pagination-controls-next-button-visible"]';

interface ExtractedJobIds {
  allIds: string[];
  eligibleIds: string[];
  ignoredCount: number;
}

function isConnectionClosedError(err: unknown): boolean {
  if (!err || typeof err !== "object") return false;
  const e = err as { name?: string; message?: string };
  return (
    e.name === "ConnectionClosedError" ||
    /connection closed|session closed|target closed/i.test(e.message || "")
  );
}

async function extractJobIds(page: Page): Promise<ExtractedJobIds> {
  for (let attempt = 1; attempt <= MAX_RETRIES; attempt++) {
    if (!getProcessState().isRunning || !page.browser().connected || page.isClosed()) {
      return { allIds: [], eligibleIds: [], ignoredCount: 0 };
    }

    try {
      await page.waitForSelector(JOB_SELECTOR, { visible: true, timeout: 10000 });

      const result = await page.evaluate(selector => {
        const ignoredStatuses = new Set(["applied", "viewed"]);
        const normalize = (value: string) => value.replace(/\s+/g, " ").trim().toLowerCase();
        const isIgnoredCard = (card: Element): boolean => {
          const nodes = card.querySelectorAll("p, span, div");
          for (const node of nodes) {
            if (node.tagName === "DIV" && node.children.length > 0) continue;
            const text = normalize(node.textContent || "");
            if (ignoredStatuses.has(text)) return true;
          }
          return false;
        };

        const allIdsSet = new Set<string>();
        const ignoredIdsSet = new Set<string>();

        for (const card of document.querySelectorAll(selector)) {
          const id = card.getAttribute("componentkey")?.replace("job-card-component-ref-", "").trim();
          if (!id) continue;

          allIdsSet.add(id);
          if (!ignoredIdsSet.has(id) && isIgnoredCard(card)) {
            ignoredIdsSet.add(id);
          }
        }

        const allIds = [...allIdsSet];
        const eligibleIds = allIds.filter(id => !ignoredIdsSet.has(id));

        return {
          allIds,
          eligibleIds,
          ignoredCount: ignoredIdsSet.size,
        };
      }, JOB_SELECTOR);

      if (result.allIds.length > 0) return result;
    } catch (err) {
      if (!page.browser().connected || page.isClosed() || isConnectionClosedError(err)) {
        return { allIds: [], eligibleIds: [], ignoredCount: 0 };
      }
    }

    if (!page.browser().connected || page.isClosed()) {
      return { allIds: [], eligibleIds: [], ignoredCount: 0 };
    }

    await page.reload({ waitUntil: "domcontentloaded", timeout: 45000 }).catch(() => {});
  }

  return { allIds: [], eligibleIds: [], ignoredCount: 0 };
}

async function waitForNextPage(
  page: Page,
  previousJobIds: string[]
): Promise<boolean> {
  try {
    await page.waitForFunction(
      (selector, previousIds) => {
        const currentIds = [
          ...new Set(
            [...document.querySelectorAll(selector)]
              .map(el => el.getAttribute("componentkey")?.replace("job-card-component-ref-", "").trim())
              .filter(Boolean)
          ),
        ];

        if (currentIds.length === 0) return false;

        if (currentIds.length !== previousIds.length) return true;

        return currentIds.some((id, i) => id !== previousIds[i]);
      },
      { timeout: 15000 },
      JOB_SELECTOR,
      previousJobIds
    );

    return true;
  } catch {
    return false;
  }
}

export async function getJobIds(browser: ResilientBrowser, searchUrl: string) {
  const page = await browser.newPage();
  const jobIds = new Set<string>();

  try {
    try {
      await page.goto(searchUrl, { waitUntil: "domcontentloaded", timeout: 45000 });
    } catch (error) {
      if (!page.browser().connected || page.isClosed() || isConnectionClosedError(error)) {
        console.error("[LinkedIn] Browser disconnected while loading search page.");
      } else {
        console.error("[LinkedIn] Search page navigation failed:", error);
      }
      return [];
    }

    let pageCount = JOB_PORTAL_PAGINATATION;

    while (pageCount-- > 0) {
      await delay(WAIT_TIME);
      if (!page.browser().connected || page.isClosed()) {
        console.error("[LinkedIn] Browser disconnected while extracting job IDs.");
        break;
      }

      const { allIds, eligibleIds, ignoredCount } = await extractJobIds(page);
      await delay(WAIT_TIME);

      if (!page.browser().connected || page.isClosed()) {
        console.error("[LinkedIn] Browser disconnected while extracting job IDs.");
        break;
      }

      if (allIds.length === 0) break;
      if (ignoredCount > 0) {
        console.log(`[LinkedIn] Ignored ${ignoredCount} Applied/Viewed job(s) on current page.`);
      }
      eligibleIds.forEach(id => {
        if (id) jobIds.add(id.trim().toLowerCase());
      });

      const exists = await page.$(NEXT_BUTTON_SELECTOR);
      if (!exists) break;
      await page.click(NEXT_BUTTON_SELECTOR);

      const pageChanged = await waitForNextPage(page, allIds);
      if (!pageChanged) break;
    }
  } catch (err) {
    if (!page.browser().connected || page.isClosed() || isConnectionClosedError(err)) {
      console.error("[LinkedIn] Browser disconnected while extracting job IDs.");
    } else {
      throw err;
    }
  } finally {
    await safeClosePage(page);
  }

  if (jobIds.size === 0) return [];
  const uniqueJobIds = await filterExistingJobIds(jobIds);
  return uniqueJobIds;
}
