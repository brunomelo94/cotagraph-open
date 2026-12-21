import { test, expect } from "@playwright/test";
import type { IndicatorRow } from "../../src/api/types";
import { findForbiddenTerms } from "../../src/lib/indicators";
import {
  INDICATOR_CODES,
  LEGAL_NATURE_SHAPES,
  buildIndicatorScatter,
  deterministicJitter,
} from "../../src/lib/indicatorChart";

function makeRow(overrides: Partial<IndicatorRow> = {}): IndicatorRow {
  return {
    row_key: "supplier_1.2025",
    rank: 1,
    year: 2025,
    years: [2022, 2023, 2024, 2025],
    legal_nature_group: "for_profit",
    supplier: {
      entity_id: "beneficiary_12345678000190",
      name: "EMPRESA EXEMPLO LTDA",
      cnpj: "12345678000190",
      kind: "company",
    },
    payer: {
      entity_id: "person_42",
      name: "Maria Silva",
      kind: "person",
    },
    payers: [],
    supplier_uf: "PI",
    author_uf: "MT",
    party: "MDB",
    house: "camara",
    houses: ["camara", "senado"],
    measure_brl: 1_500_000,
    total_brl: 1_600_000,
    top_brl: 1_500_000,
    share_pct: 93.8,
    payer_count: 3,
    beneficiary_count: 4,
    year_count: 4,
    amendment_brl: 800_000,
    quota_brl: 45_000,
    opening_date: "2024-06-01",
    first_payment_month: "2024-11-01",
    days_to_first_payment: 153,
    entities: [],
    entity_count: null,
    partner_count: null,
    payment_path: null,
    ...overrides,
  };
}

test.describe("indicator scatter chart builder", () => {
  test("produces valid axes, domains, points and neutral labels for all 9 indicators", () => {
    const rows = [
      makeRow({ row_key: "r1", rank: 1, year: 2024, total_brl: 2_000_000, share_pct: 95, year_count: 5 }),
      makeRow({
        row_key: "r2",
        rank: 2,
        year: 2025,
        legal_nature_group: "public",
        total_brl: 750_000,
        share_pct: 82,
        year_count: 3,
        amendment_brl: 100_000,
        quota_brl: 12_000,
        payer_count: 2,
        days_to_first_payment: 45,
      }),
    ];

    for (const code of INDICATOR_CODES) {
      const result = buildIndicatorScatter(code, rows);
      expect(result.points, code).toHaveLength(2);
      expect(result.xDomain[0], `${code} xDomain`).toBeLessThan(result.xDomain[1]);
      expect(result.yDomain[0], `${code} yDomain`).toBeLessThan(result.yDomain[1]);
      if (result.xAxis.scale === "log") {
        expect(result.xDomain[0], `${code} log x > 0`).toBeGreaterThan(0);
      }
      if (result.yAxis.scale === "log") {
        expect(result.yDomain[0], `${code} log y > 0`).toBeGreaterThan(0);
      }
      const copy = [
        result.xAxis.label,
        result.yAxis.label,
        result.xAxis.thresholdLabel ?? "",
        result.yAxis.thresholdLabel ?? "",
      ].join(" ");
      expect(findForbiddenTerms(copy), `${code}: ${copy}`).toEqual([]);
    }
  });

  test("deterministicJitter is repeatable and bounded within [-amplitude, +amplitude]", () => {
    const a = deterministicJitter("author_1.supplier_2", 0.22);
    const b = deterministicJitter("author_1.supplier_2", 0.22);
    const c = deterministicJitter("author_9.supplier_7", 0.22);
    expect(a).toBe(b);
    expect(Math.abs(a)).toBeLessThanOrEqual(0.22);
    expect(Math.abs(c)).toBeLessThanOrEqual(0.22);
    expect(a).not.toBe(c);
  });

  test("assigns distinct colorblind-safe shapes to all 4 legal_nature_group values", () => {
    const shapes = new Set(Object.values(LEGAL_NATURE_SHAPES).map((s) => s.shape));
    const tokens = new Set(Object.values(LEGAL_NATURE_SHAPES).map((s) => s.token));
    expect(shapes.size).toBe(4);
    expect(tokens.size).toBe(4);
    for (const entry of Object.values(LEGAL_NATURE_SHAPES)) {
      expect(findForbiddenTerms(entry.label)).toEqual([]);
    }
  });

  test("omits non-positive values on log scales and pads single-point domains cleanly", () => {
    const rows = [
      makeRow({ row_key: "ok", total_brl: 900_000, share_pct: 88 }),
      makeRow({ row_key: "neg", total_brl: -10_000, share_pct: 85 }),
    ];
    const result = buildIndicatorScatter("autor_unico", rows);
    expect(result.points).toHaveLength(1);
    expect(result.omittedCount).toBe(1);
    expect(result.xDomain[0]).toBeGreaterThan(0);
    expect(result.xDomain[0]).toBeLessThan(result.xDomain[1]);
    expect(result.yDomain[0]).toBeLessThan(result.yDomain[1]);
  });

  test("handles empty rows without NaN domains", () => {
    const result = buildIndicatorScatter("inicio_recente", []);
    expect(result.points).toHaveLength(0);
    expect(Number.isFinite(result.xDomain[0])).toBe(true);
    expect(Number.isFinite(result.xDomain[1])).toBe(true);
    expect(Number.isFinite(result.yDomain[0])).toBe(true);
    expect(Number.isFinite(result.yDomain[1])).toBe(true);
  });

  test("switches fora_da_uf X axis to rank when all rows share one year", () => {
    const singleYear = [
      makeRow({ row_key: "a", rank: 1, year: 2025, total_brl: 500_000 }),
      makeRow({ row_key: "b", rank: 2, year: 2025, total_brl: 300_000 }),
    ];
    const singleRes = buildIndicatorScatter("fora_da_uf", singleYear);
    expect(singleRes.xAxis.label).toContain("Posição");

    const multiYear = [
      makeRow({ row_key: "a", rank: 1, year: 2024, total_brl: 500_000 }),
      makeRow({ row_key: "b", rank: 2, year: 2025, total_brl: 300_000 }),
    ];
    const multiRes = buildIndicatorScatter("fora_da_uf", multiYear);
    expect(multiRes.xAxis.label).toContain("Ano");
  });
});
