import { test, expect } from "@playwright/test";
import type { DataProfile } from "../../src/api/types";
import {
  amendmentProfileNote,
  formatYears,
  graphProfileNote,
  graphWindowNote,
  missingAmendmentTypes,
  periodNote,
  quotaYears,
} from "../../src/lib/dataProfile";
import { chartDataFromByYear } from "../../src/constants/years";

const ALL = ["finalidade_definida", "transferencia_especial", "bancada", "comissao", "relator"] as const;

function profile(over: Partial<DataProfile> = {}): DataProfile {
  return {
    profile: "full",
    profiles: ["full"],
    amendment_types: [...ALL],
    amendment_years: [2025],
    amendment_periods: [],
    quota_periods: [{ house: "camara", first_year: 2025, last_year: 2025, years: [2025] }],
    sources: [],
    graph_profile: "full",
    graph_window_years: null,
    ...over,
  };
}

test.describe("data profile helpers", () => {
  test("quota years come from the profile, merged across houses, not from a constant", () => {
    const p = profile({
      quota_periods: [
        { house: "camara", first_year: 2031, last_year: 2032, years: [2031, 2032] },
        { house: "senado", first_year: 2032, last_year: 2033, years: [2032, 2033] },
      ],
    });
    expect(quotaYears(p)).toEqual([2031, 2032, 2033]);
  });

  test("years are described as a range when contiguous, else listed", () => {
    expect(formatYears([2025])).toBe("2025");
    expect(formatYears([2025, 2023, 2024])).toBe("2023–2025");
    expect(formatYears([2020, 2022])).toBe("2020, 2022");
    expect(formatYears([])).toBe("");
  });

  test("period copy states what is loaded; nothing under legacy", () => {
    expect(periodNote(profile())).toBe("Dados carregados: emendas de 2025; cota parlamentar de 2025.");
    expect(periodNote(null)).toBeNull();
  });

  test("a full load has no partial-data warning; a pix load names what it holds", () => {
    expect(missingAmendmentTypes(profile())).toEqual([]);
    expect(amendmentProfileNote(profile())).toBeNull();
    const pix = profile({ profile: "pix", amendment_types: ["transferencia_especial"] });
    expect(missingAmendmentTypes(pix)).toEqual(["finalidade_definida", "bancada", "comissao", "relator"]);
    expect(amendmentProfileNote(pix)).toContain("apenas emendas do tipo: Individual · Transferência especial");
  });

  test("the graph profile note says what the projection leaves out", () => {
    expect(graphProfileNote("full")).toBeNull();
    expect(graphProfileNote(null)).toBeNull();
    expect(graphProfileNote("pix")).toContain("Transferência especial");
    expect(graphProfileNote("free_tier")).toContain("R$ 1 milhão");
  });

  test("a windowed graph names the year it shows and says the other pages are not windowed", () => {
    expect(graphWindowNote([2025])).toBe(
      "O grafo mostra apenas o ano de 2025. Busca, totais e as demais páginas incluem todos os anos carregados.",
    );
    expect(graphWindowNote([2024, 2025])).toContain("os anos de 2024–2025");
    expect(graphWindowNote(null)).toBeNull();
    expect(graphWindowNote(undefined)).toBeNull();
    expect(graphWindowNote([])).toBeNull();
  });

  test("the per-year chart is built from the server summary, ascending", () => {
    expect(
      chartDataFromByYear([
        { year: 2026, total_brl: 5 },
        { year: 2024, total_brl: 3 },
      ]),
    ).toEqual([
      { year: 2024, total: 3 },
      { year: 2026, total: 5 },
    ]);
  });
});
