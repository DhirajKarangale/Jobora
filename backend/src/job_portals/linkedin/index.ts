import { ResilientBrowser } from "../../utils/resilientBrowser.ts";
import { getJobIds } from "./jobIds.ts";
import { getJobData } from "./jobData.ts";
import { LINKEDIN_URL_JOB_SEARCH, LINKEDIN_URL_JOB_SEARCH_EASY_APPLY } from "../../utils/constants.ts";
import { loadProfileBundle } from "../../profile/loader.ts";

export default async function linkedin(browser: ResilientBrowser): Promise<void> {
  console.log("Starting LinkedIn Pipelines in parallel...");

  const autoApplyPipeline = async () => {
    try {
      console.log("Started LinkedIn Auto Apply Pipeline...");
      const autoJobIds = await getJobIds(browser, LINKEDIN_URL_JOB_SEARCH_EASY_APPLY);
      await getJobData(browser, autoJobIds);
      console.log("Finished LinkedIn Auto Apply Pipeline.");
    } catch (e) {
      console.error("Error in LinkedIn Auto Apply Pipeline:", e);
    }
  };

  const manualApplyPipeline = async () => {
    try {
      console.log("Started LinkedIn Manual Apply (Website) Pipeline...");
      const manualJobIds = await getJobIds(browser, LINKEDIN_URL_JOB_SEARCH);
      await getJobData(browser, manualJobIds);
      console.log("Finished LinkedIn Manual Apply Pipeline.");
    } catch (e) {
      console.error("Error in LinkedIn Manual Apply Pipeline:", e);
    }
  };

  const autoApplyEnabled = loadProfileBundle().workflow_policies.portal_automation.linkedin_auto_apply_enabled;
  const pipelines: Promise<void>[] = [manualApplyPipeline()];
  if (autoApplyEnabled) {
    pipelines.unshift(autoApplyPipeline());
  }
  await Promise.all(pipelines);
}
