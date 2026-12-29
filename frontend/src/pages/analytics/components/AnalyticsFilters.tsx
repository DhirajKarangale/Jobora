import { Combobox } from "@/components/ui/combobox";
import { Badge } from "@/components/ui/badge";
import { Spinner } from "@/components/ui/spinner";
import { InlineLoader, LoadingBar } from "@/components/LoadingState";
import { Calendar, Filter, Search, Activity, Clock } from "lucide-react";
import type { AnalyticsData, AnalyticsFilter } from "@/api/queries";
import { getAllTimeDateRangeInfo } from "../utils/dateRange";

interface AnalyticsFiltersProps {
  filters: AnalyticsFilter;
  filterOptions: { sources: string[]; companies: string[] };
  onFilterChange: (key: keyof AnalyticsFilter, value: string | number) => void;
  timeSeries?: AnalyticsData["timeSeries"];
  isLoadingRange?: boolean;
  isRangeError?: boolean;
  isRefreshing?: boolean;
  isLoadingOptions?: boolean;
}

export function AnalyticsFilters({
  filters,
  filterOptions,
  onFilterChange,
  timeSeries,
  isLoadingRange = false,
  isRangeError = false,
  isRefreshing = false,
  isLoadingOptions = false,
}: AnalyticsFiltersProps) {
  const isAllDateRange = !filters.dateRange || filters.dateRange === "all";
  const rangeInfo = isAllDateRange ? getAllTimeDateRangeInfo(timeSeries) : null;

  return (
    <div className="relative bg-card p-5 rounded-2xl border border-border shadow-xs space-y-4 overflow-hidden">
      {isRefreshing && (
        <LoadingBar className="absolute top-0 left-0 right-0 rounded-none" />
      )}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="flex flex-col gap-2">
          <label className="text-xs font-semibold text-muted-foreground flex items-center gap-1.5">
            <Calendar className="w-4 h-4" /> Date Range
          </label>
          <Combobox
            options={[
              { value: 'today', label: 'Today' },
              { value: '1d', label: 'Yesterday' },
              { value: '2d', label: 'Last 2 Days' },
              { value: '3d', label: 'Last 3 Days' },
              { value: '1w', label: 'Last Week' },
              { value: '2w', label: 'Last 2 Weeks' },
              { value: '1m', label: 'Last Month' },
              { value: '2m', label: 'Last 2 Months' },
              { value: '3m', label: 'Last 3 Months' },
              { value: '6m', label: 'Last 6 Months' },
              { value: '1y', label: 'Last 1 Year' },
              { value: '1.5y', label: 'Last 1.5 Years' }
            ]}
            value={filters.dateRange ?? '1w'}
            onChange={(val) => onFilterChange('dateRange', val)}
            placeholder="All"
          />
        </div>

        <div className="flex flex-col gap-2">
          <label className="text-xs font-semibold text-muted-foreground flex items-center gap-1.5">
            <Filter className="w-4 h-4" /> Source Name
            {isLoadingOptions && <Spinner size="xs" className="text-indigo-500 ml-auto" label="Loading sources" />}
          </label>
          <Combobox
            options={filterOptions.sources}
            value={filters.sourceName || ''}
            onChange={(val) => onFilterChange('sourceName', val)}
            placeholder="All Sources"
          />
        </div>

        <div className="flex flex-col gap-2">
          <label className="text-xs font-semibold text-muted-foreground flex items-center gap-1.5">
            <Search className="w-4 h-4" /> Company Name
            {isLoadingOptions && <Spinner size="xs" className="text-indigo-500 ml-auto" label="Loading companies" />}
          </label>
          <Combobox
            options={filterOptions.companies}
            value={filters.companyName || ''}
            onChange={(val) => onFilterChange('companyName', val)}
            placeholder="All Companies"
          />
        </div>

        <div className="flex flex-col gap-2">
          <label className="text-xs font-semibold text-muted-foreground flex items-center gap-1.5">
            <Activity className="w-4 h-4" /> Job Status
            {isRefreshing && (
              <InlineLoader label="Updating..." size="xs" className="ml-auto text-[11px]" />
            )}
          </label>
          <Combobox
            options={[
              { value: 'open_to_apply', label: 'Open To Apply' },
              { value: 'applied', label: 'Applied' },
              { value: 'expired', label: 'Expired' },
              { value: 'not_eligible', label: 'Not Eligible' },
              { value: 'review_pending', label: 'Review Pending' }
            ]}
            value={filters.status || ''}
            onChange={(val) => onFilterChange('status', val)}
            placeholder="All Statuses"
          />
        </div>
      </div>

      {isAllDateRange && !(isRangeError && !rangeInfo) && (
        <div className="pt-3.5 border-t border-border/60 flex flex-wrap items-center justify-between gap-3 text-xs sm:text-sm">
          {isLoadingRange ? (
            <div className="flex items-center gap-2 text-muted-foreground">
              <Spinner size="md" className="text-indigo-500" label="Calculating date range" />
              <span>Calculating date range...</span>
            </div>
          ) : rangeInfo ? (
            <>
              <div className="flex flex-wrap items-center gap-2 text-muted-foreground">
                <Calendar className="w-4 h-4 text-indigo-500 shrink-0" />
                <span className="font-medium text-foreground/80">
                  {rangeInfo.source === "applied"
                    ? "First Applied – Today:"
                    : "First Record – Today:"}
                </span>
                <span className="font-semibold text-foreground">
                  {rangeInfo.startDateFormatted} – {rangeInfo.endDateFormatted}
                </span>
              </div>

              <Badge
                variant="secondary"
                className="bg-indigo-500/10 text-indigo-600 dark:text-indigo-400 border-indigo-500/20 px-2.5 py-1 h-auto text-xs font-semibold"
              >
                <Clock className="w-3.5 h-3.5 mr-1 shrink-0" />
                {rangeInfo.durationText}
              </Badge>
            </>
          ) : (
            <div className="flex items-center gap-2 text-muted-foreground">
              <Calendar className="w-4 h-4 shrink-0" />
              <span>No matching jobs found to determine date range.</span>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
