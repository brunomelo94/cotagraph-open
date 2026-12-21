import { test, expect } from "@playwright/test";
import {
  AUTHOR_KIND_FILTER_LABELS,
  DISCLAIMER_CLAUSE,
  DISCLAIMER_PT,
  LEGAL_NATURE_GROUPS,
  PAYMENT_PATH_LABELS,
  legalNatureGroupLabel,
} from "../../src/lib/labels";
import {
  authorKindOptions,
  CSV_EVIDENCE_LABEL,
  CSV_LIST_LABEL,
  DOWNLOAD_HELP,
  XLSX_EVIDENCE_LABEL,
  XLSX_LIST_LABEL,
  evidenceCsvUrl,
  evidenceXlsxUrl,
  evidenceReadmeUrl,
  filterPairs,
  filtersSummary,
  filtersToSearchParams,
  findForbiddenTerms,
  FORBIDDEN_TERMS,
  indicatorYears,
  listCsvUrl,
  listXlsxUrl,
  listReadmeUrl,
  parseIndicatorFilters,
  payerRefHref,
  formatShare,
} from "../../src/lib/indicators";
import type { DataProfile } from "../../src/api/types";

// Journalism plan A7 / ADR-024 §7: the indicators are statistical patterns, never accusations. The wording
// policy (docs/data/indicators_methodology.md, "Wording: never / always") is enforced here: no label,
// title or sentence outside the mandatory disclaimer may use an accusatory term.

test.describe("mandatory disclaimer", () => {
  test("it states that the indicators are not an accusation, and the clause is a verbatim part of it", () => {
    expect(DISCLAIMER_PT).toContain(DISCLAIMER_CLAUSE);
    expect(DISCLAIMER_CLAUSE).toBe("não constitui acusação, indício ou prova de irregularidade, ilegalidade ou improbidade");
    expect(DISCLAIMER_PT).toContain("verificação documental primária e contraditório");
  });
});

test.describe("neutral wording policy", () => {
  test("the forbidden-term list covers the accusatory words of the exploration report", () => {
    for (const t of ["fraude", "corrupç", "desvio", "suspeit", "esquema", "laranja", "nepotismo", "captur", "irregular"]) {
      expect(FORBIDDEN_TERMS, t).toContain(t);
    }
  });

  test("the finder is accent- and case-insensitive and ignores only the disclaimer clause", () => {
    expect(findForbiddenTerms("Alerta de FRAUDE")).toEqual(["fraude"]);
    expect(findForbiddenTerms("Empresa suspeita de corrupção")).toEqual(["corrupç", "suspeit"]);
    expect(findForbiddenTerms("Empresa capturada pelo parlamentar")).toEqual(["captur"]);
    expect(findForbiddenTerms("Uma irregularidade")).toEqual(["irregular"]);
    expect(findForbiddenTerms(DISCLAIMER_PT)).toEqual([]);
    expect(findForbiddenTerms(`Padrão estatístico: ${DISCLAIMER_CLAUSE}.`)).toEqual([]);
    expect(findForbiddenTerms("Fornecedor pago por emendas e pela cota parlamentar")).toEqual([]);
  });

  test("every label of the indicators page is neutral", () => {
    const labels = [
      ...LEGAL_NATURE_GROUPS.map(legalNatureGroupLabel),
      ...Object.values(AUTHOR_KIND_FILTER_LABELS),
      ...Object.values(PAYMENT_PATH_LABELS),
    ];
    for (const label of labels) expect(findForbiddenTerms(label), label).toEqual([]);
  });
});

test.describe("legal-nature groups", () => {
  test("the four groups of ADR-024 §6 have the owner-approved pt-BR labels; unknown says 'outras ou não informada'", () => {
    expect(LEGAL_NATURE_GROUPS).toEqual(["for_profit", "nonprofit", "public", "unknown"]);
    expect(legalNatureGroupLabel("for_profit")).toBe("Empresas (fins lucrativos)");
    expect(legalNatureGroupLabel("nonprofit")).toBe("Entidades sem fins lucrativos");
    expect(legalNatureGroupLabel("public")).toBe("Entes públicos");
    expect(legalNatureGroupLabel("unknown")).toBe("Outras naturezas ou não informada");
  });
});

test.describe("filters in the URL", () => {
  const SUPPORTED = ["legal_nature_group", "author_kind", "house", "uf", "party", "year", "min_brl"];

  test("a URL becomes API filters, in the API's names", () => {
    const sp = new URLSearchParams("natureza=for_profit&autor=person&casa=senado&uf=BA&partido=PT&ano=2025&min=1500000");
    expect(parseIndicatorFilters(sp, SUPPORTED)).toEqual({
      legal_nature_group: "for_profit",
      author_kind: "person",
      house: "senado",
      uf: "BA",
      party: "PT",
      year: 2025,
      min_brl: 1500000,
    });
  });

  test("invalid values are dropped, never sent (the API would answer 422)", () => {
    const sp = new URLSearchParams("natureza=banana&autor=x&casa=plenario&uf=BAHIA&ano=abc&min=-5");
    expect(parseIndicatorFilters(sp, SUPPORTED)).toEqual({});
  });

  test("a filter the indicator has no attribute for is dropped (the API answers 422 for it)", () => {
    const sp = new URLSearchParams("casa=camara&autor=bancada&uf=ba");
    expect(parseIndicatorFilters(sp, ["legal_nature_group", "uf", "year", "min_brl"])).toEqual({ uf: "BA" });
  });

  test("filters round-trip to URL parameters and back", () => {
    const filters = { legal_nature_group: "public", uf: "PI", year: 2025, min_brl: 5000000 } as const;
    const sp = filtersToSearchParams(filters);
    expect(sp.toString()).toBe("natureza=public&uf=PI&ano=2025&min=5000000");
    expect(parseIndicatorFilters(sp, SUPPORTED)).toEqual(filters);
  });
});

test.describe("downloads", () => {
  test("the list export carries the active filters; the evidence export is addressed by the row key", () => {
    expect(listCsvUrl("recorrencia", {})).toBe("/api/v1/indicators/recorrencia/export.csv");
    expect(listCsvUrl("autor_unico", { legal_nature_group: "for_profit", year: 2025, min_brl: 1000000 })).toBe(
      "/api/v1/indicators/autor_unico/export.csv?legal_nature_group=for_profit&year=2025&min_brl=1000000",
    );
    expect(evidenceCsvUrl("recorrencia", "person_7.supplier_9")).toBe(
      "/api/v1/indicators/recorrencia/person_7.supplier_9/evidence.csv",
    );
  });

  test("the Excel export takes the same filters as the CSV, and the evidence is addressed by the same row key", () => {
    expect(listXlsxUrl("recorrencia", {})).toBe("/api/v1/indicators/recorrencia/export.xlsx");
    const filters = { legal_nature_group: "for_profit", year: 2025, min_brl: 1000000 } as const;
    expect(listXlsxUrl("autor_unico", filters)).toBe(listCsvUrl("autor_unico", filters).replace("export.csv", "export.xlsx"));
    expect(evidenceXlsxUrl("recorrencia", "person_7.supplier_9")).toBe(
      "/api/v1/indicators/recorrencia/person_7.supplier_9/evidence.xlsx",
    );
  });

  test("Excel is the primary download and the CSV is labelled for spreadsheet power users", () => {
    expect(XLSX_LIST_LABEL).toBe("Baixar planilha (Excel)");
    expect(CSV_LIST_LABEL).toMatch(/^Baixar CSV \(.*avançados.*\)$/);
    expect(XLSX_EVIDENCE_LABEL).toBe("Baixar evidências (Excel)");
    expect(CSV_EVIDENCE_LABEL).toBe("Baixar evidências (CSV)");
    expect(DOWNLOAD_HELP).toContain("acentos");
    expect(DOWNLOAD_HELP).toContain("UTF-8");
    expect(DOWNLOAD_HELP).toContain("planilha Excel");
    expect(findForbiddenTerms(DOWNLOAD_HELP)).toEqual([]);
  });

  test("the LEIA-ME sits next to each file and takes the same filters", () => {
    expect(listReadmeUrl("recorrencia", {})).toBe("/api/v1/indicators/recorrencia/leia-me.txt");
    expect(listReadmeUrl("autor_unico", { house: "camara", year: 2025 })).toBe(
      "/api/v1/indicators/autor_unico/leia-me.txt?house=camara&year=2025",
    );
    expect(evidenceReadmeUrl("recorrencia", "person_7.supplier_9")).toBe(
      "/api/v1/indicators/recorrencia/person_7.supplier_9/leia-me.txt",
    );
  });

  test("the filters in use are summarised in Portuguese before the download", () => {
    expect(filtersSummary("recorrencia", {})).toBe("nenhum filtro");
    expect(
      filtersSummary("autor_unico", { legal_nature_group: "public", house: "senado", uf: "pi", year: 2025 }),
    ).toBe("Natureza jurídica: Entes públicos; Casa: Senado; UF do autor: PI; Ano de pagamento: 2025");
    expect(filterPairs("sobreposicao", { uf: "BA" })).toEqual([["UF do fornecedor", "BA"]]);
    expect(filterPairs("recorrencia", { author_kind: "bancada", party: "PT" })).toEqual([
      ["Tipo de autor", "Bancada estadual"],
      ["Partido", "PT"],
    ]);
    const [[name, value]] = filterPairs("recorrencia", { min_brl: 500000 });
    expect(name).toBe("Valor mínimo");
    expect(value.replace(/\u00a0/g, " ")).toBe("R$ 500.000,00");
  });
});

test.describe("author-kind filter", () => {
  test("it offers only the kinds an indicator can have; a single option means no filter", () => {
    expect(authorKindOptions("concentracao_coletiva")).toEqual(["bancada", "comissao", "relator"]);
    expect(authorKindOptions("recorrencia")).toEqual(["person", "bancada", "comissao", "relator"]);
    for (const code of ["autor_unico", "concentracao_autor", "fora_da_uf", "sobreposicao", "cota_compartilhada"]) {
      expect(authorKindOptions(code).length, code).toBeLessThanOrEqual(1);
    }
  });
});

test.describe("row helpers", () => {
  test("a payer leads to its person or author page; nothing for an unknown shape", () => {
    expect(payerRefHref("person_7")).toBe("/people/7");
    expect(payerRefHref("author_12")).toBe("/authors/12");
    expect(payerRefHref("supplier_3")).toBe("");
    expect(payerRefHref("")).toBe("");
  });

  test("a share is shown with a decimal comma", () => {
    expect(formatShare(85.25)).toBe("85,3 %");
    expect(formatShare(100)).toBe("100 %");
    expect(formatShare(null)).toBe("");
  });

  test("the year filter offers the loaded years of the sources the indicator draws on", () => {
    const profile = {
      amendment_years: [2020, 2021, 2022],
      quota_periods: [
        { house: "camara", first_year: 2021, last_year: 2023, years: [2021, 2022, 2023] },
        { house: "senado", first_year: 2022, last_year: 2023, years: [2022, 2023] },
      ],
    } as unknown as DataProfile;
    expect(indicatorYears(["cgu_amendments", "v2_read_model"], profile)).toEqual([2020, 2021, 2022]);
    expect(indicatorYears(["ceap", "ceaps", "v2_read_model"], profile)).toEqual([2021, 2022, 2023]);
    expect(indicatorYears(["cgu_amendments", "ceap", "ceaps", "v2_read_model"], profile)).toEqual([2020, 2021, 2022, 2023]);
    expect(indicatorYears(["cgu_amendments"], null)).toEqual([]);
  });
});
