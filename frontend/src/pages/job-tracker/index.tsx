import { useState } from "react";
import { useQuery, keepPreviousData } from "@tanstack/react-query";
import { ClipboardList } from "lucide-react";
import { useAnalytics, fetchFilterOptions } from "@/api/queries";
import type { AnalyticsFilter } from "@/api/queries";
import type { Job } from "@/types";
import { Skeleton } from "@/components/ui/skeleton";
import { LoadingBar, TableSkeleton } from "@/components/LoadingState";
import { PageContainer, PageHeader } from "@/components/PageLayout";
import { ErrorBanner } from "@/components/FeedbackStates";
import { JobFiltersBar } from "@/components/JobFiltersBar";
import { JobDetailModal } from "@/components/JobDetailModal";
import { getApiErrorMessage } from "@/lib/utils";
import { JobTrackerTable } from "./components/JobTrackerTable";

export function JobTracker() {
  const [filters, setFilters] = useState<AnalyticsFilter>({
    dateRange: "1w",
    sourceName: "",
    companyName: "",
    page: 1,
    limit: 10,
  });

  const [selectedJob, setSelectedJob] = useState<Job | null>(null);

  const filterOptionsQuery = useQuery({
    queryKey: ["analyticsFilterOptions", filters.sourceName || "", filters.companyName || ""],
    queryFn: async () => {
      const options = await fetchFilterOptions(filters.sourceName, filters.companyName);
      if (filters.companyName && !filters.sourceName && options.sources.length === 1) {
        setFilters((prev) =>
          prev.companyName === filters.companyName && !prev.sourceName
            ? { ...prev, sourceName: options.sources[0] }
            : prev
        );
      }
      return options;
    },
    placeholderData: keepPreviousData,
  });

  const filterOptions = filterOptionsQuery.data ?? { sources: [], companies: [] };
  const isLoadingFilterOptions = filterOptionsQuery.isFetching;

  const { data, isLoading, isFetching, isPlaceholderData, error, refetch } = useAnalytics(filters);
  const isRefreshing = isFetching && !isLoading;

  const activeSelectedJob = selectedJob
    ? (data?.jobsList.find((j) => j.id === selectedJob.id) ?? selectedJob)
    : null;

  const handleFilterChange = (key: keyof AnalyticsFilter, value: string | number) => {
    if (key === "page") {
      setFilters((prev) => ({ ...prev, page: value as number }));
    } else {
      setFilters((prev) => ({ ...prev, [key]: value, page: 1 }));
    }
  };

  return (
    <PageContainer>
      <PageHeader
        title="Job Tracker"
        description="Browse, filter, inspect, and update statuses across all tracked jobs."
        icon={ClipboardList}
      />

      <JobFiltersBar
        filters={filters}
        filterOptions={filterOptions}
        onFilterChange={handleFilterChange}
        timeSeries={!isPlaceholderData ? data?.timeSeries : undefined}
        isLoadingRange={isLoading || isPlaceholderData}
        isRangeError={Boolean(error)}
        isRefreshing={isRefreshing}
        isLoadingOptions={isLoadingFilterOptions}
      />

      {isLoading && (
        <div role="status" aria-label="Loading tracked jobs" className="bg-card rounded-2xl border border-border shadow-xs overflow-hidden">
          <div className="p-5 sm:p-6 border-b border-border space-y-1.5">
            <Skeleton className="h-5 w-32" />
            <Skeleton className="h-3.5 w-48" />
          </div>
          <TableSkeleton rows={6} columns={7} />
        </div>
      )}

      {error && !isLoading && (
        <ErrorBanner
          variant="panel"
          title="Failed to load jobs"
          message={getApiErrorMessage(error, "Failed to load tracked jobs.")}
          onRetry={() => void refetch()}
          className="py-12"
        />
      )}

      {data && !isLoading && (
        <div className="relative rounded-2xl overflow-hidden">
          {isRefreshing && (
            <LoadingBar className="absolute top-0 left-0 right-0 z-10 rounded-none" />
          )}
          <div className={`transition-opacity duration-200 ${isRefreshing ? "opacity-60 pointer-events-none" : "opacity-100"}`}>
            <JobTrackerTable
              jobsList={data.jobsList}
              pagination={data.pagination}
              onPageChange={(page) => handleFilterChange("page", page)}
              onSelectJob={setSelectedJob}
            />
          </div>
        </div>
      )}

      <JobDetailModal
        job={activeSelectedJob}
        open={Boolean(activeSelectedJob)}
        onOpenChange={(open) => {
          if (!open) setSelectedJob(null);
        }}
      />
    </PageContainer>
  );
}
