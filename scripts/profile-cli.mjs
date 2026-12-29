#!/usr/bin/env node
/**
 * Cross-platform CLI wrapper for Jobora's centralized profile validation and export.
 * Usage:
 *   node scripts/profile-cli.mjs validate [--strict]
 *   node scripts/profile-cli.mjs export
 */

import { spawnSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, "..");
const aiSrc = path.join(repoRoot, "ai", "src");

const [cmd, ...rest] = process.argv.slice(2);
const pyCmd = process.platform === "win32" ? "python" : "python3";

let code = "";
if (cmd === "validate") {
  const strict = rest.includes("--strict") ? "True" : "False";
  code = `import sys; from profile_store.validator import main; sys.exit(main(['--strict'] if ${strict} else []))`;
} else if (cmd === "export") {
  code = `import sys; from profile_store.exporter import main; sys.exit(main())`;
} else {
  console.error("Usage: node scripts/profile-cli.mjs <validate [--strict] | export>");
  process.exit(2);
}

const env = {
  ...process.env,
  PYTHONPATH: process.env.PYTHONPATH ? `${aiSrc}${path.delimiter}${process.env.PYTHONPATH}` : aiSrc,
};

const result = spawnSync(pyCmd, ["-c", code], { cwd: repoRoot, env, stdio: "inherit" });
process.exit(result.status ?? 1);
