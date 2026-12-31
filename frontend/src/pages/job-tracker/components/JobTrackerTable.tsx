import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Globe, Building2, Eye, ChevronLeft, ChevronRight, ExternalLink } from "lucide-react";
import { DownloadResumeButton } from "@/components/DownloadResumeButton";
import { JobStatusDropdown } from "@/components/JobStatusDropdown";
import { useUpdateJobStatus } from "@/api/queries";
import type { Job, JobStatus } from "@/types";

interface JobTrackerTableProps {
  jobsList: Job[];
  pagination?: { total: number; page: number; limit: number };
  onPageChange?: (page: number) => void;
  onSelectJob: (job: Job) => void;
}

export function JobTrackerTable({ jobsList, pagination, onPageChange, onSelectJob }: JobTrackerTableProps) {
  const { updateStatus, updatingJobIds } = useUpdateJobStatus();
  const totalPages = pagination ? Math.ceil(pagination.total / pagination.limit) : 1;
  const currentPage = pagination?.page || 1;

  const handleStatusChange = (jobId: string, newStatus: JobStatus) => {
    updateStatus({ jobId, status: newStatus });
  };

  return (
    <div className="bg-card rounded-2xl border border-border shadow-xs overflow-hidden">
      <div className="p-5 sm:p-6 border-b border-border space-y-1">
        <h3 className="text-lg font-bold">Tracked Jobs</h3>
        <p className="text-xs text-muted-foreground">
          {pagination
            ? pagination.total === 0
              ? "Showing 0 jobs"
              : `Showing ${(currentPage - 1) * pagination.limit + 1} to ${Math.min(currentPage * pagination.limit, pagination.total)} of ${pagination.total} jobs`
            : "List of jobs matching your current filters"}
        </p>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-sm text-left">
          <thead className="text-xs text-muted-foreground uppercase bg-muted/50 border-b border-border">
            <tr>
              <th className="px-6 py-4 font-semibold">Added Date</th>
              <th className="px-6 py-4 font-semibold">Source</th>
              <th className="px-6 py-4 font-semibold">Company</th>
              <th className="px-6 py-4 font-semibold">Role</th>
              <th className="px-6 py-4 font-semibold">Matched Role</th>
              <th className="px-6 py-4 font-semibold">Status</th>
              <th className="px-6 py-4 font-semibold text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {jobsList.map((job) => (
              <tr
                key={job.id}
                tabIndex={0}
                onClick={() => onSelectJob(job)}
                onKeyDown={(e) => {
                  if (e.target === e.currentTarget && (e.key === "Enter" || e.key === " ")) {
                    e.preventDefault();
                    onSelectJob(job);
                  }
                }}
                className="hover:bg-muted/30 transition-colors cursor-pointer focus-visible:outline-none focus-visible:bg-muted/40"
              >
                <td className="px-6 py-4 whitespace-nowrap text-muted-foreground">
                  {job.addedDate ? new Date(job.addedDate).toLocaleDateString() : "-"}
                </td>
                <td className="px-6 py-4">
                  <div className="flex items-center gap-2">
                    <Globe className="w-4 h-4 text-indigo-500" />
                    <span className="font-medium">{job.sourceName}</span>
                  </div>
                </td>
                <td className="px-6 py-4">
                  <div className="flex items-center gap-2 max-w-[200px]">
                    <Building2 className="w-4 h-4 text-emerald-500 shrink-0" />
                    <span className="truncate font-medium" title={job.companyName || ""}>
                      {job.companyName || "Unknown"}
                    </span>
                  </div>
                </td>
                <td className="px-6 py-4">
                  <div className="flex items-center gap-2 max-w-[200px]">
                    <span className="truncate font-medium" title={job.role || ""}>
                      {job.role || "-"}
                    </span>
                  </div>
                </td>
                <td className="px-6 py-4">
                  {job.matchedRole || typeof job.resumeMatchScore === "number" || typeof job.selectionProbability === "number" ? (
                    <div className="flex flex-col gap-1 max-w-[220px]">
                      {job.matchedRole && (
                        <span className="truncate text-xs font-medium text-foreground/90" title={job.matchedRole}>
                          {job.matchedRole}
                        </span>
                      )}
                      <div className="flex items-center gap-1 flex-wrap">
                        {typeof job.resumeMatchScore === "number" && (
                          <Badge variant="outline" className="w-fit bg-teal-500/10 text-teal-700 dark:text-teal-300 border-teal-500/25 text-[10px] px-1.5 py-0 font-semibold">
                            {Math.round(job.resumeMatchScore)}% Match{job.shortlistingChances ? ` · ${job.shortlistingChances.replace(/_/g, " ")}` : ""}
                          </Badge>
                        )}
                        {typeof job.selectionProbability === "number" && (
                          <Badge
                            variant="outline"
                            className="w-fit bg-indigo-500/10 text-indigo-700 dark:text-indigo-300 border-indigo-500/25 text-[10px] px-1.5 py-0 font-semibold"
                            title="Uncalibrated heuristic shortlist-fit estimate (distinct from JD Match Score)"
                          >
                            ~{Math.round(job.selectionProbability)}% Est.
                          </Badge>
                        )}
                      </div>
                    </div>
                  ) : (
                    <span className="text-muted-foreground">-</span>
                  )}
                </td>
                <td className="px-6 py-4">
                  <JobStatusDropdown
                    jobId={job.id}
                    status={job.status}
                    onStatusChange={handleStatusChange}
                    isUpdating={Boolean(updatingJobIds[job.id])}
                    size="sm"
                  />
                </td>
                <td className="px-6 py-4 text-right" onClick={(e) => e.stopPropagation()}>
                  <div className="flex justify-end items-center gap-1">
                    <DownloadResumeButton
                      jobId={job.id}
                      resumePath={job.resumePath}
                      variant="icon"
                    />
                    {job.portal_link && (
                      <a
                        href={job.portal_link}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="p-2 text-indigo-600 hover:text-indigo-500 hover:bg-indigo-500/10 rounded-lg transition-colors flex items-center justify-center"
                        title="View on Job Portal"
                      >
                        <Globe className="w-4 h-4" />
                      </a>
                    )}
                    {job.link && (
                      <a
                        href={job.link}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="p-2 text-emerald-600 hover:text-emerald-500 hover:bg-emerald-500/10 rounded-lg transition-colors flex items-center justify-center"
                        title="Direct Apply Link"
                      >
                        <ExternalLink className="w-4 h-4" />
                      </a>
                    )}
                    <Button
                      variant="ghost"
                      size="sm"
                      className="h-8 text-indigo-500 hover:text-indigo-600 hover:bg-indigo-500/10 ml-2 cursor-pointer"
                      onClick={() => onSelectJob(job)}
                    >
                      <Eye className="w-4 h-4 mr-1.5" />
                      View Details
                    </Button>
                  </div>
                </td>
              </tr>
            ))}
            {jobsList.length === 0 && (
              <tr>
                <td colSpan={7} className="px-6 py-12 text-center text-muted-foreground">
                  No jobs found matching the selected filters.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {pagination && totalPages > 1 && (
        <div className="p-4 border-t border-border flex items-center justify-between">
          <Button
            variant="outline"
            size="sm"
            onClick={() => onPageChange?.(currentPage - 1)}
            disabled={currentPage <= 1}
          >
            <ChevronLeft className="w-4 h-4 mr-1" /> Previous
          </Button>
          <span className="text-sm text-muted-foreground">
            Page {currentPage} of {totalPages}
          </span>
          <Button
            variant="outline"
            size="sm"
            onClick={() => onPageChange?.(currentPage + 1)}
            disabled={currentPage >= totalPages}
          >
            Next <ChevronRight className="w-4 h-4 ml-1" />
          </Button>
        </div>
      )}
    </div>
  );
}
