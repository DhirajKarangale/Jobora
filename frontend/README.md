# Jobora Frontend

## What is this?

The `frontend/` directory contains Jobora's React 19 web dashboard. It provides a unified workspace for triggering and monitoring scraping/AI/embedding workers, validating and reviewing eligible jobs, tracking all applications, building and managing 1-page resumes and LaTeX templates, managing the centralized candidate profile (with structured editors and AI Profile Chat), drafting application Q&A answers, generating recruiter outreach emails, inspecting analytics, and configuring rules.

## Technologies Used

- **React 19 & TypeScript (`~6.0.2`):** Core UI library and static typing.
- **Vite 8 (`@tailwindcss/vite`):** Development server and production bundler.
- **Tailwind CSS v4 & shadcn/ui (`@base-ui/react`, `cmdk`, `class-variance-authority`, `clsx`, `tailwind-merge`, `tw-animate-css`):** Utility-first styling and accessible UI primitives.
- **React Router DOM v7:** Client-side routing across grouped workspace views.
- **TanStack React Query v5:** Server state caching, mutations, and refetching.
- **Axios:** HTTP client for REST calls.
- **Recharts v3:** Interactive analytics charts.
- **React Markdown (`react-markdown`, `remark-gfm`):** Renders formatted Markdown in Profile Chat, summaries, and rule previews.
- **Lucide React:** Iconography.

## Pages & Routes

Defined in [`src/App.tsx`](./src/App.tsx) and grouped in [`src/components/Sidebar.tsx`](./src/components/Sidebar.tsx):

### Jobs
| Route | Page | Purpose |
| :--- | :--- | :--- |
| `/` | `Automation` | Two-tab workspace (**Workers** & **Indexing**): start/stop browser scraping automation, AI job worker pool, and dedicated embedding worker pool (configure 1–8 max parallel workers), monitor live SSE state & `pgvector` index status, and manage pending queued jobs (apply, remove, undo, clear). |
| `/eligible` | `JobGrid` | Browse AI-matched eligible jobs (`open_to_apply`), run live job validation checks, inspect match diagnostics in modals, download tailored 1-page PDF resumes, and update statuses. |
| `/jobs` | `JobTracker` | Filterable, paginated table of all tracked jobs across statuses (`JobFiltersBar`, `JobDetailModal`) with inline status updates. |

### Application Tools
| Route | Page | Purpose |
| :--- | :--- | :--- |
| `/resumes` | `Resumes` | Five-tab studio: **Resume Builder** (external JD approval-gated SSE workflows), **Created PDFs** (browse/preview/download/delete `ai/resumes/`), **Templates** (edit LuaLaTeX templates with preview), **Layout Rules** (`resume_layout_rules.json`), and **Writing Guide** (`resume_creation_rules.md`). |
| `/application-qa` | `QuestionAnswering` | Isolated per-job Q&A sessions backed by processed JDs and the candidate profile to draft concise, factual application answers. |
| `/outreach-emails` | `EmailGenerator` | Asynchronous session-based outreach email composer with automatic detail extraction, resume track suggestions, retry support for failed sessions, and persistent history. |

### Insights & Setup
| Route | Page | Purpose |
| :--- | :--- | :--- |
| `/analytics` | `Analytics` | Filterable summary cards and Recharts time-series/breakdown visualizations across portals, companies, and statuses. |
| `/profile` | `ProfileManagement` | Five-section profile hub: **Overview** (health, metrics, validate & export summary), **Profile Chat** (LLM-orchestrated Q&A and cross-file updates with diff previews & confirm/cancel), **Personal Info** (Contact & Links, Private & Salary), **Career & Skills** (Experience, Projects, Skills, Education, Achievements), and **Preferences**. |
| `/settings` | `Settings` | Rules and system configuration hub: **Job Filters** (`job_rules.json`), **Track Rules** (`tracks.json`), **Auto-Apply Rules** (`auto_apply_rules.json`), **Communication** (`communication_rules.json`), **Workflow Policies** (`workflow_policies.json`), and **System Files** (docs, examples, schemas, manifest, generated summary, and complete file index). |

### Legacy Route Redirects
- `/resume-creation` → `/resumes`
- `/question-answering` → `/application-qa`
- `/email-generator` → `/outreach-emails`

## Directory Structure

```text
frontend/
├── index.html
├── package.json
├── vite.config.ts
├── eslint.config.js
├── components.json
└── src/
    ├── App.tsx                         # QueryClientProvider, BrowserRouter, ProfileHealthBanner, routes
    ├── main.tsx                        # React entry point
    ├── index.css                       # Global Tailwind CSS v4 styles
    ├── api/
    │   ├── constants.ts                # BASE_URL (VITE_SERVER_URL) & typed ENDPOINTS builders
    │   ├── queries.ts                  # Automation, AI/embedding workers, pending jobs, eligible jobs, analytics
    │   ├── jobValidation.ts            # POST /api/jobs/validate helper & hook
    │   ├── resumeCreation.ts           # External resume workflow REST + SSE helpers
    │   ├── questionAnswering.ts        # Q&A sessions, JD submission, & ask hooks
    │   ├── emailGenerator.ts           # Email session generation, retry, & history hooks
    │   ├── profile.ts                  # Public profile, tracks, & health hooks (/api/profile/*)
    │   ├── profileManagement.ts        # File CRUD, templates, validation, summary export, & created PDFs
    │   └── profileChat.ts              # Profile Chat sessions, messaging, & confirm/cancel hooks
    ├── components/                     # Sidebar, Header, Footer, PageLayout, SubTabBar, SessionPanel,
    │                                   # JobDetailModal, JobFiltersBar, JobValidationPanel,
    │                                   # JobStatusBadge/Dropdown, ProfileHealthBanner, DownloadResumeButton,
    │                                   # ConfirmDialog, DeleteAllButton, FeedbackStates, LoadingState, ui/
    ├── lib/
    │   ├── utils.ts                    # Classname, relative time, & error formatting helpers
    │   └── dateRange.ts                # Analytics date range utilities
    ├── pages/
    │   ├── automation/                 # / (Workers & Indexing tabs)
    │   ├── eligible-jobs/              # /eligible
    │   ├── job-tracker/                # /jobs
    │   ├── resumes/                    # /resumes (5-tab wrapper around resume-creation & profile editors)
    │   ├── resume-creation/            # Builder components (WorkflowComposer, WorkflowDetail, WorkflowList)
    │   ├── question-answering/         # /application-qa
    │   ├── email-generator/            # /outreach-emails
    │   ├── analytics/                  # /analytics
    │   ├── profile/                    # /profile (Overview, Profile Chat, Core/Career/Skills/Rules editors,
    │   │                               # Templates & Files, Created PDFs, ResumeDocumentPreview, RawCodeEditor)
    │   └── settings/                   # /settings (Rule editors & System Files index)
    └── types/index.ts                  # Shared TypeScript interfaces
```

## Architecture Notes

- **Centralized API Layer:** Endpoint paths live in [`src/api/constants.ts`](./src/api/constants.ts) and feature-specific React Query hooks live alongside it in `src/api/`.
- **Real-Time Updates (SSE):**
  - `/api/automation/stream` streams `automation_status`, `ai_worker_status`, and `embedding_worker_status` events.
  - `/api/resume-creation/workflows/stream` streams external resume workflow creation, progress, updates, and deletions.
- **Profile Health Banner:** [`src/components/ProfileHealthBanner.tsx`](./src/components/ProfileHealthBanner.tsx) surfaces profile validation issues globally across all routes.
- **Tab Deep-Linking:** `Automation`, `Resumes`, `Profile`, and `Settings` sync active tabs/sections to URL query parameters (e.g., `/profile?tab=chat`, `/resumes?tab=templates`, `/settings?tab=tracks`).

---

## How to Run

### 1. Install Dependencies

Navigate to `frontend/` and install packages:

```bash
npm install
```

### 2. Configure Environment Variables

Create a `.env` file in `frontend/`:

```env
# Backend Express API base URL (Required)
VITE_SERVER_URL=http://localhost:2402
```

### 3. Available Scripts

```bash
npm run dev      # Start Vite dev server with HMR
npm run build    # Type-check (tsc -b) and build production bundle to dist/
npm run lint     # Run ESLint across the project
npm run preview  # Preview the built dist/ bundle locally
```

> To launch both `frontend/` and `backend/` together, run `npm run dev` from the repository root.

---

> *Note: This system is not perfect and is still evolving.*

<br/>

<div align="right">
  <strong>-DK-</strong>
</div>
