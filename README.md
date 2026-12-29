# Jobora

<p align="center">
  <em>An autonomous full-stack job discovery, AI matching, resume tailoring, and application platform.</em>
</p>

<p align="center">
  <img src="./assets/GIF.gif" alt="Jobora Demo" width="800"/>
</p>

## 📖 What is this?

Jobora is an end-to-end job search and application workspace. It automates scraping and auto-applying across major job portals, evaluates each posting against a candidate profile using a multi-agent Python AI pipeline, builds tailored 1-page ATS-safe PDF resumes (with grounding checks and semantic reuse), assists with application Q&A and recruiter outreach emails, and tracks everything in an interactive analytics dashboard.

## 📸 Screenshots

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

## ✨ Key Features

- **Automated Scraping & Auto-Apply:** Concurrently scrapes **LinkedIn, Instahyre, Wellfound, Naukri, and Cutshort** via a local authenticated Microsoft Edge instance (`puppeteer-core`), with auto-apply support and duplicate checks.
- **Multi-Agent AI Pipeline:** Consumes queued jobs from Redis Streams and runs an `AgentCoordinator` pipeline (`JobEligibilityAgent` → `ResumeSelectionAgent` → `ResumeCreationAgent` / `ResumeEvaluationAgent` / `ResumeMatchingAgent` / `SelectionProbabilityAgent` / `ResumeOptimizationAgent`).
- **Tailored 1-Page Resume Engine:** Optimizes LaTeX templates into strict 1-page PDFs via PyTinyTeX (`lualatex`), verifies claims against the candidate profile (`grounding_verifier.py`), enforces formatting rules, and indexes generated PDFs in PostgreSQL `pgvector` for semantic reuse.
- **External Resume Creation Studio:** Paste any external job description in the UI to run a live, approval-gated resume creation workflow streamed over Server-Sent Events (SSE).
- **Application Q&A Workspace:** Create isolated per-job Q&A sessions backed by processed JDs and the candidate profile to draft concise, factual application answers.
- **Recruiter Email Generator:** Paste raw outreach notes or JDs to automatically extract company/role/recruiter details, suggest the best resume track, and generate concise outreach emails with persistent history.
- **Unified Status & Analytics:** Single `jobs.status` enum (`review_pending`, `open_to_apply`, `applied`, `expired`, `not_eligible` — see [JOB_STATUS_RULES.md](./JOB_STATUS_RULES.md)) powering charts, summary cards, filters, and paginated tables.

## 🗂️ Project Structure

The repository is split into three services plus root dev scripts. **For deep technical details, environment variables, and setup instructions, see each module's README:**

- **[`profile/`](./profile/README.md):** Centralized single source of truth for personal data (gitignored `profile/core/*.json` with committed `*.example.json`), JSON Draft 2020-12 schemas, job-selection rules, resume rules/templates, auto-apply rules, communication rules, and workflow policies.
- **[`frontend/`](./frontend/README.md):** React 19 + Vite + TypeScript dashboard (Job Finder, Eligible Opportunities, Resume Creation, Question Answering, Email Generator, Analytics).
- **[`backend/`](./backend/README.md):** Node.js + Express 5 + TypeScript REST API, SSE streams, PostgreSQL/Redis integration, Puppeteer Edge automation engine, and Python subprocess managers.
- **[`ai/`](./ai/README.md):** Python multi-agent worker pool (Redis Streams), FastAPI HTTP service (external resume workflows, Q&A, email generation), multi-provider LLM router, and LuaLaTeX resume engine.
- **[`scripts/dev.mjs`](./scripts/dev.mjs):** Starts `backend/` and `frontend/` together, waits for readiness, and opens the dashboard URL in your browser.
- **[`scripts/profile-cli.mjs`](./scripts/profile-cli.mjs):** Cross-platform CLI for `npm run profile:validate` and `npm run profile:export`.
- **[`JOB_STATUS_RULES.md`](./JOB_STATUS_RULES.md):** Business rules for the unified `jobs.status` PostgreSQL enum.

## 🔗 Repository

- **Repo Link:** [https://github.com/DhirajKarangale/Jobora](https://github.com/DhirajKarangale/Jobora)
- **Branch:** `main`

## 🏗️ System Architecture

```text
Frontend (React 19 / Vite)
   │  REST API + SSE
   ▼
Backend (Express 5 / TypeScript) ──► Microsoft Edge (Puppeteer) ──► LinkedIn / Instahyre / Wellfound / Naukri / Cutshort
   │  PostgreSQL (jobs, workflows, qa_sessions, email_generations, resume_embeddings, llm_usage_logs)
   │  Redis Streams (<REDIS_CONSUMER_PROCESS>, retries, DLQ)
   ├──► Manages AI Worker Pool (ai/src/main.py)          ◄── Job queue evaluation & PDF resume creation
   └──► Manages AI FastAPI Service (ai/src/external_resume/service.py, port 2405)
                                                         ◄── External resumes, Q&A, Email generation
```

1. **Scraping & Queueing:** From the **Job Finder** page, the user triggers the backend automation engine. It launches local Microsoft Edge (reusing an authenticated profile), scrapes portals concurrently, deduplicates entries, saves raw jobs to PostgreSQL, and pushes job IDs to a Redis stream (`REDIS_CONSUMER_PROCESS`).
2. **AI Worker Processing:** The Python worker pool (started manually or directly from the dashboard via `/api/automation/ai-worker/start`) consumes jobs with consumer groups and `XAUTOCLAIM` recovery. Each job runs through pre-LLM triage, hybrid eligibility filtering, resume track selection (`AI`, `MERN`, `Java`), 7-dimension scoring (`v2.0`), deterministic selection probability calculation, optional `pgvector` reuse, and up to 3 LaTeX optimization/grounding/compilation attempts.
3. **Interactive AI Microservice:** The backend automatically launches and proxies to the local FastAPI service (`127.0.0.1:2405`) for on-demand **Resume Creation**, **Question Answering**, and **Email Generator** requests.
4. **Dashboard & Lifecycle:** Results are persisted to PostgreSQL and surfaced in real time on the frontend via React Query and SSE.

## 🚀 How to Run the Project

### Quick Start (Frontend + Backend Together)

Once dependencies, PostgreSQL migrations (`backend/src/cloud/db/migrations/`), Redis, and `.env` files are configured for `frontend/`, `backend/`, and `ai/`, start both servers from the repository root:

```bash
npm run dev
```

When both backend (`/health`) and frontend are ready, the frontend URL opens automatically in your default browser. Press `Ctrl+C` to stop both cleanly. You can also run them individually with `npm run dev:backend` or `npm run dev:frontend`.

> The backend automatically starts the **AI FastAPI Service** (`ai/src/external_resume/service.py`) for External Resume Creation, Q&A, and Email Generation. The **AI Job Queue Worker Pool** (`ai/src/main.py`) can be started from the **Job Finder** page in the UI or manually in a separate terminal (see [ai/README.md](./ai/README.md)).

### Module Setup Guides

1. **Frontend:** [frontend/README.md](./frontend/README.md) — install npm deps, configure `VITE_SERVER_URL`, run `npm run dev`.
2. **Backend:** [backend/README.md](./backend/README.md) — install npm deps, apply SQL migrations, configure `.env`, run `npm run dev`.
3. **AI Service & Workers:** [ai/README.md](./ai/README.md) — install Python deps, configure `.env` and `profile/`, run `python .\src\main.py` (or the FastAPI service standalone).

---

> *Note: This system is not perfect and is still evolving.*

<br/>

<div align="right">
  <strong>-DK-</strong>
</div>
