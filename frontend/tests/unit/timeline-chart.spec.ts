import { test, expect } from "@playwright/test";
import type { StatsTimeline } from "../../src/api/types";
import { findForbiddenTerms } from "../../src/lib/indicators";
import {
  AMENDMENT_SERIES,
  TIMELINE_STEPS,
  buildTimelineModel,
  formatTimelineStepCopy,
} from "../../src/lib/timelineChart";

function sampleTimeline(overrides: Partial<StatsTimeline> = {}): StatsTimeline {
  return {
    amendment_years: [
      {
        year: 2020,
        by_type: {
          finalidade_definida: 10_000_000_000,
          transferencia_especial: 600_000_000,
          bancada: 4_000_000_000,
          comissao: 500_000_000,
          relator: 12_000_000_000,
        },
        total_brl: 27_100_000_000,
        last_month: "2020-12-01",
        partial: false,
      },
      {
        year: 2024,
        by_type: {
          finalidade_definida: 15_000_000_000,
          transferencia_especial: 7_700_000_000,
          bancada: 8_000_000_000,
          comissao: 6_000_000_000,
          relator: 0,
        },
        total_brl: 36_700_000_000,
        last_month: "2024-12-01",
        partial: false,
      },
      {
        year: 2026,
        by_type: {
          finalidade_definida: 9_000_000_000,
          transferencia_especial: 5_000_000_000,
          bancada: 3_000_000_000,
          comissao: 1_000_000_000,
          relator: -50_000_000,
        },
        total_brl: 17_950_000_000,
        last_month: "2026-11-01",
        partial: true,
      },
    ],
    quota_years: [
      { year: 2020, camara_brl: 150_000_000, senado_brl: 20_000_000, total_brl: 170_000_000, last_month: 12, partial: false },
      { year: 2024, camara_brl: 220_000_000, senado_brl: 30_000_000, total_brl: 250_000_000, last_month: 12, partial: false },
      { year: 2026, camara_brl: 180_000_000, senado_brl: 25_000_000, total_brl: 205_000_000, last_month: 11, partial: true },
    ],
    ...overrides,
  };
}

test.describe("macro timeline data model", () => {
  test("computes stacked BRL and percentage shares cleanly, handling negative net values and partial years", () => {
    const brlModel = buildTimelineModel(sampleTimeline(), "brl");
    expect(AMENDMENT_SERIES).toHaveLength(5);
    expect(brlModel.years).toHaveLength(3);
    expect(brlModel.firstYear).toBe(2020);
    expect(brlModel.lastYear).toBe(2026);
    expect(brlModel.partialYear).toBe(2026);
    expect(brlModel.partialLastMonthLabel).toBe("11/2026");

    // Negative relator estorno in 2026 does not produce negative bar heights or NaN.
    const y2026 = brlModel.years[2];
    expect(y2026.partial).toBe(true);
    expect(y2026.hasNegativeType).toBe(true);
    for (const seg of y2026.segments) {
      expect(seg.y1).toBeGreaterThanOrEqual(seg.y0);
      expect(Number.isFinite(seg.y1)).toBe(true);
    }

    const pctModel = buildTimelineModel(sampleTimeline(), "pct");
    expect(pctModel.maxStackValue).toBe(100);
    for (const yr of pctModel.years) {
      const top = yr.segments[yr.segments.length - 1]?.y1 ?? 0;
      expect(top).toBeCloseTo(100, 4);
    }
  });

  test("computes dynamic step narrative copy in neutral Portuguese", () => {
    const model = buildTimelineModel(sampleTimeline(), "brl");
    expect(TIMELINE_STEPS).toHaveLength(4);
    for (const step of TIMELINE_STEPS) {
      const copy = formatTimelineStepCopy(step.id, model);
      expect(copy.title.length).toBeGreaterThan(5);
      expect(copy.body.length).toBeGreaterThan(20);
      expect(findForbiddenTerms(`${step.label} ${copy.title} ${copy.body}`)).toEqual([]);
    }
    const scaleCopy = formatTimelineStepCopy("scale", model);
    expect(scaleCopy.body).toContain("Cota parlamentar");
  });

  test("handles empty timeline gracefully", () => {
    const empty = buildTimelineModel({ amendment_years: [], quota_years: [] }, "brl");
    expect(empty.years).toEqual([]);
    expect(empty.totalAmendmentsBrl).toBe(0);
    expect(empty.totalQuotaBrl).toBe(0);
  });
});
