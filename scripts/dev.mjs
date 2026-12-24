import { execFile, spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import readline from "node:readline";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, "..");
const isWindows = process.platform === "win32";
const useColor = Boolean(process.stdout.isTTY) && !process.env.NO_COLOR;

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

function attachLineLogger(stream, prefix, target) {
  if (!stream) return;
  const rl = readline.createInterface({ input: stream, crlfDelay: Infinity });
  rl.on("line", (line) => {
    target.write(`${prefix} ${line}\n`);
  });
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
  attachLineLogger(child.stdout, prefix, process.stdout);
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
