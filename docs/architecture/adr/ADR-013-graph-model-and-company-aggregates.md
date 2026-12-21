---
id: adr-013-graph-model-and-company-aggregates
title: "ADR-013: Phase 0 Graph Model — Scaffolding Removal, Shared-Supplier Loading, and company_totals"
type: adr
status: decided
tags: [data-quality, neo4j, postgresql, free-tier, graph-model, phase0, company-totals]
related: [adr-001-neo4j, adr-002-postgresql, adr-008-free-tier-cloud, adr-010-deputy-identity-resolution, adr-011-deputy-identity-match-key-errata, adr-012-accent-insensitive-identity]
created: 2026-08-19
updated: 2026-10-27
summary: "Three decisions that shipped together as Phase 0 Tasks 2-4 without an ADR, written up after the fact per code review (F9): (1) :Party/:State/:Municipality stop being Neo4j nodes — state and municipality become PostgreSQL-only, party remains a :Deputy property; (2) a company only gets graph nodes/edges once its distinct payer count (amendments + CEAP unified) is 2 or more; (3) company_totals, a PostgreSQL materialised view unifying amendment and CEAP money per CNPJ, becomes the authoritative source for company-level totals, payer counts, and shared-company search. All three exist to keep the graph under AuraDB Free's 200,000 node+relationship cap while making the company a first-class entity for Phase 1."
---

# ADR-013: Phase 0 Graph Model — Scaffolding Removal, Shared-Supplier Loading, and company_totals

## Status

Amended by ADR-015 and ADR-019.

Decided — 2026-08-19 (written up retroactively; the underlying changes shipped
2026-08-09–2026-08-10 as Tasks 2, 3 and 4 of the Phase 0 Data Foundation plan,
local working notes, without an ADR — a gap flagged by code review
finding F9 and closed by this document).

## Context

Phase 0 (Data Foundation) set out to make the company a first-class entity
ahead of Phase 1 (company profile page, company ranking, `GET /search`). Doing
so required three related but separable changes to how the graph and
PostgreSQL represent money flow, all constrained by the same hard budget:
**AuraDB Free caps a graph at 200,000 nodes + relationships combined**
(ADR-001, ADR-008). None of the three was written up as an ADR at the time,
even though each is an architectural decision with real, measured
consequences on real data.

### 1. Party/State/Municipality nodes were consuming budget for no traversal value

Before Task 2, the graph carried `:Party`, `:State` and `:Municipality`
nodes, connected to `:Deputy`/`:Beneficiary` via `MEMBER_OF`, `LOCATED_IN`
and `PART_OF` edges. Measured on real data immediately before pruning:
**60,078 nodes+relationships total**. These nodes added no query capability
that PostgreSQL didn't already provide directly (`deputies.party`,
`deputies.state`, `beneficiaries.uf`/`municipality`), and — critically for a
graph whose entire value is *interlock discovery* (which suppliers/
municipalities connect multiple deputies) — a `:Party` or `:State` node is
itself the single biggest hub imaginable: every deputy of the same party
connects through one `:Party` node, making Phase 1's planned progressive
graph expansion explode outward through the party/state layer instead of
surfacing genuine money-flow interlock.

### 2. Loading every CEAP supplier would blow the budget for no benefit

Task 3 needed to bring CEAP (parliamentary expense) suppliers into the graph
so that Phase 1 could show, and let users explore, companies paid by
multiple deputies — exactly the interlock signal the graph exists for. But
real CEAP data has **50,611 distinct suppliers and 133,071 (deputy,
supplier) pairs**. Loading all of them, on top of the post-prune 42,975
baseline, would overflow the 200,000 cap outright, and a supplier paid by
exactly one deputy creates no graph connection that deputy's own profile
page (backed directly by PostgreSQL `ceap_expenses`) doesn't already show —
it would spend budget to encode information the graph model has no use for.

### 3. Amendment money and CEAP money lived in two disconnected tables

Before Task 4, "how much has this company received in total, and from how
many deputies" required a hand-written join across `amendments` and
`ceap_expenses` in every caller (API endpoints, the graph loader's own
"shared supplier" query, any future search feature) — repeated,
easy-to-drift-apart SQL for a question central to Phase 1 (company ranking,
company profile totals, the shared-supplier decision in #2 above).

## Decision

### 1. Party/State/Municipality are PostgreSQL-only; party is a `:Deputy` property

`:Party`, `:State` and `:Municipality` stop existing as Neo4j node labels.
Before deletion, `party` is copied onto each `:Deputy` node as a plain
property (already the case going forward, since `amendments_loader`'s
`:Deputy` MERGE always sets `d.party`); `MEMBER_OF`, `LOCATED_IN` and
`PART_OF` edges are removed along with the nodes they connected.
`prune_graph_scaffolding.py` performs the one-time deletion;
`amendments_loader.py`'s Neo4j loader no longer creates any of the three
node types or their edges. State and municipality live in PostgreSQL only
(`deputies.state`, `beneficiaries.uf`/`municipality`) — no graph
representation of either remains. The backend's `/api/v1/graph/{entity_id}`
endpoint drops the `party_`/`state_`/`municipality_` entity-id prefixes
accordingly (`deputy_`/`beneficiary_` are the only two left).

### 2. A company gets graph nodes/edges only once its unified payer count is 2+

`ceap_graph_loader.py` loads a `:Beneficiary` node (if one doesn't already
exist from `amendments_loader`) and one aggregated `:PAID_VIA_CEAP` edge per
(deputy, supplier) pair, but **only for companies whose distinct payer count,
counting amendments and CEAP together, is greater than 1** — the same
`payer_count > 1` / `is_shared` rule `company_totals` (decision #3) exposes.
This is a **unified** notion, not "2+ CEAP payers alone": a company reached
by exactly one CEAP payer and one different amendment payer is a genuine
interlock (two deputies connected through it via two different money paths)
and gets a `:PAID_VIA_CEAP` edge for its CEAP-side payer, even though, looked
at from CEAP data in isolation, it has only one payer (`SHARED_SUPPLIER_SQL`
in `ceap_graph_loader.py`; widened from a CEAP-only criterion during Task 4
code review, F1, after the CEAP-only version was found to silently drop
~103 such companies).

A company with a single unified payer gets **no** graph representation
beyond whatever node/edges `amendments_loader` already wrote for it — its
existence is fully queryable through PostgreSQL (`ceap_expenses`,
`amendments`, `company_totals`), just not through the graph.

### 3. `company_totals` is the authoritative company-aggregate view

`company_totals` (PostgreSQL materialised view, migration 004, refined by
migration 005) unifies amendment and CEAP money per CNPJ:

| Column | Meaning |
| --- | --- |
| `cnpj` | Company identifier (unique index) |
| `name` | `min(name)` across `beneficiaries.name` and `ceap_expenses.supplier_name` for the CNPJ |
| `amendment_brl` | Sum of `amendments.amount_brl` for the CNPJ |
| `ceap_brl` | Sum of `ceap_expenses.amount_brl` for the CNPJ |
| `total_brl` | `amendment_brl + ceap_brl` |
| `payer_count` | `count(DISTINCT deputy_camara_id)` across amendments AND ceap_expenses combined for the CNPJ |
| `is_shared` | `payer_count > 1` — this is the exact predicate decision #2 loads against |

Indexed on `cnpj` (unique), `total_brl DESC`, `payer_count DESC`, and a
trigram index on `name` (migration 004/005) plus an accent-insensitive
trigram index (migration 006, ADR-012 compliance — see that ADR and code
review finding F5). Refreshed (`REFRESH MATERIALIZED VIEW company_totals`)
at the end of every pipeline that writes `amendments` or `ceap_expenses`:
`ceap_graph_loader`, `amendments_loader`, `ceap_zip_loader`,
`ceap_api_fetcher`, and (from code review finding F7)
`merge_deputy_identities`, which repoints amendment rows onto canonical
deputy ids and can therefore change `payer_count`/`is_shared` for the
companies involved.

## Rationale

- **The graph's only reason to exist is interlock discovery.** Anything that
  doesn't help surface "which entities connect multiple deputies" is pure
  budget cost against the 200,000 cap with no offsetting value — this is
  the single thread running through all three decisions.
- **Party/State/Municipality nodes are the worst possible hubs for this
  graph's purpose.** A `:Party` node connects every same-party deputy in one
  hop; a progressive expansion (Phase 1's planned UX) would explode through
  it immediately, surfacing "same party" instead of "same supplier" or "same
  beneficiary" — the actual signal the product is about. Removing them is
  not just a budget saving (17,103 nodes+relationships, see Consequences) but
  a correctness fix for what the graph is supposed to show.
- **The unified 2+-payer rule matches what "shared" means everywhere else in
  the product.** Defining "shared" identically in `company_totals.is_shared`
  and in the graph-loading criterion means a company Phase 1 shows as
  "shared" in a list view is guaranteed to also be explorable in the graph,
  and vice versa — one predicate, not two that can silently drift apart (the
  CEAP-only version already drifted once; see decision #2 and F1).
  Excluding single-payer companies (the overwhelming majority — 30,208 of
  50,611 real CEAP suppliers, and proportionally similar for
  amendment-only beneficiaries) is not an approximation of the budget
  constraint, it is a correct interpretation of it: a single-payer supplier
  literally cannot represent an interlock, so a graph edge for it would
  encode nothing the deputy's own PostgreSQL-backed profile page doesn't
  already show.
- **A single unified aggregate table beats N ad-hoc joins.** Every consumer
  that needs "how much, from how many deputies" — the shared-supplier graph
  query, Phase 1's company ranking/search, any future company profile page —
  reads `company_totals` once instead of re-deriving the same
  `UNION`/`GROUP BY` logic, with one place (the view definition) to fix if
  the definition of "shared" or "total" ever needs to change.
- **A materialised view, not a live view or an app-side cache.** The
  underlying `UNION`/`GROUP BY` over `amendments` (36,067 rows) and
  `ceap_expenses` (847,891 rows) takes several seconds (measured
  ~3.0–3.2s after migration 005's optimisation, ~4.3–5.1s before) — too slow
  for a live view backing an interactive ranking/search endpoint, but cheap
  enough to refresh once per ingestion run rather than continuously.

## Alternatives Considered

| Option | Rejected because |
| --- | --- |
| Keep Party/State/Municipality as graph nodes, rely on Phase 1's UI to filter them out of progressive expansion | Pushes a data-model problem into every future graph-consuming feature instead of fixing it once; still burns budget for nodes with no traversal value; the hub problem (same-party explosion) would need re-solving in application code instead of being structurally absent |
| Load every CEAP supplier into the graph regardless of payer count | 133,071 pairs alone would overflow the 200,000 cap even before Party/State/Municipality removal's savings are accounted for; single-payer suppliers add zero interlock signal, only cost |
| Define "shared" as 2+ CEAP-only payers (the original Task 3 criterion) | Silently dropped ~103 genuine interlocks reached via one CEAP payer + one different amendment payer; diverges from `company_totals.is_shared`, which already counted both sources — two different "shared" definitions in the same codebase is exactly the kind of drift ADR-011 was written to stop for deputy identity, and would have recurred here (closed by F1) |
| Compute company totals on demand in each API endpoint (no materialised view) | Repeats the same `UNION`/`GROUP BY` logic in every caller, with real risk of the copies drifting (different NULL handling, different payer-count definition); at 847,891+36,067 rows, live computation on every request is also too slow for an interactive ranking/search endpoint |
| A live (non-materialised) `company_totals` view | Correct results always, but the underlying join is measured at several seconds on real data — too slow to back a request-time ranking/search endpoint; a materialised view refreshed once per ingestion run trades a small staleness window for interactive read latency |

## Consequences

- **Real-data numbers, measured 2026-08-09/10 and 2026-08-19:**
  - Pre-prune graph baseline: 60,078 nodes+relationships (11,903 nodes,
    48,175 relationships).
  - Post-prune (decision #1): 42,975 (6,441 nodes, 36,534 relationships) —
    a 17,103 (28.5%) reduction, closely matching the ~17,000 estimate made
    before the change.
  - Post shared-supplier load (decision #2, Task 3): 20,403 shared
    suppliers, 102,863 aggregated `:PAID_VIA_CEAP` edges (of 50,611 total
    CEAP suppliers / 133,071 total pairs — the unified 2+-payer rule admits
    roughly 40% of suppliers and 77% of pairs, since a shared supplier tends
    to accumulate many pairs). Current live graph total: **165,630 of the
    200,000 cap** (26,700 nodes, 138,930 relationships) — 34,370 headroom
    (17.2%; 24,370/12.8% against Task 3's own stricter internal 190,000
    stop-gate).
  - `company_totals` (decision #3): 55,899 companies, 25,058 shared
    (`payer_count > 1`) on real data.
- **The graph does not shrink back when a company stops being shared.**
  Nothing in this codebase currently removes a `:Beneficiary` node or its
  `:PAID_VIA_CEAP` edges if the company's unified `payer_count` later drops
  to 1 (e.g. an amendment gets corrected/removed, or
  `merge_deputy_identities` collapses what looked like two payers into one
  canonical deputy). This is an accepted, currently-unaddressed gap, not an
  oversight discovered late: the loader is idempotent and additive by
  design (MERGE-only, never DELETE, per its own tests' guard fixtures), and
  nothing in Phase 0's scope required handling the shrink case. Revisit if
  real data ever shows this drift accumulating meaningfully against the
  budget — a periodic reconciliation pass (delete `:Beneficiary` nodes with
  `source = 'ceap'` whose current `company_totals.payer_count` is no longer
  `> 1`) is the natural fix, not implemented here.
- **CEAP data grows every year**, so the shared-supplier pair count (and
  therefore the graph total) will keep growing on every annual bulk load and
  daily incremental sync. The 34,370-node headroom is a snapshot, not a
  permanent guarantee; Task 3's internal 190,000 stop-gate (10,000 below the
  hard 200,000 cap) exists specifically to catch this drift before it
  becomes an outage, but nothing currently alerts proactively as headroom
  shrinks — also a candidate for the observability backlog (Loki/Grafana),
  not solved here.
- **`:Beneficiary` nodes carry no degree information beyond `payer_count`**
  (added by code review finding F4, after this ADR's underlying decisions
  first shipped) — Task 3 replaced one hub problem (Party/State/Municipality)
  with a structurally smaller but still real one (max supplier in-degree
  563 on real data: fuel stations, airlines, Correios). `b.payer_count`,
  written by `ceap_graph_loader.load_ceap_graph`, lets Phase 1 rank/suppress
  these without a graph-wide computation; it reflects only PAID_VIA_CEAP
  in-degree from this loader, not the wider `company_totals.payer_count`.
- **State/municipality graph queries are gone permanently.** Any future
  feature wanting "companies in state X" or "deputies from municipality Y"
  must query PostgreSQL directly (`beneficiaries.uf`/`municipality`,
  `deputies.state` — noting the latter's pre-existing, separately-tracked
  bug for unmerged senators, see ADR-010's Consequences) rather than
  traversing the graph; this was already true in practice before this ADR
  (Party/State/Municipality nodes added no query capability PostgreSQL
  didn't already have), but is now also true structurally.
- **`ceap_graph_loader`'s supplier-node MERGE never overwrites an existing
  name** (`ON MATCH SET b.name = coalesce(b.name, row.name)`), so a true
  rebuild of CEAP-sourced supplier names after a PostgreSQL-side data-quality
  fix requires deleting the affected `:Beneficiary` nodes first — simply
  re-running the loader will not refresh an already-set name (documented in
  `ceap_graph_loader.py`'s module docstring per code review finding F8).
