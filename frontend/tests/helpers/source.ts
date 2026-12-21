import type { APIRequestContext } from "@playwright/test";

export type ReadSource = "legacy" | "v2";

/**
 * The read source of the API under test (DATA_READ_SOURCE), discovered the way the app does:
 * `GET /meta/data-profile` is 200 under v2 and 404 under legacy. Gates run against both, so
 * assertions about source-specific copy or data branch on this instead of assuming one.
 */
export async function readSource(request: APIRequestContext): Promise<ReadSource> {
  const res = await request.get("/api/v1/meta/data-profile");
  return res.ok() ? "v2" : "legacy";
}

/** A link to a person (v2 `/people/{id}`) or to a legacy deputy (`/deputies/{id}`). */
export const PERSON_LINK = 'a[href^="/people/"], a[href^="/deputies/"]';
