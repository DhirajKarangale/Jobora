# Jobora Backend API & Automation Engine

## What is this?

The `backend/` directory contains Jobora's Express 5 REST API, Server-Sent Events (SSE) streams, PostgreSQL/Redis data layer, Puppeteer-based browser automation engine, and lifecycle managers for the Python AI worker pool and FastAPI microservice.

## Technologies Used

- **Node.js & Express 5:** Core HTTP/REST and SSE server (`src/index.ts`, `src/routes/`).
- **TypeScript (`tsx`):** Static typing and hot-reload development runtime (`tsx watch src/index.ts`).
- **PostgreSQL (`pg`):** Raw SQL connection pool (`src/cloud/db/pool.ts`) with SSL enabled (`rejectUnauthorized: true`) for jobs, analytics, workflows, Q&A sessions, email generations, LLM usage logs, and `pgvector` resume embeddings.
- **Redis (`ioredis`):** Message streaming (`REDIS_CONSUMER_PROCESS`) to queue scraped jobs for AI workers, track queue/worker heartbeats, and report embedding index status.
- **Puppeteer (`puppeteer-core`):** Controls a local Microsoft Edge instance (`msedge.exe` with remote debugging) for authenticated scraping and auto-applying.

## Directory Structure

```text
backend/
├── package.json
├── tsconfig.json
└── src/
    ├── index.ts                          # Express bootstrap, /health, DB/Redis connect, AI service warm-up
    ├── cloud/
    │   ├── db/
    │   │   ├── pool.ts                   # pg Pool configuration & required env checks
    │   │   ├── index.ts                  # Jobs, analytics, filter, & duplicate-check queries
    │   │   ├── resumeCreation.ts         # External resume workflow & embedding cleanup queries
    │   │   ├── questionAnswering.ts      # Q&A sessions & messages queries
    │   │   ├── emailGenerator.ts         # Email generation history queries
    │   │   └── migrations/               # Idempotent SQL migrations (001–008)
    │   └── redis/
    │       ├── config.ts                 # ioredis client setup
    │       ├── index.ts                  # Exports
    │       ├── stream.ts                 # Stream producer helpers
    │       └── clean_redis_stream.ts     # Maintenance utility to inspect/clear Redis streams & groups
    ├── job_portals/
    │   ├── linkedin/                     # Scraper + auto_apply/ flow
    │   ├── naukri/                       # Scraper + auto_apply/ flow
    │   ├── instahyre/                    # Scraper + apply flow (reuses LinkedIn apply helpers)
    │   ├── wellfound/                    # Scraper
    │   └── cutshort/                     # Scraper + apply flow
    ├── profile/
    │   ├── types.ts                      # Typed interfaces for centralized ../profile/ JSON files
    │   ├── loader.ts                     # mtime + SHA-256 cached loader, public snapshot & health check
    │   └── resolver.ts                   # $ref resolver, skill/availability/comfort checks for auto-apply
    ├── routes/
    │   ├── index.ts                      # Mounts all /api routes
    │   ├── profile.ts                    # PII-free /api/profile/{public,tracks,health} endpoints
    │   ├── automation.ts                 # Scraping, AI worker, embedding status, & pending-jobs queue
    │   ├── eligibleJobs.ts               # Eligible jobs & status updates
    │   ├── analytics.ts                  # Aggregated metrics & filter options
    │   ├── resume.ts                     # Save generated PDF resume to Downloads
    │   ├── resumeCreation.ts             # External resume workflows, SSE, decisions, downloads, internal events
    │   ├── questionAnswering.ts          # Q&A sessions, JD processing proxy, & asking questions
    │   └── emailGenerator.ts             # Email generation & history
    └── utils/
        ├── aiWorkerManager.ts            # Spawns/stops ai/src/main.py & tracks per-worker states
        ├── externalResumeServiceManager.ts # Spawns/proxies ai/src/external_resume/service.py (port 2405)
        ├── automationState.ts            # Shared scraping process state & event emitter
        ├── browserManager.ts             # Local Microsoft Edge launcher (port 9222)
        ├── constants.ts                  # Portal URLs, blacklist, job status enum, host checks
        ├── jobDuplicateChecker.ts        # DB + Redis + in-flight deduplication
        ├── popupManager.ts               # External popup/tab handling
        ├── resilientBrowser.ts           # Resilient page/browser wrappers
        ├── resumeDownload.ts             # Safe path validation under ai/ & copy to Downloads
        └── websiteLinkValidator.ts       # Direct company apply link validator
```

## API Endpoints

All routes are mounted under `/api` (except `/health` at the root):

### Health
- `GET /health` — Server health check.

### Automation, AI Workers & Pending Queue
- `GET /api/automation/stream` — SSE stream of scraping and AI worker state updates.
- `GET /api/automation/status` | `POST /api/automation/start` | `POST /api/automation/stop` — Manage portal scraping bot.
- `GET /api/automation/ai-worker/status` | `POST /api/automation/ai-worker/start` | `POST /api/automation/ai-worker/stop` — Manage the Python AI worker pool (`ai/src/main.py`), including auto-stop monitoring when the queue drains.
- `GET /api/automation/embeddings/status` — Read embedding indexing status from Redis (`ai:embeddings:*`).
- `GET /api/automation/pending-jobs` — Inspect queued Redis stream entries joined with DB job rows.
- `DELETE /api/automation/pending-jobs/clear` | `DELETE /api/automation/pending-jobs/:messageId` — Clear queue or remove a pending job.
- `POST /api/automation/pending-jobs/:messageId/apply` | `POST /api/automation/pending-jobs/undo` — Mark pending job applied or undo status change.

### Jobs, Resumes & Analytics
- `GET /api/jobs/eligible` — Fetch eligible jobs (`status = 'open_to_apply'` and related fields).
- `PATCH /api/jobs/:jobId/status` — Update unified `jobs.status` (`review_pending`, `open_to_apply`, `applied`, `expired`, `not_eligible`).
- `POST /api/jobs/:jobId/resume/download` — Verify and copy the generated PDF resume (validated strictly inside `ai/`) to Downloads.
- `GET /api/analytics` | `GET /api/analytics/filters` — Filtered, paginated analytics data and filter dropdown options.

### External Resume Creation
- `GET /api/resume-creation/workflows` | `POST /api/resume-creation/workflows` | `DELETE /api/resume-creation/workflows` — List, start (201 + async dispatch), or bulk-delete by category.
- `GET /api/resume-creation/workflows/stream` — SSE stream for real-time workflow state transitions and agent logs.
- `GET /api/resume-creation/workflows/:workflowId` | `DELETE /api/resume-creation/workflows/:workflowId` — Inspect or delete a workflow (cleans up unreferenced PDFs and embeddings).
- `POST /api/resume-creation/workflows/:workflowId/decision` — Submit user approval decision to continue resume generation.
- `PATCH /api/resume-creation/workflows/:workflowId/job-status` — Update associated job status.
- `GET /api/resume-creation/workflows/:workflowId/download` | `POST /api/resume-creation/workflows/:workflowId/download` — Stream PDF or save it to Downloads.
- `POST /api/resume-creation/internal/events` — Internal callback endpoint for Python FastAPI workflow progress events.

### Question Answering
- `GET /api/qa/sessions` | `POST /api/qa/sessions` — List or create Q&A sessions (optionally runs JD processing via the AI service).
- `GET /api/qa/sessions/:sessionId` | `PATCH /api/qa/sessions/:sessionId` | `DELETE /api/qa/sessions/:sessionId` — Read, update, or delete a session.
- `POST /api/qa/sessions/:sessionId/jd` — Attach or replace a session's processed JD.
- `POST /api/qa/sessions/:sessionId/ask` — Generate and store a factual answer for a question.
- `DELETE /api/qa/sessions/:sessionId/messages` | `DELETE /api/qa/sessions/:sessionId/messages/:messageId` — Clear or delete messages.

### Email Generator
- `GET /api/email/generations` | `POST /api/email/generations` — List history or generate and persist an outreach email via the AI service.
- `GET /api/email/generations/:id` | `DELETE /api/email/generations/:id` — Read or delete a saved email.

## Database Migrations

SQL migrations live in [`src/cloud/db/migrations/`](./src/cloud/db/migrations/) and are designed to be additive/idempotent. Apply them in order against your PostgreSQL database (requires the `pgvector` extension for migration `004`):

1. `001_unified_job_status.sql` — Unified `job_status` enum column on `jobs`.
2. `002_resume_creation_workflows.sql` — `resume_creation_workflows` table.
3. `003_llm_usage_logs.sql` — Persistent `llm_usage_logs` telemetry table.
4. `004_pgvector_and_raw_jd.sql` — `raw_description`, `structured_data` JSONB, `vector` extension, and `resume_embeddings` HNSW table.
5. `005_scoring_diagnostics_and_outcomes.sql` — Scoring diagnostics, version tags, and hiring outcomes tracking.
6. `006_question_answering.sql` — `qa_sessions` and message history tables.
7. `007_email_generator.sql` — `email_generations` table.
8. `008_qa_processed_jd.sql` — `processed_jd` JSONB column on `qa_sessions`.

## Architecture Notes

- **Subprocess Management:**
  - `externalResumeServiceManager.ts` automatically warms up and proxies to `ai/src/external_resume/service.py` on `http://127.0.0.1:<EXTERNAL_RESUME_SERVICE_PORT>` (default `2405`) when the backend boots.
  - `aiWorkerManager.ts` lets the frontend start/stop `ai/src/main.py` and tracks idle/processing counts from worker logs.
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

# Python AI Integration (Optional)
# AI_PYTHON_PATH=                 # Override Python executable (defaults to ai/.venv or system python)
# EXTERNAL_RESUME_SERVICE_PORT=2405 # Port for ai/src/external_resume/service.py
# EXTERNAL_RESUME_MAX_WORKERS=4   # Max concurrent threads in the FastAPI service
# EXTERNAL_RESUME_AUTH_TOKEN=     # Shared X-Internal-Token header for backend <-> FastAPI auth
```

### 3. Start the Server

```bash
npm run dev
```

This runs `tsx watch src/index.ts`, connects to PostgreSQL and Redis, starts listening on `PORT`, and warms up the local Python FastAPI service.

> To launch both `backend/` and `frontend/` together, run `npm run dev` from the repository root.

---

> *Note: This system is not perfect and is still evolving.*

<br/>

<div align="right">
  <strong>-DK-</strong>
</div>
