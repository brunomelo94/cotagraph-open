---
id: adr-024-concentration-indicators
title: "ADR-024: Concentration and Recurrence Indicators"
type: adr
status: decided
tags: [indicators, read-model, materialized-views, journalism, neutral-framing, lgpd, bounded-context]
related: [adr-019-faithful-loads-and-data-profiles, adr-020-backend-thin-routers-query-modules, adr-021-amendment-authors-person-house, adr-022-v2-switch-over-and-graph-projection, data/indicators_methodology, architecture/domain_model]
created: 2026-11-10
summary: "A new supporting bounded context, Indicators, derives seven neutral statistical indicators (overlap of amendment and quota money, single-person funding, author and collective concentration, shared quota suppliers, out-of-UF beneficiaries, multi-year recurrence) as materialised views refreshed with the read model. Records the neutral titles and the mandatory disclaimer, the exclusions (masked individuals, unidentified, the payment intermediary, unresolved authors), thresholds that are documented constants, the legal-nature grouping, and provenance exports as the follow-up PRs' contract. Maintainer call CC-5 option A."
---

# ADR-024: Concentration and Recurrence Indicators

## Status

Partially superseded by ADR-026 (the export placement in §7 and §8: the CSV is a pure table and provenance moves to a companion LEIA-ME).

Accepted — 2026-11-10. The maintainer approved the journalism exploration's five recommendations on
2026-11-09 (CC-5 option A: a public, neutral "Indicadores de Concentração e Recorrência" view with
legal-nature filters, CSV provenance exports and mandatory non-accusatory disclaimers) and gave the go for
phase A of the implementation plan. This ADR is the decision record of PR A5 (the database part); the API
and CSV exports (A6) and the page (A7) follow. Builds on ADR-019, ADR-020, ADR-021 and ADR-022; changes
none of them.

## Context

The v2 facts (`amendment_payment`, `quota_expense`) and read model (ADR-022) answer "how much did X
receive". Journalists and auditors also ask which patterns in public data deserve a closer look: a company
paid by both amendments and the quota, a supplier funded almost entirely by one author, a public body
funded almost entirely by one committee. The exploration validated seven SQL signals on the live data. Two
risks come with publishing them: **defamation** (a concentration is not an irregularity; Código Penal
arts. 138–140) and **privacy** (LGPD: masked individuals must never become searchable profiles).

## Decision

1. **A new supporting bounded context, Indicators.** It owns seven materialised views
   `indicator_<code>` (migration 016) and one plain helper view `indicator_amendment_flow`. It only
   *reads* Identity, Amendments, Quota expenses and Suppliers along published keys and never writes a
   fact; its views are rebuilt, never edited. `domain_model.md` carries the context and the arrow
   (rule 8: new context, new ADR).
2. **Views, refreshed with the read model.** The views are refreshed by `pipelines/v2_read_model.py`
   after `person_totals` (they read `supplier_totals` and `person_current_mandate`), in the same
   REPEATABLE READ transaction, with `REFRESH MATERIALIZED VIEW CONCURRENTLY` (each has a unique
   `row_key`). The cost is paid at load time, not per request. Row counts and the refresh time are logged
   in the `v2_read_model` partition stats.
3. **Seven indicators, neutral titles.** The codes, the public pt-BR titles, the grain and the rules are in
   `data/indicators_methodology.md` (the one home of the formulas). Titles describe a measurable pattern
   ("Fornecedor com pagamentos concentrados em único autor"), never a conclusion.
4. **Thresholds are documented constants.** They are the values validated on the 2025 data, written into the
   view definitions, listed in the methodology doc and shown next to each indicator in the UI. A change of a
   threshold is a new migration plus a methodology edit, not a configuration switch (users must be able to
   see exactly what a list means). Year grains use the **payment** year; money is signed (estornos netted).
5. **Exclusions everywhere.** A ranked or named supplier must be graph-eligible
   (`supplier_graph_eligible`, ADR-022 CC-2): never an `individual_aggregate`, an `unidentified`
   beneficiary or the payment intermediary (Banco do Brasil). A payer is a person (one person across houses
   counts once) or a collective author (bancada, comissão, relator); `person_unresolved` and `unknown`
   authors are never a payer and never named (ADR-021 §1). Quota rows without a mandate are not
   parliamentarians. The exclusions decide who may be named and ranked, not the denominator of a share:
   the shares use the whole amendment money of the supplier or person in the year. The read-model refresh
   rolls back if an indicator row names an ineligible supplier (a gate, like the glued-digit gate).
6. **Legal-nature groups.** `legal_nature_group(legal_nature, kind)` maps the CGU "Natureza Jurídica" to
   `for_profit | nonprofit | public | unknown` by CONCLA prefixes. `public` equals the loader's
   `public_entity` rule (`supplier_dim.PUBLIC_NATURE_PREFIXES`; a test keeps them equal); an absent nature
   on a `public_entity` supplier is `public`. State-owned companies, cooperatives and any unlisted nature
   are `unknown`, which is not "not informed": the UI label must say "outras ou não informada". The
   for-profit-only indicators (`autor_unico`, `fora_da_uf`) therefore never name a nonprofit, a public body
   or an unclassified nature.
7. **Mandatory framing.** The methodological disclaimer (text in the methodology doc) is rendered on the
   page and on every indicator card, written at the top of every CSV export and repeated in `llms.txt`;
   the forbidden/preferred wording table lives in the methodology doc and is enforced by a frontend unit
   test (A7). Titles and labels never accuse. The disclaimer lists only sources Cotagraph loads today
   (CGU, Câmara, Senado) and gains a source when its loader ships.
8. **Evidence and provenance (the contract for A6).** Every row has a stable `row_key`; a row's evidence is
   the underlying `amendment_payment` / `quota_expense` rows, exported with `source_file`,
   `source_row_hash` and the `dataset_partition.loaded_at` of each source, so a reader can cite the exact
   publication. Exports never list masked beneficiaries by name.
9. **One non-inlinable wrapper.** `fora_da_uf` needs the UF of the author's mandate of each amendment. The
   rule keeps its single home (`amendment_mandate`, ADR-021 §2, migration 012); materialised-view
   population and refresh run with a restricted `search_path` (PostgreSQL 17), where that rule's function
   body cannot resolve its tables, so migration 016 reads it through `indicator_amendment_author_uf()`,
   a function with its own `SET search_path`. (The same reason makes `legal_nature_group` call
   `public.immutable_unaccent` qualified, as migration 006 does for `unaccent`.)

## Consequences

- Seven new derived objects and a longer read-model refresh: on a synthetic load of the 2020–2026 scale
  (650,000 amendment payments, 700,000 quota rows, 88,627 suppliers, 2,400 persons; PostgreSQL 17 in
  Docker) refreshing the seven views took ≈ 7 s (6.9 s and 7.3 s on two runs). The plan's budget is ≤ 30 s;
  it is **not** yet measured on the maintainer's real data (nothing was loaded into the maintainer's app by this PR).
- No fact or graph change; nothing is added to Neo4j (ADR-022 budget untouched).
- The indicator at risk of misreading is `autor_unico` / `fora_da_uf` on `unknown` natures: they are left
  out until the nature is known rather than guessed.
- Indicator S5 ("início de atividade recente") is **not** shipped: the CNPJ-prefix proxy is not a date. It
  arrives with the Receita Federal registry (phase B of the plan).
- A threshold change, a new indicator or a change of the exclusions is a new migration and a methodology
  edit; changing the neutral wording or the exclusions is a decision for the owner.

## Alternatives considered

- **Compute indicators per request in the query module.** Rejected: ~650k payment rows grouped per call;
  the refresh-time cost is paid once per load (ADR-022 §2 made the same choice for `supplier_totals`).
- **Configurable thresholds.** Rejected: a list whose meaning depends on a hidden setting cannot be cited.
- **A fifth `other` legal-nature group.** Deferred: `unknown` keeps the four groups the maintainer approved;
  revisit with the first real distribution of natures.
- **Publishing a "risk score" or a ranking of parliamentarians.** Rejected: a composite score invites the
  reading the disclaimer rules out; each indicator stays a separately explained, separately filterable list.
