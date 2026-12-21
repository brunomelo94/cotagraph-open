---
id: adr-022-v2-switch-over-and-graph-projection
title: "ADR-022: Data Foundation v2 Switch-over, Graph Projection, and Legacy Retirement"
type: adr
status: decided
tags: [data-v2, api, neo4j, migration, profiles, legacy, read-model]
related: [adr-008-free-tier-cloud, adr-018-person-mandate-author-identity, adr-019-faithful-loads-and-data-profiles, adr-020-backend-thin-routers-query-modules, adr-021-amendment-authors-person-house]
created: 2026-11-07
summary: "PostgreSQL v2 becomes the only public read source through one server-side all-endpoint switch; a v2 read model (supplier_totals, person_current_mandate, the SQL mandate-of-an-amendment rule, a data-profile meta read model) feeds the API; Neo4j is rebuilt from PostgreSQL as Person / CollectiveAuthor / eligible-supplier nodes with pair-aggregate relationships under a measured 190,000 budget for limited profiles; legacy writes stop at the switch and legacy tables are dropped in a separate, backup-tested release. Records maintainer decisions CC-1 to CC-6."
---

# ADR-022: Data Foundation v2 Switch-over, Graph Projection, and Legacy Retirement

## Status

Accepted — 2026-11-07. The maintainer approved every recommendation of the Stage 1a″ Phase 3
switch-over plan (calls CC-1 to CC-6, recorded below) and commissioned PR P3-1. Builds on ADR-018,
ADR-019, ADR-020 and ADR-021; changes none of them.

## Context

Migrations 009–011 and their loaders hold authoritative, reconciled v2 facts (person, mandate,
author, amendment, amendment_payment, quota_expense, supplier), but the public API, the UI and
Neo4j still read the legacy deputy-centric tables and graph (`deputies`, `amendments`,
`ceap_expenses`, `beneficiaries`, `company_totals`, `:Deputy`). That causes missing 2025–2026 and
non-Especiais amendments, senators labelled as deputies, beneficiary UFs shown as deputy UFs, lossy
CEAP totals and hard-coded periods. AuraDB Free permits 200,000 nodes plus relationships, while
the full v2 projection is estimated at 500–575k.

## Decision

1. **One switch.** PostgreSQL v2 is the sole public read source after one server-side,
   all-endpoint `DATA_READ_SOURCE=v2` switch; a request never mixes versions. Routers are HTTP-only
   and SQL/Cypher lives in query modules (ADR-020).
2. **v2 read model first, no public change.** Before any public read moves, the database gains
   (migration 012, P3-1): the ADR-021 §2 mandate rule implemented once as the SQL function
   `mandate_for_amendment` and view `amendment_mandate`; the `supplier_totals` aggregate (signed
   amendment and quota totals with the house split, unified payer count, `is_shared`, graph
   eligibility, type/period arrays); the `person_current_mandate` projection for the people list
   and search; and a data-profile meta read model (`backend/app/queries/meta.py`: profile, loaded
   amendment types, amendment and quota periods, source state) that drives filters and period
   messages. Every v2 load ends with one read-model refresh that prunes fact-orphaned suppliers and
   authors, refreshes the views, reconciles `supplier_totals` with the facts and refuses supplier
   names that still carry a glued CNPJ.
3. **Graph = rebuilt projection.** Neo4j is rebuilt, never incrementally patched, from PostgreSQL:
   Person, CollectiveAuthor and eligible Beneficiary/Supplier nodes; one pair-aggregate
   `SENT_AMENDMENT` and one `PAID_VIA_QUOTA` relationship per endpoint pair (signed values, counts,
   years, by type / by house). Mandate and house stay relational. A failed rebuild leaves the
   previous graph live. Fact loaders never write the graph.
4. **Budget.** `full` is local-only. `pix` / `free_tier` rebuilds compute the exact combined
   node + relationship count first and refuse above 190,000 without touching the live graph. The
   active profile is visible to users.
5. **Identity in URLs.** Câmara deputy URLs and `deputy_{camara_id}` graph ids resolve to the v2
   Person through `person_identity`; v2-only identities use `person_{id}` / `author_{id}`.
   Unresolved authors never masquerade as people.
6. **Legacy retirement.** Legacy writes stop at the switch; a backup and the legacy tables survive
   one reconciled v2 refresh, then a separate backup-tested release drops them.

### Maintainer decisions (2026-11-07)

| Call | Decision |
| --- | --- |
| CC-1 People list | **Parlamentares** list (deputies + senators) with role/house filters replaces "Deputados"; deputy detail URLs stay as compatibility aliases. |
| CC-2 Graph suppliers | Named companies, public entities and named airlines without CNPJ; always excluded: Banco do Brasil `00000000000191` (payment intermediary), `unidentified`, `individual_aggregate`. In SQL: `supplier_graph_eligible(kind, cnpj)`, exposed as `supplier_totals.graph_eligible`. |
| CC-3 Cota | One **"Cota parlamentar"** total, labelled líquido (signed net, refunds included), with a Câmara / Senado breakdown (`quota_camara_brl`, `quota_senado_brl`). |
| CC-4 Legacy data | Stop legacy writes at the switch; keep legacy tables and a backup through one verified v2 refresh; drop them in a separate release. |
| CC-5 Unresolved authors | A non-person **"Autor pendente de identificação"** page with code and totals; collective authors get the same simple author page without the warning. |
| CC-6 Stage 2 graph profile | Decided after the measured preflight (P3-2/P3-5); `free_tier` is expected if its measured projection is at most 190,000. |

## Consequences

- Users get complete, type-filterable data and correct cross-house identity (a senator is never
  "Deputado federal"; party/UF come from the displayed mandate). Net quota figures can be lower
  than legacy CEAP totals because refunds and recovered source lines are included.
- `supplier_totals` and `person_current_mandate` are materialised: they lag the facts until the
  read-model refresh at the end of each v2 load (`make read-model-v2` runs it alone).
- Deployment must pick a measured limited graph profile; `full` stays local.
- Before retirement, rollback is flag reversal; afterwards it is restore-to-new-DB plus redeploy.
- Work is staged in PRs P3-1 (read model) → P3-2 (graph) → P3-3 (query modules and flag-controlled
  routes) → P3-4 (frontend) → P3-5 (rehearsal) → P3-6 (visible switch) → P3-7 (legacy retirement).

## Alternatives considered

- **Keep legacy reads beside v2** — conflicting money and identity semantics on linked pages.
- **Drop legacy in the switch release** — no safe rollback.
- **Mandate/house nodes in the graph** — cost against the AuraDB budget without serving the
  payer ↔ supplier mission.
- **Full graph on AuraDB Free** — over the cap.
- **Mandate rule per endpoint or in Python** — duplicates ADR-021 §2; the database is the shared
  contract between ingestion and backend (domain model, context map rule 1).

## Amendment 2026-11-08 — CC-6 resolved: `free_tier` with a rolling latest-year graph window

This amendment only records the open call CC-6 ("Stage 2 graph profile — decided after the measured
preflight"); it changes none of the decisions above. The P3-5 rehearsal
(`data/p3_5_rehearsal_2026-11.md`, PR #29) measured that on the full range (amendments 2020–2026,
quota 2022–2026) neither budgeted profile fits 190,000 (`free_tier` 275,374, `pix` 246,848; the
154,547 `[:PAID_VIA_QUOTA]` pairs alone are 81 % of the budget) and that a 2025-only `free_tier`
graph (96,283) builds and refreshes inside a 1 GiB Neo4j heap's default transaction pool, whereas
2024–2026 (188,355) leaves no headroom as 2026 grows.

**Decision (maintainer, option B):** the deployed (free-tier hosted) graph uses the `free_tier`
profile with a **rolling latest-year graph window**.

1. `ingestion/profiles.yaml` gains an optional `graph.window.latest_years: N` per profile. `free_tier`
   sets `1`; `full` and `pix` have no window and behave exactly as before.
2. The window is the `N` most recent distinct calendar years present in the loaded amendment payments
   (by payment month, of the profile's types) and quota expenses, resolved at every rebuild, so it
   advances with the data instead of naming a year. **Anchor rule (maintainer, 2026-11-08):** the newest
   year counts only once it has 6 complete months of data, i.e. its data reaches month 7 (July) or later,
   otherwise the previous year present is the anchor (Nov 2026 → 2026; Jan–Jun 2027 → 2026; from Jul 2027 → 2027).
   A year's *data month* is the largest month with a loaded amendment payment (`payment_month`) or quota
   expense (`quota_expense.month`, else the month of `expense_date`); the exact rule is that the newest
   year counts once its data month >= 7; a year with no month information has data month 0. For
   `N > 1` the window is the `N` most recent distinct years counting back from the anchor, so a young
   newest year is left out entirely. With a young newest year and no earlier year present the newest
   is kept (nothing to fall back to). This is `select_window_years` in `v2_graph_loader.py`. Only `[:SENT_AMENDMENT]` / `[:PAID_VIA_QUOTA]`
   pairs built from rows of those years are projected; the `free_tier` pair rule (total ≥ R$ 1 M or
   Especial) applies to the windowed pair total; persons, collective authors and suppliers are
   derived from the windowed pairs only; the 190,000 budget check runs on the windowed projection.
3. **Only the graph is limited.** Search, totals, person / author / supplier pages, amendment and
   quota lists and every other PostgreSQL-backed read keep every loaded year.
4. The window is recorded on the published projection (`dataset_partition.stats.window_years` of the
   `v2_graph` run, `null` = no window) and exposed as `graph_window_years` on `GET /meta/data-profile`;
   the graph explorer captions the year it shows.
5. **The atomic, single-transaction rebuild (§3) stays as decided; no batched or staged rebuild.**
   The window is what keeps the rebuild inside the 1 GiB heap's default transaction pool.

Consequences: the deployed graph is a one-year view (today 2026, data through November) while the
rest of the app is multi-year; because of the month-7 anchor rule (six complete months) the graph keeps showing the
previous, complete year in the first half of a new year instead of collapsing onto a nearly empty
one, and the UI caption always names the year shown. A wider deployed window needs a new measurement against the budget (and, if its
projection no longer fits a 1 GiB heap, the batched-rebuild question this decision keeps closed).
Measured sizes with 2025–2026 loaded: `data/p3_5_rehearsal_2026-11.md` § 9 and
`architecture/graph_schema.md` "Measured windowed `free_tier` projection".

## Amendment 2026-11-08 — P3-6 executed: the visible switch

This amendment records the status of PR P3-6 (the staged plan in Consequences); it changes none of the
decisions above. The maintainer approved calls CC-1 to CC-6 (CC-6 as option B, the amendment above) and gave
the go-ahead after the P3-5 rehearsal.

- **Default read source = `v2`** (§1): `Settings.data_read_source`, compose and the docs default to `v2`;
  `legacy` stays selectable as the rollback switch and still serves the frozen legacy tables and the legacy
  graph through `queries/legacy.py`.
- **Deploy profile = `free_tier`, set explicitly:** the code default stays `full` (`profiles.yaml`
  `default:`, compose `DATA_PROFILE`) because the local app is the full-graph workbench; a deployment sets
  `DATA_PROFILE=free_tier` in its configuration (CC-6 option B; runbook in `infrastructure/local_dev.md`).
  The rolling latest-year graph window of that choice is the separate graph-window PR #30 (merged before this one).
- **CC-4 option B, implemented as a guard, not a deletion:** the legacy writers (`amendments_loader`,
  `ceap_zip_loader`, `ceap_api_fetcher`, `ceap_graph_loader`, `merge_deputy_identities`,
  `prune_graph_scaffolding`) exit 2 with a pointer to the v2 targets through `common.require_legacy_writes`,
  and `make ingest` / `make ceap-graph` fail the same way. `ALLOW_LEGACY_WRITES=1` is the one escape, for
  building a legacy dataset on a throw-away stack to rehearse the rollback. No table, model, migration or the
  legacy read path was removed; dropping them is P3-7 after one verified v2 refresh.
- **Rollback** (Consequences, "before retirement, rollback is flag reversal"): a pre-switch `make backup`
  plus the recorded graph projection version, and `DATA_READ_SOURCE=legacy`; the runbook and its smoke script
  are in `infrastructure/local_dev.md` "Switch-over runbook (P3-6)".
- **Local Neo4j memory:** the compose Neo4j now defaults to a 3 GiB heap and a 2,600 MiB transaction pool
  (overridable) so a local `full` full-range graph builds in the single transaction that §3 keeps; this is
  the measured 2.6 GiB need of the P3-5 rehearsal and does not change §3.

Remaining: P3-7 (legacy retirement) and the visual baselines under v2 on the maintainer's dataset.


## Amendment 2026-11-09 — P3-7 built: legacy retirement

This amendment records the status of PR P3-7 (the last of the staged plan in Consequences); it changes
none of the decisions above. It implements §6 and CC-4 option B: legacy writes stopped at the P3-6
switch, and the legacy tables, graph and a backup are kept through one verified v2 refresh before the
separate final drop.

- **Code removed (the release):** the legacy read path (`app/queries/legacy.py`) and the
  `DATA_READ_SOURCE` switch (`Settings.data_read_source`, `get_read_source`, `require_v2`; `/health`
  no longer reports `read_source`), the legacy SQLAlchemy models (`app/models.py`; Alembic has no
  `target_metadata`), the legacy loaders and the CGU-ZIP bridge (`amendments_loader`, `ceap_zip_loader`,
  `ceap_api_fetcher`, `ceap_transform`, `ceap_graph_loader`, `merge_deputy_identities`,
  `prune_graph_scaffolding`, `common.require_legacy_writes` / `ALLOW_LEGACY_WRITES`), the retired
  `make ingest` / `make ceap-graph` targets and the legacy parity script. Every public URL keeps
  working on v2 (`/deputies/{camara_id}…`, `/companies/{cnpj}…`, `deputy_` / `beneficiary_` graph ids,
  §5).
- **One separate, final migration (014)** drops `company_totals` (the legacy company aggregate),
  `amendments`, `ceap_expenses`, `deputies`, `beneficiaries` and `sync_logs`, and **one separate
  command** (`pipelines/retire_legacy_graph.py`) deletes the legacy `:Deputy` / `:Beneficiary {cnpj_cpf}`
  graph and its constraints, leaving the v2 projection untouched. Neither runs from app start or the v2
  refresh chain; `make retire-legacy` runs both. Migration 014's downgrade recreates the empty
  structure only, so after it **rollback is restore-from-backup into a new database and redeploy**
  (Consequences).
- **Guards:** the drop prints what it will drop and refuses unless the legacy relations are empty or a
  fresh custom-format `make backup` dump whose fingerprint equals the database is given
  (`LEGACY_DROP_SKIP_BACKUP_CHECK=1` overrides), and refuses on a database that looks like the owner's
  live app (named `cotagraph` with real data) unless `LEGACY_DROP_ALLOW_LIVE=1`; the graph command
  refuses until the tables are gone and applies the same live check.
- **Order for the live data** (runbook `infrastructure/local_dev.md`, "Legacy retirement runbook
  (P3-7)"): the verified v2 refresh first, then a fresh backup (its restore rehearsed), then the drop.
  Merging P3-7 and running it on the maintainer's data are separate, explicit decisions taken after that
  refresh.
