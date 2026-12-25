import { redis } from "./config.ts";
import { getJobLinksById } from "../db/index.ts";
import { hasValidJobLinks, isWebsiteApplyLink } from "../../utils/constants.ts";
import { invalidateRedisQueueCache } from "../../utils/jobDuplicateChecker.ts";
import { type ResilientBrowser } from "../../utils/resilientBrowser.ts";
import { validateWebsiteApplyPage } from "../../utils/websiteLinkValidator.ts";

export interface JobQueueLinks {
  portal_link?: string | null;
  apply_link?: string | null;
}

export interface AddToProcessStreamOptions {
  browser?: ResilientBrowser;
  skipWebsiteCheck?: boolean;
}

export async function addToProcessStream(
  data: Record<string, any>,
  links?: JobQueueLinks,
  options?: AddToProcessStreamOptions
): Promise<string> {
  let portalLink: unknown = links ? links.portal_link : data.portal_link;
  let applyLink: unknown = links ? links.apply_link : data.apply_link;

  if (!links && !("portal_link" in data) && !("apply_link" in data)) {
    const jobId = typeof data.id === "string" ? data.id.trim() : "";
    const dbLinks = jobId ? await getJobLinksById(jobId) : null;
    portalLink = dbLinks?.portal_link ?? null;
    applyLink = dbLinks?.apply_link ?? null;
  }

  if (!hasValidJobLinks(portalLink, applyLink)) {
    console.warn(
      `[Queue] Skipping job ${data.id ?? "unknown"}: both portal_link and apply_link are missing or invalid.`
    );
    return "";
  }

  if (!options?.skipWebsiteCheck && isWebsiteApplyLink(portalLink, applyLink)) {
    const websiteCheck = await validateWebsiteApplyPage(applyLink as string, options?.browser);
    if (!websiteCheck.valid) {
      console.warn(
        `[Queue] Skipping job ${data.id ?? "unknown"}: website apply URL failed validation (${applyLink}): ${websiteCheck.reason}`
      );
      return "";
    }
  }

  const streamKey = process.env.REDIS_CONSUMER_PROCESS;
  if (!streamKey) {
    throw new Error("Missing required environment variable: REDIS_CONSUMER_PROCESS");
  }

  const fields: string[] = [];
  for (const [key, value] of Object.entries(data)) {
    fields.push(
      key,
      typeof value === "object" && value !== null
        ? JSON.stringify(value)
        : String(value ?? "")
    );
  }

  if (fields.length === 0) {
    throw new Error("Cannot add empty object to Redis stream");
  }

  const messageId = await redis.xadd(streamKey, "*", ...fields);
  if (!messageId) {
    throw new Error(`Failed to add message to stream: ${streamKey}`);
  }

  invalidateRedisQueueCache();
  return messageId;
}
