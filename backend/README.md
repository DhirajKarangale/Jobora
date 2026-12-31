# Jobora Backend API & Automation Engine

## What is this?

The `backend/` directory contains Jobora's Express 5 REST API, Server-Sent Events (SSE) streams, PostgreSQL/`pgvector` and Redis Streams data layer, Puppeteer-based browser automation & job validation engine, centralized profile reader/management/chat routes, and lifecycle managers for all three Python AI runtimes.

## Technologies Used

- **Node.js & Express 5 (`express@^5.2.1`):** Core HTTP/REST and SSE server (`src/index.ts`, `src/routes/`), configured with `5mb` JSON/urlencoded body limits and CORS.
- **TypeScript (`tsx`):** Static typing and hot-reload runtime (`tsx watch src/index.ts`).
- **PostgreSQL (`pg`):** Pooled connection (`src/cloud/db/pool.ts`, `max: 20`, SSL `rejectUnauthorized: true`) for jobs, analytics, workflows, outcomes, LLM telemetry, `pgvector` resume embeddings, Q&A sessions, email sessions, and profile chat sessions.
- **Redis (`ioredis`):** Streams scraped jobs to `REDIS_CONSUMER_PROCESS`, inspects the dedicated embedding stream (`REDIS_EMBEDDING_STREAM`, default `jobora_embeddings`), stores embedding worker config (`ai:embeddings:config`), and reads worker/indexing status hashes.
- **Puppeteer (`puppeteer-core`):** Controls a local authenticated Microsoft Edge instance (`msedge.exe`, remote debugging port `9222`) for scraping, live availability checks, and auto-applying.

## Directory Structure

```text
backend/
├── package.json
├── tsconfig.json
└── src/
    ├── index.ts                            # Express bootstrap, /health, DB/Redis connect, FastAPI warm-up
    ├── cloud/
    │   ├── db/
    │   │   ├── pool.ts                     # pg Pool configuration & required env checks
    │   │   ├── index.ts                    # Jobs, analytics, filters, & duplicate-check queries
    │   │   ├── resumeCreation.ts           # External resume workflows & embedding cleanup queries
    │   │   ├── questionAnswering.ts        # Q&A sessions & messages queries
    │   │   ├── emailGenerator.ts           # Email generation sessions (idempotent lifecycle) queries
    │   │   ├── profileChat.ts              # Profile Chat sessions & messages (metadata/diffs) queries
    │   │   └── migrations/                 # Additive, idempotent SQL migrations (001–009)
    │   └── redis/
    │       ├── config.ts                   # ioredis client setup (requires REDIS_URL)
    │       ├── index.ts                    # Exports
    │       ├── stream.ts                   # Stream producer helpers
    │       └── clean_redis_stream.ts       # Maintenance utility to inspect/clear Redis streams & groups
    ├── job_portals/
    │   ├── linkedin/                       # Dual pipeline (manual website + optional Easy Apply auto_apply/)
    │   ├── naukri/                         # Scraper + auto_apply/ flow
    │   ├── instahyre/                      # Scraper + apply flow (reuses LinkedIn apply helpers)
    │   ├── wellfound/                      # Scraper
    │   └── cutshort/                       # Scraper + apply flow
    ├── profile/
    │   ├── types.ts                        # Typed interfaces for centralized ../profile/ JSON files
    │   ├── loader.ts                       # mtime + SHA-256 cached loader, public snapshot & health check
    │   ├── resolver.ts                     # $ref resolver, skill/availability/comfort/employment-type checks
    │   └── __tests__/profile.test.ts       # Standalone assert test suite
    ├── routes/
    │   ├── index.ts                        # Mounts all /api routes
    │   ├── profile.ts                      # PII-free /api/profile/{public,tracks,health}
    │   ├── profileManagement.ts            # File CRUD, templates, validation, summary export, created PDFs
    │   ├── profileChat.ts                  # Profile Chat sessions, messages, & confirm/cancel endpoints
    │   ├── automation.ts                   # Scraping, AI worker, embedding worker/index, & pending queue
    │   ├── eligibleJobs.ts                 # Eligible jobs, job detail, & unified status updates
    │   ├── jobValidation.ts                # Centralized job validation endpoint (POST /api/jobs/validate)
    │   ├── analytics.ts                    # Filtered, paginated analytics & filter options
    │   ├── resume.ts                       # Save generated job PDF resume to Downloads
    │   ├── resumeCreation.ts               # External resume workflows, SSE, decisions, downloads, callbacks
    │   ├── questionAnswering.ts            # Q&A sessions, JD processing proxy, & asking questions
    │   └── emailGenerator.ts               # Async email sessions, retry, & history
    └── utils/
        ├── aiWorkerManager.ts              # Spawns/stops ai/src/main.py & parses idle/processing logs
        ├── embeddingWorkerManager.ts       # Spawns/stops ai/src/embedding_main.py & manages 1–8 maxWorkers
        ├── externalResumeServiceManager.ts # Spawns/proxies ai/src/external_resume/service.py (port 2405)
        ├── automationState.ts              # Shared scraping process state & EventEmitter
        ├── browserManager.ts               # Local Microsoft Edge launcher (port 9222)
        ├── constants.ts                    # Profile-driven portal URLs, blacklist, JOB_STATUSES, link helpers
        ├── jobDuplicateChecker.ts          # Cross-portal ID extraction, URL normalization, DB/Redis/in-flight dedup
        ├── jobValidator.ts                 # Live availability, duplicate, rule, & AI validation orchestrator
        ├── popupManager.ts                 # External popup/tab lifecycle handling
        ├── resilientBrowser.ts             # Resilient Puppeteer browser/page wrappers
        ├── resumeDownload.ts               # Safe path resolution under ai/ & copy to Downloads
        ├── websiteLinkValidator.ts         # Direct company apply URL validator
        └── __tests__/jobValidator.test.ts  # Standalone assert test suite
```

## API Endpoints

All routes are mounted under `/api` (except `/health` at the root):

### Health
- `GET /health` — Server health check (`{ status: "OK", timestamp }`).

### Profile (Read-Only Public & Health)
- `GET /api/profile/public` — PII-free public profile snapshot.
- `GET /api/profile/tracks` — Ordered resume tracks, fallback track, and `profile_hash`.
- `GET /api/profile/health` — Live profile validation status and hash.

### Profile Management
- `GET /api/profile/manage/overview` — Full file catalog (`core`, `rules`, `templates`, `examples`, `schemas`, `generated`, `docs`, `manifest`), health, and summary counts.
- `GET /api/profile/manage/file?path=<rel>` — Read an allowed file under `profile/` with parsed JSON and attached schema.
- `PUT /api/profile/manage/file` — Validate and atomically save a writable file under `profile/` (includes `private.json` availability parity sync between `notice_period_days` and `is_immediate_joiner`), then hot-reload.
- `POST /api/profile/manage/templates` — Create a new `.tex` template under `profile/templates/resume/` (defaults to cloning `master_template.tex`).
- `DELETE /api/profile/manage/templates/:filename` — Delete a non-master, unreferenced custom `.tex` template.
- `POST /api/profile/manage/validate` — Run Python `profile_store.validator` (with Node health fallback).
- `POST /api/profile/manage/export-summary` — Regenerate `profile/generated/profile_summary.md` and save a copy to `~/Downloads/profile_summary.md`.
- `GET /api/profile/manage/resumes` — List generated PDFs under `ai/resumes/` (including `external/`), enriched with linked `jobs` / `resume_creation_workflows` rows.
- `GET /api/profile/manage/resumes/file?path=<rel>&inline=1` — Stream a generated PDF inline or as an attachment.
- `POST /api/profile/manage/resumes/download` — Copy a generated PDF to `~/Downloads/` using the profile's download filename.
- `DELETE /api/profile/manage/resumes?path=<rel>&force=1` — Delete a generated PDF inside `ai/resumes/` (blocks if referenced unless `force=1`) and remove its `pgvector` embedding.

### Profile Management Chat
- `GET /api/profile/chat/sessions` | `POST /api/profile/chat/sessions` | `DELETE /api/profile/chat/sessions` — List, create, or delete all chat sessions.
- `GET /api/profile/chat/sessions/:sessionId` | `PATCH /api/profile/chat/sessions/:sessionId` | `DELETE /api/profile/chat/sessions/:sessionId` — Read, rename, or delete a session.
- `POST /api/profile/chat/sessions/:sessionId/messages` — Persist user message, dispatch to FastAPI `POST /profile-chat/message` (with live created resumes & recent history), handle auto-apply or pending confirmation, refresh profile cache, and clean up embeddings for any deleted PDFs.
- `DELETE /api/profile/chat/sessions/:sessionId/messages` | `DELETE /api/profile/chat/sessions/:sessionId/messages/:messageId` — Clear or delete messages.
- `POST /api/profile/chat/sessions/:sessionId/messages/:messageId/confirm` — Apply a pending change proposal via FastAPI `POST /profile-chat/apply` and persist verification metadata.
- `POST /api/profile/chat/sessions/:sessionId/messages/:messageId/cancel` — Mark a pending change proposal as `cancelled`.

### Automation, AI Workers, Embedding Workers & Pending Queue
- `GET /api/automation/stream` — SSE stream emitting `automation_status`, `ai_worker_status`, and `embedding_worker_status`.
- `GET /api/automation/status` | `POST /api/automation/start` | `POST /api/automation/stop` — Manage portal scraping bot (auto-starts AI job workers on start and drains/auto-stops on stop).
- `GET /api/automation/ai-worker/status` | `POST /api/automation/ai-worker/start` | `POST /api/automation/ai-worker/stop` — Manage the Python AI job worker pool (`ai/src/main.py`).
- `GET /api/automation/embeddings/status` — Read `resume_embeddings` count/model, Redis `ai:embeddings:{active,status}`, stream/DLQ counts, pending entries, and worker state.
- `GET /api/automation/embeddings/worker/status` | `POST /api/automation/embeddings/worker/start` | `POST /api/automation/embeddings/worker/stop` — Manage the dedicated resume embedding worker pool (`ai/src/embedding_main.py`) with auto-stop when queue drains.
- `PUT /api/automation/embeddings/worker/config` — Persist `maxWorkers` (`1`–`8`) to Redis hash `ai:embeddings:config`.
- `GET /api/automation/pending-jobs` — Inspect queued Redis stream entries joined with DB job rows and `XPENDING` in-flight flags.
- `DELETE /api/automation/pending-jobs/clear` | `DELETE /api/automation/pending-jobs/:messageId` — Clear queue or remove a pending entry (marks DB job `not_eligible`).
- `POST /api/automation/pending-jobs/:messageId/apply` | `POST /api/automation/pending-jobs/undo` — Mark pending job `applied` or validate and re-enqueue an undone job.

### Jobs, Validation, Resumes & Analytics
- `GET /api/jobs/eligible` — Fetch eligible jobs (`status = 'open_to_apply'`).
- `POST /api/jobs/validate` — Run centralized validation (URL normalization, cross-portal ID extraction, live availability, duplicate check, company blacklist/employment-type/unpaid rules, and optional FastAPI `POST /jobs/validate` AI eligibility + JD match scoring). Accepts `jobRecordId`, `jobUrl`, `portalApplyLink`, `websiteApplyLink`, `jobId`/`externalJobId`, `company`, `role`, `jdText`, `requireLiveCheck`, `runAiEvaluation`, and `deterministicOnly` (defaults to `true`).
- `GET /api/jobs/:jobId` — Fetch full job record details.
- `PATCH /api/jobs/:jobId/status` — Update unified `jobs.status` (`review_pending`, `open_to_apply`, `applied`, `expired`, `not_eligible`).
- `POST /api/jobs/:jobId/resume/download` — Verify and copy the generated PDF (validated strictly inside `ai/`) to `~/Downloads/`.
- `GET /api/analytics` | `GET /api/analytics/filters` — Filtered, paginated analytics data and dropdown options.

### External Resume Creation
- `GET /api/resume-creation/workflows` | `POST /api/resume-creation/workflows` | `DELETE /api/resume-creation/workflows?category=<cat>` — List, start (201 + async dispatch), or bulk-delete by category (`all`, `ongoing`, `approval`, `completed`, `stopped`).
- `GET /api/resume-creation/workflows/stream` — SSE stream for live workflow transitions and agent logs.
- `GET /api/resume-creation/workflows/:workflowId` | `DELETE /api/resume-creation/workflows/:workflowId` — Inspect or delete a workflow (cleans up unreferenced PDFs and embeddings).
- `POST /api/resume-creation/workflows/:workflowId/decision` — Submit user decision (`proceed`/`cancel`) with optional `profileName` override.
- `PATCH /api/resume-creation/workflows/:workflowId/job-status` — Save associated job status, URL, or external job ID.
- `GET /api/resume-creation/workflows/:workflowId/download` | `POST /api/resume-creation/workflows/:workflowId/download` — Stream PDF (`?inline=1` supported) or save to `~/Downloads/`.
- `POST /api/resume-creation/internal/events` — Internal callback endpoint for Python FastAPI workflow progress events.

### Question Answering
- `GET /api/qa/sessions` | `POST /api/qa/sessions` | `DELETE /api/qa/sessions` — List, create (optionally processing JD via FastAPI), or delete all Q&A sessions.
- `GET /api/qa/sessions/:sessionId` | `PATCH /api/qa/sessions/:sessionId` | `DELETE /api/qa/sessions/:sessionId` — Read, update, or delete a session.
- `POST /api/qa/sessions/:sessionId/jd` — Process and attach/replace a session's `processed_jd`.
- `POST /api/qa/sessions/:sessionId/ask` — Generate and store a factual, profile-grounded answer.
- `DELETE /api/qa/sessions/:sessionId/messages` | `DELETE /api/qa/sessions/:sessionId/messages/:messageId` — Clear or delete messages.

### Email Generator
- `GET /api/email/generations` | `POST /api/email/generations` | `DELETE /api/email/generations` — List history, create an async session (idempotent per `clientRequestId`, returns immediately with `status: 'generating'`), or delete all sessions.
- `GET /api/email/generations/:id` | `DELETE /api/email/generations/:id` — Read or delete a saved email session.
- `POST /api/email/generations/:id/retry` — Re-run generation on a failed session without creating a duplicate.

## Database Migrations

SQL migrations live in [`src/cloud/db/migrations/`](./src/cloud/db/migrations/) and are additive/idempotent. Apply them in order against PostgreSQL (requires the `pgvector` extension for migration `004`):

1. `001_unified_job_status.sql` — Unified `job_status` enum column on `jobs` (replaces `is_expired`).
2. `002_resume_creation_workflows.sql` — `resume_creation_workflows` table.
3. `003_llm_usage_logs.sql` — Persistent `llm_usage_logs` telemetry table.
4. `004_pgvector_and_raw_jd.sql` — `raw_description`, `structured_data` JSONB, `vector` extension, and `resume_embeddings` HNSW table (`vector(1024)`).
5. `005_scoring_diagnostics_and_outcomes.sql` — Scoring diagnostics/version tags on `jobs` and `resume_creation_workflows`, plus `application_outcomes` table.
6. `006_question_answering.sql` — `qa_sessions` and `qa_messages` tables.
7. `007_email_generator.sql` — `email_generations` table.
8. `008_email_generator_sessions.sql` — Adds `status`, `error_message`, and unique `client_request_id` to `email_generations`.
9. `008_qa_processed_jd.sql` — Adds `processed_jd` JSONB column to `qa_sessions`.
10. `009_profile_chat.sql` — `profile_chat_sessions` and `profile_chat_messages` tables.

> Note: Both `008_email_generator_sessions.sql` and `008_qa_processed_jd.sql` share the `008_` numeric prefix; they touch different tables and are safe to apply in either order.

### Unified Job Status Enum

Defined by `001_unified_job_status.sql` and enforced via `JOB_STATUSES` / `isValidJobStatus()` in [`src/utils/constants.ts`](./src/utils/constants.ts). Every row in `jobs` stores a single non-null `status` (default `review_pending`):

| Status | Condition / Owner | Description |
| :--- | :--- | :--- |
| **`review_pending`** | Scraper insert / Pending AI (`Redis Stream`) | Newly scraped jobs waiting in the queue for AI evaluation. |
| **`open_to_apply`** | AI worker (`is_eligible = true`) | Evaluated as eligible and open for application. |
| **`applied`** | Auto-apply bot or user (`applied_date` recorded) | Application submitted (auto or manually marked via UI / pending queue / external workflow). |
| **`expired`** | User or validator marked expired | Job listing is no longer active or available on the portal. |
| **`not_eligible`** | AI worker (`is_eligible = false`) or user | Evaluated as not a fit or removed/cleared from the pending queue. |

## Architecture Notes

- **Subprocess Lifecycle Managers:**
  - `externalResumeServiceManager.ts` warms up on server boot and proxies to `ai/src/external_resume/service.py` on `http://127.0.0.1:<EXTERNAL_RESUME_SERVICE_PORT>` (default `2405`) with `JOBORA_EMBEDDING_WORKER=0`.
  - `aiWorkerManager.ts` starts/stops `ai/src/main.py` with `JOBORA_EMBEDDING_WORKER=0` and tracks idle/processing counts from stdout/stderr logs.
  - `embeddingWorkerManager.ts` starts/stops `ai/src/embedding_main.py` with `JOBORA_EMBEDDING_WORKER=1`, persists `max_workers` (`1`–`8`) in Redis `ai:embeddings:config`, and auto-stops once the queue drains.
- **Portal Integrations:** Enabled portals and concurrency are read from `profile/rules/workflow_policies.json` (`portal_automation.enabled_portals`, `max_concurrent_portals`, `linkedin_auto_apply_enabled`, `instahyre_apply_limit`, `job_portal_pagination`).
- **Browser Automation:** `browserManager.ts` launches Windows Microsoft Edge (`C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe`) with `--remote-debugging-port=9222` and `--user-data-dir=C:\temp\edge-debug-profile` to reuse authenticated sessions.

---

## How to Run

### 1. Install Dependencies

Navigate to `backend/` and install packages:

```bash
npm install
```

### 2. Configure Environment Variables

Create a `.env` file in `backend/`:

```env
# Server Configuration (Required)
PORT=2402

# PostgreSQL Configuration (Required; SSL rejectUnauthorized: true)
DB_HOST=your_db_host
DB_NAME=your_db_name
DB_USER=your_db_user
DB_PASSWORD=your_db_pass
DB_PORT=5432

# Redis Configuration (Required)
REDIS_URL=your_redis_url
REDIS_CONSUMER_PROCESS=jobora_process

# Profile Store Override (Optional; defaults to ../profile)
# JOBORA_PROFILE_DIR=

# Python AI Integration & Workers (Optional)
# AI_PYTHON_PATH=                 # Override Python executable (defaults to ai/.venv, ai/venv, or system python)
# EXTERNAL_RESUME_SERVICE_PORT=2405 # Port for ai/src/external_resume/service.py
# EXTERNAL_RESUME_MAX_WORKERS=4   # Max concurrent threads in the FastAPI service
# EXTERNAL_RESUME_AUTH_TOKEN=     # Shared X-Internal-Token header for backend <-> FastAPI auth
# REDIS_EMBEDDING_STREAM=jobora_embeddings
# EMBEDDING_WORKERS=1             # Default embedding worker count (1–8; overridden by Redis ai:embeddings:config)
```

### 3. Start the Server & Run Checks

```bash
npm run dev

# Standalone assertion tests (backend/package.json does not define a test script)
npx tsx src/profile/__tests__/profile.test.ts
npx tsx src/utils/__tests__/jobValidator.test.ts
```

This connects to PostgreSQL and Redis, starts Express on `PORT`, and warms up the local Python FastAPI service.

> To launch both `backend/` and `frontend/` together, run `npm run dev` from the repository root.

---

> *Note: This system is not perfect and is still evolving.*

<br/>

<div align="right">
  <strong>-DK-</strong>
</div>
