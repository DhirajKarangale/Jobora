import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { getResumeDownloadFilename } from "../profile/loader.ts";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, "../../..");
const AI_DIR = path.resolve(REPO_ROOT, "ai");

export function getCurrentDownloadFileName(): string {
  return getResumeDownloadFilename();
}

export function resolveSafeResumePath(storedPath: string): string | null {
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

export async function verifyReadableResumeFile(storedPath: string): Promise<string | null> {
  const safePath = resolveSafeResumePath(storedPath);
  if (!safePath) return null;

  try {
    const stats = await fs.promises.stat(safePath);
    if (!stats.isFile()) return null;
    return safePath;
  } catch {
    return null;
  }
}

export async function saveResumeToDownloads(sourcePath: string): Promise<{
  fileName: string;
  savedPath: string;
}> {
  const downloadsDir = path.join(os.homedir(), "Downloads");
  await fs.promises.mkdir(downloadsDir, { recursive: true });

  const downloadFileName = getResumeDownloadFilename();
  const entries = await fs.promises.readdir(downloadsDir);
  const targetLower = downloadFileName.toLowerCase();
  for (const entry of entries) {
    if (entry.toLowerCase() === targetLower) {
      await fs.promises
        .unlink(path.join(downloadsDir, entry))
        .catch((err: NodeJS.ErrnoException) => {
          if (err?.code !== "ENOENT") {
            throw err;
          }
        });
    }
  }

  const destinationPath = path.join(downloadsDir, downloadFileName);
  await fs.promises.copyFile(sourcePath, destinationPath);

  return {
    fileName: downloadFileName,
    savedPath: destinationPath,
  };
}
