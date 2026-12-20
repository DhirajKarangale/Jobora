import { type Request, type Response } from "express";
import { getAllEligibleJobs, updateJobStatus } from "../cloud/db/index.ts";
import { isValidJobStatus } from "../utils/constants.ts";

export async function getEligibleJobs(_req: Request, res: Response): Promise<void> {
  try {
    const jobs = await getAllEligibleJobs();

    if (jobs.length === 0) {
      res.json(null);
      return;
    }

    res.json(jobs);
  } catch (error) {
    res.json(null);
  }
}

export async function updateJobStatusHandler(req: Request, res: Response): Promise<void> {
  try {
    const jobId = String(req.params.jobId || req.body?.jobId || "").trim();
    const { status } = req.body ?? {};

    if (!jobId || !isValidJobStatus(status)) {
      res.status(400).json({
        error: "Invalid or missing jobId or status. Must be one of: review_pending, open_to_apply, applied, expired, not_eligible",
      });
      return;
    }

    const updated = await updateJobStatus(jobId, status);
    if (!updated) {
      res.status(404).json({ error: "Job not found" });
      return;
    }

    res.json({
      success: true,
      jobId: updated.id,
      status: updated.status,
      appliedDate: updated.appliedDate,
    });
  } catch (error) {
    res.status(500).json({ error: "Failed to update job status" });
  }
}
