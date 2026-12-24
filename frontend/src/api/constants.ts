export const BASE_URL = import.meta.env.VITE_SERVER_URL;

export const ENDPOINTS = {
  AUTOMATION_STATUS: "/api/automation/status",
  AUTOMATION_START: "/api/automation/start",
  AUTOMATION_STOP: "/api/automation/stop",
  AI_WORKER_STATUS: "/api/automation/ai-worker/status",
  AI_WORKER_START: "/api/automation/ai-worker/start",
  AI_WORKER_STOP: "/api/automation/ai-worker/stop",
  JOBS_ELIGIBLE: "/api/jobs/eligible",
  JOB_STATUS: (jobId: string) => `/api/jobs/${encodeURIComponent(jobId)}/status`,
  JOB_RESUME_DOWNLOAD: (jobId: string) => `/api/jobs/${encodeURIComponent(jobId)}/resume/download`,
  ANALYTICS: "/api/analytics",
  ANALYTICS_FILTERS: "/api/analytics/filters",
  PENDING_JOBS: "/api/automation/pending-jobs",
  CLEAR_PENDING_JOBS: "/api/automation/pending-jobs/clear",
  PENDING_JOBS_UNDO: "/api/automation/pending-jobs/undo",
};

export const getApiUrl = (endpoint: string) => `${BASE_URL}${endpoint}`;
