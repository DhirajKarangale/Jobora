import { execFile, execFileSync, spawn, type ChildProcess } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import readline from "node:readline";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, "../../..");
const aiDir = path.join(rootDir, "ai");
const serviceEntryScript = path.join(aiDir, "src", "external_resume", "service.py");
const isWindows = process.platform === "win32";
const LOG_PREFIX = "[external-resume-service]";
const SERVICE_PORT = Number(process.env.EXTERNAL_RESUME_SERVICE_PORT || 2405);
const SERVICE_BASE_URL = `http://127.0.0.1:${SERVICE_PORT}`;
const STARTUP_TIMEOUT_MS = 25000;

let serviceChild: ChildProcess | null = null;
let startPromise: Promise<void> | null = null;
let isStopping = false;
let hooksRegistered = false;

function resolvePythonExecutable(): string {
  const configured = process.env.AI_PYTHON_PATH?.trim();
  if (configured) return configured;

  const venvCandidates = isWindows
    ? [
        path.join(aiDir, ".venv", "Scripts", "python.exe"),
        path.join(aiDir, "venv", "Scripts", "python.exe"),
      ]
    : [
        path.join(aiDir, ".venv", "bin", "python"),
        path.join(aiDir, "venv", "bin", "python"),
      ];

  for (const candidate of venvCandidates) {
    if (fs.existsSync(candidate)) return candidate;
  }

  return isWindows ? "python" : "python3";
}

function attachLineLogger(stream: NodeJS.ReadableStream | null, target: NodeJS.WriteStream) {
  if (!stream) return;
  const rl = readline.createInterface({ input: stream, crlfDelay: Infinity });
  rl.on("line", (line) => {
    target.write(`${LOG_PREFIX} ${line}\n`);
  });
}

function killProcessTreeSync(pid: number) {
  if (isWindows) {
    try {
      execFileSync("taskkill", ["/pid", String(pid), "/T", "/F"], {
        windowsHide: true,
        stdio: "ignore",
      });
    } catch {
      // Already exited.
    }
    return;
  }

  try {
    process.kill(-pid, "SIGTERM");
  } catch {
    // Already exited.
  }
}

function killProcessTree(child: ChildProcess): Promise<void> {
  return new Promise((resolve) => {
    const pid = child.pid;
    if (!pid || child.exitCode !== null || child.signalCode !== null) {
      resolve();
      return;
    }

    if (isWindows) {
      execFile("taskkill", ["/pid", String(pid), "/T", "/F"], { windowsHide: true }, () => resolve());
      return;
    }

    let settled = false;
    const finish = () => {
      if (settled) return;
      settled = true;
      resolve();
    };

    try {
      process.kill(-pid, "SIGTERM");
    } catch {
      finish();
      return;
    }

    const timer = setTimeout(() => {
      try {
        process.kill(-pid, "SIGKILL");
      } catch {
        // Already exited.
      }
      finish();
    }, 4000);
    timer.unref();

    child.once("exit", () => {
      clearTimeout(timer);
      finish();
    });
  });
}

function registerShutdownHooks() {
  if (hooksRegistered) return;
  hooksRegistered = true;

  for (const signal of ["SIGINT", "SIGTERM", "SIGBREAK"] as const) {
    process.on(signal, () => {
      const child = serviceChild;
      if (child?.pid && child.exitCode === null && child.signalCode === null) {
        isStopping = true;
        void killProcessTree(child);
      }
    });
  }

  process.once("exit", () => {
    if (serviceChild?.pid && serviceChild.exitCode === null && serviceChild.signalCode === null) {
      killProcessTreeSync(serviceChild.pid);
    }
  });
}

async function checkHealth(): Promise<boolean> {
  try {
    const res = await fetch(`${SERVICE_BASE_URL}/health`, {
      signal: AbortSignal.timeout(1500),
    });
    return res.ok;
  } catch {
    return false;
  }
}

function delay(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

export async function ensureExternalResumeService(): Promise<void> {
  if (await checkHealth()) {
    return;
  }

  if (startPromise) {
    return startPromise;
  }

  startPromise = (async () => {
    try {
      if (await checkHealth()) return;
      if (!fs.existsSync(serviceEntryScript)) {
        throw new Error(`External resume service entrypoint not found: ${serviceEntryScript}`);
      }

      registerShutdownHooks();
      isStopping = false;

      const pythonExecutable = resolvePythonExecutable();
      const backendPort = process.env.PORT || "2402";
      const env: NodeJS.ProcessEnv = {
        ...process.env,
        PYTHONUNBUFFERED: "1",
        PYTHONIOENCODING: "utf-8",
        PYTHONUTF8: "1",
        JOBORA_EMBEDDING_WORKER: "0",
        EXTERNAL_RESUME_SERVICE_PORT: String(SERVICE_PORT),
        EXTERNAL_RESUME_MAX_WORKERS: process.env.EXTERNAL_RESUME_MAX_WORKERS || "4",
        NODE_CALLBACK_URL: `http://127.0.0.1:${backendPort}/api/resume-creation/internal/events`,
      };

      const child = spawn(pythonExecutable, [serviceEntryScript], {
        cwd: aiDir,
        env,
        stdio: ["ignore", "pipe", "pipe"],
        windowsHide: isWindows,
        detached: !isWindows,
      });

      serviceChild = child;
      attachLineLogger(child.stdout, process.stdout);
      attachLineLogger(child.stderr, process.stderr);

      let exitedEarlyError: string | null = null;
      child.once("error", (err) => {
        if (serviceChild === child) {
          serviceChild = null;
        }
        exitedEarlyError = `Failed to spawn external resume service (${pythonExecutable}): ${err.message}`;
      });
      child.once("exit", (code, signal) => {
        if (serviceChild === child) {
          serviceChild = null;
        }
        if (!isStopping) {
          exitedEarlyError = `External resume service exited unexpectedly (${signal ? `signal ${signal}` : `code ${code ?? 0}`})`;
        }
      });

      const deadline = Date.now() + STARTUP_TIMEOUT_MS;
      while (Date.now() < deadline) {
        if (exitedEarlyError) {
          throw new Error(exitedEarlyError);
        }
        if (await checkHealth()) {
          console.log(`${LOG_PREFIX} Ready on ${SERVICE_BASE_URL} (PID: ${child.pid ?? "unknown"}).`);
          return;
        }
        await delay(300);
      }

      throw new Error(`Timed out waiting for external resume service on ${SERVICE_BASE_URL}`);
    } finally {
      startPromise = null;
    }
  })();

  return startPromise;
}

function buildInternalHeaders(): Record<string, string> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  const token = process.env.EXTERNAL_RESUME_AUTH_TOKEN?.trim();
  if (token) {
    headers["X-Internal-Token"] = token;
  }
  return headers;
}

export async function dispatchStartWorkflow(workflowId: string): Promise<void> {
  await ensureExternalResumeService();
  const res = await fetch(`${SERVICE_BASE_URL}/workflows/start`, {
    method: "POST",
    headers: buildInternalHeaders(),
    body: JSON.stringify({ workflow_id: workflowId }),
    signal: AbortSignal.timeout(5000),
  });
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw new Error(`Failed to dispatch workflow start (${res.status}): ${text}`);
  }
}

export async function dispatchResumeWorkflow(
  workflowId: string,
  profileName?: string
): Promise<void> {
  await ensureExternalResumeService();
  const res = await fetch(`${SERVICE_BASE_URL}/workflows/resume`, {
    method: "POST",
    headers: buildInternalHeaders(),
    body: JSON.stringify({ workflow_id: workflowId, profile_name: profileName }),
    signal: AbortSignal.timeout(5000),
  });
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw new Error(`Failed to dispatch workflow resume (${res.status}): ${text}`);
  }
}

export interface QAProcessedJDResult {
  company: string | null;
  role: string | null;
  domain: string;
  experience: string;
  requiredSkills: string[];
  preferredSkills: string[];
  responsibilities: string[];
  summary: string;
  keywords: string[];
}

export interface ProcessJDPayload {
  jdText: string;
  company?: string | null;
  role?: string | null;
}

export interface ProcessJDResult {
  cleanedJd: string;
  company: string | null;
  role: string | null;
  processedJd: QAProcessedJDResult;
  provider?: string | null;
  model?: string | null;
  latencyMs?: number | null;
}

export async function dispatchProcessJD(
  payload: ProcessJDPayload
): Promise<ProcessJDResult> {
  await ensureExternalResumeService();
  const res = await fetch(`${SERVICE_BASE_URL}/qa/process-jd`, {
    method: "POST",
    headers: buildInternalHeaders(),
    body: JSON.stringify({
      jd_text: payload.jdText,
      company: payload.company || null,
      role: payload.role || null,
    }),
    signal: AbortSignal.timeout(40000),
  });
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    let detail = text;
    try {
      const parsed = JSON.parse(text) as { detail?: string };
      if (parsed?.detail) detail = parsed.detail;
    } catch {
      // keep raw text
    }
    throw new Error(`JD processing service failed (${res.status}): ${detail}`);
  }
  return (await res.json()) as ProcessJDResult;
}

export interface QAAnswerPayload {
  question: string;
  jdText?: string;
  processedJd?: QAProcessedJDResult | null;
  company?: string | null;
  role?: string | null;
  history?: { question: string; answer: string }[];
}

export interface GroundingReportResult {
  [key: string]: unknown;
  is_grounded: boolean;
  pii_leaks: string[];
  unverified_urls: string[];
  stale_metrics: string[];
  unowned_skill_claims: string[];
  banned_phrases: string[];
}

export interface QAAnswerResult {
  answer: string;
  provider?: string;
  model?: string;
  latencyMs?: number;
  groundingReport?: GroundingReportResult;
  profileHash?: string;
}

export async function dispatchQuestionAnswer(
  payload: QAAnswerPayload
): Promise<QAAnswerResult> {
  await ensureExternalResumeService();
  const res = await fetch(`${SERVICE_BASE_URL}/qa/answer`, {
    method: "POST",
    headers: buildInternalHeaders(),
    body: JSON.stringify({
      question: payload.question,
      jd_text: payload.jdText || "",
      processed_jd: payload.processedJd || null,
      company: payload.company || null,
      role: payload.role || null,
      history: payload.history || [],
    }),
    signal: AbortSignal.timeout(60000),
  });
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    let detail = text;
    try {
      const parsed = JSON.parse(text) as { detail?: string };
      if (parsed?.detail) detail = parsed.detail;
    } catch {
      // keep raw text
    }
    throw new Error(`Question answering service failed (${res.status}): ${detail}`);
  }
  return (await res.json()) as QAAnswerResult;
}

export interface EmailGenerationPayload {
  rawInput?: string;
  jdText?: string;
  company?: string | null;
  role?: string | null;
  recruiterName?: string | null;
  extraDetails?: string | null;
}

export interface SuggestedResumeResult {
  track: string;
  label: string;
  filename: string;
  secondaryTrack: string | null;
  secondaryFilename: string | null;
  confidence: string;
  reason: string;
}

export interface EmailGenerationResult {
  company?: string | null;
  role?: string | null;
  recruiterName?: string | null;
  hasJd?: boolean;
  subject: string;
  body: string;
  suggestedResume?: SuggestedResumeResult | null;
  provider?: string;
  model?: string;
  latencyMs?: number;
  groundingReport?: GroundingReportResult;
  profileHash?: string;
}

export async function dispatchGenerateEmail(
  payload: EmailGenerationPayload
): Promise<EmailGenerationResult> {
  await ensureExternalResumeService();
  const res = await fetch(`${SERVICE_BASE_URL}/email/generate`, {
    method: "POST",
    headers: buildInternalHeaders(),
    body: JSON.stringify({
      raw_input: payload.rawInput || "",
      jd_text: payload.jdText || "",
      company: payload.company || null,
      role: payload.role || null,
      recruiter_name: payload.recruiterName || null,
      extra_details: payload.extraDetails || null,
    }),
    signal: AbortSignal.timeout(50000),
  });
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    let detail = text;
    try {
      const parsed = JSON.parse(text) as { detail?: string };
      if (parsed?.detail) detail = parsed.detail;
    } catch {
      // keep raw text
    }
    throw new Error(`Email generator service failed (${res.status}): ${detail}`);
  }
  return (await res.json()) as EmailGenerationResult;
}

export interface ProfileChatTurnPayload {
  message: string;
  history: Array<{
    id?: string;
    role: "user" | "assistant";
    content: string;
    metadata?: Record<string, unknown> | null;
  }>;
  createdResumes?: unknown[];
  alwaysConfirm?: boolean;
}

export interface ProfileChatTurnResult {
  intent: string;
  status: "answered" | "pending_confirmation" | "applied" | "cancelled" | "failed";
  reply: string;
  changeSummary?: string;
  operations?: Array<Record<string, unknown>>;
  changes?: Array<Record<string, unknown>>;
  impactedReferences?: Array<Record<string, unknown>>;
  modifiedFiles?: string[];
  deletedResumePaths?: string[];
  verification?: Record<string, unknown> | null;
  confirmationReasons?: string[];
  warnings?: string[];
  error?: string | null;
  resolvedPendingMessageId?: string | null;
  profileHash?: string | null;
  provider?: string | null;
  model?: string | null;
}

export async function dispatchProfileChatMessage(
  payload: ProfileChatTurnPayload
): Promise<ProfileChatTurnResult> {
  await ensureExternalResumeService();
  const res = await fetch(`${SERVICE_BASE_URL}/profile-chat/message`, {
    method: "POST",
    headers: buildInternalHeaders(),
    body: JSON.stringify({
      message: payload.message,
      history: payload.history,
      created_resumes: payload.createdResumes || [],
      always_confirm: Boolean(payload.alwaysConfirm),
    }),
    signal: AbortSignal.timeout(70000),
  });
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    let detail = text;
    try {
      const parsed = JSON.parse(text) as { detail?: string };
      if (parsed?.detail) detail = parsed.detail;
    } catch {
      // keep raw text
    }
    throw new Error(`Profile chat service failed (${res.status}): ${detail}`);
  }
  return (await res.json()) as ProfileChatTurnResult;
}

export async function dispatchProfileChatApply(payload: {
  operations: Array<Record<string, unknown>>;
  changeSummary?: string;
  createdResumes?: unknown[];
}): Promise<ProfileChatTurnResult> {
  await ensureExternalResumeService();
  const res = await fetch(`${SERVICE_BASE_URL}/profile-chat/apply`, {
    method: "POST",
    headers: buildInternalHeaders(),
    body: JSON.stringify({
      operations: payload.operations,
      change_summary: payload.changeSummary || null,
      created_resumes: payload.createdResumes || [],
    }),
    signal: AbortSignal.timeout(45000),
  });
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    let detail = text;
    try {
      const parsed = JSON.parse(text) as { detail?: string };
      if (parsed?.detail) detail = parsed.detail;
    } catch {
      // keep raw text
    }
    throw new Error(`Profile chat apply service failed (${res.status}): ${detail}`);
  }
  return (await res.json()) as ProfileChatTurnResult;
}

export interface ValidateJobAiPayload {
  jdText: string;
  company?: string | null;
  role?: string | null;
  jobUrl?: string | null;
  externalJobId?: string | null;
  portalName?: string | null;
  deterministicOnly?: boolean;
}

export interface ValidateJobAiResult {
  checked: boolean;
  error?: string | null;
  isEligible: boolean | null;
  matchTier: string | null;
  roleCategory: string | null;
  selectedProfile: string | null;
  secondaryProfile: string | null;
  eligibilityReasoning: string | null;
  selectionReasoning: string | null;
  jdMatchScore: number | null;
  selectionProbability: number | null;
  shortlistingChances: string | null;
  matchedRole: string | null;
  matchedKeywords: string[];
  missingKeywords: string[];
  missingMandatory: string[];
  criticalBlockers: string[];
  appliedCaps: string[];
  dimensionScores: Record<string, number> | null;
  scoreExplanation: Record<string, unknown> | null;
  validationFlags: string[];
  scoringVersion?: string | null;
  probabilityCalibrationStatus?: string | null;
}

export async function dispatchValidateJob(
  payload: ValidateJobAiPayload
): Promise<ValidateJobAiResult> {
  await ensureExternalResumeService();
  const res = await fetch(`${SERVICE_BASE_URL}/jobs/validate`, {
    method: "POST",
    headers: buildInternalHeaders(),
    body: JSON.stringify({
      jd_text: payload.jdText,
      company: payload.company || null,
      role: payload.role || null,
      job_url: payload.jobUrl || null,
      external_job_id: payload.externalJobId || null,
      portal_name: payload.portalName || null,
      deterministic_only: payload.deterministicOnly ?? true,
    }),
    signal: AbortSignal.timeout(60000),
  });
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    let detail = text;
    try {
      const parsed = JSON.parse(text) as { detail?: string };
      if (parsed?.detail) detail = parsed.detail;
    } catch {
      // keep raw text
    }
    throw new Error(`Job validation AI service failed (${res.status}): ${detail}`);
  }
  return (await res.json()) as ValidateJobAiResult;
}
