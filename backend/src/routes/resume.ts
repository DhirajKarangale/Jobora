import { type Request, type Response } from "express";
import { getJobResumeInfo } from "../cloud/db/index.ts";
import {
  saveResumeToDownloads,
  verifyReadableResumeFile,
} from "../utils/resumeDownload.ts";

export async function downloadResume(req: Request, res: Response): Promise<void> {
  try {
    const jobId = String(req.params.jobId || "").trim();
    if (!jobId) {
      res.status(400).json({ success: false, error: "Missing jobId" });
      return;
    }

    const jobInfo = await getJobResumeInfo(jobId);
    if (!jobInfo || !jobInfo.resumePath) {
      res.status(404).json({ success: false, error: "Resume not available" });
      return;
    }

    const safeSourcePath = await verifyReadableResumeFile(jobInfo.resumePath);
    if (!safeSourcePath) {
      res.status(404).json({ success: false, error: "Resume not available" });
      return;
    }

    const { fileName, savedPath } = await saveResumeToDownloads(safeSourcePath);

    res.json({
      success: true,
      fileName,
      savedPath,
    });
  } catch (error) {
    console.error("Failed to download resume:", error);
    res.status(500).json({ success: false, error: "Failed to download resume" });
  }
}
