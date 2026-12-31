import { type Request, type Response } from "express";
import { getJobById } from "../cloud/db/index.ts";
import { dispatchValidateJob } from "../utils/externalResumeServiceManager.ts";
import { validateJobCandidate } from "../utils/jobValidator.ts";

function extractReadableJdFromDescription(rawDesc: string | null | undefined): {
  jdText: string;
  employmentType: string | null;
  salary: string | null;
} {
  const trimmed = (rawDesc || "").trim();
  if (!trimmed) return { jdText: "", employmentType: null, salary: null };
  if (trimmed.startsWith("{") && trimmed.endsWith("}")) {
    try {
      const parsed = JSON.parse(trimmed) as Record<string, unknown>;
      const asStr = (v: unknown) =>
        typeof v === "string" && v.trim() && v.trim().toLowerCase() !== "not provided"
          ? v.trim()
          : "";
      const asArr = (v: unknown) =>
        Array.isArray(v)
          ? v
              .filter((x): x is string => typeof x === "string" && x.trim().length > 0)
              .map((x) => x.trim())
          : [];

      const parts: string[] = [];
      const role = asStr(parsed.role || parsed.title);
      const location = asStr(parsed.location);
      const experience = asStr(parsed.experience);
      const education = asStr(parsed.education);
      const salary = asStr(parsed.salary);
      const employmentType = asStr(parsed.employment_type);
      const domain = asStr(parsed.domain);
      const reqSkills = asArr(parsed.required_core_skills).length
        ? asArr(parsed.required_core_skills)
        : asArr(parsed.core_skills).length
          ? asArr(parsed.core_skills)
          : asArr(parsed.skills);
      const prefSkills = asArr(parsed.preferred_skills);
      const secSkills = asArr(parsed.secondary_skills);
      const responsibilities = asArr(parsed.responsibilities);
      const extra = asArr(parsed.extra);

      if (role) parts.push(`Role: ${role}`);
      if (location) parts.push(`Location: ${location}`);
      if (experience) parts.push(`Experience: ${experience}`);
      if (education) parts.push(`Education: ${education}`);
      if (employmentType) parts.push(`Employment Type: ${employmentType}`);
      if (salary) parts.push(`Salary: ${salary}`);
      if (domain) parts.push(`Domain: ${domain}`);
      if (reqSkills.length) parts.push(`Required Skills: ${reqSkills.join(", ")}`);
      if (prefSkills.length) parts.push(`Preferred Skills: ${prefSkills.join(", ")}`);
      if (secSkills.length) parts.push(`Secondary Skills: ${secSkills.join(", ")}`);
      if (responsibilities.length) {
        parts.push(`Responsibilities:\n${responsibilities.map((r) => `- ${r}`).join("\n")}`);
      }
      if (extra.length) {
        parts.push(`Additional Details:\n${extra.map((e) => `- ${e}`).join("\n")}`);
      }

      if (parts.length > 0) {
        return {
          jdText: parts.join("\n\n"),
          employmentType: employmentType || null,
          salary: salary || null,
        };
      }
    } catch {
      // Fall back to raw description text
    }
  }
  return { jdText: trimmed, employmentType: null, salary: null };
}

export async function validateJobHandler(req: Request, res: Response): Promise<void> {
  try {
    const body = req.body ?? {};
    const jobRecordId = typeof body.jobRecordId === "string" ? body.jobRecordId.trim() : "";

    let existingRecord: Awaited<ReturnType<typeof getJobById>> = null;
    if (jobRecordId) {
      existingRecord = await getJobById(jobRecordId);
      if (!existingRecord) {
        res.status(404).json({ error: "Job record not found" });
        return;
      }
    }

    const rawJdText =
      typeof body.jdText === "string" && body.jdText.trim()
        ? body.jdText.trim()
        : typeof body.description === "string" && body.description.trim()
          ? body.description.trim()
          : "";

    const extractedFromRecord = existingRecord
      ? extractReadableJdFromDescription(existingRecord.description)
      : { jdText: "", employmentType: null, salary: null };

    const effectiveJdText = rawJdText || extractedFromRecord.jdText;
    const jobUrl =
      typeof body.jobUrl === "string" && body.jobUrl.trim()
        ? body.jobUrl.trim()
        : existingRecord?.link || existingRecord?.portal_link || null;
    const portalApplyLink =
      typeof body.portalApplyLink === "string" && body.portalApplyLink.trim()
        ? body.portalApplyLink.trim()
        : existingRecord?.portal_link || null;
    const websiteApplyLink =
      typeof body.websiteApplyLink === "string" && body.websiteApplyLink.trim()
        ? body.websiteApplyLink.trim()
        : existingRecord?.link && existingRecord.link !== existingRecord.portal_link
          ? existingRecord.link
          : null;
    const jobId =
      typeof body.jobId === "string" && body.jobId.trim()
        ? body.jobId.trim()
        : typeof body.externalJobId === "string" && body.externalJobId.trim()
          ? body.externalJobId.trim()
          : null;
    const companyName =
      typeof body.company === "string" && body.company.trim()
        ? body.company.trim()
        : typeof body.companyName === "string" && body.companyName.trim()
          ? body.companyName.trim()
          : existingRecord?.companyName || null;
    const role =
      typeof body.role === "string" && body.role.trim()
        ? body.role.trim()
        : existingRecord?.role || null;
    const sourceName =
      typeof body.sourceName === "string" && body.sourceName.trim()
        ? body.sourceName.trim()
        : existingRecord?.sourceName || null;
    const employmentType =
      typeof body.employmentType === "string" && body.employmentType.trim()
        ? body.employmentType.trim()
        : extractedFromRecord.employmentType;
    const salary =
      typeof body.salary === "string" && body.salary.trim()
        ? body.salary.trim()
        : extractedFromRecord.salary;

    if (!jobUrl && !portalApplyLink && !websiteApplyLink && !jobId && !effectiveJdText) {
      res.status(400).json({
        error: "Provide at least a Job URL, Job ID, jobRecordId, or job description to validate.",
      });
      return;
    }

    const requireLiveCheck = body.requireLiveCheck !== false;
    const runAiEvaluation = body.runAiEvaluation !== false;

    const result = await validateJobCandidate({
      sourceName,
      jobId,
      jobUrl,
      portalApplyLink,
      websiteApplyLink,
      companyName,
      role,
      jdText: effectiveJdText,
      employmentType,
      salary,
      requireLiveCheck,
      runAiEvaluation,
      knownRecordStatus: existingRecord?.status ?? null,
      excludeRecordId: existingRecord?.id ?? null,
      duplicateOptions: {
        skipActiveApplyCheck: false,
        skipQueueCheck: false,
        skipRedisCheck: false,
      },
      aiEvaluator: async (payload) => {
        return await dispatchValidateJob({
          jdText: payload.jdText,
          company: payload.company,
          role: payload.role,
          jobUrl: payload.jobUrl,
          externalJobId: payload.externalJobId,
          portalName: payload.portalName,
          deterministicOnly: body.deterministicOnly !== false,
        });
      },
    });

    res.json(result);
  } catch (err) {
    console.error("Failed to validate job:", err);
    res.status(500).json({
      error: err instanceof Error ? err.message : "Failed to validate job",
    });
  }
}
