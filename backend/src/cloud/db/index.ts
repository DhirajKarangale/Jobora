import { type DataJob, isBlacklistedCompany } from "../../utils/constants.ts";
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
      fit_resume
    )
    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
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
    data.isEligible === true ? 'General' : (data.isEligible === false ? 'NONE' : null)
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
      SET applied_date = COALESCE(applied_date, $1),
          is_auto_apply = true,
          fit_resume = CASE WHEN fit_resume IS NULL OR fit_resume = 'NONE' THEN 'General' ELSE fit_resume END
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
      is_auto_apply
    )
    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12)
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
    true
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
  isApplied: boolean;
  addedDate: string | null;
  isExpired: boolean;
  portal_link: string | null;
  role: string | null;
  fitResume?: string | null;
  resumePath?: string | null;
  matchedRole?: string | null;
  resumeMatchScore?: number | null;
  selectionProbability?: number | null;
  shortlistingChances?: string | null;
}

export async function getAllEligibleJobs(): Promise<DataJobFrontend[]> {
  await ensureSelectionProbabilityColumn();
  const query = `
    SELECT id, source, company, description, apply_link, (applied_date IS NOT NULL) AS isapplied, added_date, is_expired, portal_link, role, fit_resume, resume_path, matched_role, resume_match_score, selection_probability, shortlisting_chances
    FROM jobs
    WHERE fit_resume IS NOT NULL 
      AND fit_resume != 'NONE'
      AND applied_date IS NULL
      AND (is_expired IS NULL OR is_expired = false)
    ORDER BY
      CASE fit_resume
        WHEN 'AI' THEN 1
        WHEN 'MERN' THEN 2
        WHEN 'FullStack' THEN 2
        WHEN 'Java' THEN 3
        WHEN 'Backend' THEN 3
        ELSE 4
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
    isApplied: Boolean(r.isapplied),
    addedDate: r.added_date ? new Date(r.added_date).toISOString() : null,
    isExpired: Boolean(r.is_expired),
    portal_link: r.portal_link,
    role: r.role,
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

export async function setJobAppliedStatus(jobId: string, isApplied: boolean): Promise<boolean> {
  if (!jobId) return false;

  let query = "";
  let params: any[] = [];

  const appliedValue = isApplied ? new Date() : null;

  if (isUuid(jobId)) {
    query = `
      UPDATE jobs
      SET applied_date = $2
      WHERE id = $1::uuid OR source_job_id = $1::text OR external_job_id = $1::text
    `;
    params = [jobId, appliedValue];
  } else {
    query = `
      UPDATE jobs
      SET applied_date = $2
      WHERE source_job_id = $1 OR external_job_id = $1
    `;
    params = [jobId, appliedValue];
  }

  const { rowCount } = await pool.query(query, params);
  return (rowCount ?? 0) > 0;
}

export async function setJobExpiredStatus(jobId: string, isExpired: boolean): Promise<boolean> {
  if (!jobId) return false;

  let query = "";
  let params: any[] = [];

  if (isUuid(jobId)) {
    query = `
      UPDATE jobs
      SET is_expired = $2
      WHERE id = $1::uuid OR source_job_id = $1::text OR external_job_id = $1::text
    `;
    params = [jobId, isExpired];
  } else {
    query = `
      UPDATE jobs
      SET is_expired = $2
      WHERE source_job_id = $1 OR external_job_id = $1
    `;
    params = [jobId, isExpired];
  }

  const { rowCount } = await pool.query(query, params);
  return (rowCount ?? 0) > 0;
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
    if (status === 'applied') {
      filterQuery += ` AND applied_date IS NOT NULL`;
    } else if (status === 'eligible') {
      filterQuery += ` AND applied_date IS NULL AND fit_resume IS NOT NULL AND fit_resume != 'NONE' AND (is_expired IS NULL OR is_expired = false)`;
    } else if (status === 'pending_ai') {
      filterQuery += ` AND applied_date IS NULL AND fit_resume IS NULL AND (is_expired IS NULL OR is_expired = false)`;
    } else if (status === 'not_eligible' || status === 'ineligible') {
      filterQuery += ` AND fit_resume = 'NONE'`;
    } else if (status === 'expired') {
      filterQuery += ` AND is_expired = true`;
    }
  }

  const topCompaniesQuery = `
    SELECT company as name, COUNT(*) as count
    FROM jobs
    ${filterQuery} AND company IS NOT NULL AND ((fit_resume IS NOT NULL AND fit_resume != 'NONE') OR applied_date IS NOT NULL)
    GROUP BY company
    ORDER BY count DESC
    LIMIT 10
  `;

  const summaryQuery = `
    SELECT 
      COUNT(*) as total_jobs,
      COUNT(CASE WHEN applied_date IS NOT NULL THEN 1 END) as applied_jobs,
      COUNT(CASE WHEN applied_date IS NOT NULL AND is_auto_apply = true THEN 1 END) as auto_applied_jobs,
      COUNT(CASE WHEN applied_date IS NOT NULL AND (is_auto_apply IS NULL OR is_auto_apply = false) THEN 1 END) as manual_applied_jobs,
      COUNT(CASE WHEN fit_resume IS NULL AND applied_date IS NULL THEN 1 END) as pending_ai_jobs,
      COUNT(CASE WHEN fit_resume = 'NONE' THEN 1 END) as not_eligible_jobs,
      COUNT(CASE WHEN is_expired = true THEN 1 END) as expired_jobs,
      COUNT(CASE WHEN fit_resume IS NOT NULL AND fit_resume != 'NONE' AND applied_date IS NULL AND (is_expired IS NULL OR is_expired = false) THEN 1 END) as active_jobs
    FROM jobs
    ${filterQuery}
  `;

  const timeSeriesQuery = `
    WITH date_series AS (
      SELECT DATE(added_date) as date, 
             1 as is_added, 
             CASE WHEN (fit_resume IS NOT NULL AND fit_resume != 'NONE') OR (applied_date IS NOT NULL AND fit_resume IS NULL) THEN 1 ELSE 0 END as is_eligible,
             0 as is_applied 
      FROM jobs ${filterQuery}
      UNION ALL
      SELECT DATE(applied_date) as date, 
             0 as is_added, 
             0 as is_eligible,
             1 as is_applied 
      FROM jobs ${filterQuery} AND applied_date IS NOT NULL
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
      COUNT(CASE WHEN applied_date IS NULL AND (is_expired IS NULL OR is_expired = false) AND (fit_resume IS NOT NULL AND fit_resume != 'NONE') THEN 1 END) as to_apply,
      COUNT(CASE WHEN applied_date IS NOT NULL AND is_auto_apply = true THEN 1 END) as auto_applied,
      COUNT(CASE WHEN applied_date IS NOT NULL AND (is_auto_apply IS NULL OR is_auto_apply = false) THEN 1 END) as manual_applied
    FROM jobs
    ${filterQuery} AND source IS NOT NULL AND ((fit_resume IS NOT NULL AND fit_resume != 'NONE') OR applied_date IS NOT NULL)
    GROUP BY source
    ORDER BY (COUNT(CASE WHEN applied_date IS NULL AND (is_expired IS NULL OR is_expired = false) AND (fit_resume IS NOT NULL AND fit_resume != 'NONE') THEN 1 END) + COUNT(CASE WHEN applied_date IS NOT NULL THEN 1 END)) DESC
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
      (applied_date IS NOT NULL) AS isapplied, 
      added_date, is_expired, portal_link,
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
    { name: 'Pending AI', value: Number(summary.pending_ai_jobs) },
    { name: 'Not Eligible', value: Number(summary.not_eligible_jobs) },
    { name: 'Open (To Apply)', value: Number(summary.active_jobs) },
    { name: 'Applied', value: Number(summary.applied_jobs) },
    { name: 'Expired', value: Number(summary.expired_jobs) }
  ].filter(item => item.value > 0);

  const jobsList = jobsListResult.rows.map(r => ({
    id: String(r.id),
    sourceName: r.source,
    companyName: r.company,
    description: r.description,
    link: r.apply_link,
    isApplied: Boolean(r.isapplied),
    addedDate: r.added_date ? new Date(r.added_date).toISOString() : null,
    isExpired: Boolean(r.is_expired),
    portal_link: r.portal_link,
    isEligible: r.fit_resume !== null ? (r.fit_resume !== 'NONE') : undefined,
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
    SET fit_resume = 'NONE'
    WHERE id = ANY($1::uuid[])
  `;

  const { rowCount } = await pool.query(query, [uuidIds]);
  return (rowCount ?? 0) > 0;
}

export async function getJobsByIds(jobIds: string[]): Promise<any[]> {
  if (!jobIds || jobIds.length === 0) return [];

  const uuidIds = jobIds.filter(id => isUuid(id));
  if (uuidIds.length === 0) return [];

  const query = `
    SELECT id, role, company, source, apply_link AS link, portal_link
    FROM jobs
    WHERE id = ANY($1::uuid[])
      AND fit_resume IS NULL
      AND applied_date IS NULL
  `;

  const { rows } = await pool.query(query, [uuidIds]);
  return rows;
}

export async function setJobAppliedFromPending(jobId: string): Promise<boolean> {
  if (!isUuid(jobId)) return false;

  const query = `
    UPDATE jobs
    SET applied_date = CURRENT_DATE, fit_resume = 'General'
    WHERE id = $1
  `;

  const { rowCount } = await pool.query(query, [jobId]);
  return (rowCount ?? 0) > 0;
}

export async function resetPendingJobStatus(jobId: string): Promise<boolean> {
  if (!isUuid(jobId)) return false;

  const query = `
    UPDATE jobs
    SET applied_date = NULL, fit_resume = NULL, is_auto_apply = NULL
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
