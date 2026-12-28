import { type Browser, type Page } from "puppeteer-core";
import { closeBrowser, edge } from "./browserManager.ts";
import { getProcessState } from "./automationState.ts";
import { beginManagedPageCreation, endManagedPageCreation } from "./popupManager.ts";

const NAME_POLYFILL_SCRIPT = `
if (typeof window.__name === "undefined") {
  window.__name = function(target, value) {
    try {
      Object.defineProperty(target, "name", { value: value, configurable: true });
    } catch {}
    return target;
  };
}
`;

const nameHelperPages = new WeakSet<Page>();

/**
 * Ensures esbuild/tsx's `__name` helper exists in the browser page context
 * (on current documents and every future navigation/frame) so serialized
 * `page.evaluate(...)` callbacks containing named helper functions do not throw
 * `ReferenceError: __name is not defined`.
 */
export async function ensurePageNameHelper(page: Page): Promise<void> {
  if (!nameHelperPages.has(page)) {
    nameHelperPages.add(page);
    try {
      await page.evaluateOnNewDocument(NAME_POLYFILL_SCRIPT);
    } catch {}
  }
  try {
    await page.evaluate(NAME_POLYFILL_SCRIPT);
  } catch {}
}

/**
 * A wrapper around Puppeteer's Browser that automatically reconnects
 * if the browser gets disconnected mid-work. All portals should use
 * `getBrowser()` and `newPage()` from this class instead of accessing
 * the raw Browser directly.
 */
export class ResilientBrowser {
  private browser: Browser;
  private portalName: string;

  constructor(browser: Browser, portalName: string) {
    this.browser = browser;
    this.portalName = portalName;
  }

  /** Returns a connected browser, restarting it if disconnected. */
  async getBrowser(): Promise<Browser> {
    if (!getProcessState().isRunning) {
      throw new Error(`[${this.portalName}] Automation stopped.`);
    }

    if (this.browser && this.browser.connected) {
      return this.browser;
    }

    console.log(`[${this.portalName}] Browser disconnected. Restarting...`);
    this.browser = await edge();
    if (!getProcessState().isRunning) {
      await closeBrowser(this.browser);
      throw new Error(`[${this.portalName}] Automation stopped.`);
    }
    console.log(`[${this.portalName}] Browser restarted successfully.`);
    return this.browser;
  }

  /** Opens a new page, restarting the browser first if needed. */
  async newPage(): Promise<Page> {
    if (!getProcessState().isRunning) {
      throw new Error(`[${this.portalName}] Automation stopped.`);
    }

    let page: Page | undefined;
    for (let attempt = 0; attempt < 2; attempt++) {
      if (!getProcessState().isRunning) {
        throw new Error(`[${this.portalName}] Automation stopped.`);
      }
      const browser = await this.getBrowser();
      beginManagedPageCreation();
      try {
        page = await browser.newPage();
        endManagedPageCreation(page.target());
        break;
      } catch (err: any) {
        endManagedPageCreation(null);
        const isClosed =
          !browser.connected ||
          err?.name === "ConnectionClosedError" ||
          /connection closed/i.test(err?.message || "");
        if (attempt === 0 && isClosed && getProcessState().isRunning) {
          continue;
        }
        throw err;
      }
    }
    if (!page) {
      throw new Error(`[${this.portalName}] Failed to open a new page.`);
    }
    await ensurePageNameHelper(page);
    return page;
  }

  /** Returns all open pages, restarting the browser first if needed. */
  async pages(): Promise<Page[]> {
    if (!getProcessState().isRunning) {
      throw new Error(`[${this.portalName}] Automation stopped.`);
    }
    const browser = await this.getBrowser();
    return browser.pages();
  }

  /** Check if browser is currently connected. */
  get connected(): boolean {
    return this.browser && this.browser.connected;
  }

  /** Get the raw browser (for rare cases like checking page handles). */
  get raw(): Browser {
    return this.browser;
  }
}
