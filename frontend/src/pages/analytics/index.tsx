import { useState } from "react";
import { useQuery, keepPreviousData } from "@tanstack/react-query";
import { useAnalytics, fetchFilterOptions } from "@/api/queries";
import type { AnalyticsFilter } from "@/api/queries";
import { Skeleton } from "@/components/ui/skeleton";
import { PageContainer } from "@/components/PageLayout";
import { ErrorBanner } from "@/components/FeedbackStates";
import { JobFiltersBar } from "@/components/JobFiltersBar";
import { getApiErrorMessage } from "@/lib/utils";
import { AnalyticsHeader } from "./components/AnalyticsHeader";
import { AnalyticsSummaryCards } from "./components/AnalyticsSummaryCards";
import { AnalyticsCharts } from "./components/AnalyticsCharts";

function AnalyticsDashboardSkeleton() {
  return (
    <div role="status" aria-label="Loading analytics dashboard" className="space-y-6">
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-4 sm:gap-5">
        {[1, 2, 3, 4, 5, 6].map((i) => (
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
      <span className="sr-only">Loading analytics data...</span>
    </div>
  );
}

export function Analytics() {
  const [filters, setFilters] = useState<AnalyticsFilter>({
    dateRange: "1w",
    sourceName: "",
    companyName: "",
    page: 1,
    limit: 10,
  });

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

  const handleFilterChange = (key: keyof AnalyticsFilter, value: string | number) => {
    if (key === "page") {
      setFilters((prev) => ({ ...prev, page: value as number }));
    } else {
      setFilters((prev) => ({ ...prev, [key]: value, page: 1 }));
    }
  };

  return (
    <PageContainer>
      <AnalyticsHeader />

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
        <div className={`transition-opacity duration-200 space-y-6 ${isRefreshing ? "opacity-70" : "opacity-100"}`}>
          <AnalyticsSummaryCards summary={data.summary} />
          <AnalyticsCharts data={data} />
        </div>
      )}
    </PageContainer>
  );
}
