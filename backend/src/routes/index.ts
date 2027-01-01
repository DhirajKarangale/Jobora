import { Router } from "express";
import { getAutomationStatus, streamAutomationStatus, startAutomationProcess, stopAutomationProcess, getAiWorkerStatus, startAiWorkerProcess, stopAiWorkerProcess, getEmbeddingIndexStatus, getEmbeddingWorkerStatus, startEmbeddingWorkerProcess, stopEmbeddingWorkerProcess, updateEmbeddingWorkerConfig, removeEmbeddingQueueItem, clearEmbeddingQueue, getPendingJobs, removePendingJob, clearAllPendingJobs, markPendingJobApplied, undoPendingJob } from "./automation.ts";
import { getEligibleJobs, getJobByIdHandler, updateJobStatusHandler } from "./eligibleJobs.ts";
import { validateJobHandler } from "./jobValidation.ts";
import { getAnalytics, getFilterOptionsHandler } from "./analytics.ts";
import { downloadResume } from "./resume.ts";
import { getProfileHealthHandler, getProfileTracksHandler, getPublicProfileHandler } from "./profile.ts";
import {
  cancelProfileChatProposalHandler,
  clearProfileChatMessagesHandler,
  confirmProfileChatProposalHandler,
  createProfileChatSessionHandler,
  deleteAllProfileChatSessionsHandler,
  deleteProfileChatMessageHandler,
  deleteProfileChatSessionHandler,
  getProfileChatSessionHandler,
  listProfileChatSessionsHandler,
  sendProfileChatMessageHandler,
  updateProfileChatSessionHandler,
} from "./profileChat.ts";
import {
  createResumeTemplateHandler,
  deleteCreatedResumeHandler,
  deleteResumeTemplateHandler,
  downloadCreatedResumeToDiskHandler,
  exportProfileSummaryHandler,
  getProfileFileHandler,
  getProfileOverviewHandler,
  listCreatedResumesHandler,
  saveProfileFileHandler,
  validateProfileHandler,
  viewCreatedResumeHandler,
} from "./profileManagement.ts";
import {
  createWorkflowHandler,
  deleteWorkflowHandler,
  deleteWorkflowsByCategoryHandler,
  downloadWorkflowResumeHandler,
  getWorkflowHandler,
  internalWorkflowEventHandler,
  listWorkflowsHandler,
  saveWorkflowResumeToDownloadsHandler,
  streamWorkflowsHandler,
  submitWorkflowDecisionHandler,
  updateWorkflowJobStatusHandler,
} from "./resumeCreation.ts";
import {
  askQuestionHandler,
  clearQAMessagesHandler,
  createQASessionHandler,
  deleteAllQASessionsHandler,
  deleteQAMessageHandler,
  deleteQASessionHandler,
  getQASessionHandler,
  listQASessionsHandler,
  submitSessionJDHandler,
  updateQASessionHandler,
} from "./questionAnswering.ts";
import {
  deleteAllEmailGenerationsHandler,
  deleteEmailGenerationHandler,
  generateEmailHandler,
  getEmailGenerationHandler,
  listEmailGenerationsHandler,
  retryEmailSessionHandler,
} from "./emailGenerator.ts";

const router = Router();

router.get("/profile/public", getPublicProfileHandler);
router.get("/profile/tracks", getProfileTracksHandler);
router.get("/profile/health", getProfileHealthHandler);

// Profile Management Module
router.get("/profile/manage/overview", getProfileOverviewHandler);
router.get("/profile/manage/file", getProfileFileHandler);
router.put("/profile/manage/file", saveProfileFileHandler);
router.post("/profile/manage/templates", createResumeTemplateHandler);
router.delete("/profile/manage/templates/:filename", deleteResumeTemplateHandler);
router.post("/profile/manage/validate", validateProfileHandler);
router.post("/profile/manage/export-summary", exportProfileSummaryHandler);
router.get("/profile/manage/resumes", listCreatedResumesHandler);
router.get("/profile/manage/resumes/file", viewCreatedResumeHandler);
router.post("/profile/manage/resumes/download", downloadCreatedResumeToDiskHandler);
router.delete("/profile/manage/resumes", deleteCreatedResumeHandler);

// Profile Management Chat Module
router.get("/profile/chat/sessions", listProfileChatSessionsHandler);
router.post("/profile/chat/sessions", createProfileChatSessionHandler);
router.delete("/profile/chat/sessions", deleteAllProfileChatSessionsHandler);
router.get("/profile/chat/sessions/:sessionId", getProfileChatSessionHandler);
router.patch("/profile/chat/sessions/:sessionId", updateProfileChatSessionHandler);
router.delete("/profile/chat/sessions/:sessionId", deleteProfileChatSessionHandler);
router.post("/profile/chat/sessions/:sessionId/messages", sendProfileChatMessageHandler);
router.delete("/profile/chat/sessions/:sessionId/messages", clearProfileChatMessagesHandler);
router.delete("/profile/chat/sessions/:sessionId/messages/:messageId", deleteProfileChatMessageHandler);
router.post("/profile/chat/sessions/:sessionId/messages/:messageId/confirm", confirmProfileChatProposalHandler);
router.post("/profile/chat/sessions/:sessionId/messages/:messageId/cancel", cancelProfileChatProposalHandler);

router.get("/automation/stream", streamAutomationStatus);
router.get("/automation/status", getAutomationStatus);
router.post("/automation/start", startAutomationProcess);
router.post("/automation/stop", stopAutomationProcess);
router.get("/automation/ai-worker/status", getAiWorkerStatus);
router.post("/automation/ai-worker/start", startAiWorkerProcess);
router.post("/automation/ai-worker/stop", stopAiWorkerProcess);
router.get("/automation/embeddings/status", getEmbeddingIndexStatus);
router.get("/automation/embeddings/worker/status", getEmbeddingWorkerStatus);
router.post("/automation/embeddings/worker/start", startEmbeddingWorkerProcess);
router.post("/automation/embeddings/worker/stop", stopEmbeddingWorkerProcess);
router.put("/automation/embeddings/worker/config", updateEmbeddingWorkerConfig);
router.delete("/automation/embeddings/queue/clear", clearEmbeddingQueue);
router.delete("/automation/embeddings/queue/:messageId", removeEmbeddingQueueItem);
router.get("/automation/pending-jobs", getPendingJobs);
router.delete("/automation/pending-jobs/clear", clearAllPendingJobs);
router.delete("/automation/pending-jobs/:messageId", removePendingJob);
router.post("/automation/pending-jobs/:messageId/apply", markPendingJobApplied);
router.post("/automation/pending-jobs/undo", undoPendingJob);
router.get("/jobs/eligible", getEligibleJobs);
router.post("/jobs/validate", validateJobHandler);
router.get("/jobs/:jobId", getJobByIdHandler);
router.patch("/jobs/:jobId/status", updateJobStatusHandler);
router.post("/jobs/:jobId/resume/download", downloadResume);
router.get("/analytics", getAnalytics);
router.get("/analytics/filters", getFilterOptionsHandler);

// External Resume Creation Module
router.get("/resume-creation/workflows", listWorkflowsHandler);
router.delete("/resume-creation/workflows", deleteWorkflowsByCategoryHandler);
router.get("/resume-creation/workflows/stream", streamWorkflowsHandler);
router.post("/resume-creation/workflows", createWorkflowHandler);
router.get("/resume-creation/workflows/:workflowId", getWorkflowHandler);
router.post("/resume-creation/workflows/:workflowId/decision", submitWorkflowDecisionHandler);
router.patch("/resume-creation/workflows/:workflowId/job-status", updateWorkflowJobStatusHandler);
router.get("/resume-creation/workflows/:workflowId/download", downloadWorkflowResumeHandler);
router.post("/resume-creation/workflows/:workflowId/download", saveWorkflowResumeToDownloadsHandler);
router.delete("/resume-creation/workflows/:workflowId", deleteWorkflowHandler);
router.post("/resume-creation/internal/events", internalWorkflowEventHandler);

// Question Answering Module
router.get("/qa/sessions", listQASessionsHandler);
router.post("/qa/sessions", createQASessionHandler);
router.delete("/qa/sessions", deleteAllQASessionsHandler);
router.get("/qa/sessions/:sessionId", getQASessionHandler);
router.patch("/qa/sessions/:sessionId", updateQASessionHandler);
router.post("/qa/sessions/:sessionId/jd", submitSessionJDHandler);
router.delete("/qa/sessions/:sessionId", deleteQASessionHandler);
router.post("/qa/sessions/:sessionId/ask", askQuestionHandler);
router.delete("/qa/sessions/:sessionId/messages", clearQAMessagesHandler);
router.delete("/qa/sessions/:sessionId/messages/:messageId", deleteQAMessageHandler);

// Email Generator Module
router.get("/email/generations", listEmailGenerationsHandler);
router.post("/email/generations", generateEmailHandler);
router.delete("/email/generations", deleteAllEmailGenerationsHandler);
router.get("/email/generations/:id", getEmailGenerationHandler);
router.post("/email/generations/:id/retry", retryEmailSessionHandler);
router.delete("/email/generations/:id", deleteEmailGenerationHandler);

export default router;
