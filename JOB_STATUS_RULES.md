# 📋 Job Status Business Rules

This document outlines the core business rules for determining the status of a job in the **Jobora** system using the unified `jobs.status` enum column (`job_status`).

## 🔄 Unified `status` Enum Values

Every row in the `jobs` table stores a single, non-null `status` (`job_status` enum, defaulting to `review_pending`):

| Status | Condition / Owner | Description |
| :--- | :--- | :--- |
| **`review_pending`** | Scraper insert / Pending AI (`Redis Stream`) | Newly scraped jobs waiting in the queue for AI evaluation. |
| **`open_to_apply`** | AI worker (`is_eligible = true`) | Evaluated as eligible and open for application. |
| **`applied`** | Auto-apply bot or user (`applied_date` recorded) | Application submitted (auto or manually marked via UI). |
| **`expired`** | User marked expired | Job listing is no longer active or available on the portal. |
| **`not_eligible`** | AI worker (`is_eligible = false`) or user | Evaluated as not a fit or dismissed from pending queue. |
