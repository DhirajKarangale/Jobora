# Jobora AI Engine & Multi-Agent Service

## What is this?

The `ai/` directory houses Jobora's Python AI backend, which runs in two modes over a shared multi-agent core (`AgentCoordinator`):

1. **Queue Worker Pool (`src/main.py` → `src/worker.py` → `src/workflow.py`):** Consumes scraped job postings from Redis Streams, performs pre-LLM triage and tiered eligibility evaluation, selects the best content-verified resume track (`AI`, `MERN`, or `Java`), scores fit (`v2.0`), optionally reuses indexed PDFs via `pgvector`, and builds grounded **1-page ATS-safe LuaLaTeX PDF resumes**.
2. **FastAPI Microservice (`src/external_resume/service.py`, default port `2405`):** Serves concurrent on-demand **External Resume Creation workflows**, **Question Answering** (`/qa/*`), and **Recruiter Email Generation** (`/email/*`) to the Node.js backend.

## Technologies Used

- **Python (`multiprocessing`, `ThreadPoolExecutor`):** Concurrent queue workers and FastAPI background workflow execution.
- **Custom Multi-Agent Architecture (`src/agents/`):** Message-routed `AgentCoordinator` orchestrating specialized agents (`LLMProviderAgent`, `JobEligibilityAgent`, `ResumeSelectionAgent`, `ResumeMatchingAgent`, `SelectionProbabilityAgent`, `ResumeCreationAgent`, `ResumeEvaluationAgent`, `ResumeOptimizationAgent`).
- **FastAPI & Uvicorn:** Local HTTP service (`127.0.0.1:2405`) auto-started by the Node.js backend.
- **Multi-Provider LLM Router (`src/llm/`):** Unified adapter system with task tiers (`fast`, `balanced`, `quality`), key rotation, secret redaction, timeout caps, and DB usage logging (`llm_usage_logs`). Supports **Gemini**, **Groq**, **Hugging Face Inference**, **Anthropic** (disabled by default), and free OpenAI-compatible providers configured in [`src/config/llm_config.json`](./src/config/llm_config.json).
- **Redis Streams:** Reliable consumer groups, `XAUTOCLAIM` abandoned-job recovery, bounded retries (`MAX_JOB_RETRIES = 3`), Dead-Letter Queue (`<stream>:dlq`), worker heartbeats, and embedding status keys.
- **PostgreSQL (`psycopg2`) + `pgvector`:** Threaded connection pool, raw JD + JSONB `structured_data` persistence, scoring diagnostics, LLM telemetry, and HNSW semantic resume embeddings.
- **Sentence Transformers:** Local embeddings (`Qwen/Qwen3-Embedding-0.6B`, 1024-dim cosine) via `src/matching/`.
- **PyTinyTeX (`lualatex`) & `pypdf`:** Compiles tailored LaTeX templates to strict 1-page PDFs and validates source and extracted PDF text against [`profile/Resume_Creation_Rules.md`](./profile/Resume_Creation_Rules.md).
- **Pydantic v2 / `pydantic-settings`:** Typed configuration and LLM output schemas.

## Directory Structure

```text
ai/
├── README.md
├── requirements.txt
├── profile/
│   ├── Dhiraj_Karangale_Profile.md        # Master candidate profile, experience, & project catalog
│   ├── Resume_Creation_Rules.md           # Strict LuaLaTeX formatting, length, & safety rules
│   ├── Resume_DhirajKarangale_AI.txt      # Base LuaLaTeX template (AI track)
│   ├── Resume_DhirajKarangale_MERN.txt    # Base LuaLaTeX template (MERN track)
│   └── Resume_DhirajKarangale_Java.txt    # Base LuaLaTeX template (Java track)
├── resumes/                               # Generated 1-page PDFs (including external/)
├── tests/                                 # Pytest suite (grounding, workflows, LLM providers, scoring, Q&A)
└── src/
    ├── main.py                            # Multi-process worker pool launcher
    ├── worker.py                          # Worker loop, Redis heartbeats, circuit-breaker backoff
    ├── workflow.py                        # Per-job DB/Redis orchestration, retries, & DLQ handling
    ├── agents/
    │   ├── core/                          # BaseAgent, config, context, messages, protocols, registry
    │   ├── coordinator/coordinator.py     # Central AgentCoordinator & message bus
    │   ├── llm_provider/                  # LLM completion agent wrapper
    │   ├── eligibility/                   # Pre-LLM triage, hard filters, prompts, & eligibility agent
    │   ├── resume_selection/              # Track selection agent & deterministic fallback
    │   ├── resume_matching/               # 7-dimension JD matching agent & matcher
    │   ├── selection_probability/         # Deterministic orthogonal shortlisting estimator
    │   ├── resume_creation/               # Resume creation orchestration agent
    │   ├── resume_evaluation/             # Evaluation loop agent
    │   └── resume_optimization/           # Slot tailoring, evidence library, reuse checker,
    │                                      # LuaLaTeX compiler, rules validator, re-eval, & atomic storage
    ├── config/
    │   ├── settings.py                    # Pydantic v2 runtime settings loader
    │   ├── agents.json                    # Per-agent enablement, options, & default pipeline
    │   ├── llm_config.json                # Provider priority, task tiers, models, & limits
    │   ├── hf_models.json                 # Hugging Face model catalog
    │   ├── rules_config.json              # Tiered experience, location, domain, stack, & alias rules
    │   └── evidence_library.json          # Verified candidate evidence catalog
    ├── external_resume/
    │   ├── service.py                     # FastAPI app (/health, /workflows/*, /qa/*, /email/*)
    │   ├── workflow_runner.py             # Approval-gated external JD workflow runner + callbacks
    │   └── repository.py                  # PostgreSQL persistence for resume_creation_workflows
    ├── question_answering/
    │   ├── router.py                      # /qa/process-jd & /qa/answer endpoints
    │   ├── jd_processor.py                # Deterministic JD cleanup & extraction
    │   ├── profile_context.py             # Ranked JD-aware profile builder & question classifier
    │   └── answerer.py                    # Concise, factual, human-sounding Q&A generator
    ├── email_generator/
    │   ├── router.py                      # /email/generate endpoint
    │   ├── profile_context.py             # Email profile context & disallowed term checks
    │   ├── resume_suggester.py            # Suggests matching resume track for outreach JD
    │   └── generator.py                   # Natural outreach email generator & detail extractor
    ├── llm/
    │   ├── config.py                      # Config & env loader (mtime-cached)
    │   ├── errors.py                      # Error classification & secret redaction
    │   ├── key_manager.py                 # Round-robin key rotation & exhaustion tracking
    │   ├── manager.py                     # Central LLMManager router & complete_llm helper
    │   ├── models.py                      # Request/response dataclasses & exceptions
    │   ├── usage_logger.py                # Persistent llm_usage_logs DB telemetry
    │   └── providers/                     # gemini, groq, huggingface, anthropic, openai_compat adapters
    ├── matching/
    │   ├── embeddings.py                  # Qwen3-Embedding-0.6B embedding loader
    │   ├── reuse_index.py                 # pgvector HNSW resume index & Redis status heartbeats
    │   └── backfill.py                    # CLI to backfill existing 1-page PDFs into pgvector
    ├── resume/
    │   └── grounding_verifier.py          # Blocks fabricated metrics, tools, employers, & dates
    ├── schemas/
    │   └── llm_outputs.py                 # Pydantic schemas for structured LLM outputs
    ├── shared/
    │   ├── scoring_config.py              # Single source of truth for v2.0 weights & thresholds
    │   ├── resume_models.py               # Shared resume dataclasses & tier helpers
    │   ├── resume_analysis.py             # Section parsing & deterministic keyword overlap
    │   ├── resume_filters.py              # Direct apply link & ignored link filters
    │   ├── role_classifier.py             # AI > MERN > Java > OTHER role & location classifier
    │   ├── job_parsing.py                 # Role/token parsing helpers
    │   └── experience.py                  # Experience range extraction & normalization
    ├── scripts/
    │   ├── verify_llm_models.py           # Live smoke-test CLI for configured LLM providers/models
    │   └── calibrate_probability.py       # Offline Platt/logistic calibration from application_outcomes
    └── utils/
        ├── db.py                          # ThreadedConnectionPool & CRUD helpers
        ├── redis.py                       # Redis Streams consumer group, XAUTOCLAIM, retries, DLQ
        ├── parser.py                      # Resilient JSON extraction/repair
        ├── latex_cleaner.py               # LaTeX macro unwrapper -> compact plain text
        └── profile_parser.py              # Content-verified template discovery & profile parsing
```

## How It Works

### Job Queue Pipeline

1. **Consume & Recover ([`worker.py`](./src/worker.py), [`utils/redis.py`](./src/utils/redis.py)):**
   Workers read from `REDIS_CONSUMER_PROCESS` using consumer group `<stream>_group`, reclaim abandoned pending jobs idle `>= REDIS_CLAIM_MIN_IDLE_MS` (default `600000` ms) via `XAUTOCLAIM`, and publish heartbeats to `ai:worker:<id>:<pid>:state`.
2. **Eligibility & Track Selection (`JobEligibilityAgent`, `ResumeSelectionAgent`):**
   - Runs conservative zero-token pre-LLM triage (`eligibility/triage.py`) to reject obvious non-target titles/seniority/high-YOE postings.
   - Classifies roles in priority order `AI` > `MERN` > `Java` > `OTHER` and applies tiered hard filters from [`src/config/rules_config.json`](./src/config/rules_config.json).
   - Evaluates eligible candidates with an LLM and maps `fit_resume` to actual template content via [`utils/profile_parser.py`](./src/utils/profile_parser.py).
3. **Matching, Probability & Resume Creation (`ResumeMatchingAgent`, `SelectionProbabilityAgent`, `ResumeOptimizationAgent`):**
   - Uses [`shared/scoring_config.py`](./src/shared/scoring_config.py) (`SCORING_VERSION = "v2.0"`): 7-dimension weighted JD match (`TARGET_MATCH_SCORE = 92.0`, `AUTO_ACCEPT_MATCH_SCORE = 95.0`, `MAX_OPTIMIZATION_ATTEMPTS = 3`).
   - Computes orthogonal, deterministic `selection_probability` (`"heuristic_uncalibrated"` until calibrated against real `application_outcomes`).
   - Optionally skips non-direct portal links (`REQUIRE_DIRECT_APPLY_LINK=true`) and checks existing 1-page PDFs (`REUSE_EXISTING_RESUMES=true`) backed by the `pgvector` HNSW index (`>= 95%` direct reuse, `90–95%` LLM verify).
   - Tailors LaTeX slots against candidate profile/evidence, checks grounding (`grounding_verifier.py`), compiles 1-page PDFs via PyTinyTeX (`lualatex`), and saves atomically to `resumes/`.
4. **Persist, Retry & Backoff ([`workflow.py`](./src/workflow.py), [`worker.py`](./src/worker.py)):**
   Saves `raw_description`, JSONB `structured_data`, eligibility, scoring diagnostics, and resume metadata to PostgreSQL. Failed jobs retry up to `3` times before moving to `<stream>:dlq`. On `AllTokensExhaustedException`, the job is requeued and the worker pauses with exponential backoff (`LLM_EXHAUSTED_BACKOFF_BASE_S` to `LLM_EXHAUSTED_BACKOFF_MAX_S`).

### FastAPI Endpoints (`src/external_resume/service.py`)

Protected by optional `X-Internal-Token` header matching `EXTERNAL_RESUME_AUTH_TOKEN`:

- `GET /health` — Active/queued thread pool stats.
- `POST /workflows/start` (202) — Queue an external JD resume creation workflow.
- `POST /workflows/resume` (202) — Resume an approved workflow (with optional `profile_name` override).
- `POST /qa/process-jd` — Clean and extract structured metadata from a JD for Q&A sessions.
- `POST /qa/answer` — Generate a concise, factual, JD-grounded application answer.
- `POST /email/generate` — Extract job/recruiter details, suggest a resume track, and generate an outreach email.

---

## How to Run

### 1. Install Dependencies

Navigate to `ai/` and install Python packages:

```bash
pip install -r requirements.txt
```

> **Note:** On the first PDF build, `pytinytex` automatically downloads TinyTeX and installs required LuaLaTeX packages (`tex-gyre`, `lua-ul`, `titlesec`, `enumitem`, `babel-english`, `fontspec`, `xcolor`, `geometry`, `hyperref`, `luatexbase`, `luaotfload`) using a cross-process lock file (`~/.pytinytex.install.lock`).

### 2. Configure Environment Variables

Create `.env` in `ai/`:

```env
# PostgreSQL Configuration (Required)
DB_HOST=localhost
DB_NAME=jobora
DB_USER=postgres
DB_PASSWORD=secret
DB_PORT=5432
# DB_SSLMODE=require                  # Optional (e.g. for managed Postgres like Neon)
# DB_POOL_MIN=1                       # Optional pool minimum size
# DB_POOL_MAX=8                       # Optional pool maximum size

# Redis Configuration (Required for worker pool)
REDIS_URL=redis://localhost:6379/0
REDIS_CONSUMER_PROCESS=jobora_process
REDIS_CHECK_RATE=2000                 # XREADGROUP block/poll interval in ms (> 0)
# REDIS_CLAIM_MIN_IDLE_MS=600000      # XAUTOCLAIM idle threshold in ms (default: 600000 in redis.py)
# REDIS_SSL_CERT_REQS=required        # Optional TLS setting when using rediss:// (e.g. none)

# Worker Pool Configuration (Required for src/main.py)
WORKERS=4

# External Resume / Q&A / Email FastAPI Service (Optional)
# EXTERNAL_RESUME_SERVICE_PORT=2405
# EXTERNAL_RESUME_MAX_WORKERS=4
# EXTERNAL_RESUME_AUTH_TOKEN=         # Shared secret validated against X-Internal-Token
# NODE_CALLBACK_URL=                  # Backend callback URL for workflow progress events

# LLM Providers (Configure at least one; priority defined in src/config/llm_config.json)
GEMINI_API_KEY=your_gemini_key
GROQ_API_KEY=your_groq_key
HF_TOKENS=your_hf_token
# Also supported when enabled in llm_config.json: OPENROUTER_API_KEY, VAAYA_API_KEY,
# BAZAARLINK_API_KEY, KENARI_API_KEY, AGNES_AI_API_KEY, NaraRouter_API_KEY,
# SeaLion_API_KEY, CLOD_API_KEY, INFERBASE_API_KEY, TokenReply_API_KEY, Horde_API_KEY, ANTHROPIC_API_KEY
# LLM_PROVIDER_PRIORITY=gemini,groq,huggingface
# LLM_TIMEOUT_SECONDS=60
# LLM_CONFIG_PATH=./src/config/llm_config.json
# AGENT_CONFIG_PATH=./src/config/agents.json
# LLM_EXHAUSTED_BACKOFF_BASE_S=30
# LLM_EXHAUSTED_BACKOFF_MAX_S=300

# Feature Flags & Paths (Optional — shown with defaults)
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

Update these files before running:
- [`profile/Dhiraj_Karangale_Profile.md`](./profile/Dhiraj_Karangale_Profile.md) — Experience, skills, projects catalog, education, and preferences.
- [`profile/Resume_Creation_Rules.md`](./profile/Resume_Creation_Rules.md) — Strict 1-page LuaLaTeX formatting, character safety, and bullet rules.
- Base `.txt` templates in [`profile/`](./profile/) — `Resume_DhirajKarangale_AI.txt`, `Resume_DhirajKarangale_MERN.txt`, and `Resume_DhirajKarangale_Java.txt`.
- [`src/config/rules_config.json`](./src/config/rules_config.json) & [`src/config/evidence_library.json`](./src/config/evidence_library.json) — Tiered eligibility rules, skill aliases, and verified evidence.

### 4. Run Services & Utilities

```bash
# Start multi-process Redis queue worker pool
python .\src\main.py

# Run a single worker directly for debugging
python .\src\worker.py 1

# Start the FastAPI microservice standalone (normally auto-started by backend/)
python .\src\external_resume\service.py

# Backfill existing 1-page PDF resumes into PostgreSQL pgvector
python .\src\matching\backfill.py

# Smoke-test configured LLM providers and models
python .\src\scripts\verify_llm_models.py

# Calibrate Selection Probability from application_outcomes (offline)
python .\src\scripts\calibrate_probability.py --dry-run

# Run unit tests
pytest
```

---

> *Note: This system is not perfect and is still evolving.*

<br/>

<div align="right">
  <strong>-DK-</strong>
</div>
