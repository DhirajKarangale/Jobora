import { type Request, type Response } from "express";
import {
  addQAMessage,
  clearQAMessages,
  createQASession,
  deleteAllQASessions,
  deleteQAMessage,
  deleteQASession,
  deriveSessionTitle,
  getQASessionById,
  listQASessions,
  updateQASession,
  type QAProcessedJD,
} from "../cloud/db/questionAnswering.ts";
import { loadProfileBundle } from "../profile/loader.ts";
import {
  dispatchProcessJD,
  dispatchQuestionAnswer,
} from "../utils/externalResumeServiceManager.ts";

const MAX_JD_INPUT_CHARS = 40000;

export async function listQASessionsHandler(_req: Request, res: Response): Promise<void> {
  try {
    const sessions = await listQASessions();
    res.json({ sessions });
  } catch (error) {
    console.error("Failed to list Q&A sessions:", error);
    res.status(500).json({ error: "Failed to load Q&A sessions" });
  }
}

export async function getQASessionHandler(req: Request, res: Response): Promise<void> {
  try {
    const sessionId = String(req.params.sessionId || "").trim();
    const session = await getQASessionById(sessionId);
    if (!session) {
      res.status(404).json({ error: "Session not found" });
      return;
    }
    res.json({ session });
  } catch (error) {
    console.error("Failed to get Q&A session:", error);
    res.status(500).json({ error: "Failed to load Q&A session" });
  }
}

export async function createQASessionHandler(req: Request, res: Response): Promise<void> {
  try {
    const title = typeof req.body?.title === "string" ? req.body.title : undefined;
    const rawCompany = typeof req.body?.company === "string" ? req.body.company.trim() || undefined : undefined;
    const rawRole = typeof req.body?.role === "string" ? req.body.role.trim() || undefined : undefined;
    const rawQuestion = typeof req.body?.question === "string" ? req.body.question.trim() || undefined : undefined;
    const rawJdText = typeof req.body?.jdText === "string" ? req.body.jdText.trim() : "";
    const shouldProcessJd = req.body?.processJd !== false && rawJdText.length > 0;

    if (rawJdText.length > MAX_JD_INPUT_CHARS) {
      res.status(400).json({ error: "Job description is too long (max 40,000 characters)." });
      return;
    }

    let finalJdText = rawJdText;
    let finalCompany = rawCompany;
    let finalRole = rawRole;
    let processedJd: QAProcessedJD | null = null;

    if (shouldProcessJd) {
      const processed = await dispatchProcessJD({
        jdText: rawJdText,
        company: rawCompany ?? null,
        role: rawRole ?? null,
      });
      finalJdText = processed.cleanedJd;
      finalCompany = rawCompany || processed.company || undefined;
      finalRole = rawRole || processed.role || undefined;
      processedJd = processed.processedJd;
    }

    const session = await createQASession({
      title,
      company: finalCompany,
      role: finalRole,
      question: rawQuestion,
      jdText: finalJdText,
      processedJd,
    });
    res.status(201).json({ session: { ...session, messages: [] } });
  } catch (error) {
    const message = error instanceof Error ? error.message : "Failed to create Q&A session";
    console.error("Failed to create Q&A session:", error);
    res.status(502).json({ error: message });
  }
}

export async function submitSessionJDHandler(req: Request, res: Response): Promise<void> {
  try {
    const sessionId = String(req.params.sessionId || "").trim();
    const rawJdText = typeof req.body?.jdText === "string" ? req.body.jdText.trim() : "";
    const rawCompany =
      req.body?.company === null
        ? null
        : typeof req.body?.company === "string"
        ? req.body.company.trim() || null
        : undefined;
    const rawRole =
      req.body?.role === null
        ? null
        : typeof req.body?.role === "string"
        ? req.body.role.trim() || null
        : undefined;

    if (!rawJdText) {
      res.status(400).json({ error: "Please paste a job description before submitting." });
      return;
    }
    if (rawJdText.length > MAX_JD_INPUT_CHARS) {
      res.status(400).json({ error: "Job description is too long (max 40,000 characters)." });
      return;
    }

    const existing = await getQASessionById(sessionId);
    if (!existing) {
      res.status(404).json({ error: "Session not found" });
      return;
    }

    const companyHint = rawCompany !== undefined ? rawCompany : existing.company;
    const roleHint = rawRole !== undefined ? rawRole : existing.role;

    const processed = await dispatchProcessJD({
      jdText: rawJdText,
      company: companyHint,
      role: roleHint,
    });

    const nextCompany = rawCompany !== undefined ? rawCompany || processed.company : existing.company || processed.company;
    const nextRole = rawRole !== undefined ? rawRole || processed.role : existing.role || processed.role;

    const isDefaultTitle = existing.title.trim().toLowerCase() === "new session";
    const nextTitle = isDefaultTitle
      ? deriveSessionTitle({ role: nextRole, company: nextCompany })
      : undefined;

    const updated = await updateQASession(sessionId, {
      title: nextTitle,
      company: nextCompany,
      role: nextRole,
      jdText: processed.cleanedJd,
      processedJd: processed.processedJd,
    });

    if (!updated) {
      res.status(404).json({ error: "Session not found" });
      return;
    }

    res.json({ session: updated });
  } catch (error) {
    const message = error instanceof Error ? error.message : "Failed to process job description";
    console.error("Failed to process and save session JD:", error);
    res.status(502).json({ error: message });
  }
}

export async function updateQASessionHandler(req: Request, res: Response): Promise<void> {
  try {
    const sessionId = String(req.params.sessionId || "").trim();
    const payload: {
      title?: string;
      company?: string | null;
      role?: string | null;
      jdText?: string;
      processedJd?: QAProcessedJD | null;
    } = {};

    if (typeof req.body?.title === "string") payload.title = req.body.title;
    if (req.body?.company === null || typeof req.body?.company === "string") {
      payload.company = req.body.company;
    }
    if (req.body?.role === null || typeof req.body?.role === "string") {
      payload.role = req.body.role;
    }
    if (typeof req.body?.jdText === "string") {
      payload.jdText = req.body.jdText;
      if (!req.body.jdText.trim()) {
        payload.processedJd = null;
      }
    }

    const session = await updateQASession(sessionId, payload);
    if (!session) {
      res.status(404).json({ error: "Session not found" });
      return;
    }
    res.json({ session });
  } catch (error) {
    console.error("Failed to update Q&A session:", error);
    res.status(500).json({ error: "Failed to update Q&A session" });
  }
}

export async function deleteQASessionHandler(req: Request, res: Response): Promise<void> {
  try {
    const sessionId = String(req.params.sessionId || "").trim();
    const deleted = await deleteQASession(sessionId);
    if (!deleted) {
      res.status(404).json({ error: "Session not found" });
      return;
    }
    res.json({ success: true, sessionId });
  } catch (error) {
    console.error("Failed to delete Q&A session:", error);
    res.status(500).json({ error: "Failed to delete Q&A session" });
  }
}

export async function deleteAllQASessionsHandler(
  _req: Request,
  res: Response
): Promise<void> {
  try {
    const deletedCount = await deleteAllQASessions();
    res.json({ success: true, deletedCount });
  } catch (error) {
    console.error("Failed to delete all Q&A sessions:", error);
    res.status(500).json({ error: "Failed to delete all Q&A sessions" });
  }
}

export async function askQuestionHandler(req: Request, res: Response): Promise<void> {
  try {
    const sessionId = String(req.params.sessionId || "").trim();
    const question = typeof req.body?.question === "string" ? req.body.question.trim() : "";

    if (!question) {
      res.status(400).json({ error: "Please enter a question." });
      return;
    }
    if (question.length > 4000) {
      res.status(400).json({ error: "Question is too long (max 4,000 characters)." });
      return;
    }

    const existing = await getQASessionById(sessionId);
    if (!existing) {
      res.status(404).json({ error: "Session not found" });
      return;
    }

    // Reuse the session's submitted, processed JD and metadata across every question.
    const maxTurns = Math.max(1, Number(loadProfileBundle().communication_rules.qa?.max_history_turns ?? 6));
    const history = existing.messages.slice(-maxTurns).map((m) => ({
      question: m.question,
      answer: m.answer,
    }));

    const aiResult = await dispatchQuestionAnswer({
      question,
      jdText: existing.jdText,
      processedJd: existing.processedJd,
      company: existing.company,
      role: existing.role,
      history,
    });

    const saved = await addQAMessage({
      sessionId,
      question,
      answer: aiResult.answer,
      provider: aiResult.provider ?? null,
      model: aiResult.model ?? null,
      profileHash: aiResult.profileHash ?? null,
      groundingReport: aiResult.groundingReport ?? null,
    });

    if (!saved) {
      res.status(404).json({ error: "Session not found" });
      return;
    }

    res.status(201).json({
      session: saved.session,
      message: saved.message,
    });
  } catch (error) {
    const message = error instanceof Error ? error.message : "Failed to generate answer";
    console.error("Failed to answer question:", error);
    res.status(502).json({ error: message });
  }
}

export async function deleteQAMessageHandler(req: Request, res: Response): Promise<void> {
  try {
    const sessionId = String(req.params.sessionId || "").trim();
    const messageId = String(req.params.messageId || "").trim();
    const deleted = await deleteQAMessage(sessionId, messageId);
    if (!deleted) {
      res.status(404).json({ error: "Message not found" });
      return;
    }
    res.json({ success: true, sessionId, messageId });
  } catch (error) {
    console.error("Failed to delete Q&A message:", error);
    res.status(500).json({ error: "Failed to delete message" });
  }
}

export async function clearQAMessagesHandler(req: Request, res: Response): Promise<void> {
  try {
    const sessionId = String(req.params.sessionId || "").trim();
    const session = await clearQAMessages(sessionId);
    if (!session) {
      res.status(404).json({ error: "Session not found" });
      return;
    }
    res.json({ session });
  } catch (error) {
    console.error("Failed to clear Q&A messages:", error);
    res.status(500).json({ error: "Failed to delete all messages" });
  }
}
