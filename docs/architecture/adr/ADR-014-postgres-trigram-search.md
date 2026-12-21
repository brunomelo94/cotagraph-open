---
id: adr-014-postgres-trigram-search
title: "ADR-014: PostgreSQL Trigram Search Replaces the Assumed Elasticsearch Path for GET /search"
type: adr
status: decided
tags: [search, postgresql, pg_trgm, free-tier, phase1, unaccent]
related: [adr-006-search-first-ux, adr-008-free-tier-cloud, adr-012-accent-insensitive-identity, adr-013-graph-model-and-company-aggregates]
created: 2026-08-19
updated: 2026-08-19
summary: "ADR-006 specified a search-first UX for the graph explorer, but GET /search was never built and Elasticsearch was the assumed implementation — leaving the graph page opening empty with no way to search anything. This ADR adopts PostgreSQL pg_trgm + immutable_unaccent (already provisioned by ADR-012/migration 006) as the search backend instead: name and CNPJ lookup with accent tolerance over deputies and company_totals, at zero additional infrastructure cost. Ordering is by money within type, not text relevance — a deliberate product choice, not a limitation Elasticsearch would have avoided for free."
---

# ADR-014: PostgreSQL Trigram Search Replaces the Assumed Elasticsearch Path for GET /search

## Status

Decided — 2026-08-19

## Context

ADR-006 specified a search-first UX for Cotagraph's graph explorer: rather than
opening on an empty canvas, the user was meant to search for a deputy or
company and land on that entity's subgraph. `GET /search` was never actually
built. The result, live on this branch until now, is exactly the failure mode
ADR-006 set out to prevent: the graph page opens empty, with no way to search
anything, for every user.

At the time ADR-006 was written, Elasticsearch was the assumed implementation
for full-text search — it appears as an explicit line item in
`docs/context/status.md`'s "Blocked / Not Started" list
("Elasticsearch full-text search (`GET /search`)"). Standing up Elasticsearch
would mean a new stateful service: a container (or managed instance) to run,
an indexing pipeline to keep it in sync with PostgreSQL on every ingestion
run, and a second place (beyond PostgreSQL) where "how much has this company
received" could drift out of date. Against `docs/infrastructure/free_tier_stack.md`'s
$0/month constraint (ADR-008), that is a real cost: no free-tier managed
Elasticsearch offering fits the project's existing Render + AuraDB Free +
Upstash footprint without either paying or self-hosting a stateful search
service the free tier doesn't already give the project.

Phase 0 (ADR-012, migration 006) had already solved a narrower version of the
same problem for deputy identity matching: PostgreSQL's first-party `pg_trgm`
extension provides trigram similarity indexing, and `unaccent` (wrapped in an
`immutable_unaccent()` function, since `unaccent()` itself is `STABLE` and
cannot be indexed directly) gives accent-insensitive matching. Migration 006
already built `idx_company_totals_name_unaccent_trgm` and
`idx_deputies_name_unaccent_trgm` — trigram GIN indexes over
`upper(immutable_unaccent(name))` on both `company_totals` and `deputies` —
for ADR-012's identity-matching use case, ahead of this decision.

## Decision

`GET /search` is implemented as a PostgreSQL query against `deputies` and
`company_totals`, using the trigram infrastructure ADR-012/migration 006
already provisioned. **No Elasticsearch, no new service, no new
infrastructure.** Concretely:

- A query matching `^\d{14}$` is treated as a CNPJ and looked up by exact
  equality against `company_totals.cnpj` — a company identifier lookup, not a
  fuzzy name search.
- Any other query is matched against both `deputies.name` and
  `company_totals.name` using
  `upper(immutable_unaccent(name)) LIKE upper(immutable_unaccent(:pattern))`,
  the exact expression the trigram indexes were built on (ADR-012's match
  key). This is the load-bearing detail: PostgreSQL only uses a GIN trigram
  index when the query expression syntactically matches the indexed
  expression. Any other spelling — a bare `name ILIKE`, a different function
  wrapping order, a cast in a different place — silently falls back to a
  sequential scan over 55,899 `company_totals` rows, and no test catches
  this by itself, since the query still returns correct results, just slowly.
  `backend/app/routers/search.py` therefore centralises the two SQL
  statements as module-level `text()` constants with a docstring warning
  future editors not to respell the expression.
- Results from both tables are combined into one typed list
  (`{"type": "deputy"|"company", ...}`), ordered by `total_brl DESC` within
  each type, and interleaved by a two-pass allocation (`_allocate()`) rather
  than a single merged relevance ranking: each type gets its intended half
  of `limit` (ceiling to deputies, so deputies win the lone slot at
  `limit=1`), and any capacity a type can't fill from its own matches flows
  to the other type — in either direction — so the response is always
  exactly `limit` items when at least that many matches exist across both
  types combined, never short just because one type ran out.
- Item shape includes `entity_id` (`deputy_{camara_id}` or
  `beneficiary_{cnpj}`), directly consumable by the existing
  `/api/v1/graph/{entity_id}` endpoint (ADR-013) — search results are one
  click away from the graph explorer, closing the loop ADR-006 specified and
  this ADR's Context describes as broken.

## Rationale

- **Zero infrastructure cost, honouring ADR-008.** `pg_trgm` and `unaccent`
  are first-party PostgreSQL `contrib` extensions already enabled on this
  database (migration 003, ADR-012). No new container, no new managed
  service, no new sync pipeline to keep a search index consistent with
  PostgreSQL — there is only one copy of the data, ever.
- **The indexing work was already paid for.** Migration 006 built exactly the
  indexes this endpoint needs, for a different (identity-matching) consumer.
  Reusing them for search is not a coincidence to be grateful for; ADR-012's
  own Consequences section names `normalize_name()` and its SQL counterpart
  as "available to ... Phase 1 (search)" ahead of time.
- **CNPJ is an identifier, not a search term.** A 14-digit string is either
  exactly a company's CNPJ or it is not; routing it to an equality lookup
  against the indexed `company_totals.cnpj` column is both correct and far
  cheaper than a trigram scan over a numeric string that trigram matching is
  not designed for.
- **Correctness over cleverness on the indexed expression.** The router's
  module docstring and this ADR both say, in as many words, that the WHERE
  clause must spell `upper(immutable_unaccent(name))` exactly — because nothing
  else enforces it. `EXPLAIN (ANALYZE, BUFFERS)` was run against the shipped
  query and confirmed `Bitmap Index Scan on idx_company_totals_name_unaccent_trgm`
  and `Bitmap Index Scan on idx_deputies_name_unaccent_trgm` respectively, not
  a sequential scan (see the implementation report for the full plan output).

## Alternatives Considered

| Option | Rejected because |
| --- | --- |
| Stand up Elasticsearch (the path ADR-006 assumed) | New stateful service with no free-tier fit for this project's Render + AuraDB Free + Upstash stack (ADR-008); a second data copy to keep in sync with PostgreSQL on every ingestion run; solves a relevance-ranking problem this domain doesn't actually have (see Consequences) |
| PostgreSQL built-in full-text search (`tsvector`/`tsquery`, `to_tsvector`) | Tokenizes on word boundaries and is tuned for document search with stemming/ranking, not substring/fuzzy matching on short proper nouns (deputy and company names) where a mid-token typo or partial name (`"pantanal"` matching `"PANTANAL VEÍCULOS LTDA"`) is the common case; `pg_trgm` similarity is the better fit for this specific matching problem and was already in place for ADR-012 |
| A third-party hosted search service (Algolia, Typesense Cloud, etc.) | Same objection as Elasticsearch: external stateful dependency, sync pipeline, and typically no permanently-free tier at this project's data volume; violates ADR-008 |
| Client-side search (ship all names to the frontend, filter in JS) | 55,899 companies + ~1,000 deputies is too much to ship on every page load just to enable search; also duplicates server-side money totals and ordering logic in the frontend |

## Consequences

- **Trigram matching does not rank by relevance the way a search engine
  does.** `pg_trgm`'s `LIKE`-based substring match, combined with this
  endpoint's `ORDER BY total_brl DESC, name` within each type, means a query
  like `"a"` returns whichever deputies/companies contain the letter "a" and
  have the most money, not the "best" textual match to `"a"` — there is no
  scoring by string similarity, term frequency, or edit distance in the
  response ordering. This is a **deliberate product choice for this domain**,
  not an oversight: a civic-spending search tool's users are better served by
  surfacing the deputies/companies that move the most money among their
  matches than by a relevance score tuned for prose search. If this ever
  proves wrong in practice, `pg_trgm`'s `similarity()`/`<->` operators are
  available as a follow-up without a new ADR (still zero new infrastructure);
  swapping to an actual search engine would be a bigger jump and would
  warrant revisiting this decision explicitly.
- **The interleaving between deputies and companies is an allocation, not a
  merged ranking across types.** A query that matches many high-value
  companies but only one low-value deputy still shows that one deputy —
  the unclaimed company capacity backfills around it rather than crowding
  it out — but the overall list is not strictly sorted by `total_brl` across
  the combined result; within each type it is. **This guarantee has one
  genuine edge case, not a bug: at `limit=1` only one item can be returned
  at all, so exactly one type appears, never both** — deputies win that lone
  slot when a deputy match exists, companies fill it otherwise. "At least
  one of each type when both exist" only holds for `limit >= 2`.
- **The indexed-expression fragility is now permanent, documented debt.**
  Any future change to the search query — adding a filter, changing the
  `LIKE` pattern construction, wrapping the column differently — must
  preserve `upper(immutable_unaccent(name))` exactly or silently degrade to a
  sequential scan over a table that will only grow. This is called out in
  both this ADR and the router's module docstring; there is no automated
  test that fails on a seq-scan regression (query correctness is unaffected,
  only latency), so this remains a manual-review concern for any PR touching
  `backend/app/routers/search.py`.
- **CNPJ lookup only searches `company_totals`, not a hypothetical
  deputy-by-CPF path.** Deputies have no equivalent 14-digit identifier
  exposed by this endpoint; a bare 14-digit query is unconditionally treated
  as a company CNPJ.
- **No new infrastructure, no new migration.** This ADR adds no
  `backend/alembic/versions/` file — migration 006 already provisioned
  everything this endpoint needs. `docs/context/status.md`'s "Elasticsearch
  full-text search" line item is superseded by this decision and should be
  removed from the Blocked/Not Started list.
