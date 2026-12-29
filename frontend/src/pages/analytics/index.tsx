import { useState } from "react";
import { useQuery, keepPreviousData } from "@tanstack/react-query";
import { useAnalytics } from "@/api/queries";
import { fetchFilterOptions } from "@/api/queries";
import type { AnalyticsFilter } from "@/api/queries";
import type { Job } from "@/types";
import { Skeleton } from "@/components/ui/skeleton";
import { LoadingBar, TableSkeleton } from "@/components/LoadingState";
import { PageContainer } from "@/components/PageLayout";
import { ErrorBanner } from "@/components/FeedbackStates";
import { getApiErrorMessage } from "@/lib/utils";
import { AnalyticsHeader } from "./components/AnalyticsHeader";
import { AnalyticsFilters } from "./components/AnalyticsFilters";
import { AnalyticsSummaryCards } from "./components/AnalyticsSummaryCards";
import { AnalyticsCharts } from "./components/AnalyticsCharts";
import { AnalyticsJobTable } from "./components/AnalyticsJobTable";
import { AnalyticsJobModal } from "./components/AnalyticsJobModal";

function AnalyticsDashboardSkeleton() {
  return (
    <div role="status" aria-label="Loading analytics dashboard" className="space-y-6">
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4 sm:gap-6">
        {[1, 2, 3, 4].map((i) => (
          <div key={i} className="bg-card p-5 rounded-2xl border border-border shadow-xs flex flex-col justify-between h-32">
            <div className="flex items-center gap-3">
              <Skeleton className="h-10 w-10 rounded-xl shrink-0" />
              <Skeleton className="h-4 w-20" />
            </div>
            <Skeleton className="h-8 w-24" />
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {[1, 2].map((i) => (
          <div key={i} className="bg-card p-5 sm:p-6 rounded-2xl border border-border shadow-xs space-y-5">
            <div className="space-y-1.5">
              <Skeleton className="h-5 w-40" />
              <Skeleton className="h-3.5 w-64 max-w-full" />
            </div>
            <Skeleton className="h-72 w-full rounded-xl" />
          </div>
        ))}
        <div className="bg-card p-5 sm:p-6 rounded-2xl border border-border shadow-xs space-y-5 lg:col-span-2">
          <div className="space-y-1.5">
            <Skeleton className="h-5 w-44" />
            <Skeleton className="h-3.5 w-72 max-w-full" />
          </div>
          <Skeleton className="h-72 w-full rounded-xl" />
        </div>
      </div>

      <div className="bg-card rounded-2xl border border-border shadow-xs overflow-hidden">
        <div className="p-5 sm:p-6 border-b border-border space-y-1.5">
          <Skeleton className="h-5 w-32" />
          <Skeleton className="h-3.5 w-48" />
        </div>
        <TableSkeleton rows={5} columns={6} />
      </div>
      <span className="sr-only">Loading analytics data...</span>
    </div>
  );
}

export function Analytics() {
  const [filters, setFilters] = useState<AnalyticsFilter>({
    dateRange: '1w',
    sourceName: '',
    companyName: '',
    page: 1,
    limit: 10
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
    if (key === 'page') {
      setFilters(prev => ({ ...prev, page: value as number }));
    } else {
      setFilters(prev => ({ ...prev, [key]: value, page: 1 }));
    }
  };

  return (
    <PageContainer>
      <AnalyticsHeader />

      <AnalyticsFilters 
        filters={filters} 
        filterOptions={filterOptions} 
        onFilterChange={handleFilterChange}
        timeSeries={!isPlaceholderData ? data?.timeSeries : undefined}
        isLoadingRange={isLoading || isPlaceholderData}
        isRangeError={Boolean(error)}
        isRefreshing={isRefreshing}
        isLoadingOptions={isLoadingFilterOptions}
      />

      {isLoading && <AnalyticsDashboardSkeleton />}

      {error && !isLoading && (
        <ErrorBanner
          variant="panel"
          title="Failed to load analytics"
          message={getApiErrorMessage(error, "Failed to load analytics data.")}
          onRetry={() => void refetch()}
          className="py-12"
        />
      )}

      {data && !isLoading && (
        <div className="space-y-6">
          <div className={`transition-opacity duration-200 space-y-6 ${isRefreshing ? 'opacity-70' : 'opacity-100'}`}>
            <AnalyticsSummaryCards summary={data.summary} />
            <AnalyticsCharts data={data} />
          </div>
          <div className="relative rounded-2xl overflow-hidden">
            {isRefreshing && (
              <LoadingBar className="absolute top-6 left-0 right-0 z-10 rounded-none" />
            )}
            <div className={`transition-opacity duration-200 ${isRefreshing ? 'opacity-60 pointer-events-none' : 'opacity-100'}`}>
              <AnalyticsJobTable 
                jobsList={data.jobsList} 
                pagination={data.pagination}
                onPageChange={(page) => handleFilterChange('page', page)}
                onSelectJob={setSelectedJob} 
              />
            </div>
          </div>
        </div>
      )}

      {activeSelectedJob && (
        <AnalyticsJobModal
          job={activeSelectedJob}
          isOpen={!!activeSelectedJob}
          onClose={() => setSelectedJob(null)}
        />
      )}
    </PageContainer>
  );
}
