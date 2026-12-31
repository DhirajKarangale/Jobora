import { type Page } from "puppeteer-core";
import { type DataJob } from "../../utils/constants.ts";
import { validateJobRules } from "../../utils/jobValidator.ts";
import { type ResilientBrowser } from "../../utils/resilientBrowser.ts";
import { saveJob, saveEligibleAndAppliedJob } from "../../cloud/db/index.ts";
import { addToProcessStream } from "../../cloud/redis/index.ts";
import { checkJobDuplicate } from "../../utils/jobDuplicateChecker.ts";

export interface InstahyreModalJobInfo {
  companyName: string | null;
  cleanJobId: string;
  isAlreadyProcessed: boolean;
  isBlacklisted: boolean;
  isRuleBlocked: boolean;
  ruleBlockReasons: string[];
  jobData: DataJob | null;
}

export async function extractModalJobData(page: Page): Promise<InstahyreModalJobInfo> {
  try {
    const data = await page.evaluate(() => {
      const isVis = (el: Element | null): boolean => {
        if (!el) return false;
        const h = el as HTMLElement;
        const s = window.getComputedStyle(h);
        return s.display !== "none" && s.visibility !== "hidden" && (h.offsetWidth > 0 || h.offsetHeight > 0);
      };

      const modalCandidates = Array.from(
        document.querySelectorAll(
          ".modal.in, .modal.show, .application-modal-wrap, #application-modal, div[role='dialog'], .modal-dialog"
        )
      );
      const modal = modalCandidates.find(isVis) || document;

      const companyName = modal.querySelector("h2.company-name")?.textContent?.trim() || null;

      const locationIcon = modal.querySelector("i.fa-map-marker");
      const location = locationIcon?.parentElement?.textContent?.trim() || null;
      const experience = modal.querySelector(".experience")?.textContent?.trim() || null;
      const role = modal.querySelector("h1")?.textContent?.trim() || null;
      const description = modal.querySelector("div.profile-content.job-description")?.textContent?.trim() || null;
      const companyLink = (modal.querySelector("a#employer-website") as HTMLAnchorElement)?.href || null;

      const oppId = modal.querySelector("[data-job-id]")?.getAttribute("data-job-id")
        || modal.querySelector("[id^='opportunity-']")?.id?.replace("opportunity-", "")
        || (companyName && role ? `instahyre-${companyName}-${role}`.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") : "");

      // Only accept Instahyre's own job/opportunity URLs — never grab external LinkedIn links from JD body
      const portalAnchors = Array.from(
        modal.querySelectorAll('a[href*="/job-"], a[href*="/opportunity/"]')
      ) as HTMLAnchorElement[];
      const instahyreAnchor = portalAnchors.find(a => {
        try {
          const u = new URL(a.href, window.location.origin);
          return u.hostname.toLowerCase().endsWith("instahyre.com");
        } catch {
          return false;
        }
      });
      const portalLink = instahyreAnchor?.href
        || (window.location.hostname.toLowerCase().endsWith("instahyre.com") && window.location.href.includes("/job-")
          ? window.location.href
          : null);

      return {
        companyName,
        location,
        experience,
        role,
        description,
        companyLink,
        opportunityId: oppId,
        portalLink,
      };
    });

    if (!data.companyName) {
      return {
        companyName: "",
        cleanJobId: "",
        isAlreadyProcessed: false,
        isBlacklisted: false,
        isRuleBlocked: false,
        ruleBlockReasons: [],
        jobData: null,
      };
    }

    const cleanJobId = data.opportunityId ? data.opportunityId.trim().toLowerCase() : "";
    const ruleCheck = validateJobRules({
      companyName: data.companyName,
      role: data.role,
      description: data.description,
    });
    const isBlacklisted = ruleCheck.isBlacklisted;

    // Do NOT pass a#employer-website (usually the corporate homepage) as a dedup key
    const dupCheck = await checkJobDuplicate({
      jobId: cleanJobId,
      portalApplyLink: data.portalLink,
    });

    const fullDescription = [
      data.experience ? `Experience: ${data.experience}` : "",
      data.location ? `Location: ${data.location}` : "",
      data.description || ""
    ].filter(Boolean).join("\n\n");

    const jobData: DataJob = {
      id: null,
      sourceName: "Instahyre",
      sourceJobId: cleanJobId,
      companyName: data.companyName,
      jobId: cleanJobId,
      description: fullDescription,
      link: data.portalLink || data.companyLink || "",
      portal_link: data.portalLink || null,
      role: data.role
    };

    return {
      companyName: data.companyName,
      cleanJobId,
      isAlreadyProcessed: dupCheck.exists,
      isBlacklisted,
      isRuleBlocked: !ruleCheck.passed,
      ruleBlockReasons: ruleCheck.reasons,
      jobData,
    };
  } catch (error) {
    console.log("Error extracting Instahyre job data:", error);
    return {
      companyName: null,
      cleanJobId: "",
      isAlreadyProcessed: false,
      isBlacklisted: false,
      isRuleBlocked: false,
      ruleBlockReasons: [],
      jobData: null,
    };
  }
}

export async function saveInstahyreAppliedJob(
  jobData: DataJob,
  browser?: ResilientBrowser
): Promise<string> {
  const payload: DataJob = {
    ...jobData,
    link: jobData.link || jobData.portal_link || "",
  };
  const id = await saveEligibleAndAppliedJob(payload);
  if (id) {
    await addToProcessStream(
      { id },
      { portal_link: payload.portal_link, apply_link: payload.link },
      { browser }
    );
  }
  return id;
}

export async function saveInstahyreExternalJob(
  jobData: DataJob,
  resolvedLink: string | null | undefined,
  extraIds?: (string | null | undefined)[],
  extraLinks?: (string | null | undefined)[],
  browser?: ResilientBrowser
): Promise<boolean> {
  const cleanWebsiteLink = resolvedLink?.trim() || null;
  const postDup = await checkJobDuplicate({
    jobId: jobData.sourceJobId,
    extraIds,
    portalApplyLink: jobData.portal_link,
    websiteApplyLink: cleanWebsiteLink,
    extraLinks,
  });

  if (postDup.exists) {
    console.log(
      `[Instahyre] Skipping ${jobData.companyName || jobData.sourceJobId}: already tracked (${postDup.status || "duplicate"}, ${postDup.matchedBy}: ${postDup.matchedValue}, applied=${postDup.isApplied}).`
    );
    return false;
  }

  const payload: DataJob = {
    ...jobData,
    link: cleanWebsiteLink || jobData.portal_link || jobData.link || "",
  };

  const id = await saveJob(payload);
  if (!id) return false;

  await addToProcessStream(
    { id },
    { portal_link: payload.portal_link, apply_link: payload.link },
    { browser }
  );
  return true;
}
