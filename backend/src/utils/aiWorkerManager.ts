import { execFile, execFileSync, spawn, type ChildProcess } from "node:child_process";
import { EventEmitter } from "node:events";
import fs from "node:fs";
import path from "node:path";
import readline from "node:readline";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, "../../..");
const aiDir = path.join(rootDir, "ai");
const workerEntryScript = path.join(aiDir, "src", "main.py");
const isWindows = process.platform === "win32";
const LOG_PREFIX = "[ai-worker]";
const STARTUP_CHECK_MS = 300;
const STARTUP_READY_TIMEOUT_MS = 3000;
const ERROR_LINE_PATTERN = /\b(CRITICAL|ERROR|Traceback|Exception)\b|Error:/;
const WORKER_POOL_STARTED_PATTERN = /Successfully started (\d+) worker\(s\)\./;
const WORKER_PICKED_UP_PATTERN = /\[Worker (\d+)\] Picked up job:/;
const WORKER_FINISHED_PATTERN =
  /\[Worker (\d+)\] (?:Updated job:|Job .+ not found in DB;|Processing failed for job |All LLM providers temporarily exhausted\b)/;
const WORKER_STOPPED_PATTERN =
  /\[Worker (\d+)(?:\s*\(PID:\s*\d+\))?\] Stopping worker\b/;

export interface AiWorkerState {
  isRunning: boolean;
  isStopping: boolean;
  pid: number | null;
  startedAt: string | null;
  lastExitCode: number | null;
  lastError: string | null;
  totalWorkers: number;
  idleWorkers: number;
  processingWorkers: number;
}

export interface StartAiWorkerResult {
  statusCode: number;
  body: AiWorkerState & { success: boolean; message: string };
}

export type StopAiWorkerResult = AiWorkerState & { success: boolean; message: string };

let workerChild: ChildProcess | null = null;
let startedAt: string | null = null;
let lastExitCode: number | null = null;
let lastError: string | null = null;
let isStopping = false;
let stopPromise: Promise<void> | null = null;
let shutdownHooksRegistered = false;
const workerStates = new Map<number, "idle" | "processing">();
const stoppedWorkerIds = new Set<number>();

const aiWorkerEvents = new EventEmitter();
aiWorkerEvents.setMaxListeners(100);
let lastEmittedStateJson: string | null = null;

function emitAiWorkerState() {
  const state = getAiWorkerState();
  const serialized = JSON.stringify(state);
  if (serialized === lastEmittedStateJson) return;
  lastEmittedStateJson = serialized;
  aiWorkerEvents.emit("change", state);
}

export function onAiWorkerStateChange(listener: (state: AiWorkerState) => void): () => void {
  aiWorkerEvents.on("change", listener);
  return () => {
    aiWorkerEvents.off("change", listener);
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
      emitAiWorkerState();
    }
    return;
  }

  const pickedUpMatch = WORKER_PICKED_UP_PATTERN.exec(line);
  if (pickedUpMatch) {
    const workerId = Number(pickedUpMatch[1]);
    stoppedWorkerIds.delete(workerId);
    workerStates.set(workerId, "processing");
    emitAiWorkerState();
    return;
  }

  const finishedMatch = WORKER_FINISHED_PATTERN.exec(line);
  if (finishedMatch) {
    const workerId = Number(finishedMatch[1]);
    if (!stoppedWorkerIds.has(workerId)) {
      workerStates.set(workerId, "idle");
      emitAiWorkerState();
    }
    return;
  }

  const stoppedMatch = WORKER_STOPPED_PATTERN.exec(line);
  if (stoppedMatch) {
    const workerId = Number(stoppedMatch[1]);
    stoppedWorkerIds.add(workerId);
    workerStates.delete(workerId);
    emitAiWorkerState();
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
        process.exit(0);
        return;
      }
      isStopping = true;
      void killProcessTree(activeChild).finally(() => process.exit(0));
    });
  }

  process.once("exit", () => {
    if (workerChild?.pid && workerChild.exitCode === null && workerChild.signalCode === null) {
      killProcessTreeSync(workerChild.pid);
    }
  });
}

export function getAiWorkerState(): AiWorkerState {
  const isAlive = Boolean(
    workerChild && workerChild.exitCode === null && workerChild.signalCode === null
  );
  const counts = isAlive && !isStopping
    ? getWorkerCounts()
    : { totalWorkers: 0, idleWorkers: 0, processingWorkers: 0 };
  return {
    isRunning: isAlive && !isStopping,
    isStopping,
    pid: isAlive ? (workerChild?.pid ?? null) : null,
    startedAt: isAlive ? startedAt : null,
    lastExitCode,
    lastError,
    ...counts,
  };
}

export async function startAiWorker(): Promise<StartAiWorkerResult> {
  if (isStopping || stopPromise) {
    return {
      statusCode: 409,
      body: {
        success: false,
        message: "AI worker is currently stopping. Please try again in a moment.",
        ...getAiWorkerState(),
      },
    };
  }

  const current = getAiWorkerState();
  if (current.isRunning) {
    return {
      statusCode: 200,
      body: {
        success: true,
        message: "AI worker is already running",
        ...current,
      },
    };
  }

  if (!fs.existsSync(workerEntryScript)) {
    lastError = `AI worker entrypoint not found: ${workerEntryScript}`;
    emitAiWorkerState();
    return {
      statusCode: 500,
      body: {
        success: false,
        message: lastError,
        ...getAiWorkerState(),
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
    JOBORA_EMBEDDING_WORKER: "0",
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
    lastError = `Failed to start AI worker: ${err instanceof Error ? err.message : String(err)}`;
    emitAiWorkerState();
    return {
      statusCode: 500,
      body: {
        success: false,
        message: lastError,
        ...getAiWorkerState(),
      },
    };
  }

  workerChild = child;
  startedAt = new Date().toISOString();
  lastExitCode = null;
  lastError = null;
  isStopping = false;
  resetWorkerCounts();
  emitAiWorkerState();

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
        lastError = `Failed to start AI worker (${pythonExecutable}): ${err.message}`;
        emitAiWorkerState();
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
            ? `AI worker exited with code ${code}: ${lastDiagnosticLine}`
            : `AI worker exited unexpectedly with code ${code}`;
        } else if (!stoppedIntentionally && signal) {
          lastError = `AI worker terminated by signal ${signal}`;
        } else {
          lastError = null;
        }
        emitAiWorkerState();
      }
      console.log(
        `${LOG_PREFIX} Process exited (${signal ? `signal ${signal}` : `code ${code ?? 0}`}).`
      );
      finish();
    });
  });

  const nextState = getAiWorkerState();
  if (!nextState.isRunning) {
    return {
      statusCode: 500,
      body: {
        success: false,
        message: nextState.lastError || "AI worker exited immediately after starting",
        ...nextState,
      },
    };
  }

  console.log(`${LOG_PREFIX} Started AI worker (PID: ${nextState.pid}).`);
  return {
    statusCode: 200,
    body: {
      success: true,
      message: "AI worker started",
      ...nextState,
    },
  };
}

export async function stopAiWorker(): Promise<StopAiWorkerResult> {
  if (stopPromise) {
    await stopPromise;
    return {
      success: true,
      message: "AI worker stopped",
      ...getAiWorkerState(),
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
      message: "AI worker is already stopped",
      ...getAiWorkerState(),
    };
  }

  isStopping = true;
  lastError = null;
  emitAiWorkerState();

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
    emitAiWorkerState();
  })();

  await stopPromise;

  return {
    success: true,
    message: "AI worker stopped",
    ...getAiWorkerState(),
  };
}
