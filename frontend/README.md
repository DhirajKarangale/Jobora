# Jobora Frontend

## What is this?

The `frontend/` directory contains Jobora's web dashboard. It lets you trigger and monitor scraping/AI workers, review eligible matches, run external resume tailoring workflows, draft application Q&A answers, generate outreach emails, and inspect job-search analytics.

## Technologies Used

- **React 19 & TypeScript:** Core UI library and static typing.
- **Vite 8:** Development server and production bundler.
- **Tailwind CSS v4 & shadcn/ui (`@base-ui/react`):** Utility-first styling and accessible UI primitives.
- **React Router DOM v7:** Client-side navigation across workspace views.
- **TanStack React Query v5:** Server state caching, mutations, and refetching.
- **Axios:** HTTP client for REST calls.
- **Recharts v3:** Interactive analytics charts.
- **Lucide React:** Iconography.

## Pages & Routes

Defined in [`src/App.tsx`](./src/App.tsx) and linked from [`src/components/Sidebar.tsx`](./src/components/Sidebar.tsx):

| Route | Page | Purpose |
| :--- | :--- | :--- |
| `/` | `JobFinder` | Start/stop browser scraping automation and AI worker pool, monitor live SSE status, check embedding index status, and manage pending queued jobs (apply, remove, undo, clear). |
| `/eligible` | `JobGrid` | Browse AI-matched eligible jobs, inspect match diagnostics in modals, download tailored 1-page PDF resumes, and update job statuses. |
| `/resume-creation` | `ResumeCreation` | Paste an external JD to create a tailored resume through a live SSE-streamed multi-agent workflow with approval decisions, status tracking, and PDF download. |
| `/question-answering` | `QuestionAnswering` | Manage isolated per-job Q&A sessions with processed JD context and draft concise, profile-grounded application answers. |
| `/email-generator` | `EmailGenerator` | Paste raw notes or a JD to extract details, suggest the best resume track, generate recruiter outreach emails, and browse saved history. |
| `/analytics` | `Analytics` | Filterable summary cards, time-series/breakdown charts, and paginated job table with modal details. |

## Directory Structure

```text
frontend/
├── package.json
├── vite.config.ts
└── src/
    ├── App.tsx                       # Router & React Query provider
    ├── main.tsx                      # Entry point
    ├── api/
    │   ├── constants.ts              # BASE_URL & typed endpoint builders
    │   ├── profile.ts                # Public profile, tracks, & health hooks (/api/profile/*)
    │   ├── queries.ts                # Core automation, jobs, & analytics hooks
    │   ├── resumeCreation.ts         # External resume workflow API & SSE helpers
    │   ├── questionAnswering.ts      # Q&A session & message hooks
    │   └── emailGenerator.ts         # Email generation & history hooks
    ├── components/                   # Shared layout (Sidebar, Header, Footer), status badges/dropdowns, shadcn/ui primitives
    ├── lib/utils.ts                  # Classname utilities
    ├── pages/
    │   ├── job-finder/
    │   ├── eligible-jobs/
    │   ├── resume-creation/
    │   ├── question-answering/
    │   ├── email-generator/
    │   └── analytics/
    └── types/index.ts                # Shared TypeScript interfaces
```

## Architecture Notes

- **Centralized API Layer:** Endpoint paths live in [`src/api/constants.ts`](./src/api/constants.ts) and feature-specific hooks live alongside them in `src/api/`.
- **Real-Time Updates:** Uses Server-Sent Events (SSE) for automation/AI worker telemetry (`/api/automation/stream`) and external resume workflow progress (`/api/resume-creation/workflows/stream`).
- **Feature-Based Pages:** Each route under `src/pages/` encapsulates its own components and formatting helpers.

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
