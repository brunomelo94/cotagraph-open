import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import type { PaginatedAmendments, TypeTotal } from "@/api/types";
import {
  buildAmendmentChartData,
  chartDataFromByYear,
  deriveAmendmentYears,
  getLatestAmendmentYear,
} from "@/constants/years";
import { useDataSource } from "@/hooks/useDataSource";

/** Whose amendments: a person (v2 id or legacy Câmara id) or one non-person amendment author (v2). */
export type AmendmentOwner =
  | { kind: "person"; personId?: number | null; camaraId?: number | null }
  | { kind: "author"; authorId: number };

export type AmendmentParams = { year?: number; type?: string; limit?: number; offset?: number };

export function ownerKey(owner: AmendmentOwner): string {
  if (owner.kind === "author") return `author-${owner.authorId}`;
  return owner.personId != null ? `person-${owner.personId}` : `deputy-${owner.camaraId}`;
}

/** The amendments endpoint of an owner: `/people` or `/authors` (v2), or the legacy `/deputies` alias. */
export function fetchAmendments(owner: AmendmentOwner, params: AmendmentParams): Promise<PaginatedAmendments> {
  const p = params as Parameters<typeof api.people.amendments>[1];
  if (owner.kind === "author") return api.authors.amendments(owner.authorId, p);
  if (owner.personId != null) return api.people.amendments(owner.personId, p);
  return api.deputies.amendments(owner.camaraId as number, p);
}

export interface AmendmentSummary {
  /** Years with amendment money, ascending: data-derived, never hard-coded. */
  years: number[];
  chartData: { year: number; total: number }[];
  /** Amendment types this owner has money in (v2 only; empty under legacy). */
  types: TypeTotal[];
  latestYear: number | undefined;
}

/**
 * Unfiltered per-year / per-type summary of an owner's amendments. v2 returns it server-side
 * (`by_year`, `by_type`) from a one-row page; legacy has no summary, so it is derived from the
 * first 200 rows (the backend's page cap), as before.
 */
export function useAmendmentSummary(owner: AmendmentOwner, enabled = true) {
  const { ready, source } = useDataSource();
  return useQuery<AmendmentSummary>({
    queryKey: ["amendmentSummary", ownerKey(owner), source],
    queryFn: async () => {
      if (source === "v2") {
        const page = await fetchAmendments(owner, { limit: 1 });
        const chartData = chartDataFromByYear(page.by_year ?? []);
        return {
          years: chartData.map((d) => d.year),
          chartData,
          types: page.by_type ?? [],
          latestYear: getLatestAmendmentYear(chartData),
        };
      }
      const page = await fetchAmendments(owner, { limit: 200, offset: 0 });
      const years = deriveAmendmentYears(page.items);
      const chartData = buildAmendmentChartData(page.items, years);
      return { years, chartData, types: [], latestYear: getLatestAmendmentYear(chartData) };
    },
    enabled: enabled && ready,
    staleTime: 60_000,
  });
}
