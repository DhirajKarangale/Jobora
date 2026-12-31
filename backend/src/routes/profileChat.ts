import path from "node:path";
import { fileURLToPath } from "node:url";
import { type Request, type Response } from "express";
import {
  addProfileChatMessage,
  clearProfileChatMessages,
  createProfileChatSession,
  deleteAllProfileChatSessions,
  deleteProfileChatMessage,
  deleteProfileChatSession,
  getProfileChatMessageById,
  getProfileChatSessionById,
  listProfileChatSessions,
  updateProfileChatMessageMetadata,
  updateProfileChatSession,
  type ProfileChatChangeItem,
  type ProfileChatImpactedRef,
  type ProfileChatMessageMetadata,
  type ProfileChatVerification,
} from "../cloud/db/profileChat.ts";
import { removeResumeEmbeddingByPath } from "../cloud/db/resumeCreation.ts";
import { loadProfileBundle } from "../profile/loader.ts";
import {
  dispatchProfileChatApply,
  dispatchProfileChatMessage,
} from "../utils/externalResumeServiceManager.ts";
import { collectCreatedResumesList } from "./profileManagement.ts";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, "../../..");

const MAX_MESSAGE_CHARS = 6000;

async function cleanupDeletedResumes(deletedRelPaths: string[] | undefined): Promise<void> {
  if (!deletedRelPaths?.length) return;
  for (const rel of deletedRelPaths) {
    const abs = path.resolve(REPO_ROOT, rel);
    await removeResumeEmbeddingByPath(abs).catch(() => undefined);
  }
}

export async function listProfileChatSessionsHandler(_req: Request, res: Response): Promise<void> {
  try {
    const sessions = await listProfileChatSessions();
    res.json({ sessions });
  } catch (err) {
    console.error("[profile-chat] Failed to list sessions:", err);
    res.status(500).json({ error: "Failed to load profile chat sessions." });
  }
}

export async function getProfileChatSessionHandler(req: Request, res: Response): Promise<void> {
  try {
    const sessionId = String(req.params.sessionId || "").trim();
    const session = await getProfileChatSessionById(sessionId);
    if (!session) {
      res.status(404).json({ error: "Profile chat session not found." });
      return;
    }
    res.json({ session });
  } catch (err) {
    console.error("[profile-chat] Failed to get session:", err);
    res.status(500).json({ error: "Failed to load profile chat session." });
  }
}

export async function createProfileChatSessionHandler(req: Request, res: Response): Promise<void> {
  try {
    const title = typeof req.body?.title === "string" ? req.body.title : undefined;
    const firstMessage = typeof req.body?.firstMessage === "string" ? req.body.firstMessage : undefined;
    const session = await createProfileChatSession({ title, firstMessage });
    res.status(201).json({ session: { ...session, messages: [] } });
  } catch (err) {
    console.error("[profile-chat] Failed to create session:", err);
    res.status(500).json({ error: "Failed to create profile chat session." });
  }
}

export async function updateProfileChatSessionHandler(req: Request, res: Response): Promise<void> {
  try {
    const sessionId = String(req.params.sessionId || "").trim();
    const title = typeof req.body?.title === "string" ? req.body.title : undefined;
    const session = await updateProfileChatSession(sessionId, { title });
    if (!session) {
      res.status(404).json({ error: "Profile chat session not found." });
      return;
    }
    res.json({ session });
  } catch (err) {
    console.error("[profile-chat] Failed to update session:", err);
    res.status(500).json({ error: "Failed to update profile chat session." });
  }
}

export async function deleteProfileChatSessionHandler(req: Request, res: Response): Promise<void> {
  try {
    const sessionId = String(req.params.sessionId || "").trim();
    const deleted = await deleteProfileChatSession(sessionId);
    if (!deleted) {
      res.status(404).json({ error: "Profile chat session not found." });
      return;
    }
    res.json({ success: true, sessionId });
  } catch (err) {
    console.error("[profile-chat] Failed to delete session:", err);
    res.status(500).json({ error: "Failed to delete profile chat session." });
  }
}

export async function deleteAllProfileChatSessionsHandler(_req: Request, res: Response): Promise<void> {
  try {
    const deletedCount = await deleteAllProfileChatSessions();
    res.json({ success: true, deletedCount });
  } catch (err) {
    console.error("[profile-chat] Failed to delete all sessions:", err);
    res.status(500).json({ error: "Failed to delete all profile chat sessions." });
  }
}

export async function sendProfileChatMessageHandler(req: Request, res: Response): Promise<void> {
  try {
    const sessionId = String(req.params.sessionId || "").trim();
    const message = typeof req.body?.message === "string" ? req.body.message.trim() : "";
    const alwaysConfirm = Boolean(req.body?.alwaysConfirm);

    if (!message) {
      res.status(400).json({ error: "Please enter a message." });
      return;
    }
    if (message.length > MAX_MESSAGE_CHARS) {
      res.status(400).json({ error: `Message is too long (max ${MAX_MESSAGE_CHARS} characters).` });
      return;
    }

    const existing = await getProfileChatSessionById(sessionId);
    if (!existing) {
      res.status(404).json({ error: "Profile chat session not found." });
      return;
    }

    const hashBefore = loadProfileBundle().profileHash;

    // 1. Persist user message immediately
    const userSaved = await addProfileChatMessage({
      sessionId,
      role: "user",
      content: message,
      profileHashBefore: hashBefore,
    });
    if (!userSaved) {
      res.status(404).json({ error: "Profile chat session not found." });
      return;
    }

    // 2. Gather live created resumes list (disk + Postgres)
    const createdResumes = await collectCreatedResumesList().catch(() => []);

    // 3. Call Python Profile Chat service with full recent history
    const history = existing.messages.slice(-14).map((m) => ({
      id: m.id,
      role: m.role,
      content: m.content,
      metadata: (m.metadata as Record<string, unknown> | null) ?? null,
    }));

    let aiResult;
    try {
      aiResult = await dispatchProfileChatMessage({
        message,
        history,
        createdResumes,
        alwaysConfirm,
      });
    } catch (serviceErr) {
      const errMsg = serviceErr instanceof Error ? serviceErr.message : "Profile chat service failed.";
      const fallbackAssistant = await addProfileChatMessage({
        sessionId,
        role: "assistant",
        content: `I ran into an error while processing that request:\n\n> ${errMsg}`,
        profileHashBefore: hashBefore,
        profileHashAfter: hashBefore,
        metadata: { status: "failed", error: errMsg },
      });
      res.status(502).json({
        error: errMsg,
        session: fallbackAssistant?.session ?? userSaved.session,
        userMessage: userSaved.message,
        assistantMessage: fallbackAssistant?.message ?? null,
      });
      return;
    }

    // 4. If user confirmed/cancelled a prior pending proposal via chat text, update that proposal's status
    if (aiResult.resolvedPendingMessageId && (aiResult.status === "applied" || aiResult.status === "cancelled" || aiResult.status === "failed")) {
      await updateProfileChatMessageMetadata({
        sessionId,
        messageId: aiResult.resolvedPendingMessageId,
        metadataPatch: {
          status: aiResult.status,
          verification: (aiResult.verification as ProfileChatVerification | null | undefined) ?? undefined,
          modifiedFiles: aiResult.modifiedFiles ?? undefined,
          deletedResumePaths: aiResult.deletedResumePaths ?? undefined,
          error: aiResult.error ?? null,
        },
        profileHashAfter: aiResult.profileHash ?? undefined,
      }).catch(() => undefined);
    }

    // 5. Refresh Node backend profile cache + clean up embeddings if anything was applied
    let hashAfter = aiResult.profileHash ?? hashBefore;
    if (aiResult.status === "applied") {
      await cleanupDeletedResumes(aiResult.deletedResumePaths);
      try {
        hashAfter = loadProfileBundle(true).profileHash;
      } catch {
        // Keep hash reported by Python service
      }
    }

    const metadata: ProfileChatMessageMetadata = {
      intent: aiResult.intent,
      status: aiResult.status,
      changeSummary: aiResult.changeSummary || "",
      operations: aiResult.operations || [],
      changes: (aiResult.changes || []) as unknown as ProfileChatChangeItem[],
      impactedReferences: (aiResult.impactedReferences || []) as unknown as ProfileChatImpactedRef[],
      modifiedFiles: aiResult.modifiedFiles || [],
      deletedResumePaths: aiResult.deletedResumePaths || [],
      verification: (aiResult.verification as ProfileChatVerification | null | undefined) ?? null,
      confirmationReasons: aiResult.confirmationReasons || [],
      warnings: aiResult.warnings || [],
      error: aiResult.error ?? null,
      resolvedPendingMessageId: aiResult.resolvedPendingMessageId ?? null,
    };

    const assistantSaved = await addProfileChatMessage({
      sessionId,
      role: "assistant",
      content: aiResult.reply,
      provider: aiResult.provider ?? null,
      model: aiResult.model ?? null,
      profileHashBefore: hashBefore,
      profileHashAfter: hashAfter,
      metadata,
    });

    const refreshedSession = await getProfileChatSessionById(sessionId);

    res.status(201).json({
      session: refreshedSession ?? assistantSaved?.session ?? userSaved.session,
      userMessage: userSaved.message,
      assistantMessage: assistantSaved?.message ?? null,
      profileUpdated: aiResult.status === "applied",
      profileHash: hashAfter,
    });
  } catch (err) {
    console.error("[profile-chat] Failed to process message:", err);
    res.status(500).json({ error: err instanceof Error ? err.message : "Failed to process profile chat message." });
  }
}

export async function confirmProfileChatProposalHandler(req: Request, res: Response): Promise<void> {
  try {
    const sessionId = String(req.params.sessionId || "").trim();
    const messageId = String(req.params.messageId || "").trim();

    const targetMsg = await getProfileChatMessageById(sessionId, messageId);
    if (!targetMsg) {
      res.status(404).json({ error: "Proposal message not found." });
      return;
    }

    const meta = targetMsg.metadata;
    if (!meta || meta.status !== "pending_confirmation" || !Array.isArray(meta.operations) || meta.operations.length === 0) {
      res.status(409).json({ error: "This message does not have a pending change proposal." });
      return;
    }

    const hashBefore = loadProfileBundle().profileHash;
    const createdResumes = await collectCreatedResumesList().catch(() => []);

    const result = await dispatchProfileChatApply({
      operations: meta.operations,
      changeSummary: meta.changeSummary,
      createdResumes,
    });

    let hashAfter = result.profileHash ?? hashBefore;
    if (result.status === "applied") {
      await cleanupDeletedResumes(result.deletedResumePaths);
      try {
        hashAfter = loadProfileBundle(true).profileHash;
      } catch {
        // Keep hash from Python
      }
    }

    await updateProfileChatMessageMetadata({
      sessionId,
      messageId,
      metadataPatch: {
        status: result.status,
        changes: (result.changes || meta.changes || []) as unknown as ProfileChatChangeItem[],
        modifiedFiles: result.modifiedFiles || [],
        deletedResumePaths: result.deletedResumePaths || [],
        verification: (result.verification as ProfileChatVerification | null | undefined) ?? null,
        error: result.error ?? null,
      },
      profileHashAfter: hashAfter,
    });

    // Append a concise confirmation outcome message in the thread so history reads naturally
    await addProfileChatMessage({
      sessionId,
      role: "assistant",
      content: result.reply,
      provider: "deterministic",
      model: "executor",
      profileHashBefore: hashBefore,
      profileHashAfter: hashAfter,
      metadata: {
        intent: "confirm",
        status: result.status,
        changeSummary: meta.changeSummary,
        modifiedFiles: result.modifiedFiles || [],
        deletedResumePaths: result.deletedResumePaths || [],
        verification: (result.verification as ProfileChatVerification | null | undefined) ?? null,
        error: result.error ?? null,
        resolvedPendingMessageId: messageId,
      },
    });

    const refreshedSession = await getProfileChatSessionById(sessionId);
    res.json({
      session: refreshedSession,
      profileUpdated: result.status === "applied",
      profileHash: hashAfter,
      status: result.status,
    });
  } catch (err) {
    console.error("[profile-chat] Failed to confirm proposal:", err);
    res.status(502).json({ error: err instanceof Error ? err.message : "Failed to apply confirmed changes." });
  }
}

export async function cancelProfileChatProposalHandler(req: Request, res: Response): Promise<void> {
  try {
    const sessionId = String(req.params.sessionId || "").trim();
    const messageId = String(req.params.messageId || "").trim();

    const targetMsg = await getProfileChatMessageById(sessionId, messageId);
    if (!targetMsg) {
      res.status(404).json({ error: "Proposal message not found." });
      return;
    }

    if (targetMsg.metadata?.status !== "pending_confirmation") {
      res.status(409).json({ error: "This message is no longer pending confirmation." });
      return;
    }

    await updateProfileChatMessageMetadata({
      sessionId,
      messageId,
      metadataPatch: { status: "cancelled" },
    });

    const refreshedSession = await getProfileChatSessionById(sessionId);
    res.json({ session: refreshedSession, status: "cancelled" });
  } catch (err) {
    console.error("[profile-chat] Failed to cancel proposal:", err);
    res.status(500).json({ error: "Failed to cancel proposal." });
  }
}

export async function deleteProfileChatMessageHandler(req: Request, res: Response): Promise<void> {
  try {
    const sessionId = String(req.params.sessionId || "").trim();
    const messageId = String(req.params.messageId || "").trim();
    const deleted = await deleteProfileChatMessage(sessionId, messageId);
    if (!deleted) {
      res.status(404).json({ error: "Message not found." });
      return;
    }
    res.json({ success: true, sessionId, messageId });
  } catch (err) {
    console.error("[profile-chat] Failed to delete message:", err);
    res.status(500).json({ error: "Failed to delete message." });
  }
}

export async function clearProfileChatMessagesHandler(req: Request, res: Response): Promise<void> {
  try {
    const sessionId = String(req.params.sessionId || "").trim();
    const session = await clearProfileChatMessages(sessionId);
    if (!session) {
      res.status(404).json({ error: "Profile chat session not found." });
      return;
    }
    res.json({ session });
  } catch (err) {
    console.error("[profile-chat] Failed to clear messages:", err);
    res.status(500).json({ error: "Failed to clear messages." });
  }
}
