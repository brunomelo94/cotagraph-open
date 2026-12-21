// Legacy read source only: it has no data profile to say which quota years are loaded, so
// the filter offers every year from the first CEAP load (2022) through the current one. Under v2 the
// years come from the data profile (lib/dataProfile.ts `quotaYears`). Amendment years are never listed
// here: they always derive from loaded data.
const CEAP_START_YEAR = 2022;
export const CEAP_YEARS: number[] = Array.from(
  { length: new Date().getFullYear() - CEAP_START_YEAR + 1 },
  (_, i) => CEAP_START_YEAR + i,
);

/**
 * Derives distinct amendment years from amendment items, sorted ascending.
 */
export function deriveAmendmentYears(items: { year?: number | null }[]): number[] {
  const years = new Set<number>();
  for (const item of items) {
    if (typeof item.year === "number" && !isNaN(item.year) && item.year > 0) {
      years.add(item.year);
    }
  }
  return Array.from(years).sort((a, b) => a - b);
}

/**
 * Builds chart data points for all specified years, summing amounts per year.
 */
export function buildAmendmentChartData(
  items: { year?: number | null; amount_brl?: number | null }[],
  years: number[],
): { year: number; total: number }[] {
  const byYear: Record<number, number> = {};
  for (const item of items) {
    if (item.year) {
      byYear[item.year] = (byYear[item.year] || 0) + (item.amount_brl || 0);
    }
  }
  return years.map((y) => ({ year: y, total: byYear[y] || 0 }));
}

/**
 * Returns the most recent year with positive amendment amount.
 */
export function getLatestAmendmentYear(
  chartData: { year: number; total: number }[],
): number | undefined {
  return [...chartData].reverse().find((d) => d.total > 0)?.year;
}


/**
 * Chart points from the server-side per-year summary (v2 `by_year`), ascending, so the chart never
 * depends on a client-side page of rows.
 */
export function chartDataFromByYear(
  byYear: { year: number; total_brl: number }[],
): { year: number; total: number }[] {
  return [...byYear].sort((a, b) => a.year - b.year).map((y) => ({ year: y.year, total: y.total_brl }));
}
