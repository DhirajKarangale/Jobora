# Jobora AI Processor & Resume Engine

> For a complete step-by-step technical walkthrough—from job scraping and queue ingestion through AI eligibility filtering and 1-page PDF resume creation—see **[END_TO_END_FLOW.md](./END_TO_END_FLOW.md)**.

## What is this?

The `ai/` directory contains Jobora's Python worker application that consumes scraped job postings from Redis Streams, cleans and structures raw job descriptions with LLMs, evaluates candidate eligibility using a priority-tiered hybrid filter + LangGraph pipeline, selects the best content-verified resume track (`AI`, `MERN`, or `Java`), and automatically reuses or tailors and compiles a strict **1-page ATS-safe LuaLaTeX PDF resume** for eligible jobs with direct company apply links.

## Technologies Used

- **Python (`multiprocessing`):** Spawns concurrent worker processes (`src/main.py` -> `src/worker.py`).
- **LangGraph:** Orchestrates the 4-node stateful job analysis pipeline (`src/graphs/graph.py`).
- **Multi-Provider LLM Cascade:** Automatically cycles through **Google Gemini** (`gemini-3.5-flash-lite`), **Groq** (`openai/gpt-oss-120b`), and **Hugging Face Inference Providers** (`src/llm/hf_models.json`) via the centralized manager in `src/llm/manager.py` (configurable via `src/llm/config.json` and `LLM_PROVIDER_PRIORITY`).
- **Redis Streams:** Reliable message queuing with Consumer Groups, `XAUTOCLAIM` abandoned-job recovery, bounded retries (`MAX_JOB_RETRIES = 3`), and a Dead-Letter Queue (`<stream>:dlq`).
- **PostgreSQL (`psycopg2`):** Fetches raw job postings and stores structured JSON metadata, eligibility outcomes, and resume match/path metadata (`src/utils/db.py`).
- **PyTinyTeX (`lualatex`) & `pypdf`:** Compiles tailored LaTeX resumes into 1-page PDFs and verifies extracted PDF text against `profile/Resume_Creation_Rules.md`.

## Directory Structure

```text
ai/
├── README.md                              # Overview, setup, and run guide
├── requirements.txt                       # Python dependencies
├── profile/
│   ├── Dhiraj_Karangale_Profile.md        # Master candidate profile, experience, and project catalog
│   ├── Resume_Creation_Rules.md           # Strict LuaLaTeX formatting, length, and safety rules
│   ├── Resume_DhirajKarangale_AI.txt      # Base LuaLaTeX template (AI track)
│   ├── Resume_DhirajKarangale_MERN.txt    # Base LuaLaTeX template (MERN track)
│   └── Resume_DhirajKarangale_JAVA.txt    # Base LuaLaTeX template (Java track)
├── resumes/                               # Saved 1-page PDFs (resume_<company>_<role>.pdf)
└── src/
    ├── main.py                            # Multi-process worker pool launcher
    ├── worker.py                          # Worker loop, signal handling, token exhaustion stop
    ├── workflow.py                        # Per-job DB/Redis orchestration, retries, DLQ, pipeline entry
    ├── graphs/
    │   ├── graph.py                       # LangGraph StateGraph (clean -> structure -> evaluate -> select)
    │   ├── constants.py                   # Model lists, deterministic HTML/unicode JD cleaner, token helpers
    │   ├── prompts.py                     # Structuring, eligibility, and resume-selection prompts
    │   ├── experience.py                  # Month/year normalization & structured JSON normalization
    │   ├── role_classifier.py             # Priority role classifier (AI > MERN > Java > OTHER) & location rules
    │   ├── eligibility.py                 # Tiered hard filters, skill overlap checks, post-LLM validation
    │   └── resume_selector.py             # LLM choice normalization & deterministic resume fallback
    └── resume_creation/
        ├── pipeline.py                    # 3-step orchestrator (Base Check -> Old Reuse -> Optimize & Build)
        ├── filters.py                     # Direct company apply-link gatekeeper (excludes job portals)
        ├── models.py                      # Dataclasses & thresholds (TARGET_MATCH_SCORE = 97.0, MAX_ATTEMPTS = 3)
        ├── matching.py                    # Section-aware keyword overlap, YOE parser, 7-dim LLM evaluator
        ├── old_resume_checker.py          # Existing PDF scanner/scorer (>=95% reuse, 90-95% LLM verify, <=90% skip)
        ├── projects_catalog.py            # Parses projects & links from Dhiraj_Karangale_Profile.md + templates
        ├── template.py                    # Parses/renders locked vs editable LaTeX template slots
        ├── prompts.py                     # Matching, slot optimization, condensing, and repair prompts
    │   ├── optimizer.py                   # Slot-filling tailoring, length coercion, LaTeX structure/rules repair
    │   ├── rules_validator.py             # Enforces Resume_Creation_Rules.md on both LaTeX source & PDF text
    │   ├── latex_to_pdf.py                # TinyTeX setup, LuaLaTeX compilation, 1-page condensation loop
    │   ├── reevaluation.py                # Iterative optimize -> compile -> re-score loop (best candidate wins)
    │   └── manager.py                     # Atomic PDF saving, schema migration, DB resume metadata helpers
    ├── llm/
    │   ├── __init__.py                    # Public LLM API exports
    │   ├── config.json                    # Configurable provider priority, models, env keys, and timeouts
    │   ├── config.py                      # Config & env loader (mtime-cached)
    │   ├── hf_models.json                 # Hugging Face Inference Providers model catalog
    │   ├── models.py                      # Request/response dataclasses, error categories, exceptions
    │   ├── errors.py                      # Error classification & secret redaction helpers
    │   ├── key_manager.py                 # Thread-safe round-robin key rotation & exhaustion tracking
    │   ├── manager.py                     # Central LLMManager router & convenience functions
    │   └── providers/
    │       ├── base.py                    # Abstract provider interface & response normalization
    │       ├── gemini.py                  # Google Gemini provider
    │       ├── groq.py                    # Groq provider (TPM pre-flight & limit handling)
    │       └── huggingface.py             # Hugging Face provider (LangChain + InferenceClient fallback)
    └── utils/
        ├── db.py                          # PostgreSQL connection & CRUD helpers
        ├── redis.py                       # Redis Streams consumer group, XAUTOCLAIM, retries, DLQ
        ├── generic_llm.py                 # Thin backward-compatible wrapper delegating to src/llm/
        ├── parser.py                      # LLM text cleanup & resilient JSON extraction/repair
        ├── latex_cleaner.py               # LaTeX macro unwrapper -> compact plain text
        ├── profile_parser.py              # Content-verified resume discovery, skill extraction, compact profile
        └── rules_config.json              # Tiered experience, location, domain, stack, and alias rules
```

## How It Works

1. **Consume Queue ([`worker.py`](./src/worker.py), [`utils/redis.py`](./src/utils/redis.py)):**
   Workers listen to the configured Redis Stream via a consumer group (`<stream>_group`), reclaim abandoned pending jobs idle longer than `REDIS_CLAIM_MIN_IDLE_MS` via `XAUTOCLAIM`, and hand each `job_id` to `manage_job_workflow()` in [`workflow.py`](./src/workflow.py).

2. **Fetch Job & Run LangGraph Analysis ([`graphs/graph.py`](./src/graphs/graph.py)):**
   - **`text_cleaning`:** Losslessly strips HTML tags, entities, and whitespace artifacts deterministically (`_deterministic_clean_jd`).
   - **`structuring`:** Extracts 14 structured fields (`role`, `required_core_skills`, `preferred_skills`, `secondary_skills`, `experience`, `required_min_exp_years`, `required_max_exp_years`, `education`, `salary`, `location`, `employment_type`, `responsibilities`, `domain`, `extra`) and normalizes experience phrases.
   - **`eligibility_evaluator`:** Runs a multi-layer gate:
     1. **Role Classification ([`role_classifier.py`](./src/graphs/role_classifier.py)):** Categorizes into priority order `AI` (1) > `MERN` (2) > `Java` (3) > `OTHER` (4), filtering out buzzword/coding-tool false positives (e.g., Cursor, Copilot, "AI team").
     2. **Tiered Hard Filters & Core Skill Overlap ([`eligibility.py`](./src/graphs/eligibility.py), [`rules_config.json`](./src/utils/rules_config.json)):**
        - `AI`: Maximum flexibility (min exp < 8 yrs, 25% core skill overlap floor, accepts India, remote, and international locations as `STRETCH`).
        - `MERN`: Moderate flexibility (min exp < 7 yrs, 35% core skill overlap floor, accepts India & non-restricted remote).
        - `Java`: Strict checks (min exp < 6 yrs, 45% core skill overlap floor, full-time only, prefers Bangalore/Pune/Hyderabad & remote).
        - `OTHER`: Immediately rejected (`eligible="NO"`).
     3. **LLM Evaluation + Post-Validation:** Evaluates structured JD against a token-efficient candidate summary and reconciles the final verdict (`HIGH`, `STRETCH`, or `NO`).
   - **`resume_selector`:** For eligible jobs only, selects `fit_resume` (`AI`, `MERN`, or `Java`) plus optional `secondary_resume`, strictly aligned with `role_category` and mapped to actual file content via [`profile_parser.py`](./src/utils/profile_parser.py) (never filename alone).

3. **Create or Reuse Tailored 1-Page Resume ([`agents/coordinator/coordinator.py`](./src/agents/coordinator/coordinator.py)):**
   When `ENABLE_RESUME_CREATION` is enabled and the job passes [`check_direct_company_apply_link()`](./src/shared/resume_filters.py) (excluding job portal links like LinkedIn, Naukri, Wellfound, Cutshort, Instahyre, Indeed, etc.):
   - **Step 1 — Base Score Check ([`agents/resume_matching/`](./src/agents/resume_matching/), [`shared/scoring_config.py`](./src/shared/scoring_config.py)):** Scores the selected base resume against the complete JD across 7 weighted dimensions (`SCORING_VERSION = "v2.0"`) and computes deterministic, non-duplicated `selection_probability` (`"heuristic_uncalibrated"` until validated against real `application_outcomes`). Stops immediately if `matching_score >= 92.0` (`TARGET_MATCH_SCORE`) with `shortlisting_chances == "VERY_HIGH"`, or if `fixable_headroom <= 2.0` (all remaining gaps are immutable).
   - **Step 2 — Existing Resume Reuse ([`agents/resume_optimization/old_resume_checker.py`](./src/agents/resume_optimization/old_resume_checker.py)):** Scans 1-page PDFs in `resumes/` using the shared `EVIDENCE_CREDIT` scale and unified `SelectionProbabilityAgent` / tier reconciler. Reuses directly if score `>= 95.0%` (`DIRECT_HIGH_MATCH`); verifies with LLM if `90.0% < score < 95.0%` (requires `score >= 88.0%`, `HIGH`/`VERY_HIGH`, zero blockers → `LLM_CONFIRMED`); skips if `<= 90.0%`.
   - **Step 3 — Optimize, Ground, Compile & Re-evaluate ([`agents/resume_optimization/`](./src/agents/resume_optimization/), [`resume/grounding_verifier.py`](./src/resume/grounding_verifier.py)):** Runs up to `3` slot-filling tailoring attempts against [`Resume_Creation_Rules.md`](./profile/Resume_Creation_Rules.md), `Dhiraj_Karangale_Profile.md`, and the project catalog, locking already-matched skills on refinement passes, hard-blocking invented metrics or leaked genuine gaps, compiling via PyTinyTeX `lualatex`, and atomically saving `resumes/resume_<company>_<role>.pdf`.

4. **Persist & Acknowledge ([`workflow.py`](./src/workflow.py)):**
   Saves the structured JSON, `fit_resume` (`AI` | `MERN` | `Java` | `NONE`), `resume_path`, `matched_role`, `resume_match_score`, and `shortlisting_chances` to PostgreSQL, then acknowledges and removes the message from Redis.

## Architecture Highlights

- **Resilient Multi-Provider LLM Cascade ([`llm/manager.py`](./src/llm/manager.py)):**
  Tries providers in configurable priority order (default: **Gemini -> Groq -> Hugging Face**, configurable via [`src/llm/config.json`](./src/llm/config.json) or `LLM_PROVIDER_PRIORITY`). Supports comma/newline-separated key lists per provider with round-robin cursors, secret redaction in logs/errors, immediate fallback on Groq HTTP 413/TPM limit errors, timeout failover caps, permanent skipping of `401`/`402`/expired/credit-depleted keys, and graceful worker shutdown + Redis requeueing when `AllTokensExhaustedException` is raised.
- **Content-Verified Resume Discovery ([`profile_parser.py`](./src/utils/profile_parser.py)):**
  Inspects the actual LaTeX headline and `\section{SKILLS}` of `.txt` templates in `profile/` to map `AI`, `MERN`, and `Java` tracks via optimal 1-to-1 assignment, protecting against swapped or renamed files.
- **Fault-Tolerant Queuing ([`redis.py`](./src/utils/redis.py), [`workflow.py`](./src/workflow.py)):**
  Abandoned pending messages are reclaimed via `XAUTOCLAIM`; transient processing errors retry up to `3` times (`<stream>:retries`) before moving to `<stream>:dlq`.

---

## How to Run

### 1. Install Dependencies

Navigate to `ai/` and install the Python dependencies:

```bash
pip install -r requirements.txt
```

> **Note:** On the first resume build, `pytinytex` automatically downloads TinyTeX and installs required LuaLaTeX packages (`tex-gyre`, `lua-ul`, `titlesec`, `enumitem`, `babel-english`, `fontspec`, `xcolor`, `geometry`, `hyperref`, `luatexbase`, `luaotfload`) using a cross-process lock file (`~/.pytinytex.install.lock`).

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

# Redis Configuration (Required)
REDIS_URL=redis://localhost:6379/0
REDIS_CONSUMER_PROCESS=jobora_process
REDIS_CHECK_RATE=2000                 # XREADGROUP block/poll interval in ms (> 0)
# REDIS_CLAIM_MIN_IDLE_MS=600000      # Optional XAUTOCLAIM idle threshold in ms (default: 10 min)
# REDIS_SSL_CERT_REQS=none            # Optional TLS setting when using rediss://

# Worker Configuration (Required)
WORKERS=4                             # Number of concurrent worker processes (>= 1)

# LLM Providers (Configure at least one; default priority order: Gemini -> Groq -> Hugging Face)
GEMINI_API_KEY=your_gemini_key_1,your_gemini_key_2
GROQ_API_KEY=your_groq_key_1,your_groq_key_2
HF_TOKENS=your_hf_token_1,your_hf_token_2
# LLM_PROVIDER_PRIORITY=gemini,groq,huggingface  # Optional override of src/llm/config.json priority array
# LLM_TIMEOUT_SECONDS=60              # Optional per-request LLM timeout in seconds
# LLM_CONFIG_PATH=./src/llm/config.json  # Optional custom provider config JSON path

# Resume Creation (Optional)
# ENABLE_RESUME_CREATION=true         # Set false/0/no/off to skip PDF resume creation
# GENERATED_RESUMES_DIR=./resumes     # Override default ai/resumes/ output & scan folder
```

### 3. Configure Candidate Profile & Rules

Update these files in `profile/` and `src/utils/` before running:
- [`profile/Dhiraj_Karangale_Profile.md`](./profile/Dhiraj_Karangale_Profile.md): Candidate experience, skills, projects catalog, education, target roles, and preferences.
- [`profile/Resume_Creation_Rules.md`](./profile/Resume_Creation_Rules.md): Strict 1-page LuaLaTeX formatting, character safety, and bullet rules.
- Base `.txt` LaTeX templates in [`profile/`](./profile/): `Resume_DhirajKarangale_AI.txt`, `Resume_DhirajKarangale_MERN.txt`, and `Resume_DhirajKarangale_JAVA.txt`.
- [`src/utils/rules_config.json`](./src/utils/rules_config.json): Tiered experience ceilings, preferred cities, seniority exclusions, incompatible stacks/domains, and skill aliases.

### 4. Run the Worker Pool

Start all worker processes:

```bash
python .\src\main.py
```

Or run a single worker directly for debugging:

```bash
python .\src\worker.py 1
```

---

> *Note: This system is not perfect and is still evolving.*

<br/>

<div align="right">
  <strong>-DK-</strong>
</div>
