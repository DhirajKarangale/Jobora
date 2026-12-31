# Jobora Centralized Profile

This directory is the **single source of truth** for all candidate personal data, career evidence, job-selection criteria, resume rules/templates, communication rules, auto-apply policies, and workflow toggles across Jobora (Python AI engine, Node.js/Express backend, and React 19 frontend).

## Layout

- `manifest.json` — Central registry mapping file keys (`core`, `rules`, `templates.master_template`, `generated.profile_summary_md`) and their Draft 2020-12 JSON schemas.
- `core/` — Factual personal & career data (gitignored `*.json`; committed `*.example.json` templates only).
  - `identity.json` — Public contact details, phone formats, canonical links, location, download filename, and neutral summaries.
  - `private.json` — Sensitive PII (legal name, DOB, address, current CTC split, notice/LWD/immediate joiner, EEO, legal declarations, portal IDs) + `sharing_policy`.
  - `experience.json` — Employers, ISO dates (`YYYY-MM`), nested system/evidence blocks, skill IDs, and metric refs.
  - `projects.json` — Projects, verified URLs, highlights, tech stacks, skill refs, and proof pitches.
  - `skills.json` — Canonical owned & non-owned skill taxonomy, categories, aliases, evidence refs, adjacent groups, clusters, domain maps, and JD catalog.
  - `education.json` — Degree, field, institution, university, ISO dates, grade, and form option aliases.
  - `achievements.json` — Canonical `metrics` registry, superseded metrics, certifications, awards, OSS impact, and hackathons.
  - `preferences.json` — Employment types, work modes, expected CTC notes, locations, willingness, self-ratings, portal defaults, explicit likes & dislikes.
- `rules/` — Decision, filtering, formatting, communication, and workflow rules (`job_rules.json` is gitignored with committed `job_rules.example.json`; other rule files are tracked).
  - `job_rules.json` — Experience policy, target roles, seniority/domain/stack/title rejections, employment type catalog, blacklist, triage, classifier rules, portal search params, and location catalog.
  - `tracks.json` — Canonical resume tracks (`AI`, `MERN`, `Java`), priorities, template paths, headlines, signals, and per-track policies.
  - `auto_apply_rules.json` — Regex rules referencing `$section.field` pointers + explicit `verification_policy` (no blind `"Yes"` catch-alls).
  - `communication_rules.json` — Q&A/Email tone rules, banned phrases, dynamic signature template, expected CTC formatting, sharing policy, and missing-data responses.
  - `resume_layout_rules.json` — Single numeric source for section order, bullet/summary/achievement/tech bounds, tightening levels, condensation order, forbidden chars/macros, and default lengths.
  - `resume_creation_rules.md` — Human-readable LuaLaTeX formatting guide (no hardcoded personal facts).
  - `workflow_policies.json` — Resume creation toggles & thresholds (`enable_resume_creation`, `require_direct_apply_link`, `reuse_existing_resumes`, `process_ineligible_resumes`, `auto_accept_match_score`, `target_match_score`, `max_optimization_attempts`, `min_jd_chars`), reuse thresholds, `portal_automation` (`enabled_portals`, `max_concurrent_portals`, `linkedin_auto_apply_enabled`, `instahyre_apply_limit`, `job_portal_pagination`, `portal_domains`), and staleness thresholds.
- `schemas/` — JSON Schema Draft 2020-12 definitions for all 14 JSON files (`achievements`, `auto_apply_rules`, `communication_rules`, `education`, `experience`, `identity`, `job_rules`, `preferences`, `private`, `projects`, `resume_layout_rules`, `skills`, `tracks`, `workflow_policies`).
- `templates/resume/` — Canonical `master_template.tex` plus per-track LuaLaTeX skeletons referenced by `rules/tracks.json` (`ai.tex`, `mern.tex`, `java.tex` — gitignored `*.tex`; committed `*.example.tex` templates).
- `generated/` — Optional gitignored export directory created on demand by `npm run profile:export` or the UI export action (`profile_summary.md`). Not required at runtime; never edit manually.

> **Historical Reference:** The repo-root [`Dhiraj_Karangale_Profile.md`](../Dhiraj_Karangale_Profile.md) is retained only as a historical source cited in `meta.source` fields. It is **not** read at runtime.

## Managing & Editing Your Profile

You can update `profile/` in three ways — all changes trigger immediate validation and hot-reload (`mtime` + SHA-256 content hashes) in both Node.js (`backend/src/profile/`) and Python (`ai/src/profile_store/`) with no restart required:

1. **Structured UI Editors:**
   - **Profile (`/profile`)** — Edit `core/*.json` (Overview, Personal Info, Career & Skills, Preferences).
   - **Resumes (`/resumes`)** — Manage LuaLaTeX `templates/resume/*.tex`, `resume_layout_rules.json`, and `resume_creation_rules.md`.
   - **Settings (`/settings`)** — Edit `job_rules.json`, `tracks.json`, `auto_apply_rules.json`, `communication_rules.json`, `workflow_policies.json`, and browse system files/schemas/examples.
2. **Profile Chat (`/profile?tab=chat`):** Natural-language assistant backed by `ai/src/profile_chat/` that answers questions over your live unredacted profile, plans structured multi-file edits with deterministic cross-file sync (CTC splits, availability/notice parity, template replacements, skill conflicts, summary regeneration), requires confirmation for sensitive/destructive operations, writes atomically with rollback, and verifies disk readback.
3. **Direct File Editing + CLI Validation:** Edit files directly and validate from the repo root.

## Quick Commands

```bash
# Validate schemas, cross-file references, metrics, dates, templates, and auto-apply honesty
npm run profile:validate

# Strict validation (also fails on warnings)
node scripts/profile-cli.mjs validate --strict

# Regenerate profile/generated/profile_summary.md from profile/core/*.json
npm run profile:export
```

Set `JOBORA_PROFILE_DIR` in `backend/.env` and/or `ai/.env` to override the `profile/` location.
