import { useState } from "react";
import type { Job, JobStatus } from "@/types";
import { useJobs } from "@/api/queries";
import { JobCard } from "./components/JobCard";
import { JobDetailModal } from "./components/JobDetailModal";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { InlineLoader } from "@/components/LoadingState";
import { Briefcase, Download, Sparkles, AlertCircle, RotateCcw } from "lucide-react";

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
    <section className="w-full max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-6">
      <div className="flex flex-col sm:flex-row items-center justify-between gap-4 p-5 sm:p-6 rounded-2xl bg-gradient-to-r from-indigo-500/10 via-purple-500/10 to-pink-500/10 border border-indigo-500/20 backdrop-blur-md shadow-xs">
        <div className="space-y-1 text-center sm:text-left">
          <h2 className="text-xl sm:text-2xl font-extrabold tracking-tight flex items-center justify-center sm:justify-start gap-2">
            <Briefcase className="w-6 h-6 text-indigo-500" />
            Eligible Opportunities
          </h2>
          <p className="text-xs sm:text-sm text-muted-foreground">
            Fetch and view AI-matched eligible jobs.
          </p>
        </div>

        <Button
          size="lg"
          onClick={() => void refetchJobs()}
          disabled={isFetching}
          className="bg-gradient-to-r from-indigo-600 via-purple-600 to-pink-600 hover:from-indigo-500 hover:to-pink-500 text-white font-bold px-6 py-2.5 rounded-xl shadow-lg hover:shadow-indigo-500/25 transition-all duration-200 shrink-0 cursor-pointer disabled:cursor-not-allowed"
        >
          {isFetching ? (
            <Spinner size="md" className="mr-2" label="Fetching eligible jobs" />
          ) : (
            <Download className="w-4 h-4 mr-2" />
          )}
          {isFetching ? "Fetching Jobs..." : "Get Eligible Jobs"}
        </Button>
      </div>

      {isFetching && (
        <div role="status" aria-label="Fetching eligible jobs" className="space-y-4 py-2">
          <InlineLoader label="Fetching AI-matched eligible jobs..." />
          <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-4 sm:gap-5">
            {[1, 2, 3, 4, 5, 6, 7, 8].map((i) => (
              <div key={i} className="h-56 rounded-2xl border border-border/50 bg-card p-5 flex flex-col justify-between">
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
        <div className="flex flex-col items-center justify-center p-8 rounded-2xl border border-destructive/30 bg-destructive/5 text-center space-y-3">
          <AlertCircle className="w-10 h-10 text-destructive" />
          <h3 className="text-lg font-bold text-destructive">Failed to load jobs</h3>
          <p className="text-xs text-muted-foreground">Check backend server connectivity on port 2402.</p>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => void refetchJobs()}
            className="h-8 px-3 text-xs font-semibold cursor-pointer"
          >
            <RotateCcw className="w-3.5 h-3.5 mr-1.5" />
            Retry
          </Button>
        </div>
      )}

      {jobs !== undefined && jobs === null && !isFetching && !error && (
        <div className="flex flex-col items-center justify-center py-16 px-4 rounded-3xl border border-dashed border-border text-center space-y-4 bg-muted/20">
          <div className="h-16 w-16 rounded-full bg-indigo-500/10 flex items-center justify-center text-indigo-500">
            <Sparkles className="w-8 h-8" />
          </div>
          <div className="space-y-1">
            <h3 className="text-xl font-bold">No Eligible Jobs Available</h3>
            <p className="text-sm text-muted-foreground max-w-md">
              Run the scraper process first or check back once the AI worker has processed new job listings.
            </p>
          </div>
        </div>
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
    </section>
  );
}
