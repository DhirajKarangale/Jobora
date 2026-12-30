# Jobora Centralized Profile

This directory is the **single source of truth** for all candidate personal data, career evidence, job-selection criteria, resume rules, communication rules, and auto-apply policies across Jobora (Python AI engine, Node.js/Express backend, and React 19 frontend).

## Layout

- `core/` — Factual personal & career data (gitignored `*.json`; committed `*.example.json` templates only).
  - `identity.json` — Public contact details, canonical links, neutral summaries, download filename.
  - `private.json` — Sensitive PII (legal name, DOB, address, current CTC, notice/LWD, EEO, legal declarations, portal IDs) + `sharing_policy`.
  - `experience.json` — Employers, ISO dates (`YYYY-MM`), nested system/evidence blocks & metric refs.
  - `projects.json` — Projects, verified URLs, highlights, skill refs, proof pitches.
  - `skills.json` — Canonical owned & non-owned skill taxonomy, aliases, evidence refs, adjacent groups, umbrella/concept/domain maps, tech families.
  - `education.json` — Degree, field, institution, university, ISO dates, grade.
  - `achievements.json` — Canonical `metrics` registry + certifications, awards, OSS impact, hackathons.
  - `preferences.json` — Employment types, expected CTC, locations, remote, explicit likes & dislikes.
- `rules/` — Decision, filtering, formatting, communication, and workflow rules (safe to commit).
  - `job_rules.json` — Tier rules, target roles, seniority/domain/stack/title rejections, noise filters, blacklist, portal filters & search params.
  - `tracks.json` — Canonical resume tracks (`AI`, `MERN`, `Java`), priorities, signals, legacy aliases.
  - `auto_apply_rules.json` — Regex rules referencing `$section.field` pointers + explicit `verification_policy` (no blind `"Yes"` catch-alls).
  - `communication_rules.json` — Q&A/Email tone rules, banned phrases, dynamic signature template, closed-world grounding preamble, missing-data responses.
  - `resume_layout_rules.json` — Single numeric source for bullet/summary/achievement/tech bounds, 3 layout tightening levels, condensation order, forbidden chars/macros.
  - `resume_creation_rules.md` — Human-readable LuaLaTeX formatting guide (no hardcoded personal facts).
  - `workflow_policies.json` — Candidate-driven workflow toggles & reuse/optimization thresholds.
- `schemas/` — JSON Schema Draft 2020-12 definitions for every JSON file.
- `templates/resume/` — Canonical `master_template.tex` formatting reference plus per-track LuaLaTeX skeletons referenced dynamically by `rules/tracks.json` (gitignored `*.tex`; committed `*.example.tex` templates).
- `generated/` — Optional gitignored export directory created on demand by `npm run profile:export` (`profile_summary.md`); not required at runtime. Never edit manually.

## Quick Commands

```bash
# Validate schemas, cross-file references, metrics, dates, templates, and auto-apply honesty
npm run profile:validate

# Regenerate profile/generated/profile_summary.md from profile/core/*.json
npm run profile:export
```

Both Python (`ai/src/profile_store/`) and Node.js (`backend/src/profile/`) hot-reload changes using file `mtime` + SHA-256 content hashes — edit a file once and updates propagate across the project with no restart required. Set `JOBORA_PROFILE_DIR` in `.env` to override the location.
