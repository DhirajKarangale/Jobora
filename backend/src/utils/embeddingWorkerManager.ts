import { execFile, execFileSync, spawn, type ChildProcess } from "node:child_process";
import { EventEmitter } from "node:events";
import fs from "node:fs";
import path from "node:path";
import readline from "node:readline";
import { fileURLToPath } from "node:url";
import { connectRedis, redis } from "../cloud/redis/config.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, "../../..");
const aiDir = path.join(rootDir, "ai");
const workerEntryScript = path.join(aiDir, "src", "embedding_main.py");
const isWindows = process.platform === "win32";
const LOG_PREFIX = "[embedding-worker]";
const STARTUP_CHECK_MS = 300;
const STARTUP_READY_TIMEOUT_MS = 3000;
const ERROR_LINE_PATTERN = /\b(CRITICAL|ERROR|Traceback|Exception)\b|Error:/;
const WORKER_POOL_STARTED_PATTERN = /Successfully started (\d+) embedding worker\(s\)\./;
const WORKER_PICKED_UP_PATTERN = /\[EmbeddingWorker (\d+)\] Picked up resume:/;
const WORKER_FINISHED_PATTERN =
  /\[EmbeddingWorker (\d+)\] (?:Indexed resume:|Skipped missing resume:|Failed resume:)/;
const WORKER_STOPPED_PATTERN = /\[EmbeddingWorker (\d+)\] Stopping worker\b/;

export const EMBEDDING_STREAM_KEY =
  process.env.REDIS_EMBEDDING_STREAM?.trim() || "jobora_embeddings";
export const EMBEDDING_CONFIG_KEY = "ai:embeddings:config";
export const MIN_EMBEDDING_WORKERS = 1;
export const MAX_EMBEDDING_WORKERS = 8;

export interface EmbeddingWorkerState {
  isRunning: boolean;
  isStopping: boolean;
  pid: number | null;
  startedAt: string | null;
  lastExitCode: number | null;
  lastError: string | null;
  totalWorkers: number;
  idleWorkers: number;
  processingWorkers: number;
  maxWorkers: number;
}

export interface StartEmbeddingWorkerResult {
  statusCode: number;
  body: EmbeddingWorkerState & { success: boolean; message: string };
}

export type StopEmbeddingWorkerResult = EmbeddingWorkerState & {
  success: boolean;
  message: string;
};

let workerChild: ChildProcess | null = null;
let startedAt: string | null = null;
let lastExitCode: number | null = null;
let lastError: string | null = null;
let isStopping = false;
let stopPromise: Promise<void> | null = null;
let shutdownHooksRegistered = false;
let configuredMaxWorkers = clampWorkerCount(process.env.EMBEDDING_WORKERS, 1);
let configLoadedFromRedis = false;

const workerStates = new Map<number, "idle" | "processing">();
const stoppedWorkerIds = new Set<number>();

const embeddingWorkerEvents = new EventEmitter();
embeddingWorkerEvents.setMaxListeners(100);
let lastEmittedStateJson: string | null = null;

export function clampWorkerCount(raw: unknown, fallback = 1): number {
  const num = Number(raw);
  if (!Number.isFinite(num)) return fallback;
  const rounded = Math.trunc(num);
  return Math.max(MIN_EMBEDDING_WORKERS, Math.min(MAX_EMBEDDING_WORKERS, rounded));
}

function emitEmbeddingWorkerState() {
  const state = getEmbeddingWorkerState();
  const serialized = JSON.stringify(state);
  if (serialized === lastEmittedStateJson) return;
  lastEmittedStateJson = serialized;
  embeddingWorkerEvents.emit("change", state);
}

export function onEmbeddingWorkerStateChange(
  listener: (state: EmbeddingWorkerState) => void
): () => void {
  embeddingWorkerEvents.on("change", listener);
  return () => {
    embeddingWorkerEvents.off("change", listener);
  };
}

export async function loadEmbeddingMaxWorkers(): Promise<number> {
  if (configLoadedFromRedis) return configuredMaxWorkers;
  try {
    await connectRedis();
    const raw = await redis.hget(EMBEDDING_CONFIG_KEY, "max_workers");
    if (raw !== null && raw.trim() !== "") {
      configuredMaxWorkers = clampWorkerCount(raw, configuredMaxWorkers);
      emitEmbeddingWorkerState();
    }
    configLoadedFromRedis = true;
  } catch {
    // Fallback to env/default if Redis is temporarily unavailable.
  }
  return configuredMaxWorkers;
}

export async function setEmbeddingMaxWorkers(rawValue: unknown): Promise<{
  maxWorkers: number;
  requiresRestart: boolean;
}> {
  const parsed = Number(rawValue);
  if (
    !Number.isInteger(parsed) ||
    parsed < MIN_EMBEDDING_WORKERS ||
    parsed > MAX_EMBEDDING_WORKERS
  ) {
    throw new Error(
      `maxWorkers must be an integer between ${MIN_EMBEDDING_WORKERS} and ${MAX_EMBEDDING_WORKERS}.`
    );
  }

  configuredMaxWorkers = parsed;
  configLoadedFromRedis = true;
  try {
    await connectRedis();
    await redis.hset(EMBEDDING_CONFIG_KEY, "max_workers", String(parsed));
  } catch (err) {
    console.warn(
      `${LOG_PREFIX} Failed to persist max_workers=${parsed} to Redis:`,
      err instanceof Error ? err.message : String(err)
    );
  }

  emitEmbeddingWorkerState();
  const state = getEmbeddingWorkerState();
  return {
    maxWorkers: configuredMaxWorkers,
    requiresRestart: state.isRunning && state.totalWorkers !== configuredMaxWorkers,
  };
}

function resetWorkerCounts() {
  workerStates.clear();
  stoppedWorkerIds.clear();
}

function updateWorkerCountsFromLine(line: string) {
  const poolMatch = WORKER_POOL_STARTED_PATTERN.exec(line);
  if (poolMatch) {
    const count = Number(poolMatch[1]);
    if (Number.isInteger(count) && count > 0) {
      for (let i = 1; i <= count; i++) {
        if (!workerStates.has(i) && !stoppedWorkerIds.has(i)) {
          workerStates.set(i, "idle");
        }
      }
      emitEmbeddingWorkerState();
    }
    return;
  }

  const pickedUpMatch = WORKER_PICKED_UP_PATTERN.exec(line);
  if (pickedUpMatch) {
    const workerId = Number(pickedUpMatch[1]);
    stoppedWorkerIds.delete(workerId);
    workerStates.set(workerId, "processing");
    emitEmbeddingWorkerState();
    return;
  }

  const finishedMatch = WORKER_FINISHED_PATTERN.exec(line);
  if (finishedMatch) {
    const workerId = Number(finishedMatch[1]);
    if (!stoppedWorkerIds.has(workerId)) {
      workerStates.set(workerId, "idle");
      emitEmbeddingWorkerState();
    }
    return;
  }

  const stoppedMatch = WORKER_STOPPED_PATTERN.exec(line);
  if (stoppedMatch) {
    const workerId = Number(stoppedMatch[1]);
    stoppedWorkerIds.add(workerId);
    workerStates.delete(workerId);
    emitEmbeddingWorkerState();
  }
}

function getWorkerCounts() {
  let idleWorkers = 0;
  let processingWorkers = 0;
  for (const state of workerStates.values()) {
    if (state === "processing") {
      processingWorkers += 1;
    } else {
      idleWorkers += 1;
    }
  }
  return {
    totalWorkers: idleWorkers + processingWorkers,
    idleWorkers,
    processingWorkers,
  };
}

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

function attachLineLogger(
  stream: NodeJS.ReadableStream | null,
  target: NodeJS.WriteStream,
  onLine?: (line: string) => void
) {
  if (!stream) return;
  const rl = readline.createInterface({ input: stream, crlfDelay: Infinity });
  rl.on("line", (line) => {
    target.write(`${LOG_PREFIX} ${line}\n`);
    onLine?.(line);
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
      // Process already exited.
    }
    return;
  }

  try {
    process.kill(-pid, "SIGTERM");
  } catch {
    // Process group already exited.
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
      execFile(
        "taskkill",
        ["/pid", String(pid), "/T", "/F"],
        { windowsHide: true },
        () => resolve()
      );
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
        // Process group already exited.
      }
      finish();
    }, 5000);
    timer.unref();

    child.once("exit", () => {
      clearTimeout(timer);
      finish();
    });
  });
}

function registerShutdownHooks() {
  if (shutdownHooksRegistered) return;
  shutdownHooksRegistered = true;

  for (const signal of ["SIGINT", "SIGTERM", "SIGBREAK"] as const) {
    process.on(signal, () => {
      const activeChild = workerChild;
      if (!activeChild?.pid || activeChild.exitCode !== null || activeChild.signalCode !== null) {
        return;
      }
      isStopping = true;
      void killProcessTree(activeChild);
    });
  }

  process.once("exit", () => {
    if (workerChild?.pid && workerChild.exitCode === null && workerChild.signalCode === null) {
      killProcessTreeSync(workerChild.pid);
    }
  });
}

export function getEmbeddingWorkerState(): EmbeddingWorkerState {
  const isAlive = Boolean(
    workerChild && workerChild.exitCode === null && workerChild.signalCode === null
  );
  const counts =
    isAlive && !isStopping
      ? getWorkerCounts()
      : { totalWorkers: 0, idleWorkers: 0, processingWorkers: 0 };
  return {
    isRunning: isAlive && !isStopping,
    isStopping,
    pid: isAlive ? (workerChild?.pid ?? null) : null,
    startedAt: isAlive ? startedAt : null,
    lastExitCode,
    lastError,
    maxWorkers: configuredMaxWorkers,
    ...counts,
  };
}

export async function startEmbeddingWorker(
  overrideMaxWorkers?: number
): Promise<StartEmbeddingWorkerResult> {
  if (overrideMaxWorkers !== undefined) {
    await setEmbeddingMaxWorkers(overrideMaxWorkers);
  } else {
    await loadEmbeddingMaxWorkers();
  }

  if (isStopping || stopPromise) {
    return {
      statusCode: 409,
      body: {
        success: false,
        message: "Embedding worker is currently stopping. Please try again in a moment.",
        ...getEmbeddingWorkerState(),
      },
    };
  }

  const current = getEmbeddingWorkerState();
  if (current.isRunning) {
    return {
      statusCode: 200,
      body: {
        success: true,
        message: "Embedding worker is already running",
        ...current,
      },
    };
  }

  if (!fs.existsSync(workerEntryScript)) {
    lastError = `Embedding worker entrypoint not found: ${workerEntryScript}`;
    emitEmbeddingWorkerState();
    return {
      statusCode: 500,
      body: {
        success: false,
        message: lastError,
        ...getEmbeddingWorkerState(),
      },
    };
  }

  registerShutdownHooks();

  const pythonExecutable = resolvePythonExecutable();
  const env: NodeJS.ProcessEnv = {
    ...process.env,
    PYTHONUNBUFFERED: "1",
    PYTHONIOENCODING: "utf-8",
    PYTHONUTF8: "1",
    EMBEDDING_WORKERS: String(configuredMaxWorkers),
    REDIS_EMBEDDING_STREAM: EMBEDDING_STREAM_KEY,
    JOBORA_EMBEDDING_WORKER: "1",
  };

  let child: ChildProcess;
  try {
    child = spawn(pythonExecutable, [workerEntryScript], {
      cwd: aiDir,
      env,
      stdio: ["ignore", "pipe", "pipe"],
      windowsHide: isWindows,
      detached: !isWindows,
    });
  } catch (err) {
    lastError = `Failed to start embedding worker: ${err instanceof Error ? err.message : String(err)}`;
    emitEmbeddingWorkerState();
    return {
      statusCode: 500,
      body: {
        success: false,
        message: lastError,
        ...getEmbeddingWorkerState(),
      },
    };
  }

  workerChild = child;
  startedAt = new Date().toISOString();
  lastExitCode = null;
  lastError = null;
  isStopping = false;
  resetWorkerCounts();
  emitEmbeddingWorkerState();

  let lastDiagnosticLine: string | null = null;
  let onPoolReady: (() => void) | null = null;

  const handleOutputLine = (line: string) => {
    if (workerChild !== child) return;
    updateWorkerCountsFromLine(line);
    if (onPoolReady && getWorkerCounts().totalWorkers > 0) {
      const notify = onPoolReady;
      onPoolReady = null;
      notify();
    }
    const trimmed = line.trim();
    if (trimmed && ERROR_LINE_PATTERN.test(trimmed)) {
      lastDiagnosticLine = trimmed.slice(0, 240);
    }
  };

  attachLineLogger(child.stdout, process.stdout, (line) => {
    if (workerChild !== child) return;
    updateWorkerCountsFromLine(line);
    if (onPoolReady && getWorkerCounts().totalWorkers > 0) {
      const notify = onPoolReady;
      onPoolReady = null;
      notify();
    }
  });
  attachLineLogger(child.stderr, process.stderr, handleOutputLine);

  await new Promise<void>((resolve) => {
    let settled = false;
    let readyTimer: NodeJS.Timeout | null = null;
    const finish = () => {
      if (settled) return;
      settled = true;
      onPoolReady = null;
      if (readyTimer) {
        clearTimeout(readyTimer);
        readyTimer = null;
      }
      resolve();
    };

    const timer = setTimeout(() => {
      if (getWorkerCounts().totalWorkers > 0) {
        finish();
        return;
      }
      onPoolReady = finish;
      readyTimer = setTimeout(finish, STARTUP_READY_TIMEOUT_MS - STARTUP_CHECK_MS);
      readyTimer.unref();
    }, STARTUP_CHECK_MS);
    timer.unref();

    child.once("error", (err) => {
      clearTimeout(timer);
      if (workerChild === child) {
        workerChild = null;
        startedAt = null;
        isStopping = false;
        resetWorkerCounts();
        lastError = `Failed to start embedding worker (${pythonExecutable}): ${err.message}`;
        emitEmbeddingWorkerState();
      }
      console.error(`${LOG_PREFIX} Failed to start: ${err.message}`);
      finish();
    });

    child.once("exit", (code, signal) => {
      clearTimeout(timer);
      if (workerChild === child) {
        const stoppedIntentionally = isStopping;
        workerChild = null;
        startedAt = null;
        isStopping = false;
        resetWorkerCounts();
        lastExitCode = code;

        if (!stoppedIntentionally && code !== 0 && code !== null) {
          lastError = lastDiagnosticLine
            ? `Embedding worker exited with code ${code}: ${lastDiagnosticLine}`
            : `Embedding worker exited unexpectedly with code ${code}`;
        } else if (!stoppedIntentionally && signal) {
          lastError = `Embedding worker terminated by signal ${signal}`;
        } else {
          lastError = null;
        }
        emitEmbeddingWorkerState();
      }
      console.log(
        `${LOG_PREFIX} Process exited (${signal ? `signal ${signal}` : `code ${code ?? 0}`}).`
      );
      finish();
    });
  });

  const nextState = getEmbeddingWorkerState();
  if (!nextState.isRunning) {
    return {
      statusCode: 500,
      body: {
        success: false,
        message: nextState.lastError || "Embedding worker exited immediately after starting",
        ...nextState,
      },
    };
  }

  console.log(
    `${LOG_PREFIX} Started embedding worker (PID: ${nextState.pid}, maxWorkers: ${configuredMaxWorkers}).`
  );
  return {
    statusCode: 200,
    body: {
      success: true,
      message: "Embedding worker started",
      ...nextState,
    },
  };
}

export async function stopEmbeddingWorker(): Promise<StopEmbeddingWorkerResult> {
  if (stopPromise) {
    await stopPromise;
    return {
      success: true,
      message: "Embedding worker stopped",
      ...getEmbeddingWorkerState(),
    };
  }

  const activeChild = workerChild;
  if (!activeChild || activeChild.exitCode !== null || activeChild.signalCode !== null) {
    workerChild = null;
    startedAt = null;
    isStopping = false;
    resetWorkerCounts();
    return {
      success: true,
      message: "Embedding worker is already stopped",
      ...getEmbeddingWorkerState(),
    };
  }

  isStopping = true;
  lastError = null;
  emitEmbeddingWorkerState();

  stopPromise = (async () => {
    const exitWait = new Promise<void>((resolve) => {
      if (activeChild.exitCode !== null || activeChild.signalCode !== null) {
        resolve();
        return;
      }
      const timeout = setTimeout(resolve, 6000);
      timeout.unref();
      activeChild.once("exit", () => {
        clearTimeout(timeout);
        resolve();
      });
    });

    await killProcessTree(activeChild);
    await exitWait;

    if (workerChild === activeChild) {
      workerChild = null;
      startedAt = null;
      resetWorkerCounts();
    }
    isStopping = false;
    stopPromise = null;
    emitEmbeddingWorkerState();
  })();

  await stopPromise;

  return {
    success: true,
    message: "Embedding worker stopped",
    ...getEmbeddingWorkerState(),
  };
}
