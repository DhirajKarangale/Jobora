# Jobora AI Engine & Multi-Agent Service

## What is this?

The `ai/` directory houses Jobora's Python AI backend, which runs in **three distinct runtime modes** over a shared multi-agent core (`AgentCoordinator`) and centralized profile store (`../profile/`):

1. **Job Queue Worker Pool (`src/main.py` → `src/worker.py` → `src/workflow.py`):** Consumes scraped job postings from Redis Streams, performs pre-LLM triage and tiered eligibility evaluation, selects the best content-verified resume track (`AI`, `MERN`, or `Java`), scores fit (`v2.1`), optionally reuses indexed PDFs via `pgvector`, and builds grounded **1-page ATS-safe LuaLaTeX PDF resumes**. Runs with `JOBORA_EMBEDDING_WORKER=0` so it never loads the local embedding model.
2. **Dedicated Resume Embedding Worker Pool (`src/embedding_main.py` → `src/embedding_worker.py`):** Isolated worker pool (`1`–`8` parallel processes configured via Redis `ai:embeddings:config` or `EMBEDDING_WORKERS`) authorized with `JOBORA_EMBEDDING_WORKER=1` to load `Qwen/Qwen3-Embedding-0.6B` and upsert 1024-dim cosine vectors into PostgreSQL `pgvector` (`resume_embeddings`).
3. **FastAPI Microservice (`src/external_resume/service.py`, default port `2405`):** Serves concurrent on-demand **External Resume Creation workflows** (`/workflows/*`), **Centralized Job Validation** (`/jobs/validate`), **Question Answering** (`/qa/*`), **Outreach Email Generation** (`/email/*`), and **Profile Management Chat** (`/profile-chat/*`). Runs with `JOBORA_EMBEDDING_WORKER=0`.

## Technologies Used

- **Python (`multiprocessing`, `ThreadPoolExecutor`):** Concurrent job queue workers, isolated embedding workers, and FastAPI background workflow execution.
- **Custom Multi-Agent Architecture (`src/agents/`):** Message-routed `AgentCoordinator` orchestrating `LLMProviderAgent`, `JobEligibilityAgent`, `ResumeSelectionAgent`, `ResumeMatchingAgent`, `SelectionProbabilityAgent`, `ResumeCreationAgent`, `ResumeEvaluationAgent`, and `ResumeOptimizationAgent`.
- **FastAPI & Uvicorn:** Local HTTP service (`127.0.0.1:2405`) auto-started by the Node.js backend.
- **Multi-Provider LLM Router (`src/llm/`):** Unified adapter system with task tiers (`fast`, `balanced`, `quality`), key rotation, secret redaction, timeout caps, and DB usage logging (`llm_usage_logs`). Configured in [`src/config/llm_config.json`](./src/config/llm_config.json) with **14 enabled providers** (`gemini`, `groq`, `huggingface`, `vaaya`, `openrouter`, `bazaarlink`, `agnes`, `kenari`, `nararouter`, `sealion`, `clod`, `inferbase`, `tokenreply`, `horde`) plus `anthropic` (disabled by default).
- **Redis Streams:** Reliable consumer groups, `XAUTOCLAIM` abandoned-job recovery, bounded retries, Dead-Letter Queues (`<stream>:dlq`), worker heartbeats, embedding queue (`jobora_embeddings`), and embedding config/status hashes.
- **PostgreSQL (`psycopg2`) + `pgvector`:** Threaded connection pool, raw JD + JSONB `structured_data`, scoring diagnostics (`v2.1`), `application_outcomes`, LLM telemetry, and HNSW semantic resume embeddings.
- **Sentence Transformers:** Local instruction-aware embeddings (`Qwen/Qwen3-Embedding-0.6B`, 1024-dim cosine) isolated in `embedding_worker.py` via `src/matching/`.
- **PyTinyTeX (`lualatex`) & `pypdf`:** Compiles tailored LaTeX templates into strict 1-page PDFs and validates source and extracted PDF text against [`../profile/rules/resume_creation_rules.md`](../profile/rules/resume_creation_rules.md) and [`../profile/rules/resume_layout_rules.json`](../profile/rules/resume_layout_rules.json).
- **Pydantic v2 / `pydantic-settings`:** Typed configuration, structured LLM output schemas, and Profile Chat operation specs.

## Directory Structure

```text
ai/
├── README.md
├── requirements.txt
├── resumes/                                 # Generated 1-page PDFs (including external/)
├── tests/                                   # Pytest suite (9 test modules)
└── src/
    ├── main.py                              # Multi-process job queue worker pool launcher
    ├── worker.py                            # Job worker loop, heartbeats, circuit-breaker backoff
    ├── workflow.py                          # Per-job DB/Redis orchestration, retries, & DLQ handling
    ├── embedding_main.py                    # Multi-process dedicated embedding worker pool launcher
    ├── embedding_worker.py                  # Embedding queue consumer, PDF extraction, & pgvector upsert
    ├── profile_store/                       # Single-source-of-truth loader, validator, grounding, & exporter for ../profile/
    ├── agents/
    │   ├── core/                            # BaseAgent, config, context, messages, protocols, registry
    │   ├── coordinator/coordinator.py       # Central AgentCoordinator & message bus
    │   ├── llm_provider/                    # LLM completion agent wrapper
    │   ├── eligibility/                     # Pre-LLM triage, hard filters, prompts, & eligibility agent
    │   ├── resume_selection/                # Track selection agent & deterministic fallback
    │   ├── resume_matching/                 # 7-dimension JD matching agent & matcher
    │   ├── selection_probability/           # Deterministic orthogonal shortlisting estimator
    │   ├── resume_creation/                 # Resume creation orchestration agent
    │   ├── resume_evaluation/               # Evaluation loop agent
    │   └── resume_optimization/             # Slot tailoring, evidence library, reuse checker,
    │                                        # LuaLaTeX compiler, rules validator, re-eval, & atomic storage
    ├── config/
    │   ├── settings.py                      # Pydantic v2 runtime settings loader
    │   ├── agents.json                      # Per-agent enablement, options, & default pipeline
    │   ├── llm_config.json                  # Provider priority, task tiers, models, & limits
    │   └── hf_models.json                   # Hugging Face model catalog
    ├── external_resume/
    │   ├── service.py                       # FastAPI app (/health, /workflows/*, /jobs/validate, /qa/*, /email/*, /profile-chat/*)
    │   ├── job_validator.py                 # Centralized eligibility/selection/matching/probability validation
    │   ├── workflow_runner.py               # Approval-gated external JD workflow runner + callbacks
    │   └── repository.py                    # PostgreSQL persistence for resume_creation_workflows
    ├── profile_chat/
    │   ├── router.py                        # /profile-chat/message & /profile-chat/apply endpoints
    │   ├── agent.py                         # LLM-orchestrated Q&A, modify, confirm, cancel, & clarify agent
    │   ├── context.py                       # Dynamic unredacted live profile context builder for the owner
    │   ├── operations.py                    # Operation schemas, JSON-path helpers, & sensitivity classifier
    │   ├── impact.py                        # Deterministic cross-file dependency sync & reference scanner
    │   └── executor.py                      # Dry-run diff planner, atomic writes, rollback, & readback verifier
    ├── question_answering/
    │   ├── router.py                        # /qa/process-jd & /qa/answer endpoints
    │   ├── jd_processor.py                  # Deterministic JD cleanup & extraction
    │   ├── profile_context.py               # Ranked JD-aware profile builder & question classifier
    │   └── answerer.py                      # Concise, factual, human-sounding Q&A generator
    ├── email_generator/
    │   ├── router.py                        # /email/generate endpoint
    │   ├── profile_context.py               # Email profile context & disallowed term checks
    │   ├── resume_suggester.py              # Suggests matching resume track for outreach JD
    │   └── generator.py                     # Natural outreach email generator & detail extractor
    ├── llm/
    │   ├── config.py                        # Config & env loader (mtime-cached, comma/newline key parsing)
    │   ├── errors.py                        # Error classification & secret redaction
    │   ├── key_manager.py                   # Round-robin key rotation & exhaustion tracking
    │   ├── manager.py                       # Central LLMManager router & complete_llm helper
    │   ├── models.py                        # Request/response dataclasses & exceptions
    │   ├── usage_logger.py                  # Persistent llm_usage_logs DB telemetry
    │   └── providers/                       # gemini, groq, huggingface, anthropic, openai_compat adapters
    ├── matching/
    │   ├── embeddings.py                    # Qwen3-Embedding-0.6B loader (guarded by JOBORA_EMBEDDING_WORKER=1)
    │   ├── reuse_index.py                   # pgvector HNSW resume index & Redis status heartbeats
    │   └── backfill.py                      # CLI to backfill existing 1-page PDFs into pgvector
    ├── resume/
    │   └── grounding_verifier.py            # Blocks fabricated metrics, tools, employers, & dates
    ├── schemas/
    │   └── llm_outputs.py                   # Pydantic schemas for structured LLM outputs
    ├── shared/
    │   ├── scoring_config.py                # Single source of truth for v2.1 weights & thresholds
    │   ├── resume_models.py                 # Shared resume dataclasses & tier helpers
    │   ├── resume_analysis.py               # Section parsing & deterministic keyword overlap
    │   ├── resume_filters.py                # Direct apply link & ignored link filters
    │   ├── role_classifier.py               # Profile-driven role & location classifier
    │   ├── job_parsing.py                   # Role/token parsing helpers
    │   └── experience.py                    # Experience range extraction & normalization
    ├── scripts/
    │   ├── verify_llm_models.py             # Live smoke-test CLI for configured LLM providers/models
    │   └── calibrate_probability.py         # Offline Platt/logistic calibration from application_outcomes
    └── utils/
        ├── db.py                            # ThreadedConnectionPool & CRUD helpers
        ├── redis.py                         # Job queue Redis Streams consumer group, XAUTOCLAIM, retries, DLQ
        ├── embedding_redis.py               # Embedding queue Redis Streams producer/consumer & config helpers
        ├── parser.py                        # Resilient JSON extraction/repair
        ├── latex_cleaner.py                 # LaTeX macro unwrapper -> compact plain text
        └── profile_parser.py                # Content-verified template discovery & profile parsing
```

## How It Works

### 1. Job Queue Pipeline (`src/main.py` → `src/worker.py` → `src/workflow.py`)
1. **Consume & Recover:** Workers read from `REDIS_CONSUMER_PROCESS` using consumer group `<stream>_group`, reclaim abandoned pending jobs idle `>= REDIS_CLAIM_MIN_IDLE_MS` (default `600000` ms in `utils/redis.py`; `settings.py` defines `180000`), and publish heartbeats to `ai:worker:<id>:<pid>:state`.
2. **Eligibility & Track Selection:** Runs conservative zero-token pre-LLM triage (`eligibility/triage.py`), classifies roles dynamically from [`../profile/rules/tracks.json`](../profile/rules/tracks.json), applies tiered hard filters from [`../profile/rules/job_rules.json`](../profile/rules/job_rules.json), evaluates eligible candidates via LLM, and maps `fit_resume` to content-verified templates.
3. **Matching, Probability & Resume Creation:** Uses [`shared/scoring_config.py`](./src/shared/scoring_config.py) (`SCORING_VERSION = "v2.1"`, `PROBABILITY_MODEL_VERSION = "heuristic_v2.1"`): 7-dimension weighted JD match (`mandatory_skills` 0.35, `experience_years` 0.15, `responsibilities_alignment` 0.15, `projects_practical_depth` 0.10, `domain_knowledge` 0.10, `preferred_qualifications` 0.10, `required_qualifications` 0.05), smooth piecewise-linear mandatory-coverage ceiling, orthogonal deterministic `selection_probability` (`"heuristic_uncalibrated"` until calibrated with real `application_outcomes`), optional `pgvector` reuse, and up to `max_optimization_attempts` (from `workflow_policies.json`, default `3`) LuaLaTeX build attempts.
4. **Persist, Retry & Backoff:** Saves `raw_description`, JSONB `structured_data`, eligibility, scoring diagnostics, and resume metadata to PostgreSQL. Enqueues created PDFs to `REDIS_EMBEDDING_STREAM`. Failed jobs retry before moving to `<stream>:dlq`. On `AllTokensExhaustedException`, the job is requeued and the worker pauses with exponential backoff (`LLM_EXHAUSTED_BACKOFF_BASE_S` to `LLM_EXHAUSTED_BACKOFF_MAX_S`).

### 2. Dedicated Embedding Pipeline (`src/embedding_main.py` → `src/embedding_worker.py`)
- Reads resume paths from `REDIS_EMBEDDING_STREAM` (default `jobora_embeddings`) with worker count read from Redis hash `ai:embeddings:config` (`max_workers`, clamped `1`–`8`, falling back to `EMBEDDING_WORKERS`).
- Extracts PDF text via `load_pdf_resume_text`, generates 1024-dim normalized vectors using `Qwen/Qwen3-Embedding-0.6B` (`matching/embeddings.py`), and upserts into `resume_embeddings`.
- Retries up to `EMBEDDING_MAX_RETRIES` (default `3`) before moving to `<stream>:dlq`, and publishes heartbeats to `ai:embedding-worker:<id>:<pid>:state`.

### 3. Profile Management Chat (`src/profile_chat/`)
- **Live unredacted context (`context.py`):** Gives the authenticated profile owner full access to `core/*.json`, `rules/*`, active `templates/resume/*.tex`, and live created PDFs from disk/DB.
- **Deterministic cross-file sync (`impact.py`):** Automatically expands planned edits to maintain invariants — e.g. `availability` (`notice_period_days` ↔ `is_immediate_joiner`), `compensation_current` 3-way split, `expected_ctc` LPA ↔ INR ↔ Q&A range, phone/location/URL/name parity across `.tex` templates, `owned_skills` ↔ `known_non_owned_skills` conflicts & dangling `skill_ids`, `default_lengths` template parity, `meta.last_verified` bumps, and `generated/profile_summary.md` regeneration.
- **Safety & confirmation (`operations.py`, `executor.py`):** Enforces sensitivity classification (`normal`, `sensitive`, `destructive`) independent of the LLM, stages dry-run before/after diffs, writes atomically with rollback on failure, performs readback verification, and re-runs `profile_store.validator`.

### 4. FastAPI Endpoints (`src/external_resume/service.py`)

Protected by optional `X-Internal-Token` header matching `EXTERNAL_RESUME_AUTH_TOKEN`:

- `GET /health` — Active/queued thread pool stats (`maxWorkers`, `activeWorkers`, `queuedTasks`).
- `POST /workflows/start` (202) — Queue an external JD resume creation workflow.
- `POST /workflows/resume` (202) — Resume an approved workflow (with optional `profile_name` override).
- `POST /jobs/validate` — Run `JobEligibilityAgent`, `ResumeSelectionAgent`, `ResumeMatchingAgent`, and `SelectionProbabilityAgent` against a JD (supports `deterministic_only`).
- `POST /qa/process-jd` — Deterministically clean and extract structured metadata from a JD for Q&A sessions.
- `POST /qa/answer` — Generate a concise, factual, JD-grounded application answer.
- `POST /email/generate` — Extract job/recruiter details, suggest a resume track, and generate an outreach email.
- `POST /profile-chat/message` — Process a Profile Chat turn (answer, clarify, confirm, cancel, or plan/apply modifications).
- `POST /profile-chat/apply` — Execute stored proposal operations after explicit user confirmation.

---

## How to Run

### 1. Install Dependencies

Navigate to `ai/` and install Python packages:

```bash
pip install -r requirements.txt
```

> **Note:** On the first PDF build, `pytinytex` automatically downloads TinyTeX and installs required LuaLaTeX packages using a cross-process lock file.

### 2. Configure Environment Variables

Create `.env` in `ai/`:

```env
# PostgreSQL Configuration (Required)
DB_HOST=localhost
DB_NAME=jobora
DB_USER=postgres
DB_PASSWORD=secret
DB_PORT=5432
# DB_SSLMODE=require                  # Optional (e.g. for managed Postgres)
# DB_POOL_MIN=1                       # Optional pool minimum size
# DB_POOL_MAX=8                       # Optional pool maximum size

# Redis Configuration (Required for workers)
REDIS_URL=redis://localhost:6379/0
REDIS_CONSUMER_PROCESS=jobora_process
REDIS_CHECK_RATE=2000                 # XREADGROUP block/poll interval in ms (> 0)
# REDIS_CLAIM_MIN_IDLE_MS=600000      # XAUTOCLAIM idle threshold in ms (default: 600000 in utils/redis.py)
# REDIS_SSL_CERT_REQS=required        # Optional TLS setting when using rediss:// (e.g. none)

# Job Queue Worker Pool (Required for src/main.py)
WORKERS=4

# Dedicated Resume Embedding Worker Pool (Optional)
# REDIS_EMBEDDING_STREAM=jobora_embeddings
# EMBEDDING_WORKERS=1                 # Fallback when Redis ai:embeddings:config is unset (1–8)
# EMBEDDING_CHECK_RATE_MS=2000
# EMBEDDING_CLAIM_MIN_IDLE_MS=300000
# EMBEDDING_MAX_RETRIES=3
# JOBORA_EMBEDDING_WORKER=0           # Set automatically to 1 by embedding_worker.py, 0 by others

# External Resume / Validation / Q&A / Email / Profile Chat FastAPI Service (Optional)
# EXTERNAL_RESUME_SERVICE_PORT=2405
# EXTERNAL_RESUME_MAX_WORKERS=4
# EXTERNAL_RESUME_AUTH_TOKEN=         # Shared secret validated against X-Internal-Token
# NODE_CALLBACK_URL=                  # Backend callback URL for workflow progress events

# Profile Store Override (Optional; defaults to ../profile)
# JOBORA_PROFILE_DIR=

# LLM Providers (Configure at least one; priority & models in src/config/llm_config.json)
GEMINI_API_KEY=your_gemini_key
GROQ_API_KEY=your_groq_key
HF_TOKENS=your_hf_token
# Also supported via src/config/llm_config.json:
# OPENROUTER_API_KEY, VAAYA_API_KEY, BAZAARLINK_API_KEY, KENARI_API_KEY,
# AGNES_AI_API_KEY, NARAROUTER_API_KEY, SEALION_API_KEY, CLOD_API_KEY,
# INFERBASE_API_KEY, TOKENREPLY_API_KEY, Horde_API_KEY, ANTHROPIC_API_KEY
# LLM_PROVIDER_PRIORITY=gemini,groq,huggingface
# LLM_TIMEOUT_SECONDS=60
# LLM_CONFIG_PATH=./src/config/llm_config.json
# AGENT_CONFIG_PATH=./src/config/agents.json
# LLM_EXHAUSTED_BACKOFF_BASE_S=30
# LLM_EXHAUSTED_BACKOFF_MAX_S=300

# Feature Flags & Paths (Optional — defaults come from profile/rules/workflow_policies.json where applicable)
# ENABLE_RESUME_CREATION=true
# REQUIRE_DIRECT_APPLY_LINK=false
# REUSE_EXISTING_RESUMES=false
# PROCESS_INELIGIBLE_RESUMES=false
# ENABLE_LLM_USAGE_DB_LOG=true
# ENABLE_EMBEDDINGS=true
# EMBEDDING_MODEL_NAME=Qwen/Qwen3-Embedding-0.6B
# ENABLE_LLM_GROUNDING_CHECK=false
# GENERATED_RESUMES_DIR=./resumes
```

### 3. Configure Candidate Profile & Rules

All personal data, career evidence, job-selection rules, resume rules/templates, auto-apply rules, communication policies, and workflow flags live in [`../profile/`](../profile/README.md) (loaded via [`src/profile_store/`](./src/profile_store/)).

Run validation and export from the repo root:

```bash
npm run profile:validate
npm run profile:export
```

### 4. Run Services, Utilities & Tests

```bash
# Start multi-process Redis job queue worker pool
python .\src\main.py

# Run a single job worker directly for debugging
python .\src\worker.py 1

# Start dedicated resume embedding worker pool (normally managed from Automation UI)
python .\src\embedding_main.py

# Start the FastAPI microservice standalone (normally auto-started by backend/)
python .\src\external_resume\service.py

# Backfill existing 1-page PDF resumes into PostgreSQL pgvector
python .\src\matching\backfill.py

# Smoke-test configured LLM providers and models
python .\src\scripts\verify_llm_models.py

# Calibrate Selection Probability from application_outcomes (offline)
python .\src\scripts\calibrate_probability.py --dry-run

# Run pytest suite (9 test files under ai/tests/)
pytest
```

Test modules in `ai/tests/`: `test_evidence_and_grounding.py`, `test_external_resume_workflow.py`, `test_job_validation.py`, `test_llm_providers.py`, `test_matching_and_pipeline.py`, `test_profile_chat.py`, `test_profile_store.py`, `test_question_answering.py`, and `test_scoring_v2.py`.

---

> *Note: This system is not perfect and is still evolving.*

<br/>

<div align="right">
  <strong>-DK-</strong>
</div>
