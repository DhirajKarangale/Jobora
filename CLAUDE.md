# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Jobora is an autonomous full-stack job application and analytics platform made of three independent services that cooperate through a shared PostgreSQL database and a Redis stream queue:

- **`backend/`** — Node.js + Express + TypeScript API server and Puppeteer scraping/automation engine.
- **`frontend/`** — React 19 + Vite + Tailwind CSS v4 dashboard (shadcn/ui, React Query, Recharts).
- **`ai/`** — Python worker pool + FastAPI external resume service (native `google-genai` / `openai` / `anthropic` SDKs, Pydantic v2, local embeddings + optional `pgvector`, LuaLaTeX) that consumes the queue, structures job descriptions, evaluates eligibility, and tailors 1-page LaTeX resumes.

Each service has its own dependencies and `.env` file. There is no shared workspace at the root — the root `package.json` only spawns the two Node services.

## Commands

### Run the app

```bash
npm run dev              # root: starts backend + frontend together, opens browser (Ctrl+C to stop both)
npm run dev:backend      # backend only (tsx watch src/index.ts)
npm run dev:frontend     # frontend only (vite)
```

Dependencies are installed per-service (`npm --prefix backend install`, `npm --prefix frontend install`), and the root dev script errors if either `node_modules` is missing.

### AI worker (Python, run separately)

```bash
cd ai
pip install -r requirements.txt
python .\src\main.py       # starts the WORKERS-count process pool
python .\src\worker.py 1   # run a single worker, for debugging
```

### Frontend build & lint

```bash
cd frontend
npm run build            # tsc -b && vite build
npm run lint             # eslint .
```

There is no test suite and no test runner configured in any service (`backend`'s `npm test` is a placeholder).

## Architecture

### Data flow (the core loop)

1. Frontend `POST /api/automation/start` → backend launches scraping bots.
2. Backend drives a **local Microsoft Edge instance** via `puppeteer-core` (`utils/browserManager.ts` spawns `msedge.exe` with `--remote-debugging-port=9222` and a dedicated profile at `C:\temp\edge-debug-profile`, then connects over CDP). This reuses authenticated sessions to evade bot detection — it does **not** download Chromium.
3. Scraped jobs are written to PostgreSQL **and** their IDs pushed to the Redis stream `jobora_process` (`REDIS_CONSUMER_PROCESS`).
4. `ai/` workers consume the stream via a consumer group, run the LangGraph pipeline (`clean → structure → evaluate → select`), then update the same `jobs` row with structured JSON, `is_eligible`, and resume metadata.
5. Frontend reads processed data through the backend API for the dashboard.

The backend can also spawn the AI worker pool as a child process (`utils/aiWorkerManager.ts` runs `ai/src/main.py` and parses its stdout with regexes to track per-worker state) — the `/api/automation/ai-worker/*` routes expose start/stop/status, and pending-queue management routes sit under `/api/automation/pending-jobs/*`.

### Job status is a single enum

Every `jobs` row carries one non-null `status` (`job_status` enum, default `review_pending`) — see `JOB_STATUS_RULES.md` for the authoritative table. Status transitions are owned by different actors: the scraper inserts `review_pending`; the AI worker writes `open_to_apply` or `not_eligible`; the auto-apply bot or the user sets `applied` / `expired`. Keep these semantics consistent when touching either backend insert paths, AI persistence (`ai/src/workflow.py`), or the frontend status toggle (`PATCH /api/jobs/:jobId/status`). The canonical list lives in `backend/src/utils/constants.ts` (`JOB_STATUSES`).

### Backend

- **Raw SQL, no ORM.** PostgreSQL access goes through a `pg` connection pool (`cloud/db/pool.ts` re-exported by `cloud/db/index.ts`) with hand-written queries — analytics rely on complex aggregations that an ORM would obscure. Schema lives in `cloud/db/migrations/`.
- **Routes** (`src/routes/`) are thin handlers over DB/Redis helpers: `automation.ts` (scrape trigger + queue control + AI worker control), `eligibleJobs.ts`, `analytics.ts`, `resume.ts`. `routes/index.ts` is the single mount table under `/api`.
- **Concurrent scraping** bounded by `MAX_CONCURRENT_PORTALS` (`constants.ts`); only one automation run at a time (tracked in `utils/automationState.ts`).
- **Per-portal modules** under `job_portals/<portal>/` follow a consistent shape: `index.ts` (scraper flow), `jobIds.ts` (discover new IDs), `jobData.ts` (fetch details), `auto_apply/` (portal-specific apply flow). Add new portals in this shape.
- Portal URLs, search filters, and the company blacklist (`isBlacklistedCompany`) are centralized in `utils/constants.ts`.
- The backend uses ESM (`"type": "module"`) with `.ts` import specifiers, run through `tsx`.

### AI processor

- **Entry points:** `src/main.py` (multiprocessing pool sized by `WORKERS`) → `src/worker.py` (queue loop + Redis heartbeats + exponential backoff circuit-breaker on token exhaustion) → `src/workflow.py` (per-job DB/Redis orchestration, retries, DLQ, terminal-status guard, `raw_description`/`structured_data` preservation). External workflows run via FastAPI in `src/external_resume/service.py`.
- **Pipeline (`src/agents/`):** `eligibility/triage.py` (zero-token pre-LLM filter) → `eligibility` (clean + structure + priority role classifier `AI > MERN > Java > OTHER` + tiered hard filters in `src/config/rules_config.json` + LLM verdict) → `resume_selection` (deterministic track alignment, skipping redundant LLM calls) → `resume_evaluation` / `resume_matching` / `selection_probability` → `resume_optimization` (top-4 project selection, deterministic-first 1-page LuaLaTeX condensation, max 1 repair pass, `src/resume/grounding_verifier.py` check, plateau early-stopping, max 2 attempts).
- **Resume reuse & embeddings (`src/matching/`):** `embeddings.py` uses local instruction-aware `Qwen/Qwen3-Embedding-0.6B` (1024-dim via `sentence_transformers`, \$0 API cost), and `reuse_index.py` runs `pgvector` HNSW cosine search on `resume_embeddings` (run `python src/matching/backfill.py` to index existing PDFs) before falling back to scanning `resumes/` with LRU-cached `pypdf` extraction.
- **Native multi-provider LLM gateway (`src/llm/`):** Zero LangChain wrappers. Three cached native adapters — `gemini` (`google-genai`), `openai_compat` (`openai` SDK covering Groq, Hugging Face Router, OVHcloud, and custom OpenAI-compatible proxies), and `anthropic` (`anthropic` SDK) — configured in `src/config/llm_config.json` with `task_tiers` (`fast`/`balanced`/`quality`), Pydantic v2 `generate_structured()`, Redis-shared key rotation & `Retry-After` cooldowns (`key_manager.py`), and usage telemetry (`usage_logger.py` → `llm_usage_logs`).
- **Database pooling:** `src/utils/db.py` provides a process-wide `ThreadedConnectionPool` used by workers, FastAPI workflows, and usage logging. Apply SQL migrations in `backend/src/cloud/db/migrations/` (`001`–`004`).
- **Candidate data is code input, not constants:** `ai/profile/Dhiraj_Karangale_Profile.md`, `ai/profile/Resume_Creation_Rules.md`, the three `Resume_DhirajKarangale_*.txt` LaTeX templates, and `src/utils/rules_config.json` all drive eligibility and resume tailoring. Resume track selection is verified against actual template file *content* (`utils/profile_parser.py`), never filenames.
- **Queue resilience:** consumer group `<stream>_group`, `XAUTOCLAIM` reclaims abandoned messages, transient failures retry up to `MAX_JOB_RETRIES = 3` (`<stream>:retries`) before moving to `<stream>:dlq`.

### Frontend

- **All backend calls live in `src/api/`**: `constants.ts` holds the endpoint map (`ENDPOINTS` + `getApiUrl` against `VITE_SERVER_URL`) and `queries.ts` holds the React Query hooks. Add a new endpoint in both places rather than calling `axios` from components.
- Page-based feature modules in `src/pages/` (`eligible-jobs`, `analytics`, `job-finder`) each own their sub-components; shared layout and shadcn/ui primitives are in `src/components/` (`components.json` configures shadcn). `src/lib/` holds utilities (e.g. `cn`), `src/types/` shared types.

## Environment

Every service reads its own `.env` (none are committed). Required sets, in brief:

- `backend`: `PORT` (2402), `DB_HOST/NAME/USER/PASSWORD/PORT`, `REDIS_URL`, `REDIS_CONSUMER_PROCESS`.
- `frontend`: `VITE_SERVER_URL` (must match the backend port).
- `ai`: `DB_*`, `REDIS_URL`, `REDIS_CONSUMER_PROCESS`, `REDIS_CHECK_RATE`, `WORKERS`, at least one LLM key (`FREE_LLM_API_KEY`, `GEMINI_API_KEY`, `GROQ_API_KEY`, `HF_TOKENS`); optional `ENABLE_RESUME_CREATION`, `GENERATED_RESUMES_DIR`, `LLM_PROVIDER_PRIORITY`, `LLM_TIMEOUT_SECONDS`.

The AI worker defaults to a local Free LLM API at `http://127.0.0.1:31415/v1/chat/completions`; configure at least one cloud provider if that endpoint isn't running.

## Conventions

- `backend/` and `frontend/` are strict TypeScript; `ai/` is plain Python with `src/` on `sys.path`, so intra-package imports are written as `from graphs.graph import ...`, not `from src.graphs...`.
- Prefer deterministic parsing/cleaning over LLM calls where a rule can do the job (see `_deterministic_clean_jd`, `role_classifier.py`, `resume_selector.py` fallbacks) — LLMs are used only where judgment is genuinely required.
- Rules and thresholds belong in config/data files (`constants.ts`, `rules_config.json`, `src/llm/config.json`, `Resume_Creation_Rules.md`), not inline in logic.
- Windows-targeted tooling is assumed: `msedge.exe` paths, `C:\temp\edge-debug-profile`, `pytinytex`/`lualatex` for resume compilation.
