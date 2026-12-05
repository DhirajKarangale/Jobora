import type { AnalyticsData } from "@/api/queries";

export interface AllTimeDateRangeInfo {
  startDate: Date;
  endDate: Date;
  startDateFormatted: string;
  endDateFormatted: string;
  durationText: string;
  source: "applied" | "added";
}

/** Parses a YYYY-MM-DD (or ISO) string into a local midnight Date without UTC shift. */
export function parseDateOnly(dateStr: string): Date | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(dateStr.trim());
  if (match) {
    const year = Number(match[1]);
    const month = Number(match[2]) - 1;
    const day = Number(match[3]);
    const parsed = new Date(year, month, day);
    if (
      parsed.getFullYear() === year &&
      parsed.getMonth() === month &&
      parsed.getDate() === day
    ) {
      return parsed;
    }
    return null;
  }

  const fallback = new Date(dateStr);
  if (Number.isNaN(fallback.getTime())) return null;
  return new Date(fallback.getFullYear(), fallback.getMonth(), fallback.getDate());
}

export function formatShortDate(date: Date): string {
  return date.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

function addMonthsClamped(base: Date, months: number): Date {
  const firstOfTargetMonth = new Date(base.getFullYear(), base.getMonth() + months, 1);
  const daysInTargetMonth = new Date(
    firstOfTargetMonth.getFullYear(),
    firstOfTargetMonth.getMonth() + 1,
    0
  ).getDate();

  return new Date(
    firstOfTargetMonth.getFullYear(),
    firstOfTargetMonth.getMonth(),
    Math.min(base.getDate(), daysInTargetMonth)
  );
}

/**
 * Formats calendar duration between two dates:
 * - < 1 month: "X days" (or "1 day")
 * - >= 1 month & < 1 year: "X months" or "X months, Y days" (when Y > 0)
 * - >= 1 year: "Z years", optional "X months" (when X > 0), optional "Y days" (when Y > 0)
 */
export function formatDateDifference(startDate: Date, endDate: Date): string {
  const start = new Date(startDate.getFullYear(), startDate.getMonth(), startDate.getDate());
  const end = new Date(endDate.getFullYear(), endDate.getMonth(), endDate.getDate());

  if (start >= end) {
    return "0 days";
  }

  let totalMonths =
    (end.getFullYear() - start.getFullYear()) * 12 +
    (end.getMonth() - start.getMonth());

  let anchor = addMonthsClamped(start, totalMonths);
  if (anchor > end) {
    totalMonths -= 1;
    anchor = addMonthsClamped(start, totalMonths);
  }

  const days = Math.round(
    (Date.UTC(end.getFullYear(), end.getMonth(), end.getDate()) -
      Date.UTC(anchor.getFullYear(), anchor.getMonth(), anchor.getDate())) /
      86_400_000
  );

  const years = Math.floor(totalMonths / 12);
  const months = totalMonths % 12;

  const parts: string[] = [];
  if (years > 0) parts.push(`${years} ${years === 1 ? "year" : "years"}`);
  if (months > 0) parts.push(`${months} ${months === 1 ? "month" : "months"}`);
  if (days > 0 || parts.length === 0) {
    parts.push(`${days} ${days === 1 ? "day" : "days"}`);
  }

  return parts.join(", ");
}

/**
 * Computes start date (earliest applied job date, falling back to earliest added date),
 * end date (today), and formatted duration from analytics timeSeries data.
 */
export function getAllTimeDateRangeInfo(
  timeSeries?: AnalyticsData["timeSeries"],
  today: Date = new Date()
): AllTimeDateRangeInfo | null {
  if (!timeSeries || timeSeries.length === 0) return null;

  let earliestApplied: string | null = null;
  let earliestAdded: string | null = null;

  for (const point of timeSeries) {
    if (!point.date) continue;
    if (!earliestAdded || point.date < earliestAdded) {
      earliestAdded = point.date;
    }
    if (point.appliedJobs > 0 && (!earliestApplied || point.date < earliestApplied)) {
      earliestApplied = point.date;
    }
  }

  const chosenDateStr = earliestApplied ?? earliestAdded;
  if (!chosenDateStr) return null;

  const startDate = parseDateOnly(chosenDateStr);
  if (!startDate) return null;

  const endDate = new Date(today.getFullYear(), today.getMonth(), today.getDate());

  return {
    startDate,
    endDate,
    startDateFormatted: formatShortDate(startDate),
    endDateFormatted: formatShortDate(endDate),
    durationText: formatDateDifference(startDate, endDate),
    source: earliestApplied ? "applied" : "added",
  };
}
