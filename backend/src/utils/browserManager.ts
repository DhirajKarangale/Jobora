import { WAIT_TIME } from "./constants.ts";
import puppeteer, { type Browser } from "puppeteer-core";
import { execFile, spawn, type ChildProcess } from "node:child_process";
import { setTimeout as delay } from "node:timers/promises";

const EDGE_PATH = "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe";
const isWindows = process.platform === "win32";

let activeEdgeProcess: ChildProcess | null = null;

function killEdgeProcessTree(pid: number): Promise<void> {
  return new Promise((resolve) => {
    if (isWindows) {
      execFile(
        "taskkill",
        ["/pid", String(pid), "/T", "/F"],
        { windowsHide: true },
        () => resolve()
      );
      return;
    }

    try {
      process.kill(pid, "SIGTERM");
    } catch {
      // Process already exited.
    }
    resolve();
  });
}

export async function edge() {
  const child = spawn(
    EDGE_PATH,
    [
      "--remote-debugging-port=9222",
      "--user-data-dir=C:\\temp\\edge-debug-profile",
      "--start-maximized",
      "--disable-backgrounding-occluded-windows",
      "--disable-renderer-backgrounding",
      "--disable-background-timer-throttling",
      "--disable-hang-monitor",
      "--disable-ipc-flooding-protection",
    ],
    {
      detached: true,
      stdio: "ignore",
    }
  );
  activeEdgeProcess = child;
  child.once("exit", () => {
    if (activeEdgeProcess === child) {
      activeEdgeProcess = null;
    }
  });
  child.unref();

  await delay(WAIT_TIME);

  const browser = await puppeteer.connect({
    browserURL: "http://127.0.0.1:9222",
    protocolTimeout: 1200000,
    defaultViewport: null,
  });

  return browser;
}

export async function closeBrowser(browser?: Browser | null): Promise<void> {
  if (browser && browser.connected) {
    try {
      await browser.close();
    } catch {
      // ignore already-closed browser errors
    }
  }

  const edgeProc = activeEdgeProcess;
  activeEdgeProcess = null;
  if (edgeProc?.pid && edgeProc.exitCode === null && edgeProc.signalCode === null) {
    await killEdgeProcessTree(edgeProc.pid);
  }
}