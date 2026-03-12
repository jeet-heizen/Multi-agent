import * as React from "react";

export const DAY_OPTIONS = [7, 30, 90] as const;
export type DayOption = (typeof DAY_OPTIONS)[number];
export const DEFAULT_DAYS: DayOption = 30;

/**
 * Shared hook for managing a time-window selector (days dropdown).
 * Returns state + setter so multiple components can share or independently use it.
 */
export function useUsageWindow(initialDays: DayOption = DEFAULT_DAYS) {
  const [days, setDays] = React.useState<DayOption>(initialDays);
  return { days, setDays, options: DAY_OPTIONS };
}
