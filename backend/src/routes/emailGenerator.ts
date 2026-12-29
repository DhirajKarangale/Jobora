import { type Request, type Response } from "express";
import {
  createEmailGeneration,
  deleteEmailGeneration,
  getEmailGenerationById,
  listEmailGenerations,
} from "../cloud/db/emailGenerator.ts";
import { dispatchGenerateEmail } from "../utils/externalResumeServiceManager.ts";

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
      res.status(404).json({ error: "Email not found" });
      return;
    }
    res.json({ email });
  } catch (error) {
    console.error("Failed to get generated email:", error);
    res.status(500).json({ error: "Failed to load generated email" });
  }
}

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

    const aiResult = await dispatchGenerateEmail({
      rawInput,
      jdText,
      company,
      role,
      recruiterName,
      extraDetails,
    });

    const effectiveJdText = rawInput.trim()
      ? aiResult.hasJd
        ? rawInput
        : ""
      : jdText;

    const saved = await createEmailGeneration({
      company: aiResult.company ?? (company || null),
      role: aiResult.role ?? (role || null),
      recruiterName: aiResult.recruiterName ?? (recruiterName || null),
      extraDetails: rawInput.trim() ? rawInput : extraDetails,
      jdText: effectiveJdText,
      subject: aiResult.subject,
      body: aiResult.body,
      suggestedResume: aiResult.suggestedResume ?? null,
      provider: aiResult.provider ?? null,
      model: aiResult.model ?? null,
    });

    res.status(201).json({ email: saved });
  } catch (error) {
    const message = error instanceof Error ? error.message : "Failed to generate email";
    console.error("Failed to generate email:", error);
    res.status(502).json({ error: message });
  }
}

export async function deleteEmailGenerationHandler(req: Request, res: Response): Promise<void> {
  try {
    const id = String(req.params.id || "").trim();
    const deleted = await deleteEmailGeneration(id);
    if (!deleted) {
      res.status(404).json({ error: "Email not found" });
      return;
    }
    res.json({ success: true, id });
  } catch (error) {
    console.error("Failed to delete generated email:", error);
    res.status(500).json({ error: "Failed to delete email" });
  }
}
