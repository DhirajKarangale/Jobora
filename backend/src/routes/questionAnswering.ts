import { type Request, type Response } from "express";
import {
  addQAMessage,
  createQASession,
  deleteQAMessage,
  deleteQASession,
  getQASessionById,
  listQASessions,
  updateQASession,
} from "../cloud/db/questionAnswering.ts";
import { dispatchQuestionAnswer } from "../utils/externalResumeServiceManager.ts";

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
    const company = typeof req.body?.company === "string" ? req.body.company : undefined;
    const role = typeof req.body?.role === "string" ? req.body.role : undefined;
    const jdText = typeof req.body?.jdText === "string" ? req.body.jdText : "";

    const session = await createQASession({ title, company, role, jdText });
    res.status(201).json({ session: { ...session, messages: [] } });
  } catch (error) {
    console.error("Failed to create Q&A session:", error);
    res.status(500).json({ error: "Failed to create Q&A session" });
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
    } = {};

    if (typeof req.body?.title === "string") payload.title = req.body.title;
    if (req.body?.company === null || typeof req.body?.company === "string") {
      payload.company = req.body.company;
    }
    if (req.body?.role === null || typeof req.body?.role === "string") {
      payload.role = req.body.role;
    }
    if (typeof req.body?.jdText === "string") payload.jdText = req.body.jdText;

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

export async function askQuestionHandler(req: Request, res: Response): Promise<void> {
  try {
    const sessionId = String(req.params.sessionId || "").trim();
    const question = typeof req.body?.question === "string" ? req.body.question.trim() : "";
    const overrideJdText =
      typeof req.body?.jdText === "string" ? req.body.jdText : undefined;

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

    // If caller supplied an updated JD along with the question, persist it first.
    let activeJd = existing.jdText;
    if (overrideJdText !== undefined && overrideJdText.trim() !== existing.jdText.trim()) {
      const updated = await updateQASession(sessionId, { jdText: overrideJdText });
      if (updated) {
        activeJd = updated.jdText;
      }
    }

    const history = existing.messages.slice(-6).map((m) => ({
      question: m.question,
      answer: m.answer,
    }));

    const aiResult = await dispatchQuestionAnswer({
      question,
      jdText: activeJd,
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
