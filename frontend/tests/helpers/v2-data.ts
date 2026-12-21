import type { APIRequestContext } from "@playwright/test";

// Real v2 records found through the API itself, so the flows keep working across re-ingestions
// instead of pinning ids. Every helper returns undefined when the loaded data has no such record,
// and the spec skips with that reason.

type Person = {
  person_id: number;
  name: string;
  role: "deputy" | "senator";
  houses: string[];
  camara_id: number | null;
  party: string | null;
  uf: string | null;
};

async function json<T>(request: APIRequestContext, path: string): Promise<T | undefined> {
  const res = await request.get(path);
  return res.ok() ? ((await res.json()) as T) : undefined;
}

export async function listSenators(request: APIRequestContext): Promise<Person[]> {
  return (await json<{ items: Person[] }>(request, "/api/v1/people?house=senado&limit=200"))?.items ?? [];
}

/** A senator who never sat in the Câmara. */
export async function senatorOnly(request: APIRequestContext) {
  return (await listSenators(request)).find((p) => p.houses.length === 1 && p.camara_id === null);
}

/** A person with mandates in both houses (a deputy who became senator): one person, two authors. */
export async function crossHousePerson(request: APIRequestContext) {
  return (await listSenators(request)).find((p) => p.houses.length > 1 && p.camara_id !== null);
}

type Author = { author_id: number; kind: string; name: string; pending_identification: boolean; person_id: number | null };

/**
 * The v2 author ids are small and dense (one per SIOP code: ~1,450 on the 2020–2026 load): scan them in
 * concurrent batches for the lowest id matching `pick`. A one-by-one scan of the first 400 ids missed
 * or timed out on the full identity range (P3-5: the first unresolved author was id 147 of 1,066).
 */
export async function findAuthor(request: APIRequestContext, pick: (a: Author) => boolean): Promise<Author | undefined> {
  const BATCH = 100;
  for (let start = 1; start <= 3000; start += BATCH) {
    const ids = Array.from({ length: BATCH }, (_, i) => start + i);
    const batch = await Promise.all(ids.map((id) => json<Author>(request, `/api/v1/authors/${id}`)));
    const hit = batch.find((a) => a !== undefined && pick(a));
    if (hit) return hit;
    if (batch.every((a) => a === undefined)) return undefined; // past the last id
  }
  return undefined;
}

/** A collective author of `kind` from the top spenders (benches and committees lead the ranking). */
export async function collectiveAuthor(request: APIRequestContext, kind: string) {
  const res = await json<{ items: { graph_id: string; node_type: string; kind: string | null; name: string }[] }>(
    request,
    "/api/v1/graph/top-spenders?scope=all&limit=50",
  );
  const hit = res?.items.find((i) => i.node_type === "collective_author" && i.kind === kind);
  return hit ? { author_id: Number(hit.graph_id.replace("author_", "")), name: hit.name } : undefined;
}

export const unresolvedAuthor = (r: APIRequestContext) => findAuthor(r, (a) => a.pending_identification);

/** A person whose amendments span at least two types (the type filter has something to filter). */
export async function personWithTwoTypes(request: APIRequestContext) {
  const people = (await json<{ items: Person[] }>(request, "/api/v1/people?limit=200"))?.items ?? [];
  for (const p of people) {
    const page = await json<{ by_type: { type: string }[] }>(request, `/api/v1/people/${p.person_id}/amendments?limit=1`);
    if (page && page.by_type.length >= 2) return { person: p, types: page.by_type.map((t) => t.type) };
  }
  return undefined;
}

/** A supplier without CNPJ that has a page: a named airline (CC-2). */
export async function airlineSupplier(request: APIRequestContext) {
  const res = await json<{ items: { type: string; id: string; name: string }[] }>(request, "/api/v1/search?q=latam&limit=20");
  return res?.items.find((i) => i.type === "supplier");
}

type AmendmentRow = { amendment_code: string; convenio_count?: number };

/**
 * An amendment code with at least one convênio (`withConvenios: true`) or none, found through the
 * people's amendment lists (the same rows the person page links from). Undefined when the loaded data
 * has no such amendment (e.g. `make amendments-v2` has not loaded the convênios file yet).
 */
export async function amendmentCode(request: APIRequestContext, withConvenios: boolean) {
  const people = (await json<{ items: Person[] }>(request, "/api/v1/people?limit=200"))?.items ?? [];
  const BATCH = 20;
  for (let i = 0; i < people.length; i += BATCH) {
    const pages = await Promise.all(
      people.slice(i, i + BATCH).map(async (p) => ({
        person: p,
        page: await json<{ items: AmendmentRow[] }>(request, `/api/v1/people/${p.person_id}/amendments?limit=200`),
      })),
    );
    for (const { person, page } of pages) {
      const row = page?.items.find((r) => ((r.convenio_count ?? 0) > 0) === withConvenios);
      if (row) return { code: row.amendment_code, person };
    }
  }
  return undefined;
}

// --- indicators (journalism plan A7) ---------------------------------------------------------------------

export type IndicatorSummaryLite = { code: string; title: string; row_count: number; filters: string[]; has_year: boolean };

/** The indicator catalogue as the API serves it (every indicator, with its unfiltered row count). */
export async function indicatorCatalogue(request: APIRequestContext) {
  return (await json<{ disclaimer: string; indicators: IndicatorSummaryLite[] }>(request, "/api/v1/indicators"))?.indicators ?? [];
}

/** The `total` of an indicator's list under API filters. */
export async function indicatorTotal(request: APIRequestContext, code: string, query = ""): Promise<number | undefined> {
  return (await json<{ total: number }>(request, `/api/v1/indicators/${code}?limit=1${query ? `&${query}` : ""}`))?.total;
}

/** The first indicator with at least `min` rows loaded, optionally one that supports a given filter. */
export async function indicatorWithRows(request: APIRequestContext, opts: { min?: number; filter?: string } = {}) {
  const min = opts.min ?? 1;
  return (await indicatorCatalogue(request)).find((i) => i.row_count >= min && (!opts.filter || i.filters.includes(opts.filter)));
}
