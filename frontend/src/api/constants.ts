export const BASE_URL = import.meta.env.VITE_SERVER_URL;

export const ENDPOINTS = {
  AUTOMATION_STREAM: "/api/automation/stream",
  AUTOMATION_STATUS: "/api/automation/status",
  AUTOMATION_START: "/api/automation/start",
  AUTOMATION_STOP: "/api/automation/stop",
  AI_WORKER_STATUS: "/api/automation/ai-worker/status",
  AI_WORKER_START: "/api/automation/ai-worker/start",
  AI_WORKER_STOP: "/api/automation/ai-worker/stop",
  EMBEDDING_INDEX_STATUS: "/api/automation/embeddings/status",
  JOBS_ELIGIBLE: "/api/jobs/eligible",
  JOB_STATUS: (jobId: string) => `/api/jobs/${encodeURIComponent(jobId)}/status`,
  JOB_RESUME_DOWNLOAD: (jobId: string) => `/api/jobs/${encodeURIComponent(jobId)}/resume/download`,
  ANALYTICS: "/api/analytics",
  ANALYTICS_FILTERS: "/api/analytics/filters",
  PENDING_JOBS: "/api/automation/pending-jobs",
  CLEAR_PENDING_JOBS: "/api/automation/pending-jobs/clear",
  PENDING_JOBS_UNDO: "/api/automation/pending-jobs/undo",
  RESUME_CREATION_WORKFLOWS: "/api/resume-creation/workflows",
  RESUME_CREATION_STREAM: "/api/resume-creation/workflows/stream",
  RESUME_CREATION_WORKFLOW: (id: string) => `/api/resume-creation/workflows/${encodeURIComponent(id)}`,
  RESUME_CREATION_DECISION: (id: string) => `/api/resume-creation/workflows/${encodeURIComponent(id)}/decision`,
  RESUME_CREATION_JOB_STATUS: (id: string) => `/api/resume-creation/workflows/${encodeURIComponent(id)}/job-status`,
  RESUME_CREATION_DOWNLOAD: (id: string) => `/api/resume-creation/workflows/${encodeURIComponent(id)}/download`,
  QA_SESSIONS: "/api/qa/sessions",
  QA_SESSION: (id: string) => `/api/qa/sessions/${encodeURIComponent(id)}`,
  QA_SUBMIT_JD: (id: string) => `/api/qa/sessions/${encodeURIComponent(id)}/jd`,
  QA_ASK: (id: string) => `/api/qa/sessions/${encodeURIComponent(id)}/ask`,
  QA_CLEAR_MESSAGES: (sessionId: string) =>
    `/api/qa/sessions/${encodeURIComponent(sessionId)}/messages`,
  QA_DELETE_MESSAGE: (sessionId: string, messageId: string) =>
    `/api/qa/sessions/${encodeURIComponent(sessionId)}/messages/${encodeURIComponent(messageId)}`,
  EMAIL_GENERATIONS: "/api/email/generations",
  EMAIL_GENERATION: (id: string) => `/api/email/generations/${encodeURIComponent(id)}`,
  EMAIL_GENERATION_RETRY: (id: string) => `/api/email/generations/${encodeURIComponent(id)}/retry`,
  PROFILE_PUBLIC: "/api/profile/public",
  PROFILE_TRACKS: "/api/profile/tracks",
  PROFILE_HEALTH: "/api/profile/health",
};

export const getApiUrl = (endpoint: string) => `${BASE_URL}${endpoint}`;
