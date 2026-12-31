import type { Job, JobStatus } from "@/types";
import { parseJobDescription, getSourceShortName } from "@/api/queries";
import { getJobStatusMeta } from "@/components/jobStatusMeta";
import { Card, CardHeader, CardTitle, CardContent, CardFooter } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { JobStatusDropdown } from "@/components/JobStatusDropdown";
import { DownloadResumeButton } from "@/components/DownloadResumeButton";
import { Building2, Eye, ExternalLink } from "lucide-react";

interface JobCardProps {
  job: Job;
  isUpdating: boolean;
  onOpenDetail: (job: Job) => void;
  onStatusChange: (jobId: string, newStatus: JobStatus) => void;
}

export function JobCard({
  job,
  isUpdating,
  onOpenDetail,
  onStatusChange,
}: JobCardProps) {
  const parsed = parseJobDescription(job.description);
  const sourceShort = getSourceShortName(job.sourceName);
  const displayTitle = job.role || parsed.title || (job.description ? job.description.slice(0, 50) + "..." : "Untitled Role");
  const statusMeta = getJobStatusMeta(job.status);
  const matchedRole = job.matchedRole || (typeof parsed.data?.matched_role === "string" ? parsed.data.matched_role : null);
  const matchScore =
    typeof job.resumeMatchScore === "number"
      ? job.resumeMatchScore
      : typeof parsed.data?.resume_match_score === "number"
        ? parsed.data.resume_match_score
        : null;
  const selectionProb =
    typeof job.selectionProbability === "number"
      ? job.selectionProbability
      : typeof parsed.data?.selection_probability === "number"
        ? parsed.data.selection_probability
        : null;
  const shortlistingChances =
    job.shortlistingChances ||
    (typeof parsed.data?.shortlisting_chances === "string" ? parsed.data.shortlisting_chances : null);

  return (
    <Card
      tabIndex={0}
      onClick={() => onOpenDetail(job)}
      onKeyDown={(e) => {
        if (e.target === e.currentTarget && (e.key === "Enter" || e.key === " ")) {
          e.preventDefault();
          onOpenDetail(job);
        }
      }}
      className={`group relative flex flex-col justify-between border transition-all duration-300 rounded-xl shadow-xs hover:shadow-lg overflow-hidden min-w-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500/50 ${statusMeta.cardClass}`}
    >
      <CardHeader className="pt-4 pb-2 px-4 space-y-1">
        <div className="flex items-center justify-between w-full">
          <div className="text-[10px] text-muted-foreground/80 font-medium tracking-wide">
            {job.addedDate ? new Date(job.addedDate).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' }) : ""}
          </div>
          
          <div className="flex items-center gap-1.5">
            {parsed.data?.match_tier?.toUpperCase() === "STRETCH" && (
              <Badge
                variant="outline"
                className="bg-amber-500/10 backdrop-blur-xs font-semibold text-[8px] uppercase tracking-wider text-amber-600 dark:text-amber-400 border-amber-500/30 px-1.5 py-0 rounded-full"
                title="Borderline / Stretch Eligible Role"
              >
                Stretch
              </Badge>
            )}
            {job.fitResume && job.fitResume !== "NONE" && (
              <Badge
                variant="outline"
                className="bg-emerald-500/10 backdrop-blur-xs font-semibold text-[8px] uppercase tracking-wider text-emerald-600 dark:text-emerald-400 border-emerald-500/20 px-1.5 py-0 rounded-full"
                title="Best Fit Resume"
              >
                {job.fitResume}
              </Badge>
            )}
            <Badge
              variant="outline"
              className="bg-muted/90 backdrop-blur-xs font-semibold text-[8px] uppercase tracking-wider text-indigo-600 dark:text-indigo-400 border-indigo-500/20 px-1.5 py-0 rounded-full"
            >
              {sourceShort}
            </Badge>
          </div>
        </div>

        <div className="flex items-center justify-center gap-1.5 text-xs text-muted-foreground font-medium pt-1">
          <Building2 className="w-3.5 h-3.5 text-indigo-500 shrink-0" />
          <span className="truncate max-w-[140px]" title={job.companyName || "Unknown Company"}>
            {job.companyName || "Unknown Company"}
          </span>
        </div>
      </CardHeader>

      <CardContent className="px-4 py-2 flex-1 flex flex-col items-center justify-center text-center space-y-3">
        <CardTitle className="text-sm font-semibold text-foreground/90 leading-snug line-clamp-2 text-center">
          {displayTitle}
        </CardTitle>

        {(matchedRole || matchScore !== null || selectionProb !== null) && (
          <div className="flex flex-col items-center gap-1 w-full">
            {matchedRole && (
              <span
                className="text-[11px] font-medium text-teal-700 dark:text-teal-300 truncate max-w-full"
                title={`Matched Role: ${matchedRole}`}
              >
                Matched: {matchedRole}
              </span>
            )}
            {(matchScore !== null || selectionProb !== null) && (
              <div className="flex items-center justify-center gap-1 flex-wrap">
                {matchScore !== null && (
                  <Badge
                    variant="outline"
                    className="bg-teal-500/10 text-teal-700 dark:text-teal-300 border-teal-500/25 font-semibold text-[9px] uppercase tracking-wider px-2 py-0 rounded-full"
                  >
                    {Math.round(matchScore)}% Match{shortlistingChances ? ` · ${shortlistingChances.replace(/_/g, " ")}` : ""}
                  </Badge>
                )}
                {selectionProb !== null && (
                  <Badge
                    variant="outline"
                    className="bg-indigo-500/10 text-indigo-700 dark:text-indigo-300 border-indigo-500/25 font-semibold text-[9px] uppercase tracking-wider px-2 py-0 rounded-full"
                    title="Uncalibrated heuristic shortlist-fit estimate (distinct from JD Match Score)"
                  >
                    ~{Math.round(selectionProb)}% Est.
                  </Badge>
                )}
              </div>
            )}
          </div>
        )}

        <div className="flex items-center justify-center gap-2 pt-1 flex-wrap">
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              onOpenDetail(job);
            }}
            className="inline-flex items-center gap-1 text-[11px] font-medium text-indigo-600 dark:text-indigo-400 bg-indigo-500/10 hover:bg-indigo-500/20 px-2.5 py-1 rounded-md transition-colors cursor-pointer focus:outline-none"
          >
            <Eye className="w-3 h-3" />
            View Details
          </button>

          <JobStatusDropdown
            jobId={job.id}
            status={job.status}
            onStatusChange={onStatusChange}
            isUpdating={isUpdating}
            size="sm"
          />

          <DownloadResumeButton
            jobId={job.id}
            resumePath={job.resumePath}
            variant="inline"
          />
        </div>
      </CardContent>

      <CardFooter className="pt-2 pb-4 px-4 w-full flex items-center gap-2" onClick={(e) => e.stopPropagation()}>
        {job.portal_link ? (
          <a href={job.portal_link} target="_blank" rel="noopener noreferrer" className="flex-1 min-w-0">
            <Button
              size="sm"
              variant="outline"
              className="w-full bg-indigo-50/50 hover:bg-indigo-100/50 text-indigo-700 dark:bg-indigo-950/30 dark:hover:bg-indigo-900/50 dark:text-indigo-300 border-indigo-200 dark:border-indigo-800 font-semibold rounded-lg text-xs h-9 whitespace-nowrap px-2.5"
            >
              Portal Link
              <ExternalLink className="w-3.5 h-3.5 ml-1.5 shrink-0" />
            </Button>
          </a>
        ) : (
          <Button
            size="sm"
            variant="outline"
            disabled
            title="No portal link available for this job"
            className="flex-1 min-w-0 font-semibold rounded-lg text-xs h-9 whitespace-nowrap px-2.5 opacity-60"
          >
            Portal Link
            <ExternalLink className="w-3.5 h-3.5 ml-1.5 shrink-0" />
          </Button>
        )}
        {job.link ? (
          <a href={job.link} target="_blank" rel="noopener noreferrer" className="flex-1 min-w-0">
            <Button
              size="sm"
              className="w-full bg-gradient-to-r from-indigo-600 via-purple-600 to-indigo-700 hover:from-indigo-500 hover:to-purple-500 text-white font-bold rounded-lg shadow-xs hover:shadow-indigo-500/25 transition-all duration-200 text-xs h-9 whitespace-nowrap px-2.5"
            >
              Apply
              <ExternalLink className="w-3.5 h-3.5 ml-1.5 shrink-0" />
            </Button>
          </a>
        ) : (
          <Button
            variant="secondary"
            disabled
            size="sm"
            className="flex-1 min-w-0 rounded-lg text-xs h-9 whitespace-nowrap px-2.5"
          >
            No Link
          </Button>
        )}
      </CardFooter>
    </Card>
  );
}
