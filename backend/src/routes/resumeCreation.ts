import { EventEmitter } from "node:events";
import fs from "node:fs";
import { type Request, type Response } from "express";
import {
  createResumeWorkflow,
  deleteResumeWorkflow,
  deleteResumeWorkflowsByCategory,
  getResumeWorkflowById,
  isResumePathReferenced,
  listResumeWorkflows,
  markWorkflowFailed,
  removeResumeEmbeddingByPath,
  saveWorkflowJobStatus,
  submitWorkflowApprovalDecision,
  type ResumeCreationWorkflowDTO,
  type WorkflowFilterCategory,
} from "../cloud/db/resumeCreation.ts";
import { isValidJobStatus } from "../utils/constants.ts";
import {
  dispatchResumeWorkflow,
  dispatchStartWorkflow,
  ensureExternalResumeService,
} from "../utils/externalResumeServiceManager.ts";
import { getResumeDownloadFilename, loadProfileBundle } from "../profile/loader.ts";
import {
  resolveSafeResumePath,
  saveResumeToDownloads,
  verifyReadableResumeFile,
} from "../utils/resumeDownload.ts";

const workflowEvents = new EventEmitter();
workflowEvents.setMaxListeners(100);

function broadcastWorkflowEvent(event: string, workflow: ResumeCreationWorkflowDTO): void {
  workflowEvents.emit("sse", { event, workflow });
}

async function cleanupUnreferencedResumeFile(resumePath: string): Promise<void> {
  const safePath = resolveSafeResumePath(resumePath);
  if (!safePath) return;

  const stillReferenced = await isResumePathReferenced(resumePath).catch(() => true);
  if (stillReferenced) return;

  await fs.promises.unlink(safePath).catch(() => undefined);
  await removeResumeEmbeddingByPath(safePath);
}

export async function listWorkflowsHandler(_req: Request, res: Response): Promise<void> {
  try {
    const workflows = await listResumeWorkflows();
    res.json({ workflows });
  } catch (error) {
    console.error("Failed to list resume creation workflows:", error);
    res.status(500).json({ error: "Failed to load resume creation workflows" });
  }
}

export async function getWorkflowHandler(req: Request, res: Response): Promise<void> {
  try {
    const workflowId = String(req.params.workflowId || "").trim();
    const workflow = await getResumeWorkflowById(workflowId);
    if (!workflow) {
      res.status(404).json({ error: "Workflow not found" });
      return;
    }
    res.json({ workflow });
  } catch (error) {
    console.error("Failed to fetch resume creation workflow:", error);
    res.status(500).json({ error: "Failed to load workflow" });
  }
}

export async function createWorkflowHandler(req: Request, res: Response): Promise<void> {
  try {
    const jdText = typeof req.body?.jdText === "string" ? req.body.jdText.trim() : "";
    const company = typeof req.body?.company === "string" ? req.body.company.trim() : undefined;
    const role = typeof req.body?.role === "string" ? req.body.role.trim() : undefined;

    const minJdChars = Number(loadProfileBundle().workflow_policies.resume_creation.min_jd_chars ?? 30);
    if (!jdText || jdText.length < minJdChars) {
      res.status(400).json({ error: `Please provide a complete job description (at least ${minJdChars} characters).` });
      return;
    }

    const workflow = await createResumeWorkflow({ jdText, company, role });
    broadcastWorkflowEvent("workflow_created", workflow);
    res.status(201).json({ workflow });

    // Dispatch asynchronously after sending HTTP 201 so UI receives instant confirmation
    // and live SSE progress updates (including queue time during cold-start if any).
    void dispatchStartWorkflow(workflow.id).catch(async (err) => {
      const msg = err instanceof Error ? err.message : String(err);
      console.error(`Failed to start workflow ${workflow.id}:`, err);
      const failed = await markWorkflowFailed(workflow.id, `Failed to start AI workflow service: ${msg}`).catch(
        () => null
      );
      if (failed) {
        broadcastWorkflowEvent("workflow_updated", failed);
      }
    });
  } catch (error) {
    console.error("Failed to create resume creation workflow:", error);
    res.status(500).json({ error: "Failed to create resume creation workflow" });
  }
}

export async function submitWorkflowDecisionHandler(req: Request, res: Response): Promise<void> {
  try {
    const workflowId = String(req.params.workflowId || "").trim();
    const decision = req.body?.decision;
    const profileName = typeof req.body?.profileName === "string" ? req.body.profileName.trim() : undefined;

    if (decision !== "proceed" && decision !== "cancel") {
      res.status(400).json({ error: "Invalid decision. Expected 'proceed' or 'cancel'." });
      return;
    }

    const updated = await submitWorkflowApprovalDecision(workflowId, decision, profileName);
    if (!updated) {
      res.status(409).json({ error: "Workflow not found or no longer awaiting approval." });
      return;
    }

    broadcastWorkflowEvent("workflow_updated", updated);
    res.json({ workflow: updated });

    if (decision === "proceed") {
      void dispatchResumeWorkflow(updated.id, updated.selectedProfile ?? undefined).catch(async (err) => {
        const msg = err instanceof Error ? err.message : String(err);
        console.error(`Failed to resume workflow ${updated.id}:`, err);
        const failed = await markWorkflowFailed(updated.id, `Failed to resume AI workflow service: ${msg}`).catch(
          () => null
        );
        if (failed) {
          broadcastWorkflowEvent("workflow_updated", failed);
        }
      });
    }
  } catch (error) {
    console.error("Failed to process workflow approval decision:", error);
    res.status(500).json({ error: "Failed to submit workflow decision" });
  }
}

export async function saveWorkflowResumeToDownloadsHandler(
  req: Request,
  res: Response
): Promise<void> {
  try {
    const workflowId = String(req.params.workflowId || "").trim();
    if (!workflowId) {
      res.status(400).json({ success: false, error: "Missing workflowId" });
      return;
    }

    const workflow = await getResumeWorkflowById(workflowId);
    if (!workflow || !workflow.resumePath) {
      res.status(404).json({ success: false, error: "Resume not available" });
      return;
    }

    const safeSourcePath = await verifyReadableResumeFile(workflow.resumePath);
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
    console.error("Failed to download workflow resume:", error);
    res.status(500).json({ success: false, error: "Failed to download resume" });
  }
}

export async function downloadWorkflowResumeHandler(req: Request, res: Response): Promise<void> {
  try {
    const workflowId = String(req.params.workflowId || "").trim();
    const workflow = await getResumeWorkflowById(workflowId);
    if (!workflow || !workflow.resumePath) {
      res.status(404).json({ error: "Generated resume not available" });
      return;
    }

    const safePath = await verifyReadableResumeFile(workflow.resumePath);
    if (!safePath) {
      res.status(404).json({ error: "Generated resume file not found on disk" });
      return;
    }

    const inline = req.query.inline === "1" || req.query.inline === "true";
    res.setHeader("Content-Type", "application/pdf");
    const downloadFileName = getResumeDownloadFilename();
    res.setHeader(
      "Content-Disposition",
      `${inline ? "inline" : "attachment"}; filename="${downloadFileName}"`
    );
    res.sendFile(safePath);
  } catch (error) {
    console.error("Failed to download workflow resume:", error);
    res.status(500).json({ error: "Failed to download generated resume" });
  }
}

export async function deleteWorkflowHandler(req: Request, res: Response): Promise<void> {
  try {
    const workflowId = String(req.params.workflowId || "").trim();
    const { deleted, resumePath } = await deleteResumeWorkflow(workflowId);
    if (!deleted) {
      res.status(404).json({ error: "Workflow not found or still actively running" });
      return;
    }

    if (resumePath) {
      await cleanupUnreferencedResumeFile(resumePath);
    }

    workflowEvents.emit("sse", { event: "workflow_deleted", workflowId });
    res.json({ success: true, workflowId });
  } catch (error) {
    console.error("Failed to delete workflow:", error);
    res.status(500).json({ error: "Failed to delete workflow" });
  }
}

const VALID_CATEGORIES = new Set<WorkflowFilterCategory>([
  "all",
  "ongoing",
  "approval",
  "completed",
  "stopped",
]);

export async function deleteWorkflowsByCategoryHandler(req: Request, res: Response): Promise<void> {
  try {
    const rawCategory = String(req.query.category || "all").trim().toLowerCase() as WorkflowFilterCategory;
    if (!VALID_CATEGORIES.has(rawCategory)) {
      res.status(400).json({ error: "Invalid category. Expected all, ongoing, approval, completed, or stopped." });
      return;
    }

    const { deletedIds, resumePaths } = await deleteResumeWorkflowsByCategory(rawCategory);

    for (const resumePath of resumePaths) {
      await cleanupUnreferencedResumeFile(resumePath);
    }

    if (deletedIds.length > 0) {
      workflowEvents.emit("sse", {
        event: "workflows_deleted_bulk",
        deletedIds,
        category: rawCategory,
      });
    }

    res.json({ success: true, deletedIds, deletedCount: deletedIds.length, category: rawCategory });
  } catch (error) {
    console.error("Failed to delete workflows by category:", error);
    res.status(500).json({ error: "Failed to delete workflows in category" });
  }
}

export async function updateWorkflowJobStatusHandler(req: Request, res: Response): Promise<void> {
  try {
    const workflowId = String(req.params.workflowId || "").trim();
    const { status, jobUrl, externalJobId } = req.body ?? {};

    if (!workflowId || !isValidJobStatus(status)) {
      res.status(400).json({
        error:
          "Invalid or missing status. Must be one of: review_pending, open_to_apply, applied, expired, not_eligible",
      });
      return;
    }

    const updated = await saveWorkflowJobStatus(workflowId, {
      status,
      jobUrl: typeof jobUrl === "string" ? jobUrl : undefined,
      externalJobId: typeof externalJobId === "string" ? externalJobId : undefined,
    });

    if (!updated) {
      res.status(404).json({ error: "Workflow not found" });
      return;
    }

    broadcastWorkflowEvent("workflow_updated", updated);
    res.json({ workflow: updated });
  } catch (error) {
    const message = error instanceof Error ? error.message : "Failed to save job status";
    const statusCode =
      message.includes("Job URL") || message.includes("Job ID") ? 400 : 500;
    if (statusCode === 500) {
      console.error("Failed to save workflow job status:", error);
    }
    res.status(statusCode).json({ error: message });
  }
}

export async function streamWorkflowsHandler(req: Request, res: Response): Promise<void> {
  res.setHeader("Content-Type", "text/event-stream");
  res.setHeader("Cache-Control", "no-cache, no-transform");
  res.setHeader("Connection", "keep-alive");
  res.setHeader("X-Accel-Buffering", "no");
  res.flushHeaders?.();

  const sendFrame = (payload: Record<string, unknown>) => {
    res.write(`data: ${JSON.stringify(payload)}\n\n`);
  };

  sendFrame({ event: "connected", timestamp: new Date().toISOString() });

  const listener = (payload: Record<string, unknown>) => {
    sendFrame(payload);
  };
  workflowEvents.on("sse", listener);

  const keepalive = setInterval(() => {
    res.write(": keepalive\n\n");
  }, 15000);

  req.on("close", () => {
    clearInterval(keepalive);
    workflowEvents.off("sse", listener);
    res.end();
  });
}

export async function internalWorkflowEventHandler(req: Request, res: Response): Promise<void> {
  const event = typeof req.body?.event === "string" ? req.body.event : "workflow_progress";
  const workflow = req.body?.workflow as ResumeCreationWorkflowDTO | undefined;
  if (workflow && workflow.id) {
    broadcastWorkflowEvent(event, workflow);
  }
  res.status(200).json({ ok: true });
}

export function warmExternalResumeService(): void {
  void ensureExternalResumeService().catch((err) => {
    console.warn("[external-resume-service] Deferred warmup failed (will retry on request):", err);
  });
}
