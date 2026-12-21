import type {
  AmendmentDetail,
  AmendmentType,
  AuthorDetail,
  CompanyPayersResponse,
  CompanyProfile,
  DataProfile,
  DeputyCeapData,
  DeputyDetail,
  ExpandResponse,
  House,
  IndicatorCatalogue,
  IndicatorFilters,
  IndicatorPage,
  PaginatedAmendments,
  PaginatedDeputies,
  PartnersResponse,
  PeerDistribution,
  PeerMetric,
  PeerPeriod,
  SearchResponse,
  StatsSummary,
  StatsTimeline,
  TopSpendersResponse,
} from "@/api/types";
import { filenameFromDisposition, rowsFromHeader } from "@/lib/download";
import { listReadmeUrl } from "@/lib/indicators";

const BASE = import.meta.env.VITE_API_URL ?? "";

type Params = Record<string, string | number | boolean | undefined | null>;

export class ApiError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

/** An API path as a browser-addressable URL. */
export function apiUrl(path: string): string {
  return `${BASE}${path}`;
}

export interface DownloadedFile {
  blob: Blob;
  /** The file name the server chose (`Content-Disposition`); null when it sent none. */
  filename: string | null;
  /** The rows of a CSV (`X-Row-Count`); null for a text file or when the header is absent. */
  rows: number | null;
}

/**
 * Fetches a file endpoint so the page can show progress, a confirmation and an error (a plain `<a download>`
 * gives none of them). Throws `ApiError` for an HTTP error; a network failure throws the fetch `TypeError`.
 */
export async function fetchFile(path: string): Promise<DownloadedFile> {
  const res = await fetch(apiUrl(path));
  if (!res.ok) throw new ApiError(res.status, await res.text().catch(() => ""));
  return {
    blob: await res.blob(),
    filename: filenameFromDisposition(res.headers.get("Content-Disposition")),
    rows: rowsFromHeader(res.headers.get("X-Row-Count")),
  };
}

/** A text endpoint (the LEIA-ME shown on the page): the body without the UTF-8 BOM, with `\n` line ends. */
export async function fetchText(path: string): Promise<string> {
  const res = await fetch(apiUrl(path));
  if (!res.ok) throw new ApiError(res.status, await res.text().catch(() => ""));
  return (await res.text()).replace(/^\uFEFF/, "").replace(/\r\n/g, "\n");
}

async function get<T>(path: string, params?: Params): Promise<T> {
  const url = new URL(`${BASE}${path}`, window.location.origin);
  if (params) {
    for (const [k, v] of Object.entries(params)) {
      if (v !== undefined && v !== null) {
        url.searchParams.set(k, String(v));
      }
    }
  }
  const res = await fetch(url.toString());
  if (!res.ok) throw new ApiError(res.status, await res.text());
  return res.json() as Promise<T>;
}

type Page = { limit?: number; offset?: number };
type AmendmentParams = Page & { year?: number; type?: AmendmentType };

/**
 * Typed endpoints. The compatibility routes (`/deputies`, `/companies`, …) answer from v2 with the
 * pre-v2 keys plus v2 fields; `people`, `authors`, `suppliers` and `meta` are the v2 routes. The API has
 * served only v2 since P3-7 (until then those four answered 404 under the legacy source; api_contracts.md).
 */
export const api = {
  stats: {
    summary: () => get<StatsSummary>("/api/v1/stats/summary"),
    timeline: () => get<StatsTimeline>("/api/v1/stats/timeline"),
  },
  deputies: {
    list: (params?: { party?: string; state?: string } & Page) =>
      get<PaginatedDeputies>("/api/v1/deputies", params),
    get: (camaraId: number) => get<DeputyDetail>(`/api/v1/deputies/${camaraId}`),
    amendments: (camaraId: number, params?: AmendmentParams) =>
      get<PaginatedAmendments>(`/api/v1/deputies/${camaraId}/amendments`, params),
    ceap: (camaraId: number, params?: { year?: number }) =>
      get<DeputyCeapData>(`/api/v1/deputies/${camaraId}/ceap`, params),
  },
  // v2 only
  people: {
    list: (params?: { house?: House; party?: string; uf?: string } & Page) =>
      get<PaginatedDeputies>("/api/v1/people", params),
    get: (personId: number) => get<DeputyDetail>(`/api/v1/people/${personId}`),
    amendments: (personId: number, params?: AmendmentParams) =>
      get<PaginatedAmendments>(`/api/v1/people/${personId}/amendments`, params),
    quota: (personId: number, params?: { year?: number }) =>
      get<DeputyCeapData>(`/api/v1/people/${personId}/quota`, params),
    peerDistribution: (personId: number, params?: { metric?: PeerMetric; period?: PeerPeriod }) =>
      get<PeerDistribution>(`/api/v1/people/${personId}/peer-distribution`, params),
  },
  authors: {
    get: (authorId: number) => get<AuthorDetail>(`/api/v1/authors/${authorId}`),
    amendments: (authorId: number, params?: AmendmentParams) =>
      get<PaginatedAmendments>(`/api/v1/authors/${authorId}/amendments`, params),
  },
  amendments: {
    get: (code: string) => get<AmendmentDetail>(`/api/v1/amendments/${code}`),
  },
  suppliers: {
    get: (supplierId: number) => get<CompanyProfile>(`/api/v1/suppliers/${supplierId}`),
    payers: (supplierId: number, params?: Page) =>
      get<CompanyPayersResponse>(`/api/v1/suppliers/${supplierId}/payers`, params),
    partners: (supplierId: number, params?: Page) =>
      get<PartnersResponse>(`/api/v1/suppliers/${supplierId}/partners`, params),
  },
  meta: {
    dataProfile: () => get<DataProfile>("/api/v1/meta/data-profile"),
  },
  graph: {
    topSpenders: (params?: { year?: number; limit?: number; scope?: "people" | "all" }) =>
      get<TopSpendersResponse>("/api/v1/graph/top-spenders", params),
    expand: (
      entityId: string,
      params?: { limit?: number; edge_type?: "amendment" | "quota" | "all"; max_payers?: number }
    ) => get<ExpandResponse>(`/api/v1/graph/expand/${entityId}`, params),
  },
  indicators: {
    catalogue: () => get<IndicatorCatalogue>("/api/v1/indicators"),
    list: (code: string, filters: IndicatorFilters, page: Page) =>
      get<IndicatorPage>(`/api/v1/indicators/${code}`, { ...filters, ...page }),
    /** The LEIA-ME text of the list under `filters` (shown on the page, downloadable next to the CSV). */
    readme: (code: string, filters: IndicatorFilters) => fetchText(listReadmeUrl(code, filters)),
  },
  search: (q: string, limit = 20) => get<SearchResponse>("/api/v1/search", { q, limit }),
  companies: {
    get: (cnpj: string) => get<CompanyProfile>(`/api/v1/companies/${cnpj}`),
    payers: (cnpj: string, params?: Page) =>
      get<CompanyPayersResponse>(`/api/v1/companies/${cnpj}/payers`, params),
    partners: (cnpj: string, params?: Page) =>
      get<PartnersResponse>(`/api/v1/companies/${cnpj}/partners`, params),
  },
};
