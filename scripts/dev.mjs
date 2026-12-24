import { execFile, spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import readline from "node:readline";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, "..");
const isWindows = process.platform === "win32";
const useColor = Boolean(process.stdout.isTTY) && !process.env.NO_COLOR;
const ANSI_ESCAPE_RE = /\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])/g;
const BACKEND_READY_RE = /Server is successfully running on port (\d+)/;
const FRONTEND_READY_RE = /\bLocal:\s+(https?:\/\/[^\s]+)/;

const RESET = "\x1b[0m";
const services = [
  {
    name: "backend",
    cwd: path.join(rootDir, "backend"),
    color: "\x1b[36m", // cyan
  },
  {
    name: "frontend",
    cwd: path.join(rootDir, "frontend"),
    color: "\x1b[35m", // magenta
  },
];

for (const service of services) {
  const nodeModulesPath = path.join(service.cwd, "node_modules");
  if (!fs.existsSync(nodeModulesPath)) {
    console.error(
      `Missing dependencies in "${service.name}". Run "npm --prefix ${service.name} install" first.`
    );
    process.exit(1);
  }
}

function formatPrefix(name, color) {
  const label = `[${name}]`;
  return useColor ? `${color}${label}${RESET}` : label;
}

function attachLineLogger(stream, prefix, target, onLine) {
  if (!stream) return;
  const rl = readline.createInterface({ input: stream, crlfDelay: Infinity });
  rl.on("line", (line) => {
    target.write(`${prefix} ${line}\n`);
    if (onLine) onLine(line.replace(ANSI_ESCAPE_RE, ""));
  });
}

function parseSafeHttpUrl(rawUrl) {
  try {
    const parsed = new URL(rawUrl);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
      return null;
    }
    if (/["'&|<>^%!\r\n]/.test(parsed.href)) {
      return null;
    }
    return parsed.href;
  } catch {
    return null;
  }
}

function delay(ms) {
  return new Promise((resolve) => {
    const timer = setTimeout(resolve, ms);
    timer.unref();
  });
}

async function waitForOk(url, attempts = 10, delayMs = 500) {
  for (let i = 0; i < attempts; i++) {
    if (shuttingDown) return false;
    try {
      const response = await fetch(url, { signal: AbortSignal.timeout(2000) });
      await response.body?.cancel();
      if (response.ok) return true;
    } catch {
      // Server may still be finishing startup.
    }
    if (i < attempts - 1) {
      await delay(delayMs);
    }
  }
  return false;
}

function openBrowser(url) {
  const command = isWindows ? "cmd.exe" : process.platform === "darwin" ? "open" : "xdg-open";
  const args = isWindows ? ["/d", "/c", "start", "", url] : [url];

  const opener = spawn(command, args, {
    detached: true,
    stdio: "ignore",
    ...(isWindows ? { windowsHide: true } : {}),
  });

  opener.on("error", (err) => {
    console.error(`Failed to open browser automatically: ${err.message}. Open ${url} manually.`);
  });

  opener.unref();
}

function killProcessTree(child) {
  return new Promise((resolve) => {
    if (!child?.pid || child.exitCode !== null || child.signalCode !== null) {
      resolve();
      return;
    }

    if (isWindows) {
      execFile(
        "taskkill",
        ["/pid", String(child.pid), "/T", "/F"],
        { windowsHide: true },
        () => resolve()
      );
      return;
    }

    try {
      process.kill(-child.pid, "SIGTERM");
    } catch {
      resolve();
      return;
    }

    const timer = setTimeout(() => {
      try {
        process.kill(-child.pid, "SIGKILL");
      } catch {
        // Process group already exited.
      }
      resolve();
    }, 3000);
    timer.unref();

    child.once("exit", () => {
      clearTimeout(timer);
      resolve();
    });
  });
}

const children = [];
let shuttingDown = false;
let shutdownPromise = null;
let backendPort = null;
let frontendUrl = null;
let browserHandled = false;

async function maybeOpenBrowser() {
  if (shuttingDown || browserHandled || !backendPort || !frontendUrl) return;
  browserHandled = true;

  const targetUrl = frontendUrl;
  const healthUrl = `http://localhost:${backendPort}/health`;
  const [backendOk, frontendOk] = await Promise.all([
    waitForOk(healthUrl),
    waitForOk(targetUrl),
  ]);

  if (shuttingDown) return;

  if (!backendOk || !frontendOk) {
    const failed = [
      !backendOk ? `backend (${healthUrl})` : null,
      !frontendOk ? `frontend (${targetUrl})` : null,
    ].filter(Boolean);
    console.warn(
      `Skipping auto-open: could not verify readiness for ${failed.join(" and ")}. Open ${targetUrl} manually.`
    );
    return;
  }

  console.log(`Both backend and frontend are ready — opening ${targetUrl} in your browser...`);
  openBrowser(targetUrl);
}

function handleServiceLine(serviceName, plainLine) {
  if (serviceName === "backend") {
    const match = BACKEND_READY_RE.exec(plainLine);
    if (match) {
      const port = Number(match[1]);
      if (Number.isInteger(port) && port >= 1 && port <= 65535) {
        backendPort = port;
        void maybeOpenBrowser();
      }
    }
    return;
  }

  if (serviceName === "frontend") {
    const match = FRONTEND_READY_RE.exec(plainLine);
    if (match) {
      const url = parseSafeHttpUrl(match[1]);
      if (url) {
        frontendUrl = url;
        void maybeOpenBrowser();
      }
    }
  }
}

function shutdown(exitCode) {
  if (shutdownPromise) return shutdownPromise;
  shuttingDown = true;

  shutdownPromise = (async () => {
    await Promise.all(children.map((child) => killProcessTree(child)));
    process.exit(exitCode);
  })();

  return shutdownPromise;
}

for (const signal of ["SIGINT", "SIGTERM", "SIGBREAK"]) {
  process.on(signal, () => {
    if (!shuttingDown) {
      console.log("\nStopping backend and frontend...");
    }
    void shutdown(0);
  });
}

console.log("Starting backend and frontend (press Ctrl+C to stop both)...");

for (const service of services) {
  const prefix = formatPrefix(service.name, service.color);
  const env = {
    ...process.env,
    ...(useColor ? { FORCE_COLOR: "1" } : {}),
  };

  const child = isWindows
    ? spawn("cmd.exe", ["/d", "/s", "/c", "npm run dev"], {
        cwd: service.cwd,
        env,
        stdio: ["ignore", "pipe", "pipe"],
        windowsHide: true,
      })
    : spawn("npm", ["run", "dev"], {
        cwd: service.cwd,
        env,
        stdio: ["ignore", "pipe", "pipe"],
        detached: true,
      });

  children.push(child);
  attachLineLogger(child.stdout, prefix, process.stdout, (plainLine) => {
    handleServiceLine(service.name, plainLine);
  });
  attachLineLogger(child.stderr, prefix, process.stderr);

  child.on("error", (err) => {
    if (!shuttingDown) {
      console.error(`${prefix} Failed to start: ${err.message}`);
      void shutdown(1);
    }
  });

  child.on("exit", (code, signal) => {
    if (shuttingDown) return;
    const reason = signal ? `signal ${signal}` : `code ${code ?? 1}`;
    console.error(`${prefix} Exited unexpectedly with ${reason}. Stopping remaining service...`);
    void shutdown(code || 1);
  });
}
