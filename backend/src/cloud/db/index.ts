import {
  type DataJob,
  type JobStatus,
  isBlacklistedCompany,
  isValidJobStatus,
} from "../../utils/constants.ts";
import { pool, connectDb } from "./pool.ts";
import {
  checkJobDuplicate,
  filterActiveAndQueuedJobIds,
  getCurrentJobLockContext,
  withJobProcessingLock,
  type JobDuplicateCheckInput,
  type JobDuplicateCheckOptions,
  type JobDuplicateCheckResult,
} from "../../utils/jobDuplicateChecker.ts";

export {
  pool,
  connectDb,
  checkJobDuplicate,
  type JobDuplicateCheckInput,
  type JobDuplicateCheckOptions,
  type JobDuplicateCheckResult,
};

function isUuid(str: string): boolean {
  return /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(str);
}

export async function filterExistingJobIds(jobIds: Set<string> | string[]): Promise<string[]> {
  const rawIds = Array.from(jobIds);
  if (rawIds.length === 0) return [];

  const normalizedIds = Array.from(new Set(rawIds.map(id => id ? String(id).trim().toLowerCase() : "").filter(Boolean)));
  if (normalizedIds.length === 0) return [];

  const [{ rows }, activeOrQueuedIds] = await Promise.all([
    pool.query<{ source_job_id: string; external_job_id: string }>(
      `
      SELECT LOWER(TRIM(source_job_id)) AS source_job_id, LOWER(TRIM(external_job_id)) AS external_job_id
      FROM jobs
      WHERE LOWER(TRIM(source_job_id)) = ANY($1::text[]) OR LOWER(TRIM(external_job_id)) = ANY($1::text[])
      `,
      [normalizedIds]
    ),
    filterActiveAndQueuedJobIds(normalizedIds),
  ]);

  const existingIds = new Set<string>(activeOrQueuedIds);

  for (const row of rows) {
    if (row.source_job_id) existingIds.add(row.source_job_id.trim().toLowerCase());
    if (row.external_job_id) existingIds.add(row.external_job_id.trim().toLowerCase());
  }

  return normalizedIds.filter(id => !existingIds.has(id));
}

export async function isJobExisting(jobId: string): Promise<boolean> {
  if (!jobId) return false;
  const dup = await checkJobDuplicate({ jobId });
  return dup.exists;
}

async function insertJobRow(
  data: DataJob,
  cleanSourceJobId: string,
  cleanJobId: string | null
): Promise<string> {
  const initialStatus: JobStatus = data.status && isValidJobStatus(data.status)
    ? data.status
    : data.isEligible === true
      ? "open_to_apply"
      : data.isEligible === false
        ? "not_eligible"
        : "review_pending";

  const query = `
    INSERT INTO jobs (
      source,
      source_job_id,
      company,
      external_job_id,
      description,
      apply_link,
      added_date,
      portal_link, 
      role,
      fit_resume,
      status
    )
    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11::job_status)
    RETURNING id;
  `;

  const values = [
    data.sourceName,
    cleanSourceJobId,
    data.companyName,
    cleanJobId,
    data.description,
    data.link,
    new Date(),
    data.portal_link || null,
    data.role,
    data.isEligible === true ? "General" : null,
    initialStatus,
  ];

  const { rows } = await pool.query(query, values);
  return rows[0].id;
}

export async function saveJob(data: DataJob): Promise<string> {
  if (isBlacklistedCompany(data.companyName)) {
    return "";
  }

  const cleanSourceJobId = data.sourceJobId ? String(data.sourceJobId).trim().toLowerCase() : "";
  const cleanJobId = data.jobId ? String(data.jobId).trim().toLowerCase() : null;
  const checkInput: JobDuplicateCheckInput = {
    jobId: cleanSourceJobId,
    extraIds: [cleanJobId],
    portalApplyLink: data.portal_link,
    websiteApplyLink: data.link,
  };

  if (getCurrentJobLockContext()?.claimToken) {
    const dup = await checkJobDuplicate(checkInput);
    if (dup.exists) {
      return "";
    }
    return await insertJobRow(data, cleanSourceJobId, cleanJobId);
  }

  const outcome = await withJobProcessingLock(checkInput, async () => {
    return await insertJobRow(data, cleanSourceJobId, cleanJobId);
  });
  return outcome.skipped ? "" : outcome.result;
}

export async function saveEligibleAndAppliedJob(data: DataJob): Promise<string> {
  if (isBlacklistedCompany(data.companyName)) {
    return "";
  }

  const cleanSourceJobId = data.sourceJobId ? String(data.sourceJobId).trim().toLowerCase() : "";
  const cleanJobId = data.jobId ? String(data.jobId).trim().toLowerCase() : null;

  const dup = await checkJobDuplicate({
    jobId: cleanSourceJobId,
    extraIds: [cleanJobId],
    portalApplyLink: data.portal_link,
    websiteApplyLink: data.link,
  });
  if (dup.exists && dup.existingRowId) {
    const updateQuery = `
      UPDATE jobs
      SET status = 'applied'::job_status,
          applied_date = COALESCE(applied_date, $1),
          is_auto_apply = true,
          fit_resume = COALESCE(NULLIF(fit_resume, 'NONE'), 'General')
      WHERE id = $2
      RETURNING id;
    `;
    const { rows } = await pool.query(updateQuery, [new Date(), dup.existingRowId]);
    return rows[0]?.id ? String(rows[0].id) : dup.existingRowId;
  }

  const query = `
    INSERT INTO jobs (
      source,
      source_job_id,
      company,
      external_job_id,
      description,
      apply_link,
      fit_resume,
      added_date,
      applied_date,
      portal_link,
      role,
      is_auto_apply,
      status
    )
    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13::job_status)
    RETURNING id;
  `;

  const values = [
    data.sourceName,
    cleanSourceJobId,
    data.companyName,
    cleanJobId,
    data.description,
    data.link,
    'General',
    new Date(),
    new Date(),
    data.portal_link || null,
    data.role,
    true,
    'applied'
  ];

  const { rows } = await pool.query(query, values);
  return rows[0].id;
}


let selectionProbColReady = false;

async function ensureSelectionProbabilityColumn(): Promise<void> {
  if (selectionProbColReady) return;
  try {
    await pool.query("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS selection_probability NUMERIC(5,2);");
    selectionProbColReady = true;
  } catch {
    // Column migration may require write privileges in restricted DB setups; keep non-fatal.
  }
}

function parseSelectionProbabilityFromDesc(description: string | null): number | null {
  if (!description) return null;
  try {
    const parsed = JSON.parse(description);
    if (parsed && parsed.selection_probability !== undefined && parsed.selection_probability !== null) {
      const n = Number(parsed.selection_probability);
      return Number.isFinite(n) ? n : null;
    }
  } catch {
    // Ignore non-JSON descriptions
  }
  return null;
}

export interface DataJobFrontend {
  id: string;
  sourceName: string;
  companyName: string | null;
  description: string | null;
  link: string | null;
  status: JobStatus;
  addedDate: string | null;
  appliedDate?: string | null;
  portal_link: string | null;
  role: string | null;
  isAutoApply?: boolean;
  fitResume?: string | null;
  resumePath?: string | null;
  matchedRole?: string | null;
  resumeMatchScore?: number | null;
  selectionProbability?: number | null;
  shortlistingChances?: string | null;
}

export async function getAllEligibleJobs(): Promise<DataJobFrontend[]> {
  await ensureSelectionProbabilityColumn();
  const { getTracksOrdered } = await import("../../profile/loader.ts");
  const tracks = getTracksOrdered();
  const escapeSql = (s: string) => s.replace(/'/g, "''");
  const whenClauses = tracks.map((t) => `WHEN '${escapeSql(t.id)}' THEN ${t.priority}`).join("\n        ");
  const defaultPriority = tracks.length + 1;
  const query = `
    SELECT id, source, company, description, apply_link, status, added_date, applied_date, portal_link, role, is_auto_apply, fit_resume, resume_path, matched_role, resume_match_score, selection_probability, shortlisting_chances
    FROM jobs
    WHERE status = 'open_to_apply'
    ORDER BY
      CASE fit_resume
        ${whenClauses}
        ELSE ${defaultPriority}
      END ASC,
      id DESC
  `;

  const { rows } = await pool.query(query);

  return rows.map(r => ({
    id: String(r.id),
    sourceName: r.source,
    companyName: r.company,
    description: r.description,
    link: r.apply_link,
    status: r.status as JobStatus,
    addedDate: r.added_date ? new Date(r.added_date).toISOString() : null,
    appliedDate: r.applied_date ? new Date(r.applied_date).toISOString() : null,
    portal_link: r.portal_link,
    role: r.role,
    isAutoApply: r.is_auto_apply !== null ? Boolean(r.is_auto_apply) : undefined,
    fitResume: r.fit_resume,
    resumePath: r.resume_path || null,
    matchedRole: r.matched_role || null,
    resumeMatchScore: r.resume_match_score !== null && r.resume_match_score !== undefined ? Number(r.resume_match_score) : null,
    selectionProbability: r.selection_probability !== null && r.selection_probability !== undefined
      ? Number(r.selection_probability)
      : parseSelectionProbabilityFromDesc(r.description),
    shortlistingChances: r.shortlisting_chances || null,
  }));
}

export async function getJobById(jobId: string): Promise<DataJobFrontend | null> {
  const cleanId = String(jobId || "").trim();
  if (!cleanId) return null;

  await ensureSelectionProbabilityColumn();

  const whereClause = isUuid(cleanId)
    ? "id = $1::uuid OR source_job_id = $1::text OR external_job_id = $1::text"
    : "source_job_id = $1 OR external_job_id = $1";

  const { rows } = await pool.query(
    `
    SELECT id, source, company, description, apply_link, status, added_date, applied_date, portal_link, role, is_auto_apply, fit_resume, resume_path, matched_role, resume_match_score, selection_probability, shortlisting_chances
    FROM jobs
    WHERE ${whereClause}
    LIMIT 1
    `,
    [cleanId]
  );

  if (rows.length === 0) return null;
  const r = rows[0];
  return {
    id: String(r.id),
    sourceName: r.source,
    companyName: r.company,
    description: r.description,
    link: r.apply_link,
    status: r.status as JobStatus,
    addedDate: r.added_date ? new Date(r.added_date).toISOString() : null,
    appliedDate: r.applied_date ? new Date(r.applied_date).toISOString() : null,
    portal_link: r.portal_link,
    role: r.role,
    isAutoApply: r.is_auto_apply !== null ? Boolean(r.is_auto_apply) : undefined,
    fitResume: r.fit_resume,
    resumePath: r.resume_path || null,
    matchedRole: r.matched_role || null,
    resumeMatchScore: r.resume_match_score !== null && r.resume_match_score !== undefined ? Number(r.resume_match_score) : null,
    selectionProbability: r.selection_probability !== null && r.selection_probability !== undefined
      ? Number(r.selection_probability)
      : parseSelectionProbabilityFromDesc(r.description),
    shortlistingChances: r.shortlisting_chances || null,
  };
}

export async function updateJobStatus(
  jobId: string,
  status: JobStatus
): Promise<{ id: string; status: JobStatus; appliedDate: string | null } | null> {
  if (!jobId || !isValidJobStatus(status)) return null;

  const whereClause = isUuid(jobId)
    ? "id = $1::uuid OR source_job_id = $1::text OR external_job_id = $1::text"
    : "source_job_id = $1 OR external_job_id = $1";

  const query =
    status === "applied"
      ? `
        UPDATE jobs
        SET status = $2::job_status,
            applied_date = COALESCE(applied_date, CURRENT_DATE)
        WHERE ${whereClause}
        RETURNING id, status, applied_date
      `
      : `
        UPDATE jobs
        SET status = $2::job_status,
            applied_date = NULL,
            is_auto_apply = NULL
        WHERE ${whereClause}
        RETURNING id, status, applied_date
      `;

  const { rows } = await pool.query<{
    id: string;
    status: JobStatus;
    applied_date: Date | null;
  }>(query, [jobId, status]);

  if (rows.length === 0) return null;
  return {
    id: String(rows[0].id),
    status: rows[0].status,
    appliedDate: rows[0].applied_date ? new Date(rows[0].applied_date).toISOString() : null,
  };
}



export interface AnalyticsFilter {
  dateRange: string;
  sourceName?: string;
  companyName?: string;
  status?: string;
  page?: number;
  limit?: number;
}

export interface AnalyticsData {
  summary: {
    totalJobs: number;
    pendingAiJobs: number;
    notEligibleJobs: number;
    eligibleJobs: number;
    appliedJobs: number;
    expiredJobs: number;
    autoAppliedJobs: number;
    manualAppliedJobs: number;
  };
  timeSeries: {
    date: string;
    totalJobs: number;
    eligibleJobs: number;
    appliedJobs: number;
  }[];
  actionableJobsBySource: { name: string; toApply: number; autoApplied: number; manualApplied: number }[];
  jobsBySource: { name: string; count: number }[];
  topCompanies: { name: string; count: number }[];
  statusBreakdown: { name: string; value: number }[];
  jobsList: any[];
  pagination: {
    total: number;
    page: number;
    limit: number;
  };
}

export async function getAnalyticsData(filters: AnalyticsFilter): Promise<AnalyticsData> {
  const { dateRange, sourceName, companyName, status, page = 1, limit = 10 } = filters;

  let startDate = new Date();
  switch (dateRange) {
    case 'today': startDate.setHours(0, 0, 0, 0); break;
    case '1d': startDate.setDate(startDate.getDate() - 1); break;
    case '2d': startDate.setDate(startDate.getDate() - 2); break;
    case '3d': startDate.setDate(startDate.getDate() - 3); break;
    case '1w': startDate.setDate(startDate.getDate() - 7); break;
    case '2w': startDate.setDate(startDate.getDate() - 14); break;
    case '1m': startDate.setMonth(startDate.getMonth() - 1); break;
    case '2m': startDate.setMonth(startDate.getMonth() - 2); break;
    case '3m': startDate.setMonth(startDate.getMonth() - 3); break;
    case '6m': startDate.setMonth(startDate.getMonth() - 6); break;
    case '1y': startDate.setFullYear(startDate.getFullYear() - 1); break;
    case '1.5y': startDate.setMonth(startDate.getMonth() - 18); break;
    case 'all':
    default:
      startDate = new Date(0);
      break;
  }

  const queryParams: any[] = [startDate];
  let filterQuery = `WHERE added_date >= $1`;

  let paramIndex = 2;
  if (sourceName) {
    filterQuery += ` AND source ILIKE $${paramIndex}`;
    queryParams.push(`%${sourceName}%`);
    paramIndex++;
  }

  if (companyName) {
    filterQuery += ` AND company ILIKE $${paramIndex}`;
    queryParams.push(`%${companyName}%`);
    paramIndex++;
  }

  if (status) {
    const normalized = status.trim().toLowerCase();
    const mappedStatus: JobStatus | null =
      normalized === "eligible"
        ? "open_to_apply"
        : normalized === "pending_ai"
          ? "review_pending"
          : normalized === "ineligible"
            ? "not_eligible"
            : isValidJobStatus(normalized)
              ? normalized
              : null;

    if (mappedStatus) {
      filterQuery += ` AND status = $${paramIndex}::job_status`;
      queryParams.push(mappedStatus);
      paramIndex++;
    }
  }

  const topCompaniesQuery = `
    SELECT company as name, COUNT(*) as count
    FROM jobs
    ${filterQuery} AND company IS NOT NULL AND status IN ('open_to_apply', 'applied', 'expired')
    GROUP BY company
    ORDER BY count DESC
    LIMIT 10
  `;

  const summaryQuery = `
    SELECT 
      COUNT(*) as total_jobs,
      COUNT(CASE WHEN status = 'applied' THEN 1 END) as applied_jobs,
      COUNT(CASE WHEN status = 'applied' AND is_auto_apply = true THEN 1 END) as auto_applied_jobs,
      COUNT(CASE WHEN status = 'applied' AND (is_auto_apply IS NULL OR is_auto_apply = false) THEN 1 END) as manual_applied_jobs,
      COUNT(CASE WHEN status = 'review_pending' THEN 1 END) as pending_ai_jobs,
      COUNT(CASE WHEN status = 'not_eligible' THEN 1 END) as not_eligible_jobs,
      COUNT(CASE WHEN status = 'expired' THEN 1 END) as expired_jobs,
      COUNT(CASE WHEN status = 'open_to_apply' THEN 1 END) as active_jobs
    FROM jobs
    ${filterQuery}
  `;

  const timeSeriesQuery = `
    WITH date_series AS (
      SELECT DATE(added_date) as date, 
             1 as is_added, 
             CASE WHEN status IN ('open_to_apply', 'applied', 'expired') THEN 1 ELSE 0 END as is_eligible,
             0 as is_applied 
      FROM jobs ${filterQuery}
      UNION ALL
      SELECT DATE(applied_date) as date, 
             0 as is_added, 
             0 as is_eligible,
             1 as is_applied 
      FROM jobs ${filterQuery} AND status = 'applied' AND applied_date IS NOT NULL
    )
    SELECT 
      date,
      SUM(is_added) as total_jobs,
      SUM(is_eligible) as eligible_jobs,
      SUM(is_applied) as applied_jobs
    FROM date_series
    WHERE date IS NOT NULL
    GROUP BY date
    ORDER BY date ASC
  `;

  const jobsBySourceQuery = `
    SELECT source as name, COUNT(*) as count
    FROM jobs
    ${filterQuery} AND source IS NOT NULL
    GROUP BY source
    ORDER BY count DESC
  `;

  const actionableJobsBySourceQuery = `
    SELECT 
      source as name, 
      COUNT(CASE WHEN status = 'open_to_apply' THEN 1 END) as to_apply,
      COUNT(CASE WHEN status = 'applied' AND is_auto_apply = true THEN 1 END) as auto_applied,
      COUNT(CASE WHEN status = 'applied' AND (is_auto_apply IS NULL OR is_auto_apply = false) THEN 1 END) as manual_applied
    FROM jobs
    ${filterQuery} AND source IS NOT NULL AND status IN ('open_to_apply', 'applied')
    GROUP BY source
    ORDER BY (COUNT(CASE WHEN status = 'open_to_apply' THEN 1 END) + COUNT(CASE WHEN status = 'applied' THEN 1 END)) DESC
  `;

  const totalJobsListQuery = `
    SELECT COUNT(*) as count
    FROM jobs
    ${filterQuery}
  `;

  const offset = (page - 1) * limit;

  await ensureSelectionProbabilityColumn();
  const jobsListQuery = `
    SELECT 
      id, source, company, description, apply_link, 
      status, added_date, portal_link,
      applied_date, role, is_auto_apply, fit_resume, resume_path,
      matched_role, resume_match_score, selection_probability, shortlisting_chances
    FROM jobs
    ${filterQuery}
    ORDER BY added_date DESC
    LIMIT $${paramIndex} OFFSET $${paramIndex + 1}
  `;

  const listQueryParams = [...queryParams, limit, offset];

  const [summaryResult, timeSeriesResult, sourceResult, actionableSourceResult, totalJobsListResult, jobsListResult, topCompaniesResult] = await Promise.all([
    pool.query(summaryQuery, queryParams),
    pool.query(timeSeriesQuery, queryParams),
    pool.query(jobsBySourceQuery, queryParams),
    pool.query(actionableJobsBySourceQuery, queryParams),
    pool.query(totalJobsListQuery, queryParams),
    pool.query(jobsListQuery, listQueryParams),
    pool.query(topCompaniesQuery, queryParams)
  ]);

  const summary = summaryResult.rows[0];

  const timeSeries = timeSeriesResult.rows.map(row => ({
    date: new Date(row.date).toISOString().split('T')[0],
    totalJobs: Number(row.total_jobs),
    eligibleJobs: Number(row.eligible_jobs),
    appliedJobs: Number(row.applied_jobs),
  }));

  const statusBreakdown = [
    { name: 'Review Pending', value: Number(summary.pending_ai_jobs) },
    { name: 'Not Eligible', value: Number(summary.not_eligible_jobs) },
    { name: 'Open To Apply', value: Number(summary.active_jobs) },
    { name: 'Applied', value: Number(summary.applied_jobs) },
    { name: 'Expired', value: Number(summary.expired_jobs) }
  ].filter(item => item.value > 0);

  const jobsList = jobsListResult.rows.map(r => ({
    id: String(r.id),
    sourceName: r.source,
    companyName: r.company,
    description: r.description,
    link: r.apply_link,
    status: r.status as JobStatus,
    addedDate: r.added_date ? new Date(r.added_date).toISOString() : null,
    portal_link: r.portal_link,
    appliedDate: r.applied_date ? new Date(r.applied_date).toISOString() : null,
    role: r.role,
    isAutoApply: r.is_auto_apply !== null ? Boolean(r.is_auto_apply) : undefined,
    fitResume: r.fit_resume,
    resumePath: r.resume_path || null,
    matchedRole: r.matched_role || null,
    resumeMatchScore: r.resume_match_score !== null && r.resume_match_score !== undefined ? Number(r.resume_match_score) : null,
    selectionProbability: r.selection_probability !== null && r.selection_probability !== undefined
      ? Number(r.selection_probability)
      : parseSelectionProbabilityFromDesc(r.description),
    shortlistingChances: r.shortlisting_chances || null,
  }));

  return {
    summary: {
      totalJobs: Number(summary.total_jobs),
      pendingAiJobs: Number(summary.pending_ai_jobs),
      notEligibleJobs: Number(summary.not_eligible_jobs),
      eligibleJobs: Number(summary.active_jobs),
      appliedJobs: Number(summary.applied_jobs),
      expiredJobs: Number(summary.expired_jobs),
      autoAppliedJobs: Number(summary.auto_applied_jobs),
      manualAppliedJobs: Number(summary.manual_applied_jobs)
    },
    timeSeries,
    actionableJobsBySource: actionableSourceResult.rows.map(r => ({ name: r.name, toApply: Number(r.to_apply), autoApplied: Number(r.auto_applied), manualApplied: Number(r.manual_applied) })),
    jobsBySource: sourceResult.rows.map(r => ({ name: r.name, count: Number(r.count) })),
    topCompanies: topCompaniesResult.rows.map(r => ({ name: r.name, count: Number(r.count) })),
    statusBreakdown,
    jobsList,
    pagination: {
      total: Number(totalJobsListResult.rows[0].count),
      page,
      limit
    }
  };
}

export async function getFilterOptions(sourceName?: string, companyName?: string): Promise<{ sources: string[], companies: string[] }> {
  // ... existing code ...
  let sourcesQuery = `SELECT DISTINCT source FROM jobs WHERE source IS NOT NULL`;
  let companiesQuery = `SELECT DISTINCT company FROM jobs WHERE company IS NOT NULL`;

  const sourceParams: any[] = [];
  const companyParams: any[] = [];

  if (companyName) {
    sourcesQuery += ` AND company ILIKE $1`;
    sourceParams.push(`%${companyName}%`);
  }
  sourcesQuery += ` ORDER BY source ASC`;

  if (sourceName) {
    companiesQuery += ` AND source ILIKE $1`;
    companyParams.push(`%${sourceName}%`);
  }
  companiesQuery += ` ORDER BY company ASC`;

  const [sourcesResult, companiesResult] = await Promise.all([
    pool.query(sourcesQuery, sourceParams),
    pool.query(companiesQuery, companyParams)
  ]);

  return {
    sources: sourcesResult.rows.map(r => r.source),
    companies: companiesResult.rows.map(r => r.company)
  };
}

export async function setJobsIneligibleStatus(jobIds: string[]): Promise<boolean> {
  if (!jobIds || jobIds.length === 0) return false;

  const uuidIds = jobIds.filter(id => isUuid(id));
  if (uuidIds.length === 0) return false;

  const query = `
    UPDATE jobs
    SET status = 'not_eligible'::job_status,
        applied_date = NULL,
        is_auto_apply = NULL,
        fit_resume = NULL
    WHERE id = ANY($1::uuid[])
      AND status = 'review_pending'::job_status
  `;

  const { rowCount } = await pool.query(query, [uuidIds]);
  return (rowCount ?? 0) > 0;
}

export async function getJobsByIds(jobIds: string[]): Promise<any[]> {
  if (!jobIds || jobIds.length === 0) return [];

  const uuidIds = Array.from(new Set(jobIds.filter(id => isUuid(id))));
  if (uuidIds.length === 0) return [];

  const query = `
    SELECT id, role, company, source, apply_link AS link, portal_link, status, is_auto_apply
    FROM jobs
    WHERE id = ANY($1::uuid[])
  `;

  const { rows } = await pool.query(query, [uuidIds]);
  return rows;
}

export async function getJobLinksById(
  jobId: string
): Promise<{ portal_link: string | null; apply_link: string | null } | null> {
  if (!jobId || !isUuid(jobId)) return null;

  const { rows } = await pool.query<{ portal_link: string | null; apply_link: string | null }>(
    `
    SELECT portal_link, apply_link
    FROM jobs
    WHERE id = $1::uuid
    LIMIT 1
    `,
    [jobId]
  );

  if (rows.length === 0) return null;
  return {
    portal_link: rows[0].portal_link ?? null,
    apply_link: rows[0].apply_link ?? null,
  };
}

export async function setJobAppliedFromPending(jobId: string): Promise<boolean> {
  if (!isUuid(jobId)) return false;

  const query = `
    UPDATE jobs
    SET status = 'applied'::job_status,
        applied_date = COALESCE(applied_date, CURRENT_DATE),
        fit_resume = COALESCE(NULLIF(fit_resume, 'NONE'), 'General')
    WHERE id = $1
  `;

  const { rowCount } = await pool.query(query, [jobId]);
  return (rowCount ?? 0) > 0;
}

export async function resetPendingJobStatus(jobId: string): Promise<boolean> {
  if (!isUuid(jobId)) return false;

  const query = `
    UPDATE jobs
    SET status = 'review_pending'::job_status,
        applied_date = NULL,
        fit_resume = NULL,
        is_auto_apply = NULL
    WHERE id = $1
  `;

  const { rowCount } = await pool.query(query, [jobId]);
  return (rowCount ?? 0) > 0;
}

export async function getJobResumeInfo(
  jobId: string
): Promise<{ id: string; resumePath: string | null; company: string | null; role: string | null } | null> {
  if (!jobId || !isUuid(jobId)) return null;

  const { rows } = await pool.query<{
    id: string;
    resume_path: string | null;
    company: string | null;
    role: string | null;
  }>(
    `
    SELECT id, resume_path, company, role
    FROM jobs
    WHERE id = $1::uuid
    LIMIT 1
    `,
    [jobId]
  );

  if (rows.length === 0) return null;
  return {
    id: String(rows[0].id),
    resumePath: rows[0].resume_path || null,
    company: rows[0].company || null,
    role: rows[0].role || null,
  };
}

export default pool;
