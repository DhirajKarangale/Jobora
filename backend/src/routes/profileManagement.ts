import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import type { Request, Response } from "express";
import { pool } from "../cloud/db/pool.ts";
import { removeResumeEmbeddingByPath } from "../cloud/db/resumeCreation.ts";
import {
  getMasterResumeTemplatePath,
  getProfileHealth,
  getProfileRoot,
  loadProfileBundle,
} from "../profile/loader.ts";
import {
  saveResumeToDownloads,
  verifyReadableResumeFile,
} from "../utils/resumeDownload.ts";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, "../../..");
const AI_DIR = path.resolve(REPO_ROOT, "ai");
const AI_SRC = path.resolve(AI_DIR, "src");
const RESUMES_DIR = path.resolve(AI_DIR, "resumes");

export type ProfileFileGroup = "core" | "rules" | "templates" | "examples" | "schemas" | "generated" | "manifest" | "docs";
export type ProfileFileKind = "json" | "markdown" | "latex";

interface FileMetaEntry {
  key: string;
  label: string;
  path: string;
  group: ProfileFileGroup;
  kind: ProfileFileKind;
  exists: boolean;
  writable: boolean;
  sizeBytes: number;
  updatedAt: string | null;
  schemaPath: string | null;
  examplePath: string | null;
  lastVerified: string | null;
  status: string | null;
  isMasterTemplate?: boolean;
  trackIds?: string[];
  description?: string;
}

const FILE_DESCRIPTIONS: Record<string, string> = {
  identity: "Public contact details, phone, canonical links, location, download filename, and summaries.",
  private: "Sensitive PII, legal name, DOB, address, current CTC, availability, EEO, declarations, portal accounts, and sharing policy.",
  experience: "Employment history, nested systems, bullets, skill references, metrics, and evidence blocks.",
  projects: "Project portfolio, URLs, highlights, tech stacks, skill IDs, metrics, and proof pitches.",
  skills: "Skill categories, owned & non-owned skills, aliases, synonyms, clusters, domain terms, tech families, and JD catalog.",
  education: "Degree entries, institutions, universities, dates, grades, and form option aliases.",
  achievements: "Canonical metrics registry, superseded metrics, signature highlights, certifications, awards, OSS, and hackathons.",
  preferences: "Employment types, work modes, locations, compensation notes, willingness, self-ratings, portal defaults, likes & dislikes.",
  job_rules: "Experience policy, seniority/domain/stack filters, employment type catalog, blacklist, triage, classifier rules, portal search, and location catalog.",
  tracks: "Resume tracks, priorities, template paths, headlines, per-track policies, signals, and preferences.",
  auto_apply_rules: "Auto-apply question regex rules, verification policies, value pointers, options, and unmatched policy.",
  communication_rules: "Email & Q&A rules, banned phrases, dynamic signatures, sharing policies, and plain-English replacements.",
  resume_layout_rules: "Template style, section orders, numeric bounds, safety rules, tightening levels, condensation order, and default lengths.",
  resume_creation_rules_md: "Human-readable LuaLaTeX formatting, structure, and prose guidelines.",
  workflow_policies: "Resume creation toggles, reuse thresholds, portal automation settings, and staleness thresholds.",
  manifest: "Central profile file & schema registry.",
  profile_summary_md: "Generated markdown export summarizing profile/core/*.json.",
  readme_md: "Centralized profile layout guide and quick commands documentation.",
};

function normalizeRelPath(raw: string): string {
  return raw.replace(/\\/g, "/").replace(/^\/+/, "").trim();
}

function resolveInsideDir(baseDir: string, relPath: string): string | null {
  const clean = normalizeRelPath(relPath);
  if (!clean || clean.includes("\0")) return null;
  const resolved = path.resolve(baseDir, clean);
  const relative = path.relative(baseDir, resolved);
  if (relative.startsWith("..") || path.isAbsolute(relative)) {
    return null;
  }
  return resolved;
}

function inferKind(relPath: string): ProfileFileKind {
  const lower = relPath.toLowerCase();
  if (lower.endsWith(".tex")) return "latex";
  if (lower.endsWith(".md")) return "markdown";
  return "json";
}

function prettifyKey(key: string): string {
  return key
    .replace(/_md$/i, "")
    .replace(/\.example$/i, " (Example)")
    .replace(/[_-]+/g, " ")
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

function getFileStats(absPath: string): { exists: boolean; sizeBytes: number; updatedAt: string | null } {
  try {
    const st = fs.statSync(absPath);
    if (!st.isFile()) return { exists: false, sizeBytes: 0, updatedAt: null };
    return {
      exists: true,
      sizeBytes: st.size,
      updatedAt: st.mtime.toISOString(),
    };
  } catch {
    return { exists: false, sizeBytes: 0, updatedAt: null };
  }
}

function extractJsonMeta(absPath: string): { lastVerified: string | null; status: string | null } {
  try {
    const parsed = JSON.parse(fs.readFileSync(absPath, "utf-8")) as {
      meta?: { last_verified?: string; status?: string };
    };
    return {
      lastVerified: typeof parsed?.meta?.last_verified === "string" ? parsed.meta.last_verified : null,
      status: typeof parsed?.meta?.status === "string" ? parsed.meta.status : null,
    };
  } catch {
    return { lastVerified: null, status: null };
  }
}

function findExampleFor(root: string, relPath: string): string | null {
  const ext = path.extname(relPath);
  if (!ext) return null;
  const base = relPath.slice(0, -ext.length);
  if (base.endsWith(".example")) return null;
  const candidate = `${base}.example${ext}`;
  return fs.existsSync(path.join(root, candidate)) ? candidate : null;
}

function isAllowedProfilePath(relPath: string): { allowed: boolean; writable: boolean; group: ProfileFileGroup } {
  const clean = normalizeRelPath(relPath);
  if (clean === "manifest.json") {
    return { allowed: true, writable: true, group: "manifest" };
  }
  if (clean === "README.md") {
    return { allowed: true, writable: true, group: "docs" };
  }
  if (/^core\/[a-zA-Z0-9._-]+\.json$/.test(clean)) {
    const isExample = clean.endsWith(".example.json");
    return { allowed: true, writable: true, group: isExample ? "examples" : "core" };
  }
  if (/^rules\/[a-zA-Z0-9._-]+\.(json|md)$/.test(clean)) {
    const isExample = clean.endsWith(".example.json");
    return { allowed: true, writable: true, group: isExample ? "examples" : "rules" };
  }
  if (/^templates\/resume\/[a-zA-Z0-9._-]+\.tex$/.test(clean)) {
    const isExample = clean.endsWith(".example.tex");
    return { allowed: true, writable: true, group: isExample ? "examples" : "templates" };
  }
  if (/^schemas\/[a-zA-Z0-9._-]+\.json$/.test(clean)) {
    return { allowed: true, writable: false, group: "schemas" };
  }
  if (clean === "generated/profile_summary.md") {
    return { allowed: true, writable: false, group: "generated" };
  }
  return { allowed: false, writable: false, group: "core" };
}

function findSchemaPathForFile(root: string, relPath: string): string | null {
  const base = path.basename(relPath);
  if (relPath.startsWith("core/") || relPath.startsWith("rules/")) {
    if (!base.endsWith(".json")) return null;
    const key = base.replace(/\.example\.json$/i, "").replace(/\.json$/i, "");
    const rel = `schemas/${key}.schema.json`;
    return fs.existsSync(path.join(root, rel)) ? rel : null;
  }
  return null;
}

function validateJsonAgainstSchema(data: unknown, schema: Record<string, unknown>, label: string): string[] {
  const errors: string[] = [];
  if (schema.type === "object") {
    if (typeof data !== "object" || data === null || Array.isArray(data)) {
      errors.push(`${label}: root value must be a JSON object.`);
      return errors;
    }
    const obj = data as Record<string, unknown>;
    if (Array.isArray(schema.required)) {
      for (const reqKey of schema.required) {
        if (typeof reqKey === "string" && !(reqKey in obj)) {
          errors.push(`${label}: missing required top-level key '${reqKey}'.`);
        }
      }
    }
    if (schema.additionalProperties === false && schema.properties && typeof schema.properties === "object") {
      const allowedKeys = new Set(Object.keys(schema.properties as Record<string, unknown>));
      for (const k of Object.keys(obj)) {
        if (!allowedKeys.has(k)) {
          errors.push(`${label}: unexpected top-level key '${k}'.`);
        }
      }
    }
  }
  return errors;
}

function atomicWriteFile(absPath: string, content: string): void {
  const dir = path.dirname(absPath);
  fs.mkdirSync(dir, { recursive: true });
  const tmpPath = path.join(dir, `.${path.basename(absPath)}.${process.pid}.${Date.now()}.tmp`);
  fs.writeFileSync(tmpPath, content, "utf-8");
  fs.renameSync(tmpPath, absPath);
}

function countResumesOnDisk(): { pipeline: number; external: number } {
  const countIn = (dir: string) => {
    try {
      return fs.readdirSync(dir).filter((f) => f.toLowerCase().endsWith(".pdf")).length;
    } catch {
      return 0;
    }
  };
  return {
    pipeline: countIn(RESUMES_DIR),
    external: countIn(path.join(RESUMES_DIR, "external")),
  };
}

function buildFilesCatalog(root: string): {
  core: FileMetaEntry[];
  rules: FileMetaEntry[];
  templates: FileMetaEntry[];
  examples: FileMetaEntry[];
  schemas: FileMetaEntry[];
  generated: FileMetaEntry[];
  docs: FileMetaEntry[];
  manifest: FileMetaEntry;
  summaryCounts: Record<string, number>;
} {
  let manifestJson: {
    schema_version?: string;
    profile_id?: string;
    files?: {
      core?: Record<string, string>;
      rules?: Record<string, string>;
      templates?: { master_template?: string; resume?: Record<string, string> };
      generated?: Record<string, string>;
    };
    schemas?: Record<string, string>;
  } = {};
  const manifestAbs = path.join(root, "manifest.json");
  if (fs.existsSync(manifestAbs)) {
    try {
      manifestJson = JSON.parse(fs.readFileSync(manifestAbs, "utf-8"));
    } catch {
      manifestJson = {};
    }
  }

  let masterRel = normalizeRelPath(manifestJson.files?.templates?.master_template || "templates/resume/master_template.tex");
  const trackByTemplate = new Map<string, string[]>();
  try {
    const bundle = loadProfileBundle();
    masterRel = normalizeRelPath(path.relative(root, getMasterResumeTemplatePath(bundle)));
    for (const [tid, spec] of Object.entries(bundle.tracks.tracks ?? {})) {
      const tplRel = normalizeRelPath(spec.resume_template || "");
      if (!tplRel) continue;
      const list = trackByTemplate.get(tplRel) ?? [];
      list.push(tid);
      trackByTemplate.set(tplRel, list);
    }
  } catch {
    // Keep catalog listing resilient even if a file currently has a validation error.
  }

  const seenPaths = new Set<string>();
  const makeEntry = (key: string, relRaw: string, group: ProfileFileGroup, writable: boolean): FileMetaEntry => {
    const rel = normalizeRelPath(relRaw);
    seenPaths.add(rel);
    const abs = path.join(root, rel);
    const stats = getFileStats(abs);
    const kind = inferKind(rel);
    const meta = kind === "json" && stats.exists && group !== "schemas" && group !== "manifest"
      ? extractJsonMeta(abs)
      : { lastVerified: null, status: null };
    return {
      key,
      label: prettifyKey(key),
      path: rel,
      group,
      kind,
      exists: stats.exists,
      writable,
      sizeBytes: stats.sizeBytes,
      updatedAt: stats.updatedAt,
      schemaPath: findSchemaPathForFile(root, rel),
      examplePath: findExampleFor(root, rel),
      lastVerified: meta.lastVerified,
      status: meta.status,
      isMasterTemplate: rel === masterRel,
      trackIds: trackByTemplate.get(rel) ?? [],
      description: FILE_DESCRIPTIONS[key],
    };
  };

  const core: FileMetaEntry[] = [];
  for (const [k, rel] of Object.entries(manifestJson.files?.core ?? {})) {
    core.push(makeEntry(k, rel, "core", true));
  }

  const rules: FileMetaEntry[] = [];
  for (const [k, rel] of Object.entries(manifestJson.files?.rules ?? {})) {
    rules.push(makeEntry(k, rel, "rules", true));
  }

  const templates: FileMetaEntry[] = [];
  const examples: FileMetaEntry[] = [];
  const schemas: FileMetaEntry[] = [];
  const generated: FileMetaEntry[] = [];
  const docs: FileMetaEntry[] = [];

  // Templates: master first, then all track templates, then any extra .tex files
  const tplDir = path.join(root, "templates", "resume");
  const diskTex = fs.existsSync(tplDir)
    ? fs.readdirSync(tplDir).filter((f) => f.toLowerCase().endsWith(".tex")).sort()
    : [];

  const activeTexSet = new Set<string>();
  const addTemplate = (relRaw: string) => {
    const rel = normalizeRelPath(relRaw);
    if (activeTexSet.has(rel) || rel.endsWith(".example.tex")) return;
    activeTexSet.add(rel);
    const baseKey = path.basename(rel, ".tex");
    templates.push(makeEntry(baseKey, rel, "templates", true));
  };
  addTemplate(masterRel);
  for (const rel of trackByTemplate.keys()) addTemplate(rel);
  for (const f of diskTex) {
    const rel = `templates/resume/${f}`;
    if (f.endsWith(".example.tex")) {
      examples.push(makeEntry(path.basename(f, ".tex"), rel, "examples", true));
    } else {
      addTemplate(rel);
    }
  }

  // Example JSON files from core/ and rules/
  for (const sub of ["core", "rules"]) {
    const dir = path.join(root, sub);
    if (!fs.existsSync(dir)) continue;
    for (const f of fs.readdirSync(dir).sort()) {
      if (f.endsWith(".example.json")) {
        const rel = `${sub}/${f}`;
        examples.push(makeEntry(path.basename(f, ".json"), rel, "examples", true));
      } else if (!seenPaths.has(`${sub}/${f}`) && (f.endsWith(".json") || f.endsWith(".md"))) {
        const rel = `${sub}/${f}`;
        const key = path.basename(f, path.extname(f));
        if (sub === "core") core.push(makeEntry(key, rel, "core", true));
        else rules.push(makeEntry(key, rel, "rules", true));
      }
    }
  }

  // Schemas
  const schemasDir = path.join(root, "schemas");
  if (fs.existsSync(schemasDir)) {
    for (const f of fs.readdirSync(schemasDir).filter((x) => x.endsWith(".json")).sort()) {
      schemas.push(makeEntry(f.replace(/\.schema\.json$/i, ""), `schemas/${f}`, "schemas", false));
    }
  }

  // Generated
  for (const [k, rel] of Object.entries(manifestJson.files?.generated ?? {})) {
    generated.push(makeEntry(k, rel, "generated", false));
  }

  // Docs
  if (fs.existsSync(path.join(root, "README.md"))) {
    docs.push(makeEntry("readme_md", "README.md", "docs", true));
  }

  const manifestEntry = makeEntry("manifest", "manifest.json", "manifest", true);

  // Summary counts
  const resumeCounts = countResumesOnDisk();
  const summaryCounts: Record<string, number> = {
    core_files: core.length,
    rule_files: rules.length,
    templates: templates.length,
    examples: examples.length,
    schemas: schemas.length,
    resumes_total: resumeCounts.pipeline + resumeCounts.external,
    resumes_pipeline: resumeCounts.pipeline,
    resumes_external: resumeCounts.external,
  };
  try {
    const b = loadProfileBundle();
    summaryCounts.roles = b.experience.roles.length;
    summaryCounts.projects = b.projects.projects.length;
    summaryCounts.owned_skills = b.skills.owned_skills.length;
    summaryCounts.non_owned_skills = b.skills.known_non_owned_skills.length;
    summaryCounts.education_entries = b.education.entries.length;
    summaryCounts.metrics = Object.keys(b.achievements.metrics ?? {}).length;
    summaryCounts.achievements = b.achievements.items.length;
    summaryCounts.tracks = Object.keys(b.tracks.tracks ?? {}).length;
    summaryCounts.auto_apply_rules = b.auto_apply_rules.rules.length;
    summaryCounts.blacklisted_companies = b.job_rules.blacklisted_companies.length;
  } catch {
    // Counts optional if profile fails to load.
  }

  return { core, rules, templates, examples, schemas, generated, docs, manifest: manifestEntry, summaryCounts };
}

function runPythonProfileCli(code: string): { ok: boolean; stdout: string; stderr: string; exitCode: number } {
  const pyCmd = process.platform === "win32" ? "python" : "python3";
  const env = {
    ...process.env,
    PYTHONPATH: process.env.PYTHONPATH ? `${AI_SRC}${path.delimiter}${process.env.PYTHONPATH}` : AI_SRC,
  };
  const result = spawnSync(pyCmd, ["-c", code], {
    cwd: REPO_ROOT,
    env,
    encoding: "utf-8",
    timeout: 30_000,
  });
  return {
    ok: result.status === 0 && !result.error,
    stdout: result.stdout ?? "",
    stderr: result.error ? String(result.error) : (result.stderr ?? ""),
    exitCode: result.status ?? 1,
  };
}

export function getProfileOverviewHandler(_req: Request, res: Response): void {
  try {
    const root = getProfileRoot();
    const health = getProfileHealth();
    const catalog = buildFilesCatalog(root);
    res.status(200).json({
      profileRoot: root,
      profileHash: health.profile_hash,
      health,
      ...catalog,
    });
  } catch (err) {
    console.error("[profile-manage] Failed to load overview:", err);
    res.status(500).json({ error: err instanceof Error ? err.message : "Failed to load profile overview." });
  }
}

export function getProfileFileHandler(req: Request, res: Response): void {
  try {
    const relRaw = typeof req.query.path === "string" ? req.query.path : "";
    const rel = normalizeRelPath(relRaw);
    const access = isAllowedProfilePath(rel);
    if (!access.allowed) {
      res.status(400).json({ error: `Disallowed profile path: '${rel}'.` });
      return;
    }

    const root = getProfileRoot();
    const abs = resolveInsideDir(root, rel);
    if (!abs) {
      res.status(400).json({ error: "Invalid profile file path." });
      return;
    }
    if (!fs.existsSync(abs)) {
      res.status(404).json({ error: `File not found: '${rel}'.` });
      return;
    }

    const content = fs.readFileSync(abs, "utf-8");
    const stats = getFileStats(abs);
    const kind = inferKind(rel);
    let data: unknown = null;
    if (kind === "json") {
      try {
        data = JSON.parse(content);
      } catch {
        data = null;
      }
    }

    const schemaPath = findSchemaPathForFile(root, rel);
    let schema: Record<string, unknown> | null = null;
    if (schemaPath) {
      try {
        schema = JSON.parse(fs.readFileSync(path.join(root, schemaPath), "utf-8")) as Record<string, unknown>;
      } catch {
        schema = null;
      }
    }

    res.status(200).json({
      path: rel,
      kind,
      group: access.group,
      writable: access.writable,
      content,
      data,
      schemaPath,
      schema,
      examplePath: findExampleFor(root, rel),
      sizeBytes: stats.sizeBytes,
      updatedAt: stats.updatedAt,
    });
  } catch (err) {
    console.error("[profile-manage] Failed to read file:", err);
    res.status(500).json({ error: err instanceof Error ? err.message : "Failed to read profile file." });
  }
}

export function saveProfileFileHandler(req: Request, res: Response): void {
  try {
    const relRaw = typeof req.body?.path === "string" ? req.body.path : "";
    const rel = normalizeRelPath(relRaw);
    const access = isAllowedProfilePath(rel);
    if (!access.allowed || !access.writable) {
      res.status(400).json({ error: `File '${rel}' is not writable.` });
      return;
    }

    const root = getProfileRoot();
    const abs = resolveInsideDir(root, rel);
    if (!abs) {
      res.status(400).json({ error: "Invalid profile file path." });
      return;
    }

    const kind = inferKind(rel);
    let finalContent = "";
    let parsedData: unknown = null;

    if (kind === "json") {
      if ("data" in (req.body ?? {}) && req.body.data !== undefined) {
        parsedData = req.body.data;
        finalContent = `${JSON.stringify(parsedData, null, 2)}\n`;
      } else if (typeof req.body?.content === "string") {
        try {
          parsedData = JSON.parse(req.body.content);
        } catch (parseErr) {
          res.status(400).json({
            error: `Invalid JSON syntax: ${parseErr instanceof Error ? parseErr.message : String(parseErr)}`,
          });
          return;
        }
        finalContent = `${JSON.stringify(parsedData, null, 2)}\n`;
      } else {
        res.status(400).json({ error: "Missing 'data' or 'content' field in request body." });
        return;
      }

      if (rel === "core/private.json" && parsedData && typeof parsedData === "object" && !Array.isArray(parsedData)) {
        const priv = parsedData as {
          availability?: {
            is_immediate_joiner?: boolean | null;
            notice_period_days?: number | null;
          };
        };
        if (priv.availability) {
          const prevPrivPath = path.join(root, "core", "private.json");
          let prevAvail: { is_immediate_joiner?: boolean | null; notice_period_days?: number | null } = {};
          try {
            if (fs.existsSync(prevPrivPath)) {
              const prevJson = JSON.parse(fs.readFileSync(prevPrivPath, "utf-8")) as { availability?: typeof prevAvail };
              prevAvail = prevJson.availability ?? {};
            }
          } catch {
            prevAvail = {};
          }
          const nextDays = priv.availability.notice_period_days;
          const nextImm = priv.availability.is_immediate_joiner;
          const daysChanged = nextDays !== prevAvail.notice_period_days;
          const immChanged = nextImm !== prevAvail.is_immediate_joiner;

          if (daysChanged && nextDays === 0) {
            priv.availability.is_immediate_joiner = true;
          } else if (daysChanged && typeof nextDays === "number" && nextDays > 0) {
            priv.availability.is_immediate_joiner = false;
          } else if (immChanged && nextImm === true) {
            priv.availability.notice_period_days = 0;
          } else if (nextImm === true && nextDays !== 0) {
            priv.availability.notice_period_days = 0;
          }
          finalContent = `${JSON.stringify(parsedData, null, 2)}\n`;
        }
      }

      const schemaPath = findSchemaPathForFile(root, rel);
      if (schemaPath) {
        try {
          const schema = JSON.parse(fs.readFileSync(path.join(root, schemaPath), "utf-8")) as Record<string, unknown>;
          const schemaErrors = validateJsonAgainstSchema(parsedData, schema, rel);
          if (schemaErrors.length > 0) {
            res.status(400).json({ error: schemaErrors.join(" | "), validationErrors: schemaErrors });
            return;
          }
        } catch {
          // If schema unreadable, allow syntax-valid JSON and report via health.
        }
      }
    } else {
      if (typeof req.body?.content !== "string") {
        res.status(400).json({ error: "Missing string 'content' field in request body." });
        return;
      }
      finalContent = req.body.content;
    }

    atomicWriteFile(abs, finalContent);

    let bundleHash: string | null = null;
    try {
      const reloaded = loadProfileBundle(true);
      bundleHash = reloaded.profileHash;
    } catch {
      // Surface failure via getProfileHealth below.
    }
    const health = getProfileHealth();
    const stats = getFileStats(abs);

    res.status(200).json({
      ok: true,
      path: rel,
      kind,
      content: finalContent,
      data: parsedData,
      sizeBytes: stats.sizeBytes,
      updatedAt: stats.updatedAt,
      profileHash: bundleHash ?? health.profile_hash,
      health,
    });
  } catch (err) {
    console.error("[profile-manage] Failed to save file:", err);
    res.status(500).json({ error: err instanceof Error ? err.message : "Failed to save profile file." });
  }
}

export function createResumeTemplateHandler(req: Request, res: Response): void {
  try {
    const rawName = typeof req.body?.name === "string" ? req.body.name.trim() : "";
    const content = typeof req.body?.content === "string" ? req.body.content : null;
    const slug = rawName
      .toLowerCase()
      .replace(/\.tex$/i, "")
      .replace(/[^a-z0-9_-]+/g, "_")
      .replace(/^_+|_+$/g, "");
    if (!slug) {
      res.status(400).json({ error: "Please provide a valid template name (letters, numbers, _ or -)." });
      return;
    }
    const rel = `templates/resume/${slug}.tex`;
    const root = getProfileRoot();
    const abs = resolveInsideDir(root, rel);
    if (!abs) {
      res.status(400).json({ error: "Invalid template path." });
      return;
    }
    if (fs.existsSync(abs)) {
      res.status(409).json({ error: `Template '${slug}.tex' already exists.` });
      return;
    }

    let initialContent = content;
    if (initialContent === null) {
      const masterAbs = getMasterResumeTemplatePath();
      initialContent = fs.existsSync(masterAbs) ? fs.readFileSync(masterAbs, "utf-8") : "";
    }
    atomicWriteFile(abs, initialContent);
    const reloaded = loadProfileBundle(true);
    res.status(201).json({
      ok: true,
      path: rel,
      fileName: `${slug}.tex`,
      profileHash: reloaded.profileHash,
      health: getProfileHealth(reloaded),
    });
  } catch (err) {
    console.error("[profile-manage] Failed to create template:", err);
    res.status(500).json({ error: err instanceof Error ? err.message : "Failed to create template." });
  }
}

export function deleteResumeTemplateHandler(req: Request, res: Response): void {
  try {
    const fileName = path.basename(String(req.params.filename || "").trim());
    if (!fileName.endsWith(".tex") || fileName.endsWith(".example.tex")) {
      res.status(400).json({ error: "Only custom active .tex templates can be deleted." });
      return;
    }
    const rel = `templates/resume/${fileName}`;
    const root = getProfileRoot();
    const abs = resolveInsideDir(root, rel);
    if (!abs || !fs.existsSync(abs)) {
      res.status(404).json({ error: `Template '${fileName}' not found.` });
      return;
    }

    const bundle = loadProfileBundle();
    const masterRel = normalizeRelPath(path.relative(root, getMasterResumeTemplatePath(bundle)));
    if (rel === masterRel) {
      res.status(409).json({ error: "Cannot delete the master resume template." });
      return;
    }
    const referencingTracks = Object.values(bundle.tracks.tracks)
      .filter((t) => normalizeRelPath(t.resume_template) === rel)
      .map((t) => t.id);
    if (referencingTracks.length > 0) {
      res.status(409).json({
        error: `Template is referenced by track(s): ${referencingTracks.join(", ")}. Reassign or remove those tracks first.`,
      });
      return;
    }

    fs.unlinkSync(abs);
    const reloaded = loadProfileBundle(true);
    res.status(200).json({
      ok: true,
      deletedPath: rel,
      profileHash: reloaded.profileHash,
      health: getProfileHealth(reloaded),
    });
  } catch (err) {
    console.error("[profile-manage] Failed to delete template:", err);
    res.status(500).json({ error: err instanceof Error ? err.message : "Failed to delete template." });
  }
}

export function validateProfileHandler(_req: Request, res: Response): void {
  try {
    const nodeHealth = getProfileHealth(loadProfileBundle(true));
    const pyCode = [
      "import json",
      "from profile_store.validator import validate_profile",
      "res = validate_profile()",
      "print(json.dumps(res))",
    ].join("; ");
    const pyResult = runPythonProfileCli(pyCode);
    if (pyResult.stdout.trim()) {
      try {
        const lastLine = pyResult.stdout.trim().split(/\r?\n/).pop() || "";
        const parsed = JSON.parse(lastLine) as {
          ok: boolean;
          errors?: string[];
          warnings?: string[];
          profile_hash?: string | null;
        };
        res.status(200).json({
          engine: "python",
          ok: Boolean(parsed.ok),
          errors: parsed.errors ?? [],
          warnings: parsed.warnings ?? [],
          missing_private_fields: nodeHealth.missing_private_fields,
          profile_hash: parsed.profile_hash ?? nodeHealth.profile_hash,
        });
        return;
      } catch {
        // Fall through to nodeHealth fallback.
      }
    }
    res.status(200).json({
      engine: "node",
      ...nodeHealth,
      note: pyResult.stderr ? `Python validator unavailable: ${pyResult.stderr.slice(0, 300)}` : undefined,
    });
  } catch (err) {
    console.error("[profile-manage] Validation failed:", err);
    res.status(500).json({ error: err instanceof Error ? err.message : "Validation failed." });
  }
}

export function exportProfileSummaryHandler(_req: Request, res: Response): void {
  try {
    const pyCode = [
      "import sys",
      "from profile_store.exporter import main",
      "sys.exit(main())",
    ].join("; ");
    const pyResult = runPythonProfileCli(pyCode);
    if (!pyResult.ok) {
      res.status(500).json({
        error: pyResult.stderr || pyResult.stdout || "Failed to export profile summary.",
      });
      return;
    }
    const root = getProfileRoot();
    const summaryAbs = path.join(root, "generated", "profile_summary.md");
    const content = fs.existsSync(summaryAbs) ? fs.readFileSync(summaryAbs, "utf-8") : "";
    const stats = getFileStats(summaryAbs);

    const downloadsDir = path.join(os.homedir(), "Downloads");
    fs.mkdirSync(downloadsDir, { recursive: true });
    const downloadFileName = "profile_summary.md";
    const savedPath = path.join(downloadsDir, downloadFileName);
    if (content) {
      atomicWriteFile(savedPath, content);
    }

    res.status(200).json({
      ok: true,
      path: "generated/profile_summary.md",
      content,
      sizeBytes: stats.sizeBytes,
      updatedAt: stats.updatedAt,
      downloadFileName: content ? downloadFileName : undefined,
      savedPath: content ? savedPath : undefined,
    });
  } catch (err) {
    console.error("[profile-manage] Export summary failed:", err);
    res.status(500).json({ error: err instanceof Error ? err.message : "Failed to export profile summary." });
  }
}

interface DiskResumeItem {
  id: string;
  fileName: string;
  relativePath: string;
  category: "pipeline" | "external";
  sizeBytes: number;
  createdAt: string;
  updatedAt: string;
  isReferenced: boolean;
  linkedJob: {
    id: string;
    company: string | null;
    role: string | null;
    source: string | null;
    fitResume: string | null;
    status: string | null;
    selectionProbability: number | null;
    addedDate: string | null;
    appliedDate: string | null;
    portalLink: string | null;
    applyLink: string | null;
  } | null;
  linkedWorkflow: {
    id: string;
    title: string;
    company: string | null;
    role: string | null;
    selectedProfile: string | null;
    matchTier: string | null;
    finalMatchScore: number | null;
    finalSelectionProbability: number | null;
    shortlistingChances: string | null;
    jobStatus: string | null;
    jobRecordId: string | null;
    status: string;
    pageCount: number;
    createdAt: string | null;
  } | null;
}

function normalizeResumeKey(rawPath: string | null | undefined): string {
  if (!rawPath) return "";
  const resolved = path.isAbsolute(rawPath) ? path.resolve(rawPath) : path.resolve(REPO_ROOT, rawPath);
  return resolved.replace(/\\/g, "/").toLowerCase();
}

export async function collectCreatedResumesList(): Promise<DiskResumeItem[]> {
  const items: DiskResumeItem[] = [];
  const scanDir = (dir: string, category: "pipeline" | "external") => {
    if (!fs.existsSync(dir)) return;
    for (const entry of fs.readdirSync(dir)) {
      if (!entry.toLowerCase().endsWith(".pdf")) continue;
      const abs = path.join(dir, entry);
      let st: fs.Stats;
      try {
        st = fs.statSync(abs);
        if (!st.isFile()) continue;
      } catch {
        continue;
      }
      const relToRepo = path.relative(REPO_ROOT, abs).replace(/\\/g, "/");
      items.push({
        id: relToRepo,
        fileName: entry,
        relativePath: relToRepo,
        category,
        sizeBytes: st.size,
        createdAt: st.birthtime.toISOString(),
        updatedAt: st.mtime.toISOString(),
        isReferenced: false,
        linkedJob: null,
        linkedWorkflow: null,
      });
    }
  };

  scanDir(RESUMES_DIR, "pipeline");
  scanDir(path.join(RESUMES_DIR, "external"), "external");

  // Enrich from PostgreSQL gracefully
  try {
    const jobsRes = await pool.query<{
      id: string;
      company: string | null;
      role: string | null;
      source: string | null;
      fit_resume: string | null;
      status: string | null;
      selection_probability: string | number | null;
      added_date: string | Date | null;
      applied_date: string | Date | null;
      portal_link: string | null;
      apply_link: string | null;
      resume_path: string;
    }>(`
      SELECT id, company, role, source, fit_resume, status, selection_probability,
             added_date, applied_date, portal_link, apply_link, resume_path
      FROM jobs
      WHERE resume_path IS NOT NULL AND TRIM(resume_path) <> ''
    `);
    const jobMap = new Map<string, DiskResumeItem["linkedJob"]>();
    for (const row of jobsRes.rows) {
      const key = normalizeResumeKey(row.resume_path);
      if (!key) continue;
      jobMap.set(key, {
        id: String(row.id),
        company: row.company,
        role: row.role,
        source: row.source,
        fitResume: row.fit_resume,
        status: row.status,
        selectionProbability: row.selection_probability !== null ? Number(row.selection_probability) : null,
        addedDate: row.added_date ? new Date(row.added_date).toISOString() : null,
        appliedDate: row.applied_date ? new Date(row.applied_date).toISOString() : null,
        portalLink: row.portal_link,
        applyLink: row.apply_link,
      });
    }

    const wfRes = await pool.query<{
      id: string;
      title: string;
      company: string | null;
      role: string | null;
      selected_profile: string | null;
      match_tier: string | null;
      final_match_score: string | number | null;
      final_selection_probability: string | number | null;
      shortlisting_chances: string | null;
      job_status: string | null;
      job_record_id: string | null;
      status: string;
      page_count: number;
      created_at: string | Date | null;
      resume_path: string;
    }>(`
      SELECT id, title, company, role, selected_profile, match_tier,
             final_match_score, final_selection_probability, shortlisting_chances,
             job_status, job_record_id, status, page_count, created_at, resume_path
      FROM resume_creation_workflows
      WHERE resume_path IS NOT NULL AND TRIM(resume_path) <> ''
    `);
    const wfMap = new Map<string, DiskResumeItem["linkedWorkflow"]>();
    for (const row of wfRes.rows) {
      const key = normalizeResumeKey(row.resume_path);
      if (!key) continue;
      wfMap.set(key, {
        id: String(row.id),
        title: row.title,
        company: row.company,
        role: row.role,
        selectedProfile: row.selected_profile,
        matchTier: row.match_tier,
        finalMatchScore: row.final_match_score !== null ? Number(row.final_match_score) : null,
        finalSelectionProbability:
          row.final_selection_probability !== null ? Number(row.final_selection_probability) : null,
        shortlistingChances: row.shortlisting_chances,
        jobStatus: row.job_status,
        jobRecordId: row.job_record_id ? String(row.job_record_id) : null,
        status: row.status,
        pageCount: Number(row.page_count ?? 1),
        createdAt: row.created_at ? new Date(row.created_at).toISOString() : null,
      });
    }

    for (const item of items) {
      const key = normalizeResumeKey(item.relativePath);
      const byBaseKey = item.fileName.toLowerCase();
      item.linkedJob = jobMap.get(key) ?? [...jobMap.entries()].find(([k]) => k.endsWith(`/${byBaseKey}`))?.[1] ?? null;
      item.linkedWorkflow = wfMap.get(key) ?? [...wfMap.entries()].find(([k]) => k.endsWith(`/${byBaseKey}`))?.[1] ?? null;
      item.isReferenced = Boolean(item.linkedJob || item.linkedWorkflow);
    }
  } catch {
    // DB enrichment is optional; still return disk resumes cleanly.
  }

  items.sort((a, b) => (b.updatedAt || "").localeCompare(a.updatedAt || ""));
  return items;
}

export async function listCreatedResumesHandler(_req: Request, res: Response): Promise<void> {
  try {
    const items = await collectCreatedResumesList();
    res.status(200).json({ resumes: items, total: items.length });
  } catch (err) {
    console.error("[profile-manage] Failed to list created resumes:", err);
    res.status(500).json({ error: err instanceof Error ? err.message : "Failed to list created resumes." });
  }
}

export async function viewCreatedResumeHandler(req: Request, res: Response): Promise<void> {
  try {
    const rawPath = typeof req.query.path === "string" ? req.query.path : "";
    const safePath = await verifyReadableResumeFile(rawPath);
    if (!safePath) {
      res.status(404).json({ error: "Resume file not found." });
      return;
    }
    const inline = req.query.inline === "1" || req.query.inline === "true";
    res.setHeader("Content-Type", "application/pdf");
    res.setHeader(
      "Content-Disposition",
      `${inline ? "inline" : "attachment"}; filename="${path.basename(safePath)}"`,
    );
    res.sendFile(safePath);
  } catch (err) {
    console.error("[profile-manage] Failed to serve resume:", err);
    res.status(500).json({ error: "Failed to serve resume PDF." });
  }
}

export async function downloadCreatedResumeToDiskHandler(req: Request, res: Response): Promise<void> {
  try {
    const rawPath = typeof req.body?.path === "string" ? req.body.path : "";
    const safePath = await verifyReadableResumeFile(rawPath);
    if (!safePath) {
      res.status(404).json({ success: false, error: "Resume file not found." });
      return;
    }
    const { fileName, savedPath } = await saveResumeToDownloads(safePath);
    res.status(200).json({ success: true, fileName, savedPath });
  } catch (err) {
    console.error("[profile-manage] Failed to save resume to Downloads:", err);
    res.status(500).json({ success: false, error: "Failed to save resume to Downloads." });
  }
}

export async function deleteCreatedResumeHandler(req: Request, res: Response): Promise<void> {
  try {
    const rawPath = typeof req.query.path === "string" ? req.query.path : "";
    const safePath = await verifyReadableResumeFile(rawPath);
    if (!safePath) {
      res.status(404).json({ error: "Resume file not found." });
      return;
    }
    const relToResumes = path.relative(RESUMES_DIR, safePath);
    if (relToResumes.startsWith("..") || path.isAbsolute(relToResumes)) {
      res.status(400).json({ error: "Only PDFs inside ai/resumes/ can be deleted." });
      return;
    }

    const force = req.query.force === "1" || req.query.force === "true";
    if (!force) {
      const base = path.basename(safePath).toLowerCase();
      try {
        const refCheck = await pool.query<{ cnt: string }>(
          `
          SELECT (
            (SELECT COUNT(*) FROM jobs WHERE LOWER(resume_path) LIKE $1) +
            (SELECT COUNT(*) FROM resume_creation_workflows WHERE LOWER(resume_path) LIKE $1)
          )::text AS cnt
          `,
          [`%${base}`],
        );
        const count = Number(refCheck.rows[0]?.cnt ?? 0);
        if (count > 0) {
          res.status(409).json({
            error: `This resume is linked to ${count} job/workflow record(s). Remove those records first or confirm force delete.`,
          });
          return;
        }
      } catch {
        // Proceed if DB check isn't available.
      }
    }

    await fs.promises.unlink(safePath);
    await removeResumeEmbeddingByPath(safePath).catch(() => undefined);
    res.status(200).json({ ok: true, deletedPath: rawPath });
  } catch (err) {
    console.error("[profile-manage] Failed to delete resume:", err);
    res.status(500).json({ error: err instanceof Error ? err.message : "Failed to delete resume." });
  }
}
