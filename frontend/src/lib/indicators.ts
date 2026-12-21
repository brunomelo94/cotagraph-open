// Pure helpers of the /indicadores page (journalism plan A7, ADR-024, ADR-026, ADR-027): the wording policy, the filters
// in the URL, the download paths and their summary, and small row formatters. No React, no fetching.
import type { DataProfile, IndicatorAuthorKind, IndicatorFilters, LegalNatureGroup } from "@/api/types";
import { quotaYears } from "@/lib/dataProfile";
import {
  AUTHOR_KIND_FILTER_LABELS,
  DISCLAIMER_CLAUSE,
  LEGAL_NATURE_GROUPS,
  houseShortLabel,
  legalNatureGroupLabel,
} from "@/lib/labels";

// --- wording policy -----------------------------------------------------------------------------------

/**
 * Stems of the accusatory words the indicators never use (docs/data/indicators_methodology.md "Wording:
 * never / always"), lower-case and accent-free except where the stem itself carries the accent mark that
 * is dropped by `fold` (so `corrupç` is matched as `corrupc`).
 */
export const FORBIDDEN_TERMS = [
  "fraude",
  "corrupç",
  "desvio",
  "suspeit",
  "esquema",
  "laranja",
  "nepotismo",
  "captur",
  "irregular",
] as const;

function fold(text: string): string {
  return text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
}

/**
 * The forbidden stems found in `text`, in list order. The disclaimer's own clause ("não constitui acusação,
 * indício ou prova de irregularidade, ilegalidade ou improbidade") is the only allowed place for them.
 */
export function findForbiddenTerms(text: string): string[] {
  const rest = fold(text).split(fold(DISCLAIMER_CLAUSE)).join(" ");
  return FORBIDDEN_TERMS.filter((t) => rest.includes(fold(t)));
}

// --- filters in the URL -------------------------------------------------------------------------------

/** URL parameter (pt-BR, shareable) → API filter name. Order is the order of the generated query string. */
const PARAMS: [param: string, filter: keyof IndicatorFilters][] = [
  ["natureza", "legal_nature_group"],
  ["autor", "author_kind"],
  ["casa", "house"],
  ["uf", "uf"],
  ["partido", "party"],
  ["ano", "year"],
  ["min", "min_brl"],
];

/** The filters of the URL that the indicator supports and whose value the API would accept. */
export function parseIndicatorFilters(sp: URLSearchParams, supported: readonly string[]): IndicatorFilters {
  const out: IndicatorFilters = {};
  for (const [param, name] of PARAMS) {
    const raw = sp.get(param);
    if (!raw || !supported.includes(name)) continue;
    switch (name) {
      case "legal_nature_group":
        if ((LEGAL_NATURE_GROUPS as string[]).includes(raw)) out.legal_nature_group = raw as LegalNatureGroup;
        break;
      case "author_kind":
        if (raw in AUTHOR_KIND_FILTER_LABELS) out.author_kind = raw as IndicatorFilters["author_kind"];
        break;
      case "house":
        if (raw === "camara" || raw === "senado") out.house = raw;
        break;
      case "uf":
        if (/^[A-Za-z]{2}$/.test(raw)) out.uf = raw.toUpperCase();
        break;
      case "party":
        if (raw.length <= 40) out.party = raw;
        break;
      case "year": {
        const y = Number(raw);
        if (Number.isInteger(y) && y > 0 && y <= 9999) out.year = y;
        break;
      }
      case "min_brl": {
        const v = Number(raw);
        if (Number.isFinite(v) && v >= 0 && v < 1e13) out.min_brl = v;
        break;
      }
    }
  }
  return out;
}

/** The URL parameters of a set of filters (the inverse of `parseIndicatorFilters`). */
export function filtersToSearchParams(filters: IndicatorFilters): URLSearchParams {
  const sp = new URLSearchParams();
  for (const [param, name] of PARAMS) {
    const v = filters[name];
    if (v !== undefined && v !== null && v !== "") sp.set(param, String(v));
  }
  return sp;
}

// --- downloads ----------------------------------------------------------------------------------------

/** The Excel file is the primary download (no text-encoding ambiguity); the CSV is for spreadsheet power users. */
export const XLSX_LIST_LABEL = "Baixar planilha (Excel)";
export const CSV_LIST_LABEL = "Baixar CSV (usuários avançados de planilhas)";
export const XLSX_EVIDENCE_LABEL = "Baixar evidências (Excel)";
export const CSV_EVIDENCE_LABEL = "Baixar evidências (CSV)";
/** Page help under the list downloads: which file to take, and what to do when accents look wrong in a CSV. */
export const DOWNLOAD_HELP =
  "A planilha Excel (.xlsx) abre direto no Excel, no LibreOffice e no Google Planilhas, inclusive no celular, " +
  "com números, datas e CNPJ já formatados. Se os acentos aparecerem errados ao abrir o CSV, importe-o escolhendo " +
  "a codificação UTF-8 ou use a planilha Excel.";

function apiQuery(filters: IndicatorFilters): string {
  const sp = new URLSearchParams();
  for (const [, name] of PARAMS) {
    const v = filters[name];
    if (v !== undefined && v !== null && v !== "") sp.set(name, String(v));
  }
  const qs = sp.toString();
  return qs ? `?${qs}` : "";
}

/** API path of the whole filtered list as CSV (every row, not just the visible page). */
export function listCsvUrl(code: string, filters: IndicatorFilters): string {
  return `/api/v1/indicators/${code}/export.csv${apiQuery(filters)}`;
}

/** API path of the whole filtered list as an Excel workbook (same filters and columns as the CSV; typed cells). */
export function listXlsxUrl(code: string, filters: IndicatorFilters): string {
  return `/api/v1/indicators/${code}/export.xlsx${apiQuery(filters)}`;
}

/** API path of the LEIA-ME of that list (filters, sources, disclaimer): the text that used to head the CSV. */
export function listReadmeUrl(code: string, filters: IndicatorFilters): string {
  return `/api/v1/indicators/${code}/leia-me.txt${apiQuery(filters)}`;
}

/** API path of the payments and expenses behind one row, as CSV. */
export function evidenceCsvUrl(code: string, rowKey: string): string {
  return `/api/v1/indicators/${code}/${rowKey}/evidence.csv`;
}

/** API path of the payments and expenses behind one row, as an Excel workbook. */
export function evidenceXlsxUrl(code: string, rowKey: string): string {
  return `/api/v1/indicators/${code}/${rowKey}/evidence.xlsx`;
}

/** API path of the LEIA-ME of one row's evidence. */
export function evidenceReadmeUrl(code: string, rowKey: string): string {
  return `/api/v1/indicators/${code}/${rowKey}/leia-me.txt`;
}

const FILTER_VALUE_FORMATS = {
  min: new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" }),
};

/**
 * The filters in use as `[name, value]` pairs in Portuguese, in the order of the URL (the same wording the
 * LEIA-ME uses): what the download holds, shown before the click. Empty when no filter is set.
 */
export function filterPairs(code: string, filters: IndicatorFilters): [string, string][] {
  const out: [string, string][] = [];
  if (filters.legal_nature_group) out.push(["Natureza jurídica", legalNatureGroupLabel(filters.legal_nature_group)]);
  if (filters.author_kind) out.push(["Tipo de autor", AUTHOR_KIND_FILTER_LABELS[filters.author_kind]]);
  if (filters.house) out.push(["Casa", houseShortLabel(filters.house)]);
  if (filters.uf) out.push([code === "sobreposicao" ? "UF do fornecedor" : "UF do autor", filters.uf.toUpperCase()]);
  if (filters.party) out.push(["Partido", filters.party]);
  if (filters.year) out.push(["Ano de pagamento", String(filters.year)]);
  if (filters.min_brl !== undefined && filters.min_brl !== null) {
    out.push(["Valor mínimo", FILTER_VALUE_FORMATS.min.format(filters.min_brl)]);
  }
  return out;
}

/** "Natureza jurídica: Entes públicos; Ano de pagamento: 2025", or "nenhum filtro". */
export function filtersSummary(code: string, filters: IndicatorFilters): string {
  const pairs = filterPairs(code, filters);
  return pairs.length ? pairs.map(([k, v]) => `${k}: ${v}`).join("; ") : "nenhum filtro";
}

// --- rows ---------------------------------------------------------------------------------------------

/** Where a row's payer leads: a person page or a collective author's page. */
export function payerRefHref(entityId: string | null | undefined): string {
  const m = entityId ? /^(person|author)_(\d+)$/.exec(entityId) : null;
  if (!m) return "";
  return m[1] === "person" ? `/people/${m[2]}` : `/authors/${m[2]}`;
}

/** "85,3 %" (one decimal, comma); "" when the indicator has no share. */
export function formatShare(pct: number | null | undefined): string {
  if (pct === null || pct === undefined) return "";
  return `${new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 1 }).format(pct)} %`;
}

/**
 * Years the year filter offers for an indicator: the loaded years of the sources it draws on (amendments
 * from the CGU, quota from the Câmara and Senado), from the data profile — never a constant.
 */
export function indicatorYears(sources: readonly string[], profile: DataProfile | null): number[] {
  if (!profile) return [];
  const years = new Set<number>();
  if (sources.includes("cgu_amendments")) for (const y of profile.amendment_years) years.add(y);
  if (sources.includes("ceap") || sources.includes("ceaps")) for (const y of quotaYears(profile)) years.add(y);
  return [...years].sort((a, b) => a - b);
}

/**
 * The author kinds worth offering for an indicator's "Tipo de autor" filter. Person-grain indicators have
 * only one (a filter with one option is not shown); the collective-author indicator has the three
 * collective kinds; the pair indicator has all four. Mirrors the registry of the API's `author_kind_sql`.
 */
export function authorKindOptions(code: string): IndicatorAuthorKind[] {
  switch (code) {
    case "concentracao_coletiva":
      return ["bancada", "comissao", "relator"];
    case "recorrencia":
      return ["person", "bancada", "comissao", "relator"];
    default:
      return ["person"];
  }
}
