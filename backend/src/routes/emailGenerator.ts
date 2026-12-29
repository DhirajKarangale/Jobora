import { type Request, type Response } from "express";
import {
  completeEmailSession,
  createEmailSession,
  deleteAllEmailGenerations,
  deleteEmailGeneration,
  failEmailSession,
  getEmailGenerationById,
  listEmailGenerations,
  markEmailSessionGenerating,
} from "../cloud/db/emailGenerator.ts";
import { dispatchGenerateEmail } from "../utils/externalResumeServiceManager.ts";

// Prevents duplicate concurrent AI calls for the same session ID.
const inFlightSessions = new Set<string>();

function runBackgroundEmailGeneration(
  sessionId: string,
  payload: {
    rawInput: string;
    jdText: string;
    company: string;
    role: string;
    recruiterName: string;
    extraDetails: string;
  }
): void {
  if (inFlightSessions.has(sessionId)) {
    return;
  }
  inFlightSessions.add(sessionId);

  void (async () => {
    try {
      const aiResult = await dispatchGenerateEmail({
        rawInput: payload.rawInput,
        jdText: payload.jdText,
        company: payload.company,
        role: payload.role,
        recruiterName: payload.recruiterName,
        extraDetails: payload.extraDetails,
      });

      const effectiveJdText = payload.rawInput.trim()
        ? aiResult.hasJd
          ? payload.rawInput
          : ""
        : payload.jdText;

      await completeEmailSession(sessionId, {
        company: aiResult.company ?? (payload.company || null),
        role: aiResult.role ?? (payload.role || null),
        recruiterName: aiResult.recruiterName ?? (payload.recruiterName || null),
        jdText: effectiveJdText,
        subject: aiResult.subject,
        body: aiResult.body,
        suggestedResume: aiResult.suggestedResume ?? null,
        provider: aiResult.provider ?? null,
        model: aiResult.model ?? null,
        profileHash: aiResult.profileHash ?? null,
        groundingReport: aiResult.groundingReport ?? null,
        rawInput: payload.rawInput || payload.extraDetails || payload.jdText,
      });
    } catch (error) {
      const message = error instanceof Error ? error.message : "Failed to generate email";
      console.error(`Failed to generate email for session ${sessionId}:`, error);
      try {
        await failEmailSession(sessionId, message);
      } catch (dbErr) {
        console.error(`Failed to persist failure state for session ${sessionId}:`, dbErr);
      }
    } finally {
      inFlightSessions.delete(sessionId);
    }
  })();
}

export async function listEmailGenerationsHandler(_req: Request, res: Response): Promise<void> {
  try {
    const emails = await listEmailGenerations();
    res.json({ emails });
  } catch (error) {
    console.error("Failed to list generated emails:", error);
    res.status(500).json({ error: "Failed to load generated emails" });
  }
}

export async function getEmailGenerationHandler(req: Request, res: Response): Promise<void> {
  try {
    const id = String(req.params.id || "").trim();
    const email = await getEmailGenerationById(id);
    if (!email) {
      res.status(404).json({ error: "Email session not found" });
      return;
    }
    res.json({ email });
  } catch (error) {
    console.error("Failed to get generated email:", error);
    res.status(500).json({ error: "Failed to load generated email" });
  }
}

/**
 * Immediately creates a persisted session (`status: 'generating'`), saves the submitted data,
 * starts AI generation asynchronously, and returns the session right away so the UI updates instantly.
 * Idempotent per `clientRequestId` so a single generation request never creates duplicate sessions.
 */
export async function generateEmailHandler(req: Request, res: Response): Promise<void> {
  try {
    const rawInput = typeof req.body?.rawInput === "string" ? req.body.rawInput : "";
    const jdText = typeof req.body?.jdText === "string" ? req.body.jdText : "";
    const company = typeof req.body?.company === "string" ? req.body.company : "";
    const role = typeof req.body?.role === "string" ? req.body.role : "";
    const recruiterName =
      typeof req.body?.recruiterName === "string" ? req.body.recruiterName : "";
    const extraDetails =
      typeof req.body?.extraDetails === "string" ? req.body.extraDetails : "";
    const clientRequestId =
      typeof req.body?.clientRequestId === "string" ? req.body.clientRequestId : undefined;

    if (rawInput.length > 35000) {
      res.status(400).json({ error: "Input is too long (max 35,000 characters)." });
      return;
    }
    if (jdText.length > 30000) {
      res.status(400).json({ error: "Job description is too long (max 30,000 characters)." });
      return;
    }
    if (extraDetails.length > 5000) {
      res.status(400).json({ error: "Additional details are too long (max 5,000 characters)." });
      return;
    }

    const { session, created } = await createEmailSession({
      rawInput,
      jdText,
      company,
      role,
      recruiterName,
      extraDetails,
      clientRequestId,
    });

    if (created || (session.status === "generating" && !inFlightSessions.has(session.id))) {
      runBackgroundEmailGeneration(session.id, {
        rawInput,
        jdText,
        company,
        role,
        recruiterName,
        extraDetails,
      });
    }

    res.status(created ? 201 : 200).json({ email: session });
  } catch (error) {
    console.error("Failed to create email session:", error);
    res.status(500).json({ error: "Failed to create email session" });
  }
}

/**
 * Re-run generation on an existing failed session without creating a duplicate session.
 */
export async function retryEmailSessionHandler(req: Request, res: Response): Promise<void> {
  try {
    const id = String(req.params.id || "").trim();
    const overrideRawInput =
      typeof req.body?.rawInput === "string" ? req.body.rawInput : undefined;

    if (overrideRawInput !== undefined && overrideRawInput.length > 35000) {
      res.status(400).json({ error: "Input is too long (max 35,000 characters)." });
      return;
    }

    const existing = await getEmailGenerationById(id);
    if (!existing) {
      res.status(404).json({ error: "Email session not found" });
      return;
    }

    if (inFlightSessions.has(existing.id) || existing.status === "generating") {
      res.json({ email: existing });
      return;
    }

    const updated = await markEmailSessionGenerating(id, overrideRawInput);
    if (!updated) {
      res.status(404).json({ error: "Email session not found" });
      return;
    }

    const activeRaw = updated.extraDetails || updated.jdText || "";
    runBackgroundEmailGeneration(updated.id, {
      rawInput: activeRaw,
      jdText: updated.jdText || "",
      company: updated.company || "",
      role: updated.role || "",
      recruiterName: updated.recruiterName || "",
      extraDetails: updated.extraDetails || "",
    });

    res.status(202).json({ email: updated });
  } catch (error) {
    console.error("Failed to retry email generation:", error);
    res.status(500).json({ error: "Failed to retry email generation" });
  }
}

export async function deleteEmailGenerationHandler(req: Request, res: Response): Promise<void> {
  try {
    const id = String(req.params.id || "").trim();
    const deleted = await deleteEmailGeneration(id);
    if (!deleted) {
      res.status(404).json({ error: "Email session not found" });
      return;
    }
    inFlightSessions.delete(id);
    res.json({ success: true, id });
  } catch (error) {
    console.error("Failed to delete generated email:", error);
    res.status(500).json({ error: "Failed to delete email session" });
  }
}

export async function deleteAllEmailGenerationsHandler(
  _req: Request,
  res: Response
): Promise<void> {
  try {
    const deletedCount = await deleteAllEmailGenerations();
    inFlightSessions.clear();
    res.json({ success: true, deletedCount });
  } catch (error) {
    console.error("Failed to delete all email sessions:", error);
    res.status(500).json({ error: "Failed to delete all email sessions" });
  }
}
