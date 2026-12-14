import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { type Request, type Response } from "express";
import { getJobResumeInfo } from "../cloud/db/index.ts";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, "../../..");
const AI_DIR = path.resolve(REPO_ROOT, "ai");
const DOWNLOAD_FILE_NAME = "DhirajKarangale.pdf";

function resolveSafeResumePath(storedPath: string): string | null {
  const trimmed = storedPath.trim();
  if (!trimmed) return null;

  const resolved = path.isAbsolute(trimmed)
    ? path.resolve(trimmed)
    : path.resolve(REPO_ROOT, trimmed);

  const relativeToAi = path.relative(AI_DIR, resolved);
  if (relativeToAi.startsWith("..") || path.isAbsolute(relativeToAi)) {
    return null;
  }

  return resolved;
}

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

    const safeSourcePath = resolveSafeResumePath(jobInfo.resumePath);
    if (!safeSourcePath) {
      res.status(404).json({ success: false, error: "Resume not available" });
      return;
    }

    let stats: fs.Stats;
    try {
      stats = await fs.promises.stat(safeSourcePath);
    } catch {
      res.status(404).json({ success: false, error: "Resume not available" });
      return;
    }

    if (!stats.isFile()) {
      res.status(404).json({ success: false, error: "Resume not available" });
      return;
    }

    const downloadsDir = path.join(os.homedir(), "Downloads");
    await fs.promises.mkdir(downloadsDir, { recursive: true });

    const destinationPath = path.join(downloadsDir, DOWNLOAD_FILE_NAME);
    await fs.promises.copyFile(safeSourcePath, destinationPath);

    res.json({
      success: true,
      fileName: DOWNLOAD_FILE_NAME,
      savedPath: destinationPath,
    });
  } catch (error) {
    console.error("Failed to download resume:", error);
    res.status(500).json({ success: false, error: "Failed to download resume" });
  }
}
