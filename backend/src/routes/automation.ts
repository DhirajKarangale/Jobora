import { type Request, type Response } from "express";
import { type Browser } from "puppeteer-core";
import { closeBrowser, edge } from "../utils/browserManager.ts";
import { ResilientBrowser } from "../utils/resilientBrowser.ts";
import linkedin from "../job_portals/linkedin/index.ts";
import instahyre from "../job_portals/instahyre/index.ts";
import wellfound from "../job_portals/wellfound/index.ts";
import naukri from "../job_portals/naukri/index.ts";
import cutshort from "../job_portals/cutshort/index.ts";
import { getProcessState, onProcessStateChange, resetProcessState, setProcessStarted } from "../utils/automationState.ts";
import { getAiWorkerState, onAiWorkerStateChange, startAiWorker, stopAiWorker } from "../utils/aiWorkerManager.ts";
import {
  EMBEDDING_STREAM_KEY,
  MAX_EMBEDDING_WORKERS,
  MIN_EMBEDDING_WORKERS,
  getEmbeddingWorkerState,
  loadEmbeddingMaxWorkers,
  onEmbeddingWorkerStateChange,
  setEmbeddingMaxWorkers,
  startEmbeddingWorker,
  stopEmbeddingWorker,
} from "../utils/embeddingWorkerManager.ts";
import { loadProfileBundle } from "../profile/loader.ts";
import { MAX_CONCURRENT_PORTALS, hasValidJobLinks, isWebsiteApplyLink } from "../utils/constants.ts";
import { validateWebsiteApplyPage } from "../utils/websiteLinkValidator.ts";
import { redis, connectRedis } from "../cloud/redis/config.ts";
import { addToProcessStream } from "../cloud/redis/index.ts";
import { pool, getJobLinksById, getJobsByIds, setJobsIneligibleStatus, setJobAppliedFromPending, resetPendingJobStatus } from "../cloud/db/index.ts";
import { invalidateRedisQueueCache, resetInFlightJobTracking } from "../utils/jobDuplicateChecker.ts";

const GLOBAL_STREAM_KEY = process.env.REDIS_CONSUMER_PROCESS;
const GLOBAL_CONSUMER_GROUP = GLOBAL_STREAM_KEY ? `${GLOBAL_STREAM_KEY}_group` : "";
const EMBEDDING_ACTIVE_KEY = "ai:embeddings:active";
const EMBEDDING_STATUS_KEY = "ai:embeddings:status";
const EMBEDDING_ACTIVE_STALE_SECONDS = 60;

async function ackAndDeleteStreamEntry(streamKey: string, messageId: string): Promise<void> {
  if (GLOBAL_CONSUMER_GROUP) {
    try {
      await redis.xack(streamKey, GLOBAL_CONSUMER_GROUP, messageId);
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      if (!msg.includes("NOGROUP")) {
        console.warn(`[Queue] Failed XACK for ${messageId}: ${msg}`);
      }
    }
  }
  await redis.xdel(streamKey, messageId);
}
const AUTO_STOP_CHECK_INTERVAL_MS = 3000;
const AUTO_STOP_GRACE_MS = 3000;

type AiWorkerAutoStopMode = "off" | "always" | "after_work";

let globalBrowser: Browser | null = null;
let aiAutoStopMode: AiWorkerAutoStopMode = "off";
let aiWorkerHadActivity = false;
function isAiAutoStopArmed(): boolean {
  return aiAutoStopMode !== "off";
}
let autoStartInFlight = false;
let autoStopCheckInFlight = false;
let autoStopInterval: NodeJS.Timeout | null = null;
let emptyQueueSinceMs: number | null = null;

onAiWorkerStateChange((state) => {
  if (aiAutoStopMode !== "off" && state.processingWorkers > 0) {
    aiWorkerHadActivity = true;
    emptyQueueSinceMs = null;
  }
});

let embeddingAutoStopArmed = false;
let embeddingAutoStartInFlight = false;
let embeddingAutoStopCheckInFlight = false;
let embeddingAutoStopInterval: NodeJS.Timeout | null = null;
let embeddingEmptyQueueSinceMs: number | null = null;

function stopEmbeddingAutoStopMonitor(): void {
  if (embeddingAutoStopInterval) {
    clearInterval(embeddingAutoStopInterval);
    embeddingAutoStopInterval = null;
  }
  embeddingEmptyQueueSinceMs = null;
}

async function checkAutoStopEmbeddingWorker(): Promise<void> {
  if (embeddingAutoStopCheckInFlight) return;
  if (!embeddingAutoStopArmed) {
    stopEmbeddingAutoStopMonitor();
    return;
  }
  if (embeddingAutoStartInFlight) {
    embeddingEmptyQueueSinceMs = null;
    return;
  }

  const embState = getEmbeddingWorkerState();
  if (!embState.isRunning && !embState.isStopping) {
    embeddingAutoStopArmed = false;
    stopEmbeddingAutoStopMonitor();
    return;
  }
  if (embState.isStopping || embState.processingWorkers > 0) {
    embeddingEmptyQueueSinceMs = null;
    return;
  }

  embeddingAutoStopCheckInFlight = true;
  try {
    await connectRedis();
    const pendingCount = await redis.xlen(EMBEDDING_STREAM_KEY);

    if (!embeddingAutoStopArmed || embeddingAutoStartInFlight) {
      embeddingEmptyQueueSinceMs = null;
      return;
    }

    const latestEmbState = getEmbeddingWorkerState();
    if (!latestEmbState.isRunning && !latestEmbState.isStopping) {
      embeddingAutoStopArmed = false;
      stopEmbeddingAutoStopMonitor();
      return;
    }
    if (latestEmbState.isStopping || latestEmbState.processingWorkers > 0 || pendingCount > 0) {
      embeddingEmptyQueueSinceMs = null;
      return;
    }

    if (embeddingEmptyQueueSinceMs === null) {
      embeddingEmptyQueueSinceMs = Date.now();
      return;
    }

    if (Date.now() - embeddingEmptyQueueSinceMs >= AUTO_STOP_GRACE_MS) {
      embeddingAutoStopArmed = false;
      stopEmbeddingAutoStopMonitor();
      console.log("[embedding-worker] Embedding stream is empty. Auto-stopping embedding worker...");
      await stopEmbeddingWorker();
    }
  } catch (error) {
    console.error("[embedding-worker] Failed to check pending embedding stream for auto-stop:", error);
  } finally {
    embeddingAutoStopCheckInFlight = false;
  }
}

function startEmbeddingAutoStopMonitor(): void {
  embeddingEmptyQueueSinceMs = null;
  if (embeddingAutoStopInterval) return;
  embeddingAutoStopInterval = setInterval(() => {
    void checkAutoStopEmbeddingWorker();
  }, AUTO_STOP_CHECK_INTERVAL_MS);
  embeddingAutoStopInterval.unref();
}

async function maybeAutoStartEmbeddingWorker(): Promise<void> {
  if (embeddingAutoStartInFlight) return;
  if (getProcessState().isRunning) return;
  const aiState = getAiWorkerState();
  if (aiState.isRunning || aiState.isStopping) return;

  embeddingAutoStartInFlight = true;
  try {
    await connectRedis();
    const [aiPendingCount, embPendingCount] = await Promise.all([
      GLOBAL_STREAM_KEY ? redis.xlen(GLOBAL_STREAM_KEY) : Promise.resolve(0),
      redis.xlen(EMBEDDING_STREAM_KEY),
    ]);
    if (aiPendingCount > 0) {
      console.log(
        `[embedding-worker] Deferring auto-start: AI job queue still has ${aiPendingCount} pending job(s).`
      );
      return;
    }
    if (embPendingCount <= 0) {
      console.log("[embedding-worker] AI work complete and no pending embedding jobs.");
      return;
    }
    if (getProcessState().isRunning) return;
    const latestAiState = getAiWorkerState();
    if (latestAiState.isRunning || latestAiState.isStopping) return;

    const currentEmb = getEmbeddingWorkerState();
    if (currentEmb.isRunning || currentEmb.isStopping) return;

    console.log(
      `[embedding-worker] AI worker finished and queue is empty. Auto-starting embedding worker for ${embPendingCount} pending resume(s)...`
    );
    embeddingAutoStopArmed = true;
    startEmbeddingAutoStopMonitor();
    const result = await startEmbeddingWorker();
    if (!result.body.success) {
      embeddingAutoStopArmed = false;
      stopEmbeddingAutoStopMonitor();
      console.error("[embedding-worker] Auto-start failed:", result.body.message);
    }
  } catch (error) {
    embeddingAutoStopArmed = false;
    stopEmbeddingAutoStopMonitor();
    console.error("[embedding-worker] Auto-start error:", error);
  } finally {
    embeddingAutoStartInFlight = false;
  }
}

function stopAutoStopMonitor(): void {
  if (autoStopInterval) {
    clearInterval(autoStopInterval);
    autoStopInterval = null;
  }
  emptyQueueSinceMs = null;
}

async function checkAutoStopAiWorker(): Promise<void> {
  if (autoStopCheckInFlight) return;
  if (aiAutoStopMode === "off") {
    stopAutoStopMonitor();
    return;
  }
  if (autoStartInFlight || getProcessState().isRunning) {
    emptyQueueSinceMs = null;
    return;
  }

  const workerState = getAiWorkerState();
  if (!workerState.isRunning && !workerState.isStopping) {
    const hadWork = aiAutoStopMode === "always" || aiWorkerHadActivity;
    aiAutoStopMode = "off";
    aiWorkerHadActivity = false;
    stopAutoStopMonitor();
    if (hadWork) {
      void maybeAutoStartEmbeddingWorker();
    }
    return;
  }
  if (workerState.processingWorkers > 0) {
    aiWorkerHadActivity = true;
    emptyQueueSinceMs = null;
    return;
  }
  if (workerState.isStopping) {
    emptyQueueSinceMs = null;
    return;
  }
  if (!GLOBAL_STREAM_KEY) {
    return;
  }

  autoStopCheckInFlight = true;
  try {
    await connectRedis();
    const pendingCount = await redis.xlen(GLOBAL_STREAM_KEY);

    if (!isAiAutoStopArmed() || autoStartInFlight || getProcessState().isRunning) {
      emptyQueueSinceMs = null;
      return;
    }

    const latestWorkerState = getAiWorkerState();
    if (!latestWorkerState.isRunning && !latestWorkerState.isStopping) {
      const hadWork = aiAutoStopMode === "always" || aiWorkerHadActivity;
      aiAutoStopMode = "off";
      aiWorkerHadActivity = false;
      stopAutoStopMonitor();
      if (hadWork) {
        void maybeAutoStartEmbeddingWorker();
      }
      return;
    }
    if (latestWorkerState.processingWorkers > 0 || pendingCount > 0) {
      aiWorkerHadActivity = true;
      emptyQueueSinceMs = null;
      return;
    }
    if (latestWorkerState.isStopping) {
      emptyQueueSinceMs = null;
      return;
    }

    // Manual start with empty queue: stay running until work actually runs and finishes.
    if (aiAutoStopMode === "after_work" && !aiWorkerHadActivity) {
      emptyQueueSinceMs = null;
      return;
    }

    if (emptyQueueSinceMs === null) {
      emptyQueueSinceMs = Date.now();
      return;
    }

    if (Date.now() - emptyQueueSinceMs >= AUTO_STOP_GRACE_MS) {
      aiAutoStopMode = "off";
      aiWorkerHadActivity = false;
      stopAutoStopMonitor();
      console.log("[ai-worker] Automation engine stopped and AI queue is empty. Auto-stopping AI worker...");
      await stopAiWorker();
      void maybeAutoStartEmbeddingWorker();
    }
  } catch (error) {
    console.error("[ai-worker] Failed to check pending queue for auto-stop:", error);
  } finally {
    autoStopCheckInFlight = false;
  }
}

function startAutoStopMonitor(): void {
  emptyQueueSinceMs = null;
  if (autoStopInterval) return;
  autoStopInterval = setInterval(() => {
    void checkAutoStopAiWorker();
  }, AUTO_STOP_CHECK_INTERVAL_MS);
  autoStopInterval.unref();
}

async function autoStartAiWorker(): Promise<void> {
  autoStartInFlight = true;
  try {
    if (embeddingAutoStopArmed && getEmbeddingWorkerState().isRunning) {
      embeddingAutoStopArmed = false;
      stopEmbeddingAutoStopMonitor();
      console.log("[embedding-worker] Stopping auto-started embedding worker before AI worker starts...");
      await stopEmbeddingWorker();
    }
    if (getAiWorkerState().isStopping) {
      await stopAiWorker();
    }
    if (!getProcessState().isRunning || aiAutoStopMode !== "always") {
      return;
    }
    const result = await startAiWorker();
    if (!result.body.success) {
      console.error("[ai-worker] Auto-start failed:", result.body.message);
    }
  } catch (error) {
    console.error("[ai-worker] Auto-start error:", error);
  } finally {
    autoStartInFlight = false;
  }
}

async function getGlobalBrowser(): Promise<Browser> {
  if (globalBrowser && globalBrowser.connected) return globalBrowser;
  globalBrowser = await edge();
  globalBrowser.on('disconnected', () => { globalBrowser = null; });
  return globalBrowser;
}

export async function getAutomationStatus(_req: Request, res: Response): Promise<void> {
  res.json(getProcessState());
}

export async function streamAutomationStatus(req: Request, res: Response): Promise<void> {
  res.setHeader("Content-Type", "text/event-stream");
  res.setHeader("Cache-Control", "no-cache, no-transform");
  res.setHeader("Connection", "keep-alive");
  res.setHeader("X-Accel-Buffering", "no");
  res.flushHeaders?.();

  const sendFrame = (payload: Record<string, unknown>) => {
    res.write(`data: ${JSON.stringify(payload)}\n\n`);
  };

  sendFrame({ event: "connected", timestamp: new Date().toISOString() });
  sendFrame({ event: "automation_status", status: getProcessState() });
  sendFrame({ event: "ai_worker_status", status: getAiWorkerState() });
  sendFrame({ event: "embedding_worker_status", status: getEmbeddingWorkerState() });

  const unsubscribeAutomation = onProcessStateChange((status) => {
    sendFrame({ event: "automation_status", status });
  });
  const unsubscribeAiWorker = onAiWorkerStateChange((status) => {
    sendFrame({ event: "ai_worker_status", status });
  });
  const unsubscribeEmbeddingWorker = onEmbeddingWorkerStateChange((status) => {
    sendFrame({ event: "embedding_worker_status", status });
  });

  const keepalive = setInterval(() => {
    res.write(": keepalive\n\n");
  }, 15000);
  keepalive.unref();

  req.on("close", () => {
    clearInterval(keepalive);
    unsubscribeAutomation();
    unsubscribeAiWorker();
    unsubscribeEmbeddingWorker();
    res.end();
  });
}

async function runWithConcurrency(tasks: (() => Promise<void>)[], concurrencyLimit: number) {
  const executing = new Set<Promise<void>>();
  for (const task of tasks) {
    if (!getProcessState().isRunning) {
      break;
    }
    const p = Promise.resolve().then(() => task()).catch(err => {
      console.error("Task execution failed:", err);
    });
    executing.add(p);

    const clean = () => executing.delete(p);
    p.then(clean);

    if (executing.size >= concurrencyLimit) {
      await Promise.race(executing);
    }
  }
  await Promise.all(executing);
}

export async function startAutomationProcess(_req: Request, res: Response): Promise<void> {
  const currentState = getProcessState();
  if (currentState.isRunning) {
    res.json({ ...currentState, success: true, message: "Already running" });
    return;
  }

  resetProcessState();
  aiAutoStopMode = "always";
  aiWorkerHadActivity = false;
  startAutoStopMonitor();
  void autoStartAiWorker();
  res.json({ success: true, message: "Automation started" });

  (async () => {
    try {
      const browser = await getGlobalBrowser();
      if (!getProcessState().isRunning) {
        return;
      }
      const resilientBrowser = new ResilientBrowser(browser, "Global");

const _portalRegistry: Record<string, (b: ResilientBrowser) => Promise<void>> = {
        linkedin,
        instahyre,
        wellfound,
        cutshort,
        naukri,
      };
      const bundle = loadProfileBundle();
      const enabledPortals = bundle.workflow_policies.portal_automation.enabled_portals ?? ["linkedin"];
      const portals = enabledPortals
        .map((key) => key.trim().toLowerCase())
        .filter((key) => key in _portalRegistry)
        .map((key) => async () => {
          try {
            await _portalRegistry[key](resilientBrowser);
          } catch (e) {
            console.error(`${key} error:`, e);
          }
        });
      const maxConcurrent = bundle.workflow_policies.portal_automation.max_concurrent_portals || MAX_CONCURRENT_PORTALS;
      await runWithConcurrency(portals, maxConcurrent);
    } catch (error) {
      console.error("Global automation error:", error);
    } finally {
      resetInFlightJobTracking();
      setProcessStarted(false);
      const browserToClose = globalBrowser;
      globalBrowser = null;
      await closeBrowser(browserToClose);
      if (isAiAutoStopArmed()) {
        startAutoStopMonitor();
        void checkAutoStopAiWorker();
      }
    }
  })();
}

export async function stopAutomationProcess(_req: Request, res: Response): Promise<void> {
  setProcessStarted(false);
  resetInFlightJobTracking();

  const browserToClose = globalBrowser;
  globalBrowser = null;
  await closeBrowser(browserToClose);

  const workerState = getAiWorkerState();
  if (workerState.isRunning || workerState.isStopping) {
    let pendingCount = 0;
    let queueCheckFailed = false;

    if (GLOBAL_STREAM_KEY) {
      try {
        await connectRedis();
        pendingCount = await redis.xlen(GLOBAL_STREAM_KEY);
      } catch (error) {
        queueCheckFailed = true;
        console.error("[ai-worker] Failed to check pending queue during automation stop:", error);
      }
    }

    if (!queueCheckFailed && pendingCount === 0 && workerState.processingWorkers === 0) {
      aiAutoStopMode = "off";
      aiWorkerHadActivity = false;
      stopAutoStopMonitor();
      console.log("[ai-worker] Automation engine stopped and queue is empty. Stopping AI workers...");
      await stopAiWorker();
      void maybeAutoStartEmbeddingWorker();
    } else {
      aiAutoStopMode = "always";
      startAutoStopMonitor();
      console.log(
        `[ai-worker] Automation engine stopped with ${pendingCount} pending job(s) and ${workerState.processingWorkers} active worker(s). Keeping AI workers running until queue drains.`
      );
    }
  } else {
    aiAutoStopMode = "off";
    aiWorkerHadActivity = false;
    stopAutoStopMonitor();
  }

  res.json({ success: true, message: "Automation stopped" });
}

export async function getAiWorkerStatus(_req: Request, res: Response): Promise<void> {
  res.json(getAiWorkerState());
}

export async function getEmbeddingIndexStatus(_req: Request, res: Response): Promise<void> {
  let available = true;
  let totalIndexed = 0;
  let model: string | null = null;
  let dbLastIndexedAt: string | null = null;

  try {
    const [statsResult, modelResult] = await Promise.all([
      pool.query<{ total_indexed: number; last_indexed_at: Date | string | null }>(
        `SELECT COUNT(*)::int AS total_indexed, MAX(updated_at) AS last_indexed_at FROM resume_embeddings;`
      ),
      pool.query<{ embedding_model: string | null }>(
        `SELECT embedding_model FROM resume_embeddings ORDER BY updated_at DESC LIMIT 1;`
      ),
    ]);
    const statsRow = statsResult.rows[0];
    totalIndexed = Number(statsRow?.total_indexed ?? 0);
    if (statsRow?.last_indexed_at) {
      const dt = statsRow.last_indexed_at instanceof Date
        ? statsRow.last_indexed_at
        : new Date(statsRow.last_indexed_at);
      dbLastIndexedAt = Number.isNaN(dt.getTime()) ? null : dt.toISOString();
    }
    model = modelResult.rows[0]?.embedding_model ?? null;
  } catch (err) {
    const code = (err as { code?: string })?.code;
    if (code === "42P01") {
      available = false;
    } else {
      console.error("Error querying resume_embeddings status:", err);
      available = false;
    }
  }

  let activeFiles: string[] = [];
  let lastIndexedFile: string | null = null;
  let lastIndexedAt = dbLastIndexedAt;
  let lastDurationMs: number | null = null;
  let lastError: string | null = null;
  let pendingCount = 0;
  let dlqCount = 0;
  const pendingJobs: Array<{
    messageId: string;
    resumePath: string;
    filename: string;
    profileName: string | null;
    headline: string | null;
    jobId: string | null;
    queuedAt: string | null;
  }> = [];

  try {
    await loadEmbeddingMaxWorkers();
    await connectRedis();
    const [activeMap, statusMap, streamLen, dlqLen, streamItems] = await Promise.all([
      redis.hgetall(EMBEDDING_ACTIVE_KEY),
      redis.hgetall(EMBEDDING_STATUS_KEY),
      redis.xlen(EMBEDDING_STREAM_KEY),
      redis.xlen(`${EMBEDDING_STREAM_KEY}:dlq`),
      redis.xrange(EMBEDDING_STREAM_KEY, "-", "+", "COUNT", 50) as Promise<any[]>,
    ]);

    pendingCount = Number(streamLen || 0);
    dlqCount = Number(dlqLen || 0);

    for (const item of streamItems || []) {
      const messageId = String(item[0] || "");
      const fields = Array.isArray(item[1]) ? item[1] : [];
      const map: Record<string, string> = {};
      for (let i = 0; i < fields.length; i += 2) {
        map[String(fields[i])] = String(fields[i + 1] ?? "");
      }
      const resumePath = map.resume_path || "";
      const filename =
        map.filename ||
        (resumePath ? resumePath.split(/[\\/]/).pop() || "resume.pdf" : "resume.pdf");
      let queuedAt: string | null = null;
      if (map.queued_at) {
        const tsSec = Number(map.queued_at);
        if (Number.isFinite(tsSec) && tsSec > 0) {
          queuedAt = new Date(tsSec * 1000).toISOString();
        }
      }
      pendingJobs.push({
        messageId,
        resumePath,
        filename,
        profileName: map.profile_name || null,
        headline: map.headline || null,
        jobId: map.job_id || null,
        queuedAt,
      });
    }

    const nowSec = Math.floor(Date.now() / 1000);
    const staleMembers: string[] = [];
    for (const [member, rawValue] of Object.entries(activeMap || {})) {
      const sepIdx = rawValue.indexOf("|");
      const ts = Number(sepIdx >= 0 ? rawValue.slice(0, sepIdx) : rawValue);
      const file = sepIdx >= 0 ? rawValue.slice(sepIdx + 1).trim() : "";
      if (!Number.isFinite(ts) || nowSec - ts > EMBEDDING_ACTIVE_STALE_SECONDS) {
        staleMembers.push(member);
      } else {
        activeFiles.push(file || "resume.pdf");
      }
    }
    if (staleMembers.length > 0) {
      redis.hdel(EMBEDDING_ACTIVE_KEY, ...staleMembers).catch(() => {});
    }

    if (statusMap) {
      if (!model && statusMap.model) {
        model = statusMap.model;
      }
      if (statusMap.last_indexed_file) {
        lastIndexedFile = statusMap.last_indexed_file;
      }
      if (!lastIndexedAt && statusMap.last_indexed_at) {
        const tsSec = Number(statusMap.last_indexed_at);
        if (Number.isFinite(tsSec) && tsSec > 0) {
          lastIndexedAt = new Date(tsSec * 1000).toISOString();
        }
      }
      if (statusMap.last_duration_ms !== undefined && statusMap.last_duration_ms !== "") {
        const parsedMs = Number(statusMap.last_duration_ms);
        lastDurationMs = Number.isFinite(parsedMs) && parsedMs >= 0 ? parsedMs : null;
      }
      if (statusMap.last_error) {
        lastError = statusMap.last_error;
      }
    }
  } catch {
    // Redis status is best-effort; Postgres count still reports overall index state.
  }

  const activeCount = activeFiles.length;
  const status: "indexing" | "error" | "idle" | "unavailable" = !available
    ? "unavailable"
    : activeCount > 0
      ? "indexing"
      : lastError
        ? "error"
        : "idle";

  res.json({
    available,
    status,
    totalIndexed,
    model,
    activeCount,
    activeFiles,
    lastIndexedFile,
    lastIndexedAt,
    lastDurationMs,
    lastError,
    streamName: EMBEDDING_STREAM_KEY,
    pendingCount,
    dlqCount,
    pendingJobs,
    worker: getEmbeddingWorkerState(),
  });
}

export async function getEmbeddingWorkerStatus(_req: Request, res: Response): Promise<void> {
  await loadEmbeddingMaxWorkers();
  res.json(getEmbeddingWorkerState());
}

export async function startEmbeddingWorkerProcess(req: Request, res: Response): Promise<void> {
  try {
    embeddingAutoStopArmed = false;
    stopEmbeddingAutoStopMonitor();
    const rawMax = req.body?.maxWorkers;
    const overrideMax =
      rawMax !== undefined && rawMax !== null && rawMax !== "" ? Number(rawMax) : undefined;
    if (
      overrideMax !== undefined &&
      (!Number.isInteger(overrideMax) ||
        overrideMax < MIN_EMBEDDING_WORKERS ||
        overrideMax > MAX_EMBEDDING_WORKERS)
    ) {
      res.status(400).json({
        success: false,
        message: `maxWorkers must be an integer between ${MIN_EMBEDDING_WORKERS} and ${MAX_EMBEDDING_WORKERS}.`,
        ...getEmbeddingWorkerState(),
      });
      return;
    }
    const result = await startEmbeddingWorker(overrideMax);
    res.status(result.statusCode).json(result.body);
  } catch (error) {
    console.error("Error in startEmbeddingWorkerProcess:", error);
    res.status(500).json({
      success: false,
      message: error instanceof Error ? error.message : "Failed to start embedding worker",
      ...getEmbeddingWorkerState(),
    });
  }
}

export async function stopEmbeddingWorkerProcess(_req: Request, res: Response): Promise<void> {
  try {
    embeddingAutoStopArmed = false;
    stopEmbeddingAutoStopMonitor();
    const result = await stopEmbeddingWorker();
    res.json(result);
  } catch (error) {
    console.error("Error in stopEmbeddingWorkerProcess:", error);
    res.status(500).json({
      success: false,
      message: error instanceof Error ? error.message : "Failed to stop embedding worker",
      ...getEmbeddingWorkerState(),
    });
  }
}

export async function updateEmbeddingWorkerConfig(req: Request, res: Response): Promise<void> {
  try {
    const { maxWorkers, requiresRestart } = await setEmbeddingMaxWorkers(req.body?.maxWorkers);
    res.json({
      success: true,
      requiresRestart,
      message: requiresRestart
        ? `Saved max parallel workers (${maxWorkers}). Restart embedding worker to apply.`
        : `Max parallel workers set to ${maxWorkers}.`,
      ...getEmbeddingWorkerState(),
    });
  } catch (error) {
    res.status(400).json({
      success: false,
      message:
        error instanceof Error
          ? error.message
          : `maxWorkers must be an integer between ${MIN_EMBEDDING_WORKERS} and ${MAX_EMBEDDING_WORKERS}.`,
      ...getEmbeddingWorkerState(),
    });
  }
}

export async function startAiWorkerProcess(_req: Request, res: Response): Promise<void> {
  try {
    if (embeddingAutoStopArmed && getEmbeddingWorkerState().isRunning) {
      embeddingAutoStopArmed = false;
      stopEmbeddingAutoStopMonitor();
      console.log("[embedding-worker] Stopping auto-started embedding worker before AI worker starts...");
      await stopEmbeddingWorker();
    }

    if (getProcessState().isRunning) {
      aiAutoStopMode = "always";
      aiWorkerHadActivity = false;
    } else {
      aiAutoStopMode = "after_work";
      aiWorkerHadActivity = false;
      if (GLOBAL_STREAM_KEY) {
        try {
          await connectRedis();
          const pendingCount = await redis.xlen(GLOBAL_STREAM_KEY);
          if (pendingCount > 0) {
            aiWorkerHadActivity = true;
          }
        } catch (err) {
          console.warn(
            "[ai-worker] Could not inspect pending queue on manual start:",
            err instanceof Error ? err.message : String(err)
          );
        }
      }
    }
    startAutoStopMonitor();
    const result = await startAiWorker();
    if (!result.body.success) {
      aiAutoStopMode = "off";
      aiWorkerHadActivity = false;
      stopAutoStopMonitor();
    }
    res.status(result.statusCode).json(result.body);
  } catch (error) {
    aiAutoStopMode = "off";
    aiWorkerHadActivity = false;
    stopAutoStopMonitor();
    console.error("Error in startAiWorkerProcess:", error);
    res.status(500).json({
      success: false,
      message: error instanceof Error ? error.message : "Failed to start AI worker",
      ...getAiWorkerState(),
    });
  }
}

export async function stopAiWorkerProcess(_req: Request, res: Response): Promise<void> {
  try {
    aiAutoStopMode = "off";
    aiWorkerHadActivity = false;
    stopAutoStopMonitor();
    const result = await stopAiWorker();
    if (!getProcessState().isRunning) {
      void maybeAutoStartEmbeddingWorker();
    }
    res.json(result);
  } catch (error) {
    console.error("Error in stopAiWorkerProcess:", error);
    res.status(500).json({
      success: false,
      message: error instanceof Error ? error.message : "Failed to stop AI worker",
      ...getAiWorkerState(),
    });
  }
}

export async function getPendingJobs(_req: Request, res: Response): Promise<void> {
  try {
    await connectRedis();
    if (!GLOBAL_STREAM_KEY) {
      res.json([]);
      return;
    }
    const items = await redis.xrange(GLOBAL_STREAM_KEY, '-', '+') as any[];

    if (items.length === 0) {
      res.json([]);
      return;
    }

    const dbIdMap = new Map<string, string>();

    for (const item of items) {
      const messageId = item[0];
      const fields = item[1];
      for (let i = 0; i < fields.length; i += 2) {
        if (fields[i] === 'id') {
          dbIdMap.set(messageId, fields[i + 1]);
          break;
        }
      }
    }

    const dbIds = Array.from(dbIdMap.values());
    const jobsData = await getJobsByIds(dbIds);

    const results = [];
    for (const [messageId, dbId] of dbIdMap.entries()) {
      const jobDbData = jobsData.find(j => String(j.id) === dbId);
      if (jobDbData) {
        results.push({
          messageId,
          dbId,
          role: jobDbData.role || "Unknown Role",
          companyName: jobDbData.company || "Unknown Company",
          sourceName: jobDbData.source || "Unknown Portal",
          link: jobDbData.link || null,
          portalLink: jobDbData.portal_link || null
        });
      } else {
        if (GLOBAL_STREAM_KEY) {
          ackAndDeleteStreamEntry(GLOBAL_STREAM_KEY, messageId).catch(() => { });
        }
      }
    }

    res.json(results);
  } catch (error) {
    console.error("Error in getPendingJobs:", error);
    res.status(500).json({ error: "Failed to fetch pending jobs", details: String(error) });
  }
}

export async function removePendingJob(req: Request, res: Response): Promise<void> {
  try {
    const messageId = String(req.params.messageId);
    const { dbId } = req.body;

    if (!messageId || !dbId || !GLOBAL_STREAM_KEY) {
      res.status(400).json({ error: "Missing required parameters" });
      return;
    }

    await connectRedis();
    await ackAndDeleteStreamEntry(GLOBAL_STREAM_KEY, messageId);
    invalidateRedisQueueCache();
    await setJobsIneligibleStatus([dbId]);

    res.json({ success: true, messageId });
  } catch (error) {
    res.status(500).json({ error: "Failed to remove pending job" });
  }
}

export async function markPendingJobApplied(req: Request, res: Response): Promise<void> {
  try {
    const messageId = String(req.params.messageId);
    const { dbId } = req.body;

    if (!messageId || !dbId || !GLOBAL_STREAM_KEY) {
      res.status(400).json({ error: "Missing required parameters" });
      return;
    }

    await connectRedis();
    await ackAndDeleteStreamEntry(GLOBAL_STREAM_KEY, messageId);
    invalidateRedisQueueCache();
    await setJobAppliedFromPending(dbId);

    res.json({ success: true, messageId });
  } catch (error) {
    res.status(500).json({ error: "Failed to mark pending job as applied" });
  }
}

export async function clearAllPendingJobs(_req: Request, res: Response): Promise<void> {
  try {
    await connectRedis();
    if (!GLOBAL_STREAM_KEY) {
      res.status(400).json({ error: "No stream key configured" });
      return;
    }

    const items = await redis.xrange(GLOBAL_STREAM_KEY, '-', '+') as any[];

    if (items.length > 0) {
      const dbIds: string[] = [];
      for (const item of items) {
        const fields = item[1];
        for (let i = 0; i < fields.length; i += 2) {
          if (fields[i] === 'id') {
            dbIds.push(fields[i + 1]);
            break;
          }
        }
      }

      if (dbIds.length > 0) {
        await setJobsIneligibleStatus(dbIds);
      }
    }

    await redis.xtrim(GLOBAL_STREAM_KEY, "MAXLEN", 0);
    invalidateRedisQueueCache();
    res.json({ success: true });
  } catch (error) {
    res.status(500).json({ error: "Failed to clear pending jobs" });
  }
}

export async function undoPendingJob(req: Request, res: Response): Promise<void> {
  try {
    const { dbId } = req.body;

    if (!dbId || !GLOBAL_STREAM_KEY) {
      res.status(400).json({ error: "Missing required parameters" });
      return;
    }

    const jobLinks = await getJobLinksById(String(dbId));
    if (!jobLinks) {
      res.status(404).json({ error: "Job not found" });
      return;
    }

    if (!hasValidJobLinks(jobLinks.portal_link, jobLinks.apply_link)) {
      res.status(400).json({ error: "Cannot queue job: both portal_link and apply_link are missing or invalid" });
      return;
    }

    if (isWebsiteApplyLink(jobLinks.portal_link, jobLinks.apply_link)) {
      const validatorBrowser =
        globalBrowser && globalBrowser.connected
          ? new ResilientBrowser(globalBrowser, "QueueValidator")
          : undefined;
      const websiteCheck = await validateWebsiteApplyPage(jobLinks.apply_link as string, validatorBrowser);
      if (!websiteCheck.valid) {
        res.status(400).json({
          error: `Cannot queue job: website apply URL is invalid or empty (${websiteCheck.reason})`,
        });
        return;
      }
    }

    await resetPendingJobStatus(dbId);
    const newMessageId = await addToProcessStream({ id: dbId }, jobLinks, { skipWebsiteCheck: true });

    res.json({ success: true, messageId: newMessageId, dbId });
  } catch (error) {
    console.error("Error in undoPendingJob:", error);
    res.status(500).json({ error: "Failed to undo pending job action" });
  }
}
