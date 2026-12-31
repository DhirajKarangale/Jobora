# Jobora

<p align="center">
  <em>An autonomous full-stack job discovery, validation, AI matching, resume tailoring, profile management, and application platform.</em>
</p>

<p align="center">
  <img src="./assets/GIF.gif" alt="Jobora Demo" width="800"/>
</p>

## What is this?

Jobora is an end-to-end job search and application workspace powered by a centralized candidate profile (`profile/`). It automates scraping and auto-applying across five major job portals, validates job postings for availability/duplicates/rule compliance/fit, runs a multi-agent Python AI pipeline over Redis Streams, builds tailored grounded 1-page ATS-safe PDF resumes indexed in `pgvector` by a dedicated embedding worker, provides a structured and chat-based Profile Management system with deterministic cross-file sync, assists with application Q&A and recruiter outreach emails, and tracks everything in an interactive analytics dashboard.

## Screenshots

### Analytics Dashboard
<p align="center">
  <img src="./assets/Analytics%20Cards.png" alt="Analytics Cards" width="800"/>
</p>
<p align="center">
  <img src="./assets/Analytics%20Chart.png" alt="Analytics Chart" width="800"/>
</p>

### Job Table & Details
<p align="center">
  <img src="./assets/Analytics%20Job%20Table.png" alt="Analytics Job Table" width="800"/>
</p>
<p align="center">
  <img src="./assets/Job%20Modal.png" alt="Job Modal" width="800"/>
</p>

### Eligible Opportunities
<p align="center">
  <img src="./assets/Eligible%20Opportunities.png" alt="Eligible Opportunities" width="800"/>
</p>

## Key Features

- **Portal Automation & Auto-Apply:** Concurrently scrapes **LinkedIn, Instahyre, Wellfound, Naukri, and Cutshort** via a local authenticated Microsoft Edge instance (`puppeteer-core`), with portal-specific auto-apply flows, `workflow_policies.json` toggles (`enabled_portals`, `linkedin_auto_apply_enabled`), and DB/Redis/in-flight deduplication.
- **Centralized Job Validation:** Validates URLs, portal IDs, live availability (expired/closed/unavailable/already applied), duplicate status, blacklist/employment-type/unpaid rules, and AI eligibility + JD match scoring (`POST /api/jobs/validate` → FastAPI `POST /jobs/validate`) across both automated scraping and on-demand UI checks (`JobValidationPanel`).
- **Multi-Agent AI Pipeline (`SCORING_VERSION = v2.1`):** Consumes queued jobs from Redis Streams and runs `AgentCoordinator` (`JobEligibilityAgent` → `ResumeSelectionAgent` → `ResumeMatchingAgent` → `SelectionProbabilityAgent` → `ResumeCreationAgent` / `ResumeEvaluationAgent` / `ResumeOptimizationAgent`), producing 7-dimension match scores and heuristic shortlisting estimates.
- **Tailored 1-Page Resume Engine & Dedicated Embedding Worker:** Optimizes LaTeX templates into strict 1-page PDFs via PyTinyTeX (`lualatex`), enforces grounding (`grounding_verifier.py`) and layout rules, and indexes generated PDFs into PostgreSQL `pgvector` (HNSW, `Qwen/Qwen3-Embedding-0.6B`, 1024-dim) via an isolated **Resume Embedding Worker Pool** (`ai/src/embedding_main.py`) so AI job workers and FastAPI never load the embedding model.
- **Unified Resumes Workspace (`/resumes`):** Combines the SSE-streamed **Resume Builder** (approval-gated external JD workflows), **Created PDFs** browser/preview/download/delete, live LuaLaTeX **Templates** editor, **Layout Rules** editor, and **Writing Guide**.
- **Centralized Profile Management & Profile Chat (`/profile`):** Structured editors for `profile/core/*.json` (personal info, private/salary fields, experience, projects, skills, education, achievements, preferences) plus an LLM-orchestrated **Profile Chat** (`/profile?tab=chat`) with persistent sessions, deterministic cross-file sync (`impact.py`), confirmation gates for sensitive/destructive edits, atomic writes with rollback, readback verification, and automatic `profile_summary.md` regeneration.
- **Application Q&A Workspace (`/application-qa`):** Isolated per-job Q&A sessions backed by deterministically cleaned/processed JDs (`processed_jd` JSONB) and the candidate profile to draft concise, factual application answers with grounding reports.
- **Outreach Email Generator (`/outreach-emails`):** Asynchronous session-based generator with idempotent `clientRequestId` handling, retry support, automatic company/role/recruiter extraction, best resume track suggestion, and persistent history.
- **Unified Status, Job Tracker & Analytics (`/jobs`, `/analytics`, `/settings`):** Single `jobs.status` PostgreSQL enum (`review_pending`, `open_to_apply`, `applied`, `expired`, `not_eligible` — see [JOB_STATUS_RULES.md](./JOB_STATUS_RULES.md)), filterable summary cards, charts, paginated tracker table, and centralized rule/system-file settings.

## Project Structure

The repository is split into three services, a centralized profile store, and root scripts. **For deep technical details, environment variables, API endpoints, and setup instructions, see each module's README:**

- **[`profile/`](./profile/README.md):** Runtime single source of truth for candidate data (`core/*.json`, gitignored with committed `*.example.json`), JSON Draft 2020-12 `schemas/`, `rules/` (job filters, tracks, auto-apply, communication, resume layout, writing guide, workflow policies), `templates/resume/*.tex` (with committed `*.example.tex`), `manifest.json`, and optional `generated/profile_summary.md`.
- **[`frontend/`](./frontend/README.md):** React 19 + Vite 8 + TypeScript dashboard (`Automation`, `Eligible Jobs`, `Job Tracker`, `Resumes`, `Application Q&A`, `Outreach Emails`, `Analytics`, `Profile`, `Settings`).
- **[`backend/`](./backend/README.md):** Node.js + Express 5 + TypeScript REST API, SSE streams, PostgreSQL/Redis integration, Puppeteer Edge automation & job validation engine, and Python subprocess managers.
- **[`ai/`](./ai/README.md):** Python multi-agent job queue worker pool (`src/main.py`), dedicated resume embedding worker pool (`src/embedding_main.py`), FastAPI microservice (`src/external_resume/service.py`, port `2405`), multi-provider LLM router, Profile Chat engine, and LuaLaTeX resume generator.
- **[`scripts/dev.mjs`](./scripts/dev.mjs):** Starts `backend/` and `frontend/` together, waits for `/health` and Vite readiness, and opens the dashboard URL in your default browser.
- **[`scripts/profile-cli.mjs`](./scripts/profile-cli.mjs):** Cross-platform CLI wrapper for `npm run profile:validate` (`--strict` supported) and `npm run profile:export`.
- **[`JOB_STATUS_RULES.md`](./JOB_STATUS_RULES.md):** Business rules for the unified `jobs.status` PostgreSQL enum.
- **[`Dhiraj_Karangale_Profile.md`](./Dhiraj_Karangale_Profile.md):** Historical candidate reference document cited in `meta.source` fields inside `profile/core/*.json` and `profile/rules/tracks.json`. It is **not** read at runtime — `profile/` is the runtime single source of truth.

## Repository

- **Repo Link:** [https://github.com/DhirajKarangale/Jobora](https://github.com/DhirajKarangale/Jobora)
- **Branch:** `main`

## System Architecture

```text
Frontend (React 19 / Vite 8 / TypeScript)
   │  REST API + SSE (/api/automation/stream, /api/resume-creation/workflows/stream)
   ▼
Backend (Express 5 / TypeScript, default port 2402)
   ├──► Microsoft Edge (puppeteer-core, port 9222) ──► LinkedIn / Instahyre / Wellfound / Naukri / Cutshort
   ├──► PostgreSQL (+ pgvector HNSW)
   │      jobs, resume_creation_workflows, application_outcomes, llm_usage_logs,
   │      resume_embeddings, qa_sessions, qa_messages, email_generations,
   │      profile_chat_sessions, profile_chat_messages
   ├──► Redis Streams
   │      <REDIS_CONSUMER_PROCESS> (scraped job queue, retries, DLQ)
   │      <REDIS_EMBEDDING_STREAM> (default: jobora_embeddings, retries, DLQ)
   ├──► Manages AI Job Queue Worker Pool (ai/src/main.py)            ──► Eligibility, scoring v2.1, 1-page PDF builds
   ├──► Manages Embedding Worker Pool (ai/src/embedding_main.py)     ──► Qwen3-Embedding-0.6B -> pgvector HNSW
   └──► Manages AI FastAPI Service (ai/src/external_resume/service.py, port 2405)
          ├── /workflows/*     (External Resume Builder)
          ├── /jobs/validate   (Centralized Job Validation)
          ├── /qa/*            (Application Q&A)
          ├── /email/*         (Outreach Email Generator)
          └── /profile-chat/*  (Profile Management Chat)

Centralized Profile Store (profile/) ◄── mtime + SHA-256 hot-reload ──► Backend & Python AI
```

### Core Data Flows

1. **Scraping, Validation & Queueing:** From **Automation** (`/`), the backend launches authenticated Microsoft Edge and runs enabled portals concurrently (capped by `workflow_policies.json`). Each job goes through link unwrapping, duplicate checking (DB + Redis + in-flight locks), availability/rule validation, PostgreSQL insertion (`status = 'review_pending'`), and enqueueing to `REDIS_CONSUMER_PROCESS`.
2. **AI Job Evaluation & Resume Generation:** The AI worker pool (`ai/src/main.py`, auto-started with automation or manually from the UI, with auto-stop monitoring when the queue drains) consumes jobs via consumer groups and `XAUTOCLAIM` recovery. Each job runs pre-LLM triage, hybrid eligibility filtering, content-verified track selection (`AI`, `MERN`, `Java`), 7-dimension JD matching (`v2.1`), orthogonal shortlisting estimation, optional `pgvector` reuse, and up to 3 LuaLaTeX optimization/grounding/compilation attempts.
3. **Dedicated Resume Embedding Indexing:** Generated 1-page PDFs are enqueued onto `REDIS_EMBEDDING_STREAM` (`jobora_embeddings`). The isolated embedding worker pool (`ai/src/embedding_main.py`, configurable 1–8 parallel workers via Redis `ai:embeddings:config`) loads `Qwen/Qwen3-Embedding-0.6B` and upserts 1024-dim vectors into `resume_embeddings`. Both `ai/src/main.py` and the FastAPI service run with `JOBORA_EMBEDDING_WORKER=0` so they never load the embedding model into GPU/RAM.
4. **Interactive AI Workflows:** The backend auto-starts and proxies to the local FastAPI service (`127.0.0.1:2405`) for **Resumes Builder**, **Job Validation**, **Application Q&A**, **Outreach Emails**, and **Profile Chat**.
5. **Profile Management & Live Hot-Reload:** Edits made through `/profile`, `/resumes`, `/settings`, or **Profile Chat** write atomically to `profile/` (with schema checks, cross-file sync, readback verification, and rollback on failure). Both Node.js (`backend/src/profile/`) and Python (`ai/src/profile_store/`) detect updates via file `mtime` + SHA-256 content hashes with no server restart required.

## How to Run the Project

### Quick Start (Frontend + Backend Together)

Once dependencies, PostgreSQL migrations (`backend/src/cloud/db/migrations/`), Redis, `profile/`, and `.env` files are configured for `frontend/`, `backend/`, and `ai/`, start both servers from the repository root:

```bash
npm run dev
```

When backend (`/health`) and frontend are ready, the dashboard opens automatically in your browser. Press `Ctrl+C` to stop both cleanly.

Useful root scripts:

```bash
npm run dev               # Start backend + frontend together
npm run dev:backend       # Start backend only
npm run dev:frontend      # Start frontend only
npm run profile:validate  # Validate profile schemas, refs, dates, templates, and auto-apply rules
npm run profile:export    # Regenerate profile/generated/profile_summary.md
```

> The backend automatically starts the **AI FastAPI Service** (`ai/src/external_resume/service.py`) for External Resume Creation, Job Validation, Q&A, Email Generation, and Profile Chat. Both the **AI Job Queue Worker Pool** (`ai/src/main.py`) and the **Resume Embedding Worker Pool** (`ai/src/embedding_main.py`) can be started/stopped from the **Automation** (`/`) page or run manually in separate terminals (see [ai/README.md](./ai/README.md)).

### Module Setup Guides

1. **Profile Store:** [profile/README.md](./profile/README.md) — populate `profile/core/*.json`, `profile/rules/job_rules.json`, and `profile/templates/resume/*.tex` from `*.example.*` templates, then run `npm run profile:validate`.
2. **Backend:** [backend/README.md](./backend/README.md) — install npm deps, apply SQL migrations (`001`–`009`), configure `.env`, run `npm run dev`.
3. **Frontend:** [frontend/README.md](./frontend/README.md) — install npm deps, configure `VITE_SERVER_URL`, run `npm run dev`.
4. **AI Service & Workers:** [ai/README.md](./ai/README.md) — install Python deps, configure `.env`, run workers/service/tests.

---

> *Note: This system is not perfect and is still evolving.*

<br/>

<div align="right">
  <strong>-DK-</strong>
</div>
