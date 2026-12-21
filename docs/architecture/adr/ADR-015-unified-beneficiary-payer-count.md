---
id: adr-015-unified-beneficiary-payer-count
title: "ADR-015: :Beneficiary.payer_count Is the Unified company_totals Count, Superseding ADR-013's F4 Note"
type: adr
status: decided
tags: [graph, neo4j, ceap_graph_loader, payer_count, phase1, hub-suppression]
related: [adr-013-graph-model-and-company-aggregates, adr-014-postgres-trigram-search]
created: 2026-08-25
summary: "ADR-013's F4 note documented b.payer_count as ceap_graph_loader's own PAID_VIA_CEAP in-degree, explicitly not company_totals' wider unified metric. That made /graph/expand's max_payers hub filter silently useless for the 5,290 :Beneficiary nodes with no payer_count at all -- amendment-only nodes, whose coalesce(other.payer_count, 0) defaulted to 0 and passed every filter. This ADR supersedes that one clause: b.payer_count is now written exclusively by a new sync_payer_counts step sourced from company_totals, and means the same thing everywhere in the product."
---

# ADR-015: :Beneficiary.payer_count Is the Unified company_totals Count, Superseding ADR-013's F4 Note

## Status

Decided — 2026-08-25

## Context

ADR-013 (Phase 0, code review finding F4) added `b.payer_count` to `:Beneficiary`
nodes so `/graph/expand`'s `max_payers` parameter could suppress commodity-supplier
hubs (fuel stations, airlines, Correios — in-degree up to 563 on real data)
without a graph-wide computation at request time. That ADR's Consequences
section states the choice explicitly:

> `b.payer_count`, written by `ceap_graph_loader.load_ceap_graph`, ... reflects
> only PAID_VIA_CEAP in-degree from this loader, not the wider
> `company_totals.payer_count`.

This was a deliberate, documented decision at the time — `ceap_graph_loader`
only ever sees CEAP data, so counting only its own edges was the cheap thing
to compute. It went uncaught until a whole-branch review of Phase 1 found the
consequence: `backend/app/routers/graph.py`'s `max_payers` filter reads
`coalesce(other.payer_count, 0) <= $max_payers`. Every `:Beneficiary` node
created only by `amendments_loader.py` (5,290 of the graph's 25,693 nodes on
real data) has no `payer_count` property at all — it was never that loader's
job to write one — so `coalesce` silently substitutes `0`, which passes every
`max_payers` filter regardless of the node's real payer count.

Live proof: `GET /api/v1/graph/expand/deputy_73586?limit=50&max_payers=1`
returned ESTADO DE MINAS GERAIS (`beneficiary_18715615000160`), a node with 48
distinct amendment payers verified against `company_totals`, as if it had
zero. The filter was not merely imprecise for this class of node — it did
nothing at all, and `backend/tests/test_graph_expand.py`'s own
`test_expand_can_exclude_hub_suppliers` used `node["data"].get("payer_count",
0) <= 10`, the identical `coalesce`-shaped assertion, so the bug had a test
that passed *because of* it rather than in spite of it.

## Decision

`b.payer_count` now means the same thing everywhere in the product: the
unified distinct-deputy count across amendments AND CEAP combined, exactly
`company_totals.payer_count`. Concretely:

- `ceap_graph_loader.load_ceap_graph` no longer writes `b.payer_count` at
  all. It still creates/updates supplier nodes and `PAID_VIA_CEAP` edges
  exactly as before (ADR-013 decisions #1/#2 are unchanged).
- A new function, `ceap_graph_loader.sync_payer_counts(engine, driver)`, is
  the sole writer. It reads `cnpj, payer_count` from `company_totals` (after
  the view has been refreshed for this run) and `MATCH`es + `SET`s
  `payer_count` onto every existing `:Beneficiary` node with that cnpj —
  including nodes this run's edge load never touched, which is what
  backfills the property onto `amendments_loader`-only nodes.
- `ceap_graph_loader.main()` calls `sync_payer_counts` immediately after
  `REFRESH MATERIALIZED VIEW company_totals`, so the values written are never
  stale relative to the same run's own PostgreSQL writes.
- A `cnpj` in `company_totals` with no matching `:Beneficiary` node is a
  harmless no-op — most of `company_totals`' 55,899 rows have no graph node
  at all (ADR-013 decision #2: only `payer_count > 1` companies are loaded),
  and the `MATCH` in `sync_payer_counts` simply skips them.

## Rationale

- **One property, one meaning.** Before this decision, reading
  `payer_count` off a `:Beneficiary` node answered a different question
  depending on which loader had last touched that specific node — an
  invisible distinction with no signal in the API response telling a caller
  which one they got. Sourcing it exclusively from `company_totals` removes
  the ambiguity: it is the same number `/search`, `/companies`, and
  `frontend/public/llms.txt` already promise.
- **The hub-suppression feature ADR-013 built this property for only works
  if the property is present.** `max_payers` exists specifically to filter
  out high-degree commodity suppliers; a node silently exempt from that
  filter because a different loader created it is the opposite of "filtered
  by payer count" with no error, warning, or test failure to reveal it.
- **Backfilling from `company_totals` costs one bulk read plus one `MATCH`
  per row, not a graph-wide traversal.** `company_totals` is already a
  materialized, indexed aggregate (`idx_company_totals_cnpj` unique index);
  reading all 55,899 rows and `MATCH`ing each against `:Beneficiary` by its
  unique `cnpj_cpf` constraint is cheap relative to the CEAP load this
  pipeline already performs every run.
- **Keeping the write inside `ceap_graph_loader`, not a new standalone
  script, matches this codebase's existing pattern.** Every pipeline that
  writes `amendments`/`ceap_expenses` already refreshes `company_totals` at
  the end of its own run (F7, ADR-013); `sync_payer_counts` slots into
  `ceap_graph_loader.main()` the same way, immediately after that refresh.

## Alternatives Considered

| Option | Rejected because |
| --- | --- |
| Fix only the Cypher filter (`coalesce(other.payer_count, 0)` → treat missing as "unknown, always exclude" or similar) | Papers over the real defect instead of fixing it: the property would still lie about the node's actual payer count everywhere else it's read (a future feature reading `payer_count` directly, not through this one filter, inherits the same bug) |
| Have `amendments_loader.py` also write `payer_count` on the nodes it creates | Requires `amendments_loader` to either duplicate `company_totals`' unified-count logic or query the view it doesn't currently touch, and still leaves a synchronization gap whenever CEAP data changes a cnpj's count after `amendments_loader` last ran; centralizing the write in one place sourced from the one canonical aggregate is simpler and matches the existing "loaders refresh company_totals" pattern |
| A dedicated new pipeline/script, separate from `ceap_graph_loader` | Adds a new pipeline to schedule, run, and keep in sync with the others for no benefit — `ceap_graph_loader` already runs every CEAP ingestion cycle and already refreshes `company_totals` at the end of its run; the natural place for the very next step is inside it |

## Consequences

- **`ceap_graph_loader.load_ceap_graph`'s own test suite changed.** The
  previous `test_load_writes_payer_count_on_supplier_node` asserted
  `load_ceap_graph` itself wrote the CEAP-only in-degree (and explicitly
  asserted the old MIXED_CNPJ case stayed at `1`, not the unified `2`) — that
  assertion is now the thing being fixed, not a guarantee to preserve. It is
  replaced by `test_load_does_not_write_payer_count_itself` (load_ceap_graph
  no longer touches the property) and
  `test_sync_payer_counts_writes_unified_count_from_company_totals` (the new
  function writes the unified figure, verified against the same MIXED_CNPJ
  fixture that motivated ADR-013's own F1 fix).
- **A node's `payer_count` can now change without that node's own edges
  changing.** If a deputy sends an amendment to a CNPJ that already has a
  CEAP-sourced `:Beneficiary` node, the next `ceap_graph_loader` run updates
  that node's `payer_count` even though `load_ceap_graph`'s own edge/node
  MERGE logic never touches it in that run. This is intended — the property
  tracks the unified total, not this loader's edges — but means
  `payer_count` alone is no longer a reliable proxy for "this loader's
  PAID_VIA_CEAP in-degree"; nothing in this codebase relied on that
  distinction after this change.
- **`sync_payer_counts` runs against the full `company_totals` view every
  time `ceap_graph_loader.main()` runs, not just the shared-supplier subset
  `load_ceap_graph` loads.** This is a full 55,899-row read plus up to that
  many `MATCH` operations per run (batched at `BATCH_SIZE`, same as the rest
  of this loader) — a fixed, bounded cost independent of how much CEAP data
  changed, not a regression against Phase 0's stated performance numbers for
  this pipeline, but worth remembering if `company_totals` grows an order of
  magnitude.
- **Does not by itself change graph size.** `sync_payer_counts` only `SET`s
  a property on nodes that already exist — it creates no nodes and no
  relationships, so it has no effect on the 200,000 node+relationship cap
  ADR-013 tracks.
