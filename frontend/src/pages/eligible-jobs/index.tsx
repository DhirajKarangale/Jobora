import { useState } from "react";
import type { Job, JobStatus } from "@/types";
import { useJobs } from "@/api/queries";
import { JobCard } from "./components/JobCard";
import { JobDetailModal } from "@/components/JobDetailModal";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { InlineLoader } from "@/components/LoadingState";
import { PageContainer, PageHeader } from "@/components/PageLayout";
import { EmptyState, ErrorBanner } from "@/components/FeedbackStates";
import { getApiErrorMessage } from "@/lib/utils";
import { Briefcase, Download, Sparkles } from "lucide-react";

export function JobGrid() {
  const { jobs, isFetching, error, refetchJobs, updateStatus, updatingJobIds } = useJobs();
  const [selectedJob, setSelectedJob] = useState<Job | null>(null);
  const [modalOpen, setModalOpen] = useState(false);

  const handleOpenDetail = (job: Job) => {
    setSelectedJob(job);
    setModalOpen(true);
  };

  const handleStatusChange = (jobId: string, newStatus: JobStatus) => {
    updateStatus({ jobId, status: newStatus });
  };

  const activeSelectedJob = selectedJob
    ? (jobs?.find((j) => j.id === selectedJob.id) ?? selectedJob)
    : null;

  return (
    <PageContainer>
      <PageHeader
        title="Eligible Jobs"
        description="Review and apply to AI-matched eligible job opportunities."
        icon={Briefcase}
        actions={
          <Button
            size="lg"
            onClick={() => void refetchJobs()}
            disabled={isFetching}
            className="bg-gradient-to-r from-indigo-600 via-purple-600 to-indigo-600 hover:from-indigo-500 hover:to-purple-500 text-white font-semibold px-5 h-9 rounded-lg shadow-sm cursor-pointer disabled:cursor-not-allowed"
          >
            {isFetching ? (
              <Spinner size="md" className="mr-2" label="Fetching eligible jobs" />
            ) : (
              <Download className="w-4 h-4 mr-2" />
            )}
            {isFetching ? "Fetching Jobs..." : "Get Eligible Jobs"}
          </Button>
        }
      />

      {isFetching && (
        <div role="status" aria-label="Fetching eligible jobs" className="space-y-4 py-2">
          <InlineLoader label="Fetching AI-matched eligible jobs..." />
          <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-4 sm:gap-5">
            {[1, 2, 3, 4, 5, 6, 7, 8].map((i) => (
              <div key={i} className="h-56 rounded-xl border border-border/60 bg-card p-5 flex flex-col justify-between">
                <div className="space-y-3">
                  <div className="flex items-center justify-between">
                    <Skeleton className="h-3 w-16" />
                    <Skeleton className="h-4 w-12 rounded-full" />
                  </div>
                  <Skeleton className="h-3.5 w-2/3 mx-auto" />
                  <Skeleton className="h-5 w-4/5 mx-auto" />
                  <div className="flex justify-center gap-1.5 pt-1">
                    <Skeleton className="h-5 w-16 rounded-full" />
                    <Skeleton className="h-5 w-14 rounded-full" />
                  </div>
                </div>
                <div className="flex gap-2">
                  <Skeleton className="h-9 flex-1 rounded-lg" />
                  <Skeleton className="h-9 flex-1 rounded-lg" />
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {error && !isFetching && (
        <ErrorBanner
          variant="panel"
          title="Failed to load jobs"
          message={getApiErrorMessage(error, "Check backend server connectivity.")}
          onRetry={() => void refetchJobs()}
          className="py-12"
        />
      )}

      {jobs === undefined && !isFetching && !error && (
        <EmptyState
          variant="dashed"
          icon={Sparkles}
          title="Ready to load eligible jobs"
          description="Click Get Eligible Jobs above to fetch your AI-matched job opportunities."
          iconClassName="w-10 h-10 text-indigo-500/35"
          className="py-16"
        />
      )}

      {jobs !== undefined && (jobs === null || jobs.length === 0) && !isFetching && !error && (
        <EmptyState
          variant="dashed"
          icon={Sparkles}
          title="No Eligible Jobs Available"
          description="Run the scraper process first or check back once the AI worker has processed new job listings."
          iconClassName="w-10 h-10 text-indigo-500/35"
          className="py-16"
        />
      )}

      {Array.isArray(jobs) && jobs.length > 0 && !isFetching && (
        <div className="space-y-4">
          <div className="flex items-center justify-between text-xs font-semibold text-muted-foreground px-1">
            <span>Showing {jobs.length} Matched Job{jobs.length > 1 ? "s" : ""}</span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-4 sm:gap-5">
            {jobs.map((job: Job) => {
              const isUpdating = Boolean(updatingJobIds[job.id]);

              return (
                <JobCard
                  key={job.id}
                  job={job}
                  isUpdating={isUpdating}
                  onOpenDetail={handleOpenDetail}
                  onStatusChange={handleStatusChange}
                />
              );
            })}
          </div>
        </div>
      )}

      <JobDetailModal
        job={activeSelectedJob}
        open={modalOpen}
        onOpenChange={setModalOpen}
      />
    </PageContainer>
  );
}
