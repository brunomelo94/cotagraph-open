---
id: ctx-status
title: "Current Status — Cotagraph"
type: context
status: current
tags: [status, living-doc, progress, open-questions]
created: 2026-04-07
updated: 2026-12-30
summary: "Living document. Current project phase, done, in progress, blocked, open questions. Read this before starting any work."
---

# Current Status — Cotagraph

**Last updated:** 2026-12-21

> This is the working log of the AI agents that build the project, kept in full on purpose. To understand the system,
> read [`architecture/README.md`](../architecture/README.md) instead.

> PR and issue numbers (`#N`) in this file and in the ADRs refer to the private development
> repository; this public copy carries the resulting code and docs.

**Phase:** Roadmap **Stage 1 — Useful, stable, beautiful**. Steps **1a′
(Design foundation, PR #9)**, **1a (Stabilize, PR #10)**, and **1a″ (Data foundation v2)** are done and merged to
`master` (including P3-1 through P3-7 legacy retirement). Also merged on `master`: concentration and recurrence
indicators (`ADR-024`, `ADR-026`, `ADR-027`), 2020–2021 quota history backfill (`#42`), Receita Federal CNPJ
registry and QSA enrichment (`ADR-028`, `ADR-029`, `ADR-030`, `#47`, `#48`, `#49`, `#53`, `#54`), the
"início de atividade recente" indicator (`#50`), amendment flow chart and indicator scatter visualization (`#51`),
macro timeline and peer comparison visualizations (`#52`). The
vision and the stage order were revised on 2026-10-05 — see
`context/project_overview.md` and `context/roadmap.md`.

**Validation runs use a throwaway stack (2026-11-09):** `make test-isolated` runs the backend and
ingestion suites on their own Compose project (removed afterwards) and `.no-mistakes.yaml` points the
validation pipeline's test step at it, after two pipeline runs improvised against the maintainer's live
stack. See `process/testing_strategy.md` "Throwaway stack".

**Architecture compliance in review (2026-11-11):** the no-mistakes review step now also checks each PR
against the `cotagraph-architecture` skill, `domain_model.md`, the decided ADRs, data-intensive
principles and Hard-Parts trade-off discipline, via `review.path_instructions` in `.no-mistakes.yaml`
(active once merged to the default branch). See `process/claude_code_setup.md` "Architecture
compliance in review". The deep whole-codebase audit is separate and not yet done.

**Backend survives a database boot race (2026-12-11):** after the 2026-11-30 reboot the backend
started before Neo4j accepted Bolt, its startup check raised `ServiceUnavailable` and the
`uvicorn --reload` worker exited while the container stayed Up (no data served until a manual restart).
Startup now retries Neo4j and PostgreSQL (including 57P03 "starting up") with capped backoff,
without a deadline by default (`STARTUP_WAIT_SECONDS=0`; a positive value sets one), and logs one
line per failed attempt; non-transient errors (bad credentials) still fail at once; since 2026-12-21 the server's SQLSTATE decides (only 57P03 and class 08 are transient), because SQLAlchemy 2.1 wraps a wrong password (28P01) in `OperationalError` too. See `process/backend_guide.md` "The Lifespan".

## How phases are numbered in this file

Two independent numbering schemes exist in this project's history. To avoid
ambiguity, headings below carry a label:

- **Build Phase 0–5** — the original sequence (Design → Infrastructure
  Scaffold → Backend API → Frontend → CEAP → Cloud Deployment, plus the
  4.5 identity fix). Build Phases 0–4.5 are done; Build Phase 5 has not started.
- **Overhaul Phase 0 / Overhaul Phase 1** — the exploration overhaul's own
  phases (Data Foundation; Company & Search Slice), both done. In commit
  messages, local working-note reports and older text in this file they are
  called plain "Phase 0" / "Phase 1"; read those as the overhaul phases.

From 2026-10-05 onward, new work is numbered by `context/roadmap.md`'s
**Stages** (Stage 1 app quality → Stage 2 free deployment → Stage 3
observability), with steps like 1a, 1b. "Build Phase 5 — Cloud deployment"
is now Roadmap Stage 2.

## Branch / merge state

`master` (= `origin/master`) is integrated through GitHub pull requests:
#1 identity migration, #2 README/license, #3 exploration-overhaul spec and
Phase 0 plan, #7 Graph Explorer repair plus Build Phase 4.5 and Overhaul
Phase 0/1, #8 documentation drift guardrails, #9 Stage 1a′ design foundation,
#10 Stage 1a stabilization, #11 1a″ Data foundation v2 Phase 1 and #12 Phase 2 (both merged
2026-10-27). Superseded PRs #4–#6 were closed (their commits
reached `master` through #7).

- The exploration-overhaul spec and Phase 0 plan are dated 2026-08-09
  (working documents, not in the public copy).
- Per-task briefs, reports and fix reports for the overhaul and the repair
  live in local, gitignored working notes.

---

## Done

> **Note:** Test counts (and row/graph counts) quoted in `Done` entries below are historical — they record what was measured at the time each phase or step completed.

### Build Phase 0 — Design (complete)

- [x] All ADRs finalized (ADR-001 through ADR-009)
- [x] Neo4j graph schema designed (`architecture/graph_schema.md`)
- [x] PostgreSQL schema designed — 5 tables
- [x] API contracts specified (`architecture/api_contracts.md`)
- [x] Free-tier cloud stack chosen (`infrastructure/free_tier_stack.md`)
- [x] TDD strategy defined (`process/testing_strategy.md`)
- [x] All 9 Mermaid diagrams created (`diagrams/all_diagrams.md`)
- [x] Q1, Q2, Q3 open questions resolved (see history below)

### Build Phase 1 — Infrastructure Scaffold (complete)

- [x] Docker Compose running locally: PostgreSQL 17, Neo4j 5, FastAPI
- [x] Alembic migrations — `backend/alembic/versions/001_initial_schema.py`
- [x] SQLAlchemy ORM models — `backend/app/models.py` (Deputy, Beneficiary, Municipality, Amendment, SyncLog)
- [x] Ingestion pipeline — 36,590 amendment rows loaded (R$ 20.7B), PG = Neo4j reconciliation passed
- [x] React 19 + Vite + TypeScript frontend scaffold
- [x] 4 page shells: Dashboard, Deputies, DeputyDetail, GraphExplorer
- [x] Typed API client — `frontend/src/api/client.ts` + `frontend/src/api/types.ts`

### Build Phase 2 — Backend API (complete)

All 6 endpoints built with TDD, 19 tests passing:

- [x] `GET /api/v1/stats/summary`
- [x] `GET /api/v1/deputies` (paginated, party/state filters)
- [x] `GET /api/v1/deputies/{camara_id}`
- [x] `GET /api/v1/deputies/{camara_id}/amendments`
- [x] `GET /api/v1/graph/top-spenders`
- [x] `GET /api/v1/graph/{entity_id}` — Cytoscape.js subgraph format
- [x] Test infrastructure: NullPool for PG, session-scoped event loop for Neo4j

### Build Phase 3 — Frontend Wiring + Visual Refactor (complete)

All 4 pages connected to the real API and fully redesigned:

- [x] Design system — Inter font, orange-500 primary, slate-900 sidebar, CSS variables in `index.css`
- [x] `SidebarLayout.tsx` — orange active nav, 4 items, contextual "← Voltar ao Grafo" footer button
- [x] `Dashboard` — dark hero banner, 4 stat cards, Recharts horizontal bar chart (top spenders)
- [x] `Deputies` — Tailwind table, shadcn Select filters (party/state), orange name links, graph badge
- [x] `DeputyDetail` — photo hero, 3 stat cards, amendments-by-year BarChart, paginated table, context back button
- [x] `GraphExplorer` — URL search params for depth/max/year, left panel controls, node click → deputy detail with `graphUrl` state (depth/max/year controls later replaced by `limit`/`edge_type`/`max_payers` in the Graph Explorer repair — see below)
- [x] Stateful graph navigation — back to exact graph URL via `location.state.graphUrl`

### Build Phase 4 — CEAP Ingestion (complete)

- [x] `ceap_expenses` table + migration 002
- [x] Shared `common.py` (validate_cnpj, parse_brl) + pure `ceap_transform.py`
- [x] `ceap_zip_loader.py` — bulk 2022/2023 load
- [x] `ceap_api_fetcher.py` — 2024/2025 + incremental per-deputy
- [x] `[:PAID_VIA_CEAP]` per-year aggregated edges reusing `:Beneficiary` nodes (later replaced by `ceap_graph_loader`'s one-edge-per-pair, shared-suppliers-only model in Overhaul Phase 0 — ADR-013)
- [x] `GET /deputies/{id}/ceap`; CEAP totals in stats/detail; graph `edge_type` filter
- [x] DeputyDetail CeapSection (category chart + suppliers tabs)
- [x] Self-sufficient `ceap_zip_loader` — seeds deputies from ZIP (utf-8-sig, correct accents), no FK filter
- [x] Real CEAP data loaded 2022–2026 (386k+ rows), verified encoding + coverage via SQL + Playwright
- [x] CeapSection dedicated year filter (2022→current, auto-extensible), decoupled from amendments
- [x] Amendments query capped at backend limit (200); gitignore `frontend/src/**/*.js{,.map}`

### Build Phase 4.5 — Canonical Deputy Identity (complete)

- [x] ADR-010 decided + ADR-011 errata (name-only match key, corrects ADR-010 prose)
- [x] `merge_deputy_identities.py` — one-way migration, PostgreSQL + Neo4j, idempotent, strict 1:1 `upper(name)` match
- [x] `resolve_canonical_id()` added to `common.py`, shared by the migration and the amendments loader
- [x] `amendments_loader.py` fixed — resolves authors onto the canonical Câmara id at load time (PostgreSQL + Neo4j), so future loads no longer recreate SIOP-era duplicates; MEMBER_OF edges sourced from rows so remapped authors keep a party edge (MEMBER_OF and `:Party` nodes were later removed from the graph in Overhaul Phase 0 — ADR-013)
- [x] Tests: `test_merge_deputy_identities.py` (9) + `test_amendments_loader_remap.py` (2), real PostgreSQL + Neo4j with sentinel IDs — ingestion 29/29 and backend 25/25 passing (2026-08-09)
- [x] Migration executed against local data (2026-08-09, pg_dump backup taken first): 0 confident pairs remaining — data was already in the migrated state, PostgreSQL and Neo4j consistent
- [x] Verified state: 1,162 deputies (272 SIOP-space, 890 Câmara-space), 533 rows with `name_aliases`, 36,067 amendments (23,142 on canonical Câmara ids); Neo4j matches exactly (1,162 Deputy, 272 SIOP, 36,067 SENT_AMENDMENT, 12,925 still on SIOP ids for unmerged senators/ex-deputies per ADR-010 clause 4)

### Overhaul Phase 0 — Data Foundation (complete)

Four-task plan (local working notes) making the company a
first-class entity ahead of Overhaul Phase 1's company profile, ranking and search.
Real PostgreSQL + Neo4j throughout, sentinel-id test isolation on every task:

- [x] Task 1 — ADR-012 accent-insensitive deputy identity matching, applied
      to real data: **1,007 deputies** (was 1,162), 117 SIOP-sourced rows
      still unmerged per ADR-010 clause 4; PostgreSQL and Neo4j consistent
- [x] Task 2 — pruned `:Party`/`:State`/`:Municipality` scaffolding nodes
      from the graph: 6,441 nodes + 36,534 relationships = 42,975 total
      (down from 60,078, the measured real pre-prune state), well under
      the AuraDB Free 200,000 cap
- [x] Task 3 — loaded CEAP suppliers shared by 2+ deputies into the graph
      as aggregated `[:PAID_VIA_CEAP]` edges. Widened during Task 4 code
      review (F1): "shared" now means unified payer_count > 1 across
      amendments AND CEAP combined (matching `company_totals.is_shared`),
      not just 2+ CEAP-only payers — a company reached by one CEAP payer
      and one different amendment payer is a genuine interlock that the
      CEAP-only rule silently missed (+103 edges on real data, negligible
      against the budget). Final real-data state at the time: 20,403 shared suppliers,
      102,863 aggregated edges, replacing 467 old per-year edges; graph
      total **165,630** nodes+relationships — **165,630 of the 200,000
      cap**, 34,370 headroom (17.2%; 24,370 / 12.8% against Task 3's own
      internal 190,000 stop-gate, a stricter budget than the 200,000 cap). Note: as of 2026-10-06 after the CEAP refresh, the graph budget is 172,623 (27,770 nodes + 144,853 relationships).
- [x] Task 4 — `company_totals` materialised view (migration 004, refined
      by migration 005 — see below) unifying amendment and CEAP money per
      CNPJ: `cnpj`, `name`, `amendment_brl`, `ceap_brl`, `total_brl`,
      `payer_count`, `is_shared`, indexed on cnpj (unique), total_brl,
      payer_count, and a trigram index on name for fuzzy search. Refreshed
      at the end of every loader that writes `amendments` or
      `ceap_expenses` (`ceap_graph_loader`, `amendments_loader`,
      `ceap_zip_loader`, `ceap_api_fetcher`) so the view never lags the
      source tables. Real-data numbers: **55,899 companies, 25,058
      shared** (payer_count > 1). Migration 005 (code review F2) replaced
      the `names` CTE's per-row correlated subquery (55,899 lookups per
      refresh) with a single pre-aggregated `GROUP BY` + `LEFT JOIN`,
      verified to produce byte-identical rows; refresh time on the real
      dataset (847,891 CEAP rows + 36,067 amendments) dropped from
      **~4.3–5.1s to ~3.0–3.2s**.
- [x] Whole-branch code review fix wave (2026-08-19, local working notes) —
      9 findings (F1-F9), all fixed:
      - **F1 (critical):** `test_ceap_zip_loader.py` had inserted a real
        airline's CNPJ into `beneficiaries` with the truncated name `AZUL`
        and never cleaned it up, silently overwriting `company_totals`'
        displayed name for a real company with 257 payers. Fixture now uses
        a sentinel CNPJ; the poisoned row was deleted from the live
        database and the view refreshed — `company_totals` now correctly
        shows `AZUL LINHAS AEREAS BRASILEIRAS S.A.`.
      - **F2 (critical):** `ceap_zip_loader.load_neo4j` (also called by the
        daily incremental `ceap_api_fetcher`) still wrote legacy per-year
        `PAID_VIA_CEAP` edges that could never match the new aggregated
        edges, creating parallel edges that double-counted money under the
        API's `edge_type=ceap` filter. Now a documented no-op;
        `ceap_graph_loader` is the sole writer of `PAID_VIA_CEAP` edges.
      - **F3:** `ceap_graph_loader.load_ceap_graph`'s edge MERGE now
        deletes any legacy year-keyed edge for the exact pair it is about
        to write, immediately before merging — a guarantee that no longer
        depends on `main()`'s call order.
      - **F4:** `ceap_graph_loader` now writes `b.payer_count` on every
        supplier node (its PAID_VIA_CEAP in-degree), so Phase 1 can rank
        and suppress hub suppliers (max in-degree 563 on real data)
        without a graph-wide computation. Re-run against real data:
        20,403 nodes now carry the property.
      - **F5:** Migration **006** adds `immutable_unaccent(text)` (the
        IMMUTABLE wrapper `unaccent()` itself cannot be, since it is
        STABLE) plus a trigram index over `upper(immutable_unaccent(name))`
        on `company_totals` and `deputies`, matching ADR-012's match key —
        without it, accent-insensitive search had no index to run against
        (7.6% of company names, 19.7% of deputy names carry diacritics).
      - **F6:** Added the real-data autouse guard fixture (present in
        `test_merge_deputy_identities`, `test_prune_graph_scaffolding`,
        `test_ceap_graph_loader`, `test_company_totals`) to
        `test_amendments_loader_remap.py` and `test_ceap_zip_loader.py` —
        the two modules reaching real mutators without one.
      - **F7:** `merge_deputy_identities.main()` now refreshes
        `company_totals` at the end of its run, matching every other loader
        that writes `amendments`/`ceap_expenses`.
      - **F8:** Removed the dead MEMBER_OF-edge-move block in
        `merge_deputy_identities.py`; fixed two stale docstrings
        (`common.py::resolve_canonical_id`, `ceap_graph_loader.py`'s
        rebuild-from-scratch note).
      - **F9:** Added **ADR-013**, covering the three architectural
        decisions that shipped in Tasks 2-4 without one: removing
        Party/State/Municipality from the graph, the unified 2+-payer rule
        for graph loading, and `company_totals`' semantics.
      - Migration now at **006** (was 005). Ingestion suite: **61/61**
        passing (was 55/55 — 6 new tests from F2-F5). Backend suite
        unchanged: **28/28**. Graph total unchanged: **165,630** (well
        under the 190,000 internal stop-gate and the 200,000 cap) — none of
        the fixes added or removed graph nodes/relationships.

Overhaul Phase 1 (company profile page, company ranking, `/search`) was
unblocked by this and built against this schema (see below).

### Stage 1a″ P1 — Data foundation v2: identity + CEAP/CEAPS (done 2026-10-08)

- [x] Migration 009 (person, person_identity, mandate, author, identity_review, supplier, quota_expense, dataset_partition); Câmara and Senado identity loaders; CEAP v2 and CEAPS replace-by-year loaders with reconciliation (ADR-018, ADR-019); Make targets `identity`, `ceap-v2`, `ceaps`, `data-v2`, `backup`.
- [x] Real load 2026-10-08 (backup `~/cotagraph-backups/pre_v2_p1_2026-10-08.dump`): 2,079 Câmara + 391 Senado identities, 2,365 persons, 105 cross-house links, 0 open reviews; CEAP v2 2022–2026 = 997,634 rows (each year equals its source ZIP, signed refunds kept); CEAPS 2022–2026 = 95,577 rows. Full tables in `data/data_freshness_2026-10.md` § "v2 Phase 1 load".
- [x] Final-review fix wave (2026-10-08): MEI supplier names embed owners' CPFs; `normalize.mask_cpf_runs` now strips them from every stored name, migration 010 masked the legacy `ceap_expenses.supplier_name` and the live Neo4j `Beneficiary.name` values, and all quota partitions were reloaded (policy: `data/data_quality.md` B1). The Câmara had republished its CEAP files after the first load, so the reloaded Câmara partitions are smaller (2022-2026: 817,669 rows, R$ 967.4 M net) than the first-load figures above; backup `pre_v2_p1_fix_2026-10-08.dump` holds the first-load state. **Decision (2026-10-08): the republished files are accepted as authoritative** — ADR-019 makes the database mirror the latest publication, reconciled; the controller independently recounted Ano-2022 (183,612 rows, net R$ 198,744,675.78, Last-Modified 2026-10-08 06:22 UTC). The first-load state is kept only in the backup as provenance evidence; re-check the Câmara files around 2026-10-22 in case the removal (~26k rows in 2022, mostly refunds) is reverted.
- [x] Follow-up fix (2026-10-28): the legacy `amendments_loader` also masks CPFs in beneficiary names (PostgreSQL and Neo4j) and replaces stored names that still hold one — migration 010 runs only once, so a load after it had re-leaked 19 CPFs on a fresh 2025 load; it also skips and counts non-numeric author codes (CGU `S/I`, 25 rows in 2025 individual amendments) instead of crashing. Ingestion 252 passed.
- [x] Tests (first-load run): ingestion 167 passed, backend 64 passed, frontend gates 188 passed. Legacy tables (`deputies`, `ceap_expenses`, `amendments`) unchanged; API and frontend still read them.
- Follow-ups found: 45 CEAP rows (2023/2024, R$ 8,286.29) are attached through `mandate_legislature_fallback` because the source legislature label disagrees with mandate periods (`data/data_quality.md` A16); the audit's "R$ 185 M airlines without CNPJ" is a legacy-loader artefact: legacy `ceap_expenses` 2022–2026 has R$ 223.8 M with no CNPJ (TAM 111.2 M, GOL 45.8 M, AZUL 28.2 M) whereas v2 attributes the airlines by CNPJ and leaves R$ 0.87 M unidentified (`data/data_freshness_2026-10.md`); supplier orphans left by partition replaces are pruned in Phase 3; one supplier is named by its CNPJ (no name in source); `author` is still empty (Phase 2).

### Stage 1a″ P2 — Data foundation v2: amendments (done 2026-10-08)

- [x] ADR-021 (author = SIOP code → person + house, or a collective); migration 011 (`author` reshape with the `S/I` seed, `amendment`, `amendment_payment`, beneficiary columns on `supplier`, `mandate.display_name`); data profiles (`ingestion/profiles.yaml`: `full` | `pix` | `free_tier`); CGU ZIP reader; SIOP author resolution with review queue; beneficiary classification; advisory locks; `cgu_amendments_loader` (replace by payment year, per-type reconciliation); Make target `amendments-v2` (`AMENDMENT_YEARS`, `DATA_PROFILE`, `AMENDMENT_ARGS`), `data-v2` now ends with it. Tests after the real load: backend 78 passed, ingestion 248 passed.
- [x] Real load 2026-10-08 (backup `~/cotagraph-backups/pre_v2_p2_2026-10-08.dump`, 85.3 MB; CGU snapshot `Last-Modified` 2026-10-08 02:49 GMT): payments 2020–2026 = 652,408 rows / signed R$ 227,553,049,937.76, every year and type equal to an independent recount of the ZIP; 2020–2025 equal the plan's prototype exactly, 2026 has +821 rows from the CGU's daily republication. Legacy cross-check: Especiais 2020–2024 (positive, valid CNPJ) = 36,582 rows / R$ 20,695,281,025.25 = legacy `amendments` sum exactly. Authors 1,451 codes (1,181 deputy, 187 senator, 4 unresolved, 49 comissão, 27 bancada, 2 relator, 1 unknown); 53,598 amendments; profile switch full → pix → full on the same ZIP restored the identical `source_row_hash` set. Legacy tables and Neo4j verified unchanged; privacy checks 0; ZIP deleted. Full tables in `data/data_freshness_2026-10.md` § "v2 Phase 2 load".
- Follow-ups found: 4 open `identity_review(siop)` rows — codes 2611 and 4491 (`no_name_match`), 3672 and 3843 (`multiple_window_matches`, "PEDRO (PINHEIRO) CHAVES" homonyms); 139 of 583 EX-PARLAMENTAR successor rows (2025–2026) have no `indicated_by_person_id`; Banco do Brasil (`00000000000191`, payment intermediary, 32,981 rows / R$ 74.74 bn) must be excluded from the graph in Phase 3; supplier orphans left by profile switches and partition replaces are pruned in Phase 3; the API, frontend, legacy `amendments` table and Neo4j still lack amendments 2025–2026 and non-Especiais types until the Phase 3 switch-over. **2026-10-27 re-check:** the Câmara restored the full CEAP files (2022–2024 identical to the first load; `data/data_freshness_2026-10.md`), so the Câmara `quota_expense` partitions must be reloaded (`make ceap-v2`) once Docker runs again — blocked on 2026-10-27 because the Windows hypervisor is not running (Docker Desktop cannot start). Final-review items for P3: subset-year runs recompute author house/display name and dominant type from partial data (load all years until fixed); the amendment→mandate link is computed by the loader but not stored (store `amendment.mandate_id` or reuse `mandate_for_amendment` in the API); index `amendment_payment.indicated_by_person_id`; orphan authors as well as suppliers need pruning; rebuild `company_totals` on v2 before dropping legacy tables; 45 company `canonical_name`s still carry a 12–14 digit number (CNPJ glued to the name); graph per `profiles.graph` with the 190k budget check.

### Overhaul Phase 1 — Company & Search Slice (complete)

Five-task plan (local working notes) turning the exploration
overhaul's data foundation (Phase 0 above) into a company profile page,
universal search, and bounded graph expansion — the walking skeleton for
letting a user (or an agent) go from a deputy or a company name to the
other side of a payment. Branch `feat/phase1-walking-skeleton`.

- [x] Task 1 — `GET /api/v1/search` universal typed search over deputies
      and companies, PostgreSQL `pg_trgm` + `immutable_unaccent` trigram
      indexes (no Elasticsearch — supersedes the "Elasticsearch full-text
      search" item formerly listed under Blocked / Not Started; see
      ADR-014). Accent-insensitive, CNPJ-aware, EXPLAIN-verified index
      usage. Backend 39/39.
- [x] Task 2 — `GET /api/v1/companies/{cnpj}` and `/companies/{cnpj}/payers`.
      Verified live against real data: PANTANAL-VEICULOS LTDA,
      07319323000191, 178 payers, R$ 13.989.017,22, CEAP-only, 2022-2026
      year series. Backend 46/46.
- [x] Task 3 — `GET /api/v1/graph/expand/{entity_id}`, bounded per-neighbour
      graph expansion (aggregated edge per neighbour, not per relationship)
      in Cytoscape.js-compatible form, replacing unbounded depth traversal.
      Verified to agree with Task 2's payers totals via two independent
      query paths. Backend 58/58.
- [x] Task 4 — frontend wiring: `SearchBox` (combobox + listbox/option,
      placeholder `Buscar deputado, empresa ou CNPJ`, keyboard nav,
      `aria-activedescendant`) and `CompanyDetail` page at
      `/companies/:cnpj` (`<h1>` name, `Pago por {N} deputados` badge,
      year-by-year chart + accessible table, paginated payers table with
      `<a href="/deputies/{camara_id}">` links). Verified in a real browser.
- [x] Task 5 — agent surface and acceptance tests:
      - `frontend/public/llms.txt` — served at the site root (verified with
        `curl`, not swallowed by the SPA fallback since it lives in Vite's
        `public/` dir); documents the two entity types (`deputy_{camara_id}`,
        `beneficiary_{cnpj}`), the real API routes, and that all data is
        public (Portal da Transparência/SIOP, Câmara open data).
      - `frontend/tests/missions.spec.ts` + `frontend/playwright.config.ts` —
        Playwright acceptance tests for three of the five UX-audit missions
        that previously failed end to end against this app:
        - **M5** ("I know a company's name — show me everything about it"):
          search "pantanal" → company profile renders.
        - **M2** ("which deputies paid this company?"): the payers table on
          `/companies/07319323000191` lists more than one deputy.
        - **M4** (two deputies sharing a supplier are reachable from one
          company page): more than one distinct deputy link on that page.
        - `@playwright/test` added as a new frontend dev dependency;
          chromium installed via `npx playwright install chromium`.
        - 3/3 passing (also run with `--repeat-each=3`, 9/9, to rule out
          flakiness). Backend suite unaffected: 58/58.
      - **M1 (which deputy spent the most overall, combining amendments and
        CEAP) and M3 (is this deputy's spending high or low compared to
        peers) remain unanswered.** Nothing in this slice builds a combined
        ranking or peer baselines — that is a later slice's work, not
        something this status update should imply is done.
- [x] Whole-branch code review fix wave (2026-08-25,
      local working notes) — 9 findings
      (C1-C9), all fixed:
      - **C1 (critical):** `company_totals`' `names` CTE picked `min(name)`
        alphabetically across `beneficiaries` and `ceap_expenses.supplier_
        name`, mislabelling 45 amendment-dominant companies (R$301,075,937)
        with their CEAP-side name purely by alphabetical accident — e.g.
        CNPJ 81648859000103 (MUNICIPIO DE BITURUNA, R$41.3M in amendments vs
        R$150 in CEAP) displayed as "GREZELLE HOTEL". Migration **007**
        recreates the view choosing the name from the money-dominant side
        (`amendment_brl >= ceap_brl` → prefer `beneficiaries`, else prefer
        CEAP, falling back to whichever exists) and recreates all 5 indexes
        the view carries (unique `cnpj`, `total_brl`, `payer_count`, both
        trigram indexes). Verified live: the CNPJ above now reads MUNICIPIO
        DE BITURUNA; all 45 previously mislabelled companies now show their
        amendment-side name.
      - **C2 (critical):** `/graph/expand` 404s for 30,206 of `company_
        totals`' 55,898 companies (only 2+-unified-payer companies got a
        `:Beneficiary` node — Phase 0 Task 3/ADR-013), but llms.txt claimed
        both `entity_id`s "are the node ids the graph endpoints expect" for
        all companies. Added `in_graph` (bool) to `GET /api/v1/companies/
        {cnpj}`, backed by a new Neo4j dependency on that router; corrected
        llms.txt to state the 2+-payer rule and point callers at `in_graph`
        before calling `/graph/expand`. Two new tests with real verified
        CNPJs (`in_graph: true`/`false`).
      - **C3 (important):** `/graph/expand`'s `max_payers` filter used
        `coalesce(other.payer_count, 0)`, but `payer_count` was written only
        by `ceap_graph_loader` onto the 20,403 CEAP-shared nodes it loads —
        5,290 amendment-only `:Beneficiary` nodes had no `payer_count` at
        all, so `coalesce` defaulted them to 0 and they passed every filter
        (verified live: `max_payers=1` still returned a 48-payer amendment
        hub). New `ceap_graph_loader.sync_payer_counts()` is now the sole
        writer, sourced from `company_totals`' unified count, run after
        every `REFRESH MATERIALIZED VIEW company_totals`; all 25,693
        `:Beneficiary` nodes now carry the correct unified `payer_count` (0
        missing, was 5,290). **ADR-015** supersedes ADR-013's F4 note, which
        had documented the CEAP-only figure as intentional. Ingestion suite
        62/62 (was 61 — two tests replaced one). Graph total unchanged at
        165,630 (property writes only, no new nodes/relationships).
      - **C4 (important):** `GET /search` computed a deputy's `total_brl`
        from amendments only while a company's came from `company_totals.
        total_brl` (amendments + CEAP) — the same unlabelled money column
        meant two different things depending on row type. `DEPUTY_SQL` now
        sums CEAP too; llms.txt documents `total_brl` as unified for both
        types.
      - **C5 (important):** the UI's actual graph page (`GraphExplorer.tsx`)
        calls the legacy `GET /graph/{entity_id}`, whose `_rel_to_cytoscape`
        built edge ids as `{type}_{source}_{target}` with no per-
        relationship disambiguator — a deputy with several separate
        relationships to the same neighbour collided on id and Cytoscape.js
        silently dropped all but one (verified live: `GET /graph/
        deputy_69871?depth=2` returned 119 edges, 99 unique ids). Edge id
        now includes Neo4j's own `element_id`. New regression test asserts
        uniqueness on the exact case that collided.
      - **C6 (important):** `SearchBox.tsx` destructured only `data`/
        `isFetching`, so a 500 or network failure rendered "Nenhum
        resultado para …" — an outage presented as a factual empty-result
        claim. Added a Portuguese error branch, matching `CompanyDetail.tsx`.
      - **C7 (important):** `frontend/src/api/types.ts` had no type for
        `/graph/expand` (`edge_count`, `truncated`, `total_neighbours`,
        `center` were undeclared). Added `ExpandEdge`/`ExpandResponse` and
        `api.graph.expand()`.
      - **C8 (minor):** `DeputyDetail.tsx` never reset pagination/year filter
        when `camaraId` changed (component stays mounted across
        `/deputies/:camaraId` navigations). Same fix as `CompanyDetail.tsx`.
      - **C9 (minor):** CNPJ `00000000000000` passes `validate_cnpj`'s
        checksum (a false positive of the algorithm, not a data bug) and
        merged two unrelated private individuals' CEAP expenses into one
        fake "shared supplier" (`payer_count: 2, is_shared: true`). Excluded
        from migration 007's view. Checked all ten repeated-digit 14-digit
        strings against the checksum on real data — only all-zeros both
        passes and appears in the source tables.
      - Migration now at **007** (was 006). Backend suite: **63/63** (was
        58 — 5 new tests: 2 for C2, 1 for C3, 1 for C4, 1 for C5). Playwright:
        **3/3** unchanged. Graph total unchanged: **165,630**.
- [x] Post-review follow-ups (2026-08-25, commits `39a690e`, `492f709`):
      - **P1:** `GET /api/v1/companies/{cnpj}` no longer 500s when Neo4j is
        down — the `in_graph` lookup degrades to `null` ("could not check",
        distinct from `true`/`false`) while the PostgreSQL-derived profile
        still returns 200. New test; backend suite **64/64**.
      - **P2:** disclosed the `ceap_graph_loader` operator sequencing gap
        (see Blocked / Not Started) and closed it for `make ingest`, which
        now chains `ceap_graph_loader.py` after `amendments_loader.py`; added
        a standalone `make ceap-graph` target.

### Graph Explorer repair (done — committed `1012374`, merged to `master` via PR #7)

Branch `fix/graph-explorer-repair` (report:
local working notes). Repairs the UI's
graph page (`GraphExplorer.tsx`, `GraphCanvas.tsx`, `NodeInfoCard.tsx`),
which still targeted the pre-overhaul graph model. Frontend-only; verified
live in a browser.

- [x] D1 — removed the dead `Party`/`State`/`Municipality` node types from
      the legend, canvas colours and info card (those nodes were pruned from
      the graph in Overhaul Phase 0); legend now shows only Deputado /
      Beneficiário.
- [x] D2 — header shows the entity's real name (via `/deputies/{id}` or
      `/companies/{cnpj}`) instead of the raw id, with no role claim;
      falls back to the id while loading or on failure.
- [x] D3 — hairball readability: value-based labelling (centre + top 8
      neighbours by connected R$) replaces meaningless hop-distance labels;
      other labels appear on hover, zoom > 1.3x, or sparse graphs (≤ 15
      nodes). All nodes remain clickable.
- [x] D4 — migrated from the legacy depth-based `GET /graph/{entity_id}` to
      `GET /graph/expand/{entity_id}`: controls are now `limit` (1–50),
      `edge_type` (all/amendment/ceap) and `max_payers` (0 = no limit), all
      carried in URL search params; a truncation banner ("Mostrando N de M
      vizinhos") appears only when the API reports `truncated`.
- [x] D5 — deputy node colour now matches the legend (orange).
- [x] Regression found and fixed during verification: `NodeInfoCard` read
      the legacy `amount_brl` edge field, so totals rendered R$ 0 against
      `/graph/expand`'s aggregated edges; now reads `value_brl ?? amount_brl`
      and sums `edge_count` for amendment counts.
- Tests (re-run 2026-10-05 before commit): backend **64/64**, Playwright
  **3/3**, `npx tsc --noEmit` clean, `vite build` ok.
- Open follow-ups raised by the report (owner's call, not done):
  - The info card's "Por ano" bars collapse to a single "?" bucket for
    beneficiaries, because `/graph/expand` edges carry no `year`; would need
    a secondary per-year fetch (e.g. `CompanyProfile.by_year`).
  - _Resolved in Stage 1a′ Task 1:_ `frontend/tsconfig.json` now sets
    `noEmit: true` (build is `tsc --noEmit && vite build`) and
    `frontend/tsconfig.tsbuildinfo` is untracked and gitignored.

---

### Documentation drift guardrails (done 2026-10-05, branch `chore/docs-guardrails`)

Owner priority: docs are the project's memory; drift is a severe defect.

- [x] `docs/process/documentation.md` — rules (docs part of done, verify
      against code, one fact one home, label unbuilt as planned) and a
      machine-readable code→docs map.
- [x] Agent layer: `.claude/hooks/doc_drift_reminder.py` now covers backend,
      ingestion, frontend and infra files and names the exact docs to check.
- [x] Hard layer: `.githooks/commit-msg` → `scripts/check_doc_drift.py`
      rejects commits staging mapped source without a mapped doc, unless
      `Docs-Impact: none — <reason>`; 9 tests in `scripts/tests/`. Enable per
      clone with `make hooks`.
- [x] PR checklist `.github/pull_request_template.md`; root `CLAUDE.md` and
      `AGENT_START_HERE.md` lead with the rule.
- [x] Legacy parallel source `memory/` archived (not in the public copy)
      with a not-maintained banner.

### Stage 1a — Stabilize (done, PR #10)

- [x] Task A: Fixed `make ingest` and `make ceap-graph` to run loaders in module mode (`python -m pipelines.<module>`).
- [x] Task B: Fixed `last_sync_at` bug (stats last_sync_at filtered status 'completed' but loaders write 'success').
- [x] Task C: Installed pytest in backend image for testing.
- [x] Task D: Removed Redis from the stack (ADR-017).
- [x] Task E: Removed legacy `GET /graph/{id}` endpoint and dead Party/State/Municipality code.
- [x] Task F: Dropped unused `municipalities` table (migration 008).
- [x] Task G: Refreshed CEAP 2025–2026 via annual ZIPs (API fetcher broken upstream), maintaining graph safely below AuraDB limits (172,623 < 200,000) and reaching R$ 1,115,017,884.21 total CEAP BRL.
- [x] Task H: Made real-data backend tests robust to data refreshes by deriving expected values from independent queries instead of hardcoding live totals.

---

### Stage 1a′ — Design foundation (complete)

- [x] ~15 ds components created; all 6 pages migrated to the "Arquivo" design system (tokens, fonts, layout).
- [x] Legacy shell and files removed.
- [x] Gate tests (188 tests) passing (Axe a11y, layout bounds, contrast, indicator usage).
- [x] Visual baselines generated via Playwright inside Docker for light/dark schemes.
- [x] Agent UX review rubric created (`ux_review_rubric.md`).

**Known gaps:**
- labels not re-placed on pan
- Deputies list dropped the per-row Grafo badge and CEAP column (API lacks it)
- DeputyDetail dropped Cód. Emenda/Tipo columns
- DeputyDetail chart uses first 200 amendments
- ds Button not created, `components/ui/button.tsx` unused

---

### Linux / cross-platform local dev portability (done 2026-10-28)

- [x] Local development setup is now portable to Linux (and any machine) without editing tracked files (`infrastructure/local_dev.md`, `data/data_sources.md`, `data/etl_pipeline.md`, `.claude/skills/{stack-up,test-all}/SKILL.md`).
- [x] New `.env` settings (`.env.example`, `docker-compose.yml`, `Makefile`): `DATA_DIR` (default `./data`, tracked via `data/.gitkeep`), `BACKUP_DIR` (default `./backups`, gitignored), and published host ports `PG_PORT` (`5432`), `NEO4J_HTTP_PORT` (`7474`), `NEO4J_BOLT_PORT` (`7687`), `BACKEND_PORT` (`8000`).
- [x] `Makefile`: `neo4j-shell` uses `$(NEO4J_PASSWORD)`, `health` no longer requires a host `python`, `identity` accepts optional `LEGISLATURES`, and non-interactive `exec` targets (`migrate`, `test`) pass `-T`.
- [x] **Follow-up:** `frontend/vite.config.ts` loads the repo-root `BACKEND_PORT`
  (with process-environment override and `8000` default) for its `/api` and
  `/health` proxy targets.

---

### Deputy amendment year filter & chart (done 2026-10-28)

- [x] Replaced hardcoded `AMENDMENT_YEARS = [2019..2024]` in `frontend/src/constants/years.ts` with dynamic helpers (`deriveAmendmentYears`, `buildAmendmentChartData`, `getLatestAmendmentYear`).
- [x] In `DeputyDetail.tsx`, derived distinct amendment years from the deputy's loaded amendment rows (sorted ascending) so the amendment year filter dropdown, per-year bar chart, and "Ano mais recente" stat tile follow loaded data (including 2025). Default selection remains "Todos os anos".
- [x] Added unit tests in `frontend/tests/unit/years.spec.ts` proving 2025 data yields 2025 in the dropdown and as the latest year.

### Agent skills & architecture guardrails (done 2026-10-29)

- [x] New `architecture/domain_model.md` (ubiquitous language, 8 bounded contexts, context map; strategic DDD only) and project skill `cotagraph-architecture` (design pre-flight), pointed to from root `CLAUDE.md`.
- [x] Added `vercel-react-best-practices`; bumped `fastapi` and `neo4j-driver-python-skill` to pinned upstream SHAs; kept the other vendored skills; every vendored folder has a `PROVENANCE.md`; 11 candidate skills rejected (see `process/claude_code_setup.md`).
- [x] `.agents/skills/` mirror of `.claude/skills/` (guarded by `scripts/tests/test_skill_mirror.py`) and a root `AGENTS.md` pointer for Codex/Antigravity.

---

### Neo4j Python driver version pin (done 2026-11-07)

- [x] Pinned `neo4j>=6.4.1` in `backend/pyproject.toml`, `ingestion/pyproject.toml`, and both Dockerfiles to avoid the 6.4.0 pool acquisition hang documented in `neo4j-driver-python-skill`.

---

### Legacy amendments downloadable via CGU ZIP mode (done 2026-10-28)

- [x] `amendments_loader.py` can now download (or reuse cached) CGU `EmendasParlamentares.zip` (`--cgu-zip`, `--years`, `--keep-zip`), making legacy tables loadable on fresh machines without the locally prepared CSV (Report item R11, option a). Legacy CSV mode remains supported when the file is present.
- [x] CGU-ZIP mode maps `EmendasParlamentares_PorFavorecido.csv` to the legacy schema, filtering to individual amendments (`transferencia_especial` / `INDIVIDUAL`).
- [x] Resolution to Câmara authors uses `person` and `mandate` tables from `make identity`; senators are excluded and logged (counted in load summary). If identity tables are empty, loader fails fast with `IdentityDataRequiredError` directing the operator to run `make identity` first.
- [x] Deputy party and state (`deputies.party`, `deputies.state`) are derived from mandate data rather than taking deputy state from `UF Favorecido`.
- [x] Idempotent reload: existing amendments for the selected years are deleted from PostgreSQL and Neo4j before insertion, and orphan deputies are cleaned up. Reconciliation checks (PG = Neo4j = CSV/ZIP) pass.
- [x] `Makefile` `make ingest` updated to depend on `identity`.
- [x] Test suite added in `ingestion/tests/test_amendments_loader_cgu.py` (8 unit and integration tests passing).

## In Progress

Roadmap step 1a″ (Data foundation v2) and Stage 1c journalism layer items: merged to `master` (PRs #11, #12, #23–#55; see Done and items below).

- [x] Plan approved by the maintainer 2026-11-07: every recommendation, calls CC-1–CC-6 recorded in ADR-022 (Parlamentares list with deputy-URL compatibility; graph suppliers = named companies + public entities + named airlines without CNPJ, never Banco do Brasil / unidentified / individual aggregates; one líquido "Cota parlamentar" with house breakdown; legacy writes stop at the switch, legacy tables + backup kept through one verified v2 refresh, dropped separately; "Autor pendente de identificação" page for unresolved authors; Stage 2 graph profile decided after preflight, `free_tier` expected if ≤ 190,000). Staged PRs P3-1 … P3-7 (ADR-022 Consequences).
- [x] **P3-1 — v2 read model** (merged in PR #23; no public API change): migration 012 (`mandate_for_amendment()` + view `amendment_mandate` = ADR-021 §2 once in SQL; MVs `supplier_totals` and `person_current_mandate` with their indexes; `supplier_display_name()` glued-digit gate; `supplier_graph_eligible()` = CC-2; partial index `idx_amendment_payment_indicated_by`); `ingestion/pipelines/v2_read_model.py` (prune fact-orphaned suppliers/authors, refresh, reconcile, gate; called by every v2 loader; `make read-model-v2`); `backend/app/queries/meta.py` (data profile: profile, loaded types, amendment/quota periods, source state). The unused Python `siop_authors.mandate_for_amendment` was removed (the SQL function is the one home). Verified 2026-11-07 on a fresh stack with 2025 loaded through the v2 loaders (`make identity LEGISLATURES="56 57"`, `ceap-v2`/`ceaps` 2025, `amendments-v2` 2025): `supplier_totals` 46,324 suppliers / R$ 43,785,485,928.81 = facts; 0 orphans; 3 glued-digit names cleaned; refresh ≈ 2.5 s; every new index used in EXPLAIN ANALYZE; migration 012 down/up round trip ok. Tests: backend 104 passed, ingestion 257 passed.
- [x] **P3-2 — v2 graph projection** (merged in PR #24; no public API change — legacy `:Deputy` / `:Beneficiary {cnpj_cpf}` graph stays untouched until P3-6): `ingestion/pipelines/v2_graph_loader.py` (6-step rebuild per ADR-020 / ADR-022: session advisory lock `v2_graph`, `REPEATABLE READ` preflight projection of `:Person`, `:CollectiveAuthor` including `person_unresolved`, and CC-2 eligible `:Beneficiary:Supplier` nodes plus pair-aggregated `[:SENT_AMENDMENT]` and `[:PAID_VIA_QUOTA]` edges, stale read-model refusal via `ReadModelStaleError` before projection, 190,000 combined budget refusal before Neo4j mutation via `GraphBudgetExceededError`, transactional v2 namespace rebuild with constraints `v2_person_id`/`v2_collective_author_id`/`v2_supplier_id`/`v2_supplier_natural_key`/`v2_supplier_cnpj`, in-tx centavos/by-type/by-house/CC-2 exclusion reconciliation, `dataset_partition` logging as `v2_graph` exposed on `DataProfile.graph_profile` in `backend/app/queries/meta.py`; `--report` across `full` / `pix` / `free_tier`; `make graph-v2`, chained at the end of `make data-v2`). Folded in P3-1 review findings F1–F5 (sentinel teardown refreshes `supplier_totals`/`person_current_mandate` and asserts 0 sentinel rows remain; v2 loaders skip `prune_orphan_amendments` and `refresh_after_load` when a partition load fails; `id DESC` tie-breaker in `queries/meta.py`; 7-tuple reconciliation in `v2_read_model.py`; `btrim(..., ' -:/')` in `supplier_display_name`). Verified 2026-11-07 on a fresh isolated stack (`cotagraph-p32`) with 2025 v2 data loaded (`legislatures 56 57`, `ceap-v2`/`ceaps`/`amendments-v2` 2025): measured 2025 projection report (CC-6 evidence in `architecture/graph_schema.md` and `data/etl_pipeline.md`) = `full` **158,264** combined (47,046 nodes: 881 `:Person`, 223 `:CollectiveAuthor`, 45,942 `:Beneficiary:Supplier`; 111,218 rels: 63,935 `[:SENT_AMENDMENT]`, 47,283 `[:PAID_VIA_QUOTA]`; R$ 43,578,485,192.67), `pix` **84,287** combined (28,643 nodes + 55,644 rels; R$ 7,161,941,994.04; fits 190,000 budget; vs `full`, excludes 18,403 nodes — 229 `:Person`, 222 `:CollectiveAuthor`, 17,952 `:Beneficiary:Supplier` — and 55,574 `[:SENT_AMENDMENT]` pairs / R$ 36,416,543,198.63 across `finalidade_definida` 39,647 pairs / R$ 17.21B, `bancada` 8,097 pairs / R$ 9.70B, `comissao` 7,307 pairs / R$ 8.63B, `relator` 632 pairs / R$ 0.89B, 0 quota pairs), `free_tier` **96,284** combined (32,297 nodes + 63,987 rels; R$ 32,670,231,232.13; fits 190,000 budget; vs `full`, excludes 14,749 nodes — 180 `:Person`, 164 `:CollectiveAuthor` [0 bancada, 11 comissao, 1 relator, 152 person_unresolved], 14,405 `:Beneficiary:Supplier` [9,486 company, 4,919 public_entity, 0 airline_no_cnpj] — and 47,231 `[:SENT_AMENDMENT]` pairs / R$ 10,908,253,960.54 across `finalidade_definida` 35,096 pairs / R$ 7.32B, `bancada` 6,476 pairs / R$ 1.28B, `comissao` 5,171 pairs / R$ 2.14B, `relator` 463 pairs / R$ 0.17B, 0 Pix pairs and 0 quota pairs). Rebuilt and reconciled all three profiles (`~5.4 s` `free_tier`, `~8.5 s` `full`). Tests: backend 104 passed, ingestion 277 passed.
- [x] **P3-3 — v2 backend** (merged in PR #27; default read source stays `legacy`, so no public change): server-side `DATA_READ_SOURCE` (`legacy` default | `v2`; `app/config.py`, dependency `get_read_source`, `.env.example`, compose) switches **every** endpoint together (ADR-022 §1); routers are HTTP-only (a test fails on SQL/Cypher in `app/routers/`), the legacy reads moved unchanged to `app/queries/legacy.py`; v2 query modules `people.py` (Parlamentares list, person detail, Câmara compatibility resolver, shared person-total and Câmara-id SQL), `authors.py` (CC-5 author page, `pending_identification`), `amendments.py` (per amendment × beneficiary × payment year, signed, type/year filters, server-side by-year/by-type), `quota.py` (one líquido Cota parlamentar with house breakdown, CC-3), `suppliers.py` (profile from `supplier_totals`; payers with the exact `payer_count` key), `search.py` (people / non-person authors / suppliers), `graph.py` (v2 namespace expand and top spenders, `scope` people/all), `stats.py`, plus `entity_ids.py` (one parser: `deputy_`, `beneficiary_`, `person_`, `author_`, `supplier_`) and `errors.py` (404/400 mapped once in `main.py`). New v2-only routes `/people`, `/people/{id}` (+ `/amendments`, `/quota`), `/authors/{id}` (+ `/amendments`), `/suppliers/{id}` (+ `/payers`), `/meta/data-profile` (404 under legacy); legacy `/deputies/{camara_id}` URLs and `deputy_{camara_id}` graph ids resolve to the v2 person through `person_identity` (else a SIOP author code linked to a person); senators get role/party/UF from their mandate. Contracts and the intended differences: `architecture/api_contracts.md`. Verified 2026-11-07 on an isolated stack (`cotagraph-p33`, host ports 55432/57474/57687/58000) with 2025 loaded in both models (v2: `identity` 56–57, `ceap-v2`/`ceaps`/`amendments-v2` 2025, `graph-v2` full = 158,264; legacy: `amendments_loader --cgu-zip --years 2025`, `ceap_zip_loader`, `ceap_graph_loader`): side-by-side report `data/v2_read_source_parity_2025.md` shows only expected differences — legacy-comparable v2 amendments = legacy exactly (7,400 rows / R$ 5,329,158,577.38; per person 573/573), all 993 legacy deputy ids resolve (420 people had two legacy ids), CEAP gap = refunds + Senado + the 12,559 extra document lines legacy dropped, `/payers.total = payer_count` for the 50 largest companies; slowest call `GET /search?q=a` ≈ 0.3 s. Tests: backend 169 passed, ingestion 277 passed; frontend `tsc` clean and gates 201 passed / 6 failed — the one `deputy.spec.ts` "amendment year … 2025" gate in all six projects, a data precondition of the legacy read: on a fresh 2025 CGU-ZIP legacy load Bacelar's amendments sit on SIOP-space ids 3051/1270, not on Câmara id 69871 (no legacy identity merge ran), so legacy `/deputies/69871/amendments` is empty; under `v2` the same URL resolves to the person with R$ 31.8 M.
- [x] **P3-4 — v2 frontend** (merged in PR #28; the default read source stays `legacy`, the frontend works against **both** values): the app discovers the source from `GET /meta/data-profile` (200 = v2 with the data profile, 404 = legacy; `hooks/useDataSource.ts`) and one source-neutral set of types (legacy keys + optional v2 fields, `api/types.ts`) — the legacy-named routes answer under both sources, so only the list, person and amendment-summary pickers branch by source. New/changed UX: **Parlamentares** list (`/people`; `/deputies` is the same page, with house/party/UF filters under v2) and person pages `/people/:id` with role, party and UF from the mandate (Deputado(a) federal vs Senador(a)), a "Mandatos" table and a cross-house badge — `/deputies/:camaraId` redirects to the person under v2 and keeps working under legacy (CC-1); **author pages** `/authors/:id` for bancada, comissão and relator, and the non-person "Autor pendente de identificação" page with a "Não é uma pessoa" note (CC-5; a person author redirects to its person); supplier pages `/suppliers/:id` for named airlines without CNPJ; one líquido **Cota parlamentar** total with the house breakdown (CC-3); amendment **type** filter and column for all loaded types and per-year/per-type charts from the server-side summary; every year/type control derives from data (amendments from the maintainer's own rows, quota years and period/partial-data copy from the data profile — no hard-coded amendment year anywhere, `DataProfileNote`); search groups Parlamentares / Autores de emendas / Empresas; graph: person/collective-author/supplier nodes and legend, `quota` edge type (`ceap` URLs still read), header and back link resolved from each entity's own API, CC-2 suppliers-rule caption and the active graph profile note. Backend (P3-3 review m1/n2): path ids bounded `1…2³¹−1`, `year` `0…9999` with `0` = all years normalised in the shared routes, entity-id keys capped at int32 (`app/routers/params.py`, `queries/entity_ids.py`) — out-of-range input is now 422/400/404, never 500. Verified 2026-11-08 on an isolated stack (`cotagraph-p34`, host ports 61432/61474/61687/61800/61801, 2025 loaded in both models as in P3-3 plus `merge_deputy_identities` on the legacy tables so the legacy amendment gate has its data precondition): backend 232 passed; frontend `tsc` clean, `vite build` ok, unit 29 passed; the full gate suite (`unit` + `missions` + 6 `gates-*` projects) is 332 passed / 0 failed against `DATA_READ_SOURCE=v2` and 236 passed / 96 skipped (the v2-only flows) / 0 failed against `legacy`. Not run: the Docker visual baselines (`make visual-compare`, not part of `test:gates`; they depend on the maintainer's data and the pinned image, and the dashboard/list/person/company screens changed copy, so regenerate them with `make visual-baselines` on the maintainer's dataset).
- [x] **P3-5 — rehearsal** (the default read source stays `legacy`): full report `data/p3_5_rehearsal_2026-11.md`. Fresh isolated stack (`cotagraph-p35`) loaded with every year the loaders fetch in both models from one CGU snapshot (identity 52–57: 2,365 persons; quota 2022–2026: 1,104,023 rows; amendments 2020–2026: 654,601 payments; legacy + `merge_deputy_identities`). **P1/P2 reconciliation exact** (17 partitions: source = persisted = independent SQL recount). **Graph budget (CC-6 evidence):** `full` 464,822, `pix` **246,848**, `free_tier` **275,374** — neither budgeted profile fits 190,000 on the full range (154,547 quota pairs in every profile); `free_tier` fits only for a 2024–2026 window (188,355); an independent SQL recount equals the loader report; the budget refusal works (exit 2, nothing written). **Single-transaction rebuild memory:** full-range `full` fails at ≤ 1.7 GiB transaction memory and builds at 2.6 GiB (3 GiB heap, ≈ 4 GiB container); 2025 `full` (158k) needs 0.9–1.1 GiB; 2025 `free_tier` (96k) fits a 1 GiB heap's 716 MiB pool; a batched/staged rebuild would need a superseding ADR (maintainer decision, not done). **Side-by-side:** only expected differences; legacy-comparable v2 = legacy in every year 2020–2026 and for 899/899 people. **Flag test** legacy → v2 → legacy on the 2025 copy: backend 237/237 each phase, gates 242 + 96 skipped / 338/338 / 242 + 96 skipped; fixed two harness defects (backend `client` fixture now pins `legacy` — 45 legacy tests ran as v2 under a v2 process; gates `findAuthor` scans author ids concurrently). An open tab survives legacy → v2; after a v2 → legacy rollback, v2-only URLs (`/people/…`, `/authors/…`, `/suppliers/…`) are 404. **Backup/restore** scripted (`make backup` with a fingerprint + recorded graph projection version, `make restore` into a new DB, `make db-fingerprint`, `make restore-serve`; runbook `infrastructure/local_dev.md`): restored copies identical; on the restored 2025 copy the rebuilt graph equals the recorded version and backend 237 + gates 338 pass. Review follow-ups: **m2** fixed — materialised view `person_totals` (migration 013, refreshed and reconciled by `v2_read_model`) replaces the per-row laterals (`/search?q=ma` 280 → 16 ms); **m3** fixed — the top-spenders year view sums only the pairs the graph holds for that year (under `free_tier` 1,150 of 1,178 people diverged); **m5** — 1 SIOP code equals another person's Câmara id (3155), 0 of them a legacy deputy id, now asserted by parity script (non-zero exit) and test; **n-6** — visual baselines regenerated on the rehearsal data (legacy UI; 12/12 twice). Tests: backend 237 passed, ingestion 277 passed, frontend `tsc` clean, unit 29 passed.
- [x] **CC-6 graph window** (merged in PR #30; the default read source was still `legacy` then, P3-6 flips it): the maintainer's CC-6 decision after P3-5 is **option B — `free_tier` with a rolling latest-year graph window; the atomic single-transaction rebuild stays, no batched rebuild** (ADR-022 amendment 2026-11-08). `ingestion/profiles.yaml` gains an optional `graph.window.latest_years` (`free_tier`: `1`; `full` / `pix`: none, unchanged); `v2_graph_loader` resolves the N most recent calendar years present in the loaded amendment payments and quota expenses (`graph_window_years`; maintainer's anchor rule: the newest year counts only once it has 6 complete months, i.e. its data month >= 7 (July) — largest month of a loaded payment or quota expense, a year with no month information has data month 0 — otherwise the previous year anchors, so Nov 2026 → 2026, Jan–Jun 2027 → 2026, from Jul 2027 → 2027; `select_window_years`), projects only those years' pairs (the R$ 1 M pair rule applies to the windowed total) with the persons, authors and suppliers they reach, and runs the 190,000 budget check on that windowed projection; the years are stored on the published run (`dataset_partition.stats.window_years`) and exposed as `graph_window_years` on `GET /meta/data-profile`; the graph explorer captions the year shown (`graphWindowNote`, "O grafo mostra apenas o ano de …"). Only the graph is windowed — search, totals and every PostgreSQL-backed page keep all years. Measured 2026-11-08 on an isolated stack with 2025 + 2026 loaded: committed `free_tier` window = 2026 → **85,345** combined (explicit 2025 window 96,284 = the P3-2 report; 2025–2026 142,946); the rebuild and a refresh pass on a 1 GiB Neo4j heap (`data/p3_5_rehearsal_2026-11.md` § 9). Tests: ingestion (profile parsing/validation; both sides of the month-7 anchor threshold; window years, windowed-pair-only nodes, pair rule on windowed totals, budget on the windowed projection, no-window profiles unchanged, `window_years` published), backend (`graph_window_years` query and `/meta/data-profile`), frontend unit (`graphWindowNote`) and the data-profile graph gate (caption). The `deputy.spec.ts` amendment-year gate now derives the latest year from the loaded rows instead of hard-coding 2025 (it failed on master too once 2026 was loaded).
- [x] **P3-6 — the visible switch** (merged in PR #31; maintainer go-ahead after P3-5, CC-1–CC-6 approved, CC-6 = option B, ADR-022 amendments 2026-11-08): `DATA_READ_SOURCE` now defaults to **`v2`** (`app/config.py`, compose, docs; `legacy` stays selectable as the rollback and `queries/legacy.py`, the legacy tables and the legacy graph are untouched); the code default data profile stays **`full`** (the local app is the full-graph workbench) and a deployment sets **`DATA_PROFILE=free_tier`** explicitly (runbook and docs; CC-6 option B; the rolling latest-year graph window is the separate graph-window PR #30, merged before this one); **CC-4 option B** — the legacy writers (`amendments_loader`, `ceap_zip_loader`, `ceap_api_fetcher`, `ceap_graph_loader`, `merge_deputy_identities`, `prune_graph_scaffolding`) exit 2 with a pointer to the v2 targets through `common.require_legacy_writes` before any connection, `make ingest` / `make ceap-graph` fail the same way, and `ALLOW_LEGACY_WRITES=1` is the one escape (rollback rehearsal on a throw-away stack); no table drop, no migration. The compose Neo4j now defaults to a 3 GiB heap, 768 MiB page cache and a 2,600 MiB transaction pool, overridable by `NEO4J_HEAP_INITIAL` / `NEO4J_HEAP_MAX` / `NEO4J_PAGECACHE` / `NEO4J_TX_MEMORY_MAX`, so a local `full` full-range graph builds in one transaction (measured 2.6 GiB need, ≈ 4 GiB container peak). New: `backend/scripts/switch_smoke.py` and the runbook `infrastructure/local_dev.md` "Switch-over runbook (P3-6)" (pre-switch `make backup`, deploy, smoke checks, rollback). Verified 2026-11-08 on an isolated stack (`cotagraph-p36`, Neo4j heap 1 GiB / pool 716 MiB, one browser suite at a time, `--workers=1`; the 2025 database of the P3-5 backup restored to an identical fingerprint, the frozen legacy tables and legacy graph rebuilt on it with the escape hatch, a `free_tier` graph built with `DATA_PROFILE=free_tier` = 96,283 and reconciled): under the **default (v2)** backend 238 passed, ingestion 285 passed, `tsc` clean, the whole gate suite incl. missions M2/M4/M5 **338 passed / 0 failed**; with **`DATA_READ_SOURCE=legacy`** (rollback) backend 238 passed, gates 242 passed / 96 skipped (the v2-only flows) / 0 failed, smoke green; `switch_smoke.py` all green under v2 on the 2025 data (newest year, all five amendment types, current URLs, senator role/UF/totals = independent recount: amendments R$ 59,013,141.80, Senado quota R$ 605,552.51) and on the full-range 2020–2026 database restored from the P3-5 dump (newest year 2026, all five types, senator totals = recount; PostgreSQL pages only, no full-range graph was built). The Docker visual baselines were regenerated under the v2 default on that 2025 rehearsal data (`make visual-baselines` recipe with `--workers=1`; 12/12 passing twice after) — regenerate them again on the maintainer's dataset when it is switched. The baselines show the unwindowed graph screen (`full` profile or no window): against a windowed `free_tier` graph the `graph` screen is 61 px taller by the window caption (after the rebase onto the graph-window PR #30 only those two screens differed, 10/12 passed), so regenerate on the same profile the baselines are compared on. Not run: the real pre-switch backup/graph rebuild of the local app (cotagraph-s2, out of scope); an old local `.env` still sets `DATA_READ_SOURCE=legacy` and overrides the new compose default — remove that line (`.env.example` itself now says `v2`).
- [x] **P3-7 — legacy retirement** (ADR-022 amendment 2026-11-09; CC-4 option B). **Code:** the legacy read path and the `DATA_READ_SOURCE` switch are gone (`queries/legacy.py`, `Settings.data_read_source`, `get_read_source`, `require_v2`; every route reads v2, `/health` no longer reports `read_source`, an old `.env` line is ignored); the legacy SQLAlchemy models (`app/models.py`; Alembic has no `target_metadata`); the legacy loaders and the CGU-ZIP bridge (`amendments_loader`, `ceap_zip_loader`, `ceap_api_fetcher`, `ceap_transform`, `ceap_graph_loader`, `merge_deputy_identities`, `prune_graph_scaffolding`, `common.require_legacy_writes` / `ALLOW_LEGACY_WRITES`), `make ingest` / `make ceap-graph`, the compose `/data` mount and `CSV_PATH`, and `scripts/read_source_parity.py`. Every public URL keeps working on v2 (`/deputies/{camara_id}…`, `/companies/{cnpj}…`, `deputy_` / `beneficiary_` graph ids). **Drop:** one separate, final migration **014** (`company_totals`, `amendments`, `ceap_expenses`, `deputies`, `beneficiaries`, `sync_logs`; downgrade = empty structure only) guarded by `app/legacy_retirement.py` — prints what it drops, refuses unless the relations are empty or a fresh (≤ 24 h) custom-format `make backup` dump whose fingerprint equals the database is given (`LEGACY_DROP_SKIP_BACKUP_CHECK=1` overrides) and refuses on a live-looking database (named `cotagraph` with real data) unless `LEGACY_DROP_ALLOW_LIVE=1` — plus one separate command `pipelines/retire_legacy_graph.py` (dry run by default; deletes `:Deputy`, non-`:Supplier` `:Beneficiary`, scaffolding labels, their relationships and the `deputy_camara_id` / `beneficiary_cnpj` constraints in batches, checks the v2 counts did not move; refuses while the legacy tables exist and on a live-looking database). Neither runs from app start or `make data-v2`; `make retire-legacy-plan` (read-only), `make retire-legacy` (014 with the newest dump mounted read-only, then the graph step) and `make retire-legacy-graph`. Runbook with the order for the live data (verified v2 refresh → fresh backup with its restore rehearsed → drop) and the restore-to-new-database rollback: `infrastructure/local_dev.md` "Legacy retirement runbook (P3-7)". **Verified 2026-11-09** on an isolated stack only (`cotagraph-p37`, database `cotagraph_p37`, host ports 62432/62474/62687/62800, vite 62300; explicit compose project/files/env, never the live app; Neo4j heap 1 GiB / page cache 512 MiB): the P3-5 2025 rehearsal dump restored (fingerprint identical), the legacy graph built on it (580 `:Deputy`, 10,299 legacy `:Beneficiary`, 7,400 + 27,538 relationships) next to the `free_tier` v2 graph (96,283), a v2 refresh (`read-model-v2`, `graph-v2` reconciled), the plan refusing without a backup, `make backup`, the plan accepting it, `make retire-legacy` (014 dropped the six relations; the graph step removed the legacy graph and both constraints in < 1 s, v2 projection unchanged at 32,296 + 63,987); then backend **188 passed**, ingestion **232 passed**, `tsc` clean, the gate suite (`unit` + `missions` + 6 `gates-*`, `--workers=1`) **338 passed / 1 failed** — the `v2-parlamentares` cross-house gate in `gates-desktop-dark`, axe run during the `/deputies/:id` → `/people/:id` redirect (a timing flake: 6/6 passed on rerun, frontend unchanged) — and `switch_smoke.py` all green on the dropped database. **Restore rehearsal:** the pre-drop dump restored into a new database (`cotagraph_p37_restore`, 5 s) with an identical fingerprint; `make restore-serve` rebuilt the graph from it equal to the recorded projection version (96,283 / R$ 32,672,009,578.33) and `switch_smoke.py` passed on it; the guard refused that copy with the same dump once `restore-serve` had added a row ("changed since the backup"). Grep: no code or test reads a legacy table or label (run once on 2026-11-09 and its result is recorded in the PR description); remaining mentions are history, ADRs, the retirement command/guard and the "retired" doc sections. Follow-up (not done): the frontend still carries the P3-4 legacy-source fallback branches (inactive now that `/meta/data-profile` always answers).
- [x] CC-4 precondition met 2026-11-09: the local app had its verified v2 refresh (`make data-v2` on 2020–2026, `full` graph 464,923, `switch_smoke.py` all green; the live database still at head 013 with its legacy tables).
- [x] **Journalism layer, phase A — PR A2: `amendment_convenio`** (ADR-023; maintainer calls CC-1 option A and CC-3 option B of the journalism exploration). Migration **015** adds `amendment_convenio` (one row per line of the CGU `EmendasParlamentares_Convenios.csv` whose emenda code has an `amendment` row; `value_brl` is the agreement value, never a payment; `convenente_supplier_id` is a derived link). `cgu_amendments_reader` streams the file (`iter_convenio_rows`, exact 12-column header, `dd/mm/yyyy`); `cgu_amendments_loader` gains step 5 (`load_convenios`: one `replace_partition`, source `cgu_convenios`, key `EmendasParlamentares.zip`, run only when every payment year was ok and after the orphan prune, which now also deletes the pruned amendments' convênio rows; a failure is an `error` partition that keeps the previous rows and makes the run not ok); `supplier_dim.match_convenente` links the convenente by name only among the same amendment's company / public-entity beneficiaries (the file has no CNPJ). Measured 2026-11-10 by loading the CGU snapshot of that day into an empty throwaway database (full profile, 2020–2026): **65,012 rows reconciled** (85,416 in the file; 9,190 without an emenda code and 11,214 without an `amendment` row skipped and counted), 19,080 amendments, 57,649 convenentes linked (88.7 %), about 37 MB; the Piauí example rows (`202460110004` ↔ `965689` and `952631`) are present (`data/data_quality.md` A22). The amendment endpoint with the links (A3) and the amendment page (A4) read it (their entries below); the other phase-A PRs (A1, A6, A7) and phases B and C are *planned*; the maintainer's live app is untouched and has not loaded the convênios (`make amendments-v2` after migration 015 does).
- [x] **Journalism layer, phase A — PR A3: amendment endpoint with convênios and official-portal links** (ADR-023 §5, CC-1 read side and CC-3 option B). **Built:** `GET /api/v1/amendments/{code}` (`AmendmentDetail`: attributes, author, payment totals with a by-year split, beneficiaries, convênios, links; `code` is the 12-digit SIOP code or a synthetic `SI-<hex8>`, other shapes 422, unknown 404); `convenio_count` on every row of `/people/{id}/amendments`, `/authors/{id}/amendments` and the Câmara compatibility route (the amendment's convênio count, from `idx_amendment_convenio_amendment`); `app/queries/external_links.py`, the one home of the Portal da Transparência / TransfereGov URL builders (convênio, emenda, pessoa jurídica; `None` for a key that is not a well-formed identifier, e.g. the 298 non-numeric convênio numbers and synthetic codes; `ALLOWED_HOSTS`). A convênio's `value_brl` is the agreement value and stays out of every total. No schema change, no migration. **Tests:** `test_external_links.py` (pure), `test_v2_amendments.py` (real PostgreSQL on the sentinel world, now with three sentinel convênios; sentinel amendment codes are 12-digit `2099998NNNNN`, the real format, because the endpoint validates the code). **Not verified:** the emenda and pessoa-jurídica URL patterns (the Portal's human check blocked automation; PR A4's manual check is in its entry below); the acceptance figure "< 100 ms on the full load" was not measured (nothing was loaded into the maintainer's app). **Not built here:** the amendment page and clickable code cells (A4, below); the other phase-A PRs (A1, A6, A7) and phases B and C.
- [x] **Official photos of deputies and senators** (ADR-025; maintainer request "the deputies' official photos … where it sits properly, design wise, UX"). Migration **017** adds `person_identity.photo_url` (a URL per house identity; no image is stored); `camara_identity_loader` reads `ultimoStatus.urlFoto` (list row as fallback), `senado_identity_loader` reads `UrlFotoParlamentar` (upgraded from `http://`), both through `normalize_photo_url` (https and `.leg.br` only) and rewriting it on every run, existing identities included. Every person-shaped API answer now returns `photo_url` (people list/detail and `/deputies` aliases, search persons, company payers, top spenders, graph-expand person nodes), chosen by one rule in `queries/people.py` (the current mandate's house wins). Frontend: one `Avatar` component (`ds/Avatar.tsx`: lazy, no referrer, fixed box, initials fallback, pt-BR alt text) placed beside people's names in the person page header (96×128 portrait), the Parlamentares list, search results, the dashboard ranking, company payers and the graph node card — deliberately not on graph canvas nodes (`architecture/frontend_components.md` § "Official photos"). Measured 2026-11-10 against the live APIs: Câmara and Senado both return the URL fields; the Senado `http://` URL redirects to `https://legis.senado.leg.br/senadores/fotos-oficiais/{code}`. Tests: backend 189 passed, ingestion 260 passed (`make test-isolated`), frontend `tsc` clean, new unit and `photos` gate specs. The maintainer's live app is untouched: its identity tables carry no photo URL until `make identity` is re-run after migration 017 (`make migrate`); the Docker visual baselines change for the person, list, dashboard, company and search screens (regenerated with `make visual-baselines`, photo hosts stubbed).
- [x] **Journalism layer, phase A — PR A4: amendment page and deep links** (ADR-023 §5–§6, CC-3 option B UI). **Built (frontend only; no backend, schema or ADR change):** route `/emendas/:code` (`pages/AmendmentDetail.tsx`) on `GET /api/v1/amendments/{code}`: header with "Ver emenda no Portal da Transparência", four tiles (Total pago — payments only, the note says it excludes the convênios' value —, Pagamentos, Período, Convênios), the author card (a parliamentarian shows the official `Avatar` fetched from `/people/{id}`; a collective author links to `/authors/{id}`; an unresolved code stays "Autor pendente de identificação · Não é uma pessoa"), the attributes, "Convênios vinculados" (number, object, convenente — a link only when the API matched a supplier —, publication, type, "Valor do convênio (valor pactuado, não é pagamento)", "Ver no Portal da Transparência", "Ver no TransfereGov"; empty state for Pix and fundo-a-fundo amendments), "Beneficiários" and, when the payments span years, "Pagamentos por ano". `DataTable` has a new `external` column kind and `ds/ExternalLink` is the one place an external `href` is written (new tab, `rel="noopener noreferrer"`, "(abre em nova aba)" for screen readers, nothing rendered unless the host is on the allow-list `lib/external.ts`, twin of the backend `ALLOWED_HOSTS`); the person and author amendment tables link each "Emenda" code to the page and show a "Convênios" count column when a row has convênios; the footer sources line adds TransfereGov. **Tests:** unit `external-links.spec.ts` (allow-list, hrefs), gate spec `amendment.spec.ts` (convênio links, empty state, author photo, not-found, code links; six viewport/scheme projects, axe + layout) and mission A4; found and fixed a phone-width overflow (the hidden "abre em nova aba" span escaped the scrolling table). **Verified 2026-11-11** on a private throwaway stack (project `cotagraph-a4`, host ports 63xxx, Neo4j 1 GiB heap, the backend sentinel world seeded — not the maintainer's data): `tsc` clean, unit 44 passed, the `amendment` gates 15/15 in three projects and the A4 mission pass; the rest of the gate suite was also run (desktop-light) on that sentinel-only database: its 19 failing specs are, by name, the ones that need the maintainer's real records or a built graph (the PANTANAL company, a named deputy, the Neo4j graph, the dashboard ranking; only the shell search one was inspected) — the suite was **not** run against real data, so treat it as unconfirmed there. **Manual check of the Portal URL patterns (2026-11-11, automated browser):** `https://portaldatransparencia.gov.br/emendas/detalhe?codigoEmenda=202460110004` opened once as the page "Emenda Parlamentar" (the Portal kept the code in the URL); every following request, including `/convenios/965689` and `/pessoa-juridica/06535751000199`, got the Portal's "Let's confirm you are human" challenge, which was not bypassed, and the TransfereGov guest link was not opened (credentials in the URL). So the emenda pattern is plausible but its content for that code was not read, and the convênio pattern (verified 2026-11-10) and the pessoa-jurídica pattern still need a person with a normal browser — a wrong pattern is a one-line fix in `backend/app/queries/external_links.py`. **Not built:** the other phase-A PRs (A1, A6, A7) and phases B and C. The Docker visual baselines of the person screen change where a row has convênios (the code cell is now a link; the baselines were taken before migration 015 existed — regenerate them with `make visual-baselines` on the maintainer's dataset, see the item above). The maintainer's live app is untouched: it shows nothing new until `make amendments-v2` has loaded the convênios (migration 015).
- [ ] Next: a fresh `make backup` of the local app with its restore rehearsed, then — by explicit decision — run `make retire-legacy` there (`LEGACY_DROP_ALLOW_LIVE=1`; P3-7 merged in PR #33); regenerate the visual baselines under v2 on the maintainer's dataset. The graph rebuild stays atomic (single transaction; ADR-022 CC-6 option B).
- [x] **Stage 1c started — journalism layer, PR A5: indicator views** (owner approved the journalism exploration's five calls on 2026-11-09 — CC-5 option A: a public neutral "Indicadores de Concentração e Recorrência" view — and the go for phase A of its implementation plan; ADR-024). **Built:** migration 016 (`legal_nature_group()`, `indicator_amendment_author_uf()`, view `indicator_amendment_flow`, seven materialised views `indicator_sobreposicao`, `indicator_autor_unico`, `indicator_concentracao_autor`, `indicator_concentracao_coletiva`, `indicator_cota_compartilhada`, `indicator_fora_da_uf`, `indicator_recorrencia`, each with a unique `row_key`); `pipelines/v2_read_model.py` refreshes them after `person_totals`, logs `indicator_rows_<code>` / `indicator_refresh_ms` and rolls back if an indicator row names an ineligible supplier; `data/indicators_methodology.md` (titles, thresholds, exclusions, wording table, disclaimer); ADR-024 and the Indicators context in `domain_model.md`. **Tests:** `test_migration_016.py` on a second sentinel world, ingestion refresh/parity/cleanup tests. **Measured:** the seven views refresh in ≈ 7 s on a synthetic load of the 2020–2026 scale; **not** measured on the maintainer's real data (nothing was loaded into the maintainer's app). **Not built:** the indicators API and CSV provenance exports (A6), the `/indicadores` page and its disclaimer UI (A7), indicator "início de atividade recente" (needs the Receita Federal registry). **Open:** the owner reviews the first real ranking and the legal-nature prefix list against the loaded distribution of natures (`data/data_quality.md` A22); migration `016` revises `015` (`amendment_convenio`, PR A2, merged before this PR).
- [x] **Journalism layer, phase A — PR A6: indicators API and CSV provenance exports** (CC-5 option A, ADR-024 §8; no new ADR, no migration). **Built:** `GET /api/v1/indicators` (catalogue: title, grain, formula, thresholds, supported filters, row count, sources, disclaimer), `GET /api/v1/indicators/{code}` (rows with `legal_nature_group`, `author_kind`, `house`, `uf`, `party`, `year`, `min_brl`, `limit` ≤ 200, `offset`; a filter the indicator has no attribute for is 422), `GET /api/v1/indicators/{code}/export.csv` (the whole filtered list) and `GET /api/v1/indicators/{code}/{row_key}/evidence.csv` (the payments and expenses behind one row, with `source_file` and `source_row_hash`): UTF-8 BOM, `;` separator, decimal comma, a `# ` comment block with the indicator, rule, filters, live partitions and load dates from `dataset_partition`, and the full disclaimer. `app/queries/indicators.py` (the registry mirroring `data/indicators_methodology.md`, rows, evidence, provenance), `app/routers/indicators.py`, `app/indicator_csv.py`; `llms.txt` carries the "statistical patterns, not accusations" framing for agents; evidence never names an unresolved author, a masked individual aggregate, an unidentified beneficiary or the payment intermediary. `docker-compose.yml` mounts `./docs` read-only into the backend so a test can keep the registry equal to the methodology doc. **Tests:** `test_indicators_api.py` (55 tests, real PostgreSQL, indicator sentinel world). **Not measured:** the plan's acceptance figures on the maintainer's real data (`concentracao_coletiva?year=2025&limit=5` returning DER-PI first, `recorrencia` export in < 2 s, evidence equal to the person page numbers): nothing was loaded into the maintainer's app. **Not built:** the `/indicadores` page, its disclaimer banner and the download buttons (A7), indicator "início de atividade recente" (phase B).
- [x] **Journalism layer, phase A — PR A7: the `/indicadores` page** (CC-5 option A, ADR-024 §7; frontend only: no backend, schema or ADR change). **Built:** route `/indicadores` (`pages/Indicators.tsx`, `components/indicators/`): "Indicadores de Concentração e Recorrência" with the full mandatory disclaimer at the top (outside any query, no control to close it; `DISCLAIMER_PT` is `data/indicators_methodology.md` verbatim), seven indicator cards (grain, title, one-sentence rule, row count) from `GET /indicators`, the selected indicator's rule and thresholds with the disclaimer's clause repeated, filters kept in the URL (`i`, `natureza`, `autor`, `casa`, `uf`, `partido`, `ano`, `min`; only the ones the indicator supports; a parameter it lacks is dropped, not sent), a table per indicator (suppliers → their pages, payers → person/author pages, 50/page), "Baixar lista (CSV)" (the whole filtered list) and "Baixar evidências (CSV)" per row (`download` links to the A6 files), and a nav entry "Indicadores" (top bar and mobile menu). Legal-nature filter labels: Empresas (fins lucrativos), Entidades sem fins lucrativos, Entes públicos, **Outras naturezas ou não informada** (ADR-024 §6: `unknown` is not only "not informed"; the plan's shorter "Natureza não informada" was not used for that reason). `DataTable` gained an optional `render` cell; party and UF options moved to `constants/parliament.ts`; `llms.txt` lists the page. **Tests:** unit `indicators.spec.ts` (forbidden stems `fraude`, `corrupç`, `desvio`, `suspeit`, `esquema`, `laranja`, `nepotismo`, `captur`, `irregular` outside the disclaimer clause; neutral page labels; URL ↔ API filters; download paths), gate spec `indicadores.spec.ts` (10 tests × the six projects: the seven cards and the disclaimer, not dismissable, neutral wording over the rendered page, the legal-nature filter against the API's count, URL-restored filters, CSV `download` links and files starting with the disclaimer, row links, nav) and mission **M6**. **Verified 2026-11-11** on a private throwaway stack (project `cotagraph-a7`, backend on host port 63801, Neo4j 1 GiB heap, the backend indicator sentinel world seeded — not the maintainer's data): `tsc` clean, `indicadores` gates 60/60 over the six projects, missions M6 and A4 pass, unit suite green; the remaining gate specs that need the maintainer's real records or a built graph fail on that sentinel-only database as they did for A4 (M2/M4/M5 and the 18 per project that need PANTANAL, a named deputy, the graph or the dashboard ranking) and were not run against real data. **Not done:** the Docker visual baselines — the top bar gained a nav item (every baseline changes) and `screens.spec.ts` has a new `indicadores` screen; regenerate all with `make visual-baselines` on the maintainer's dataset (a baseline from the sentinel data would be wrong content), see the item above; **the maintainer signs off the wording** (plan acceptance) and reviews the first real rankings (open item of PR A5); the plan's per-row link to an *amendment* page is not on the table (an indicator row sums several amendments; the amendment pages stay reachable from the person and author pages). **Not built:** indicator "início de atividade recente" (phase B), phases B and C. The maintainer's live app is untouched; the page lists rows once that stack has migration 016 applied and its read model refreshed (`make migrate`, then `make read-model-v2` or a full load).
- [x] **Indicator downloads rework — clean CSV + LEIA-ME + download feedback** (ADR-026, which supersedes the export placement of ADR-024 §7–§8; maintainer request after testing the A6/A7 downloads: "the format, responsiveness for user feedback … not good"; no migration). **Built:** each CSV is a pure table (header on line 1, no `#` lines) with Portuguese per-indicator columns, enums translated through `app/indicator_labels.py` (parity covered by backend API tests and Playwright gates), CNPJ `00.000.000/0000-00`, amendment code `2020-3927-0001`, dates `dd/mm/aaaa`, months `mm/aaaa`, year lists `2020, 2021`, no internal id as a column; the evidence CSV has three column sets (amendment, quota, both for `sobreposicao`) and keeps `Arquivo de origem` + `Identificador da linha na fonte`; readable file names without internal ids (`cotagraph_<indicador>_<filtros>_<aaaa-mm-dd>.csv`); `X-Row-Count` header; new `GET /indicators/{code}/leia-me.txt` and `/{row_key}/leia-me.txt` (the former comment block: rule, filters, sources and load dates, how to open, disclaimer); on `/indicadores` the downloads are buttons (`DownloadButton`, `useFileDownload`) with "Gerando arquivo…", a confirmation with the row count, a Portuguese error, an `aria-live` region, a row-count and filters summary before the click, and the LEIA-ME readable on the page. **Tests:** `test_indicators_api.py` (82 tests: exact headers per indicator, parser tests with Python `csv` and `pandas.read_csv(sep=';', decimal=',')`, LEIA-ME texts, file names, privacy over the new texts; `pandas` added to the backend test image), unit `download.spec.ts` / `indicators.spec.ts`, gate spec `indicadores.spec.ts` (real downloads, the button states and the error path against canned answers) and mission M6. **Verified 2026-11-11** on a private throwaway stack (sentinel world only, not the maintainer's data): backend `tests/test_indicators_api.py` 82/82, `tsc` clean, unit suite and the `indicadores` gates green over the six projects. **Not built:** the `.xlsx` download (maintainer call Q1 "yes": a separate follow-up PR that reuses the same column definitions); no visual baseline of `/indicadores` is committed (`tests/visual/screens.spec.ts-snapshots` has none), so none was regenerated.
- [x] **Journalism layer, phase A — PR A1: quota history 2020–2021** (CC-1 option A; no schema change, no ADR). **Built:** the `Makefile` `YEARS` default is now `2020 … 2026` (Câmara CEAP and Senado CEAPS; amendments already were), so `make data-v2` loads the full history; no loader change was needed (the 2020 and 2021 source files have exactly the layout the loaders read — frozen in `ingestion/tests/test_quota_source_layout.py` — and both quota loaders now count `alphanumeric_cnpj_rows`, the first sight of the Receita's alphanumeric CNPJs, risk R6; the CGU loader does not yet). **Measured 2026-11-11** on an empty throwaway database loaded with every year (`data/data_freshness_2026-11.md`): the four partitions (`ceap` 2020: 167,144 rows, 2021: 218,761; `ceaps` 2020: 14,088, 2021: 16,827) reconcile exactly, every Câmara row with an `ideCadastro` attaches to a legislature-56 mandate (`mandate_legislature_fallback` 0), `GET /meta/data-profile` reports `quota_periods` 2020–2026 for both houses, 1,522,678 quota rows in all; the `full` graph is **511,121** combined (+9.8 % on the owner's 465,668), `pix` 292,770 (refused), `free_tier` 85,886 (window 2026, unaffected); the 2020–2021 quota is ≈ 184 MB of PostgreSQL (the plan estimated ≈ 60 MB; relevant to the Stage 2 500 MB limit). **Neo4j memory:** the one-transaction rebuild now needs a **5 GiB heap and a 4,000 MiB transaction pool** (PR A1 first set these as the compose defaults; superseded by the "Neo4j serving vs rebuild memory" entry below: they are now the `make graph-v2` rebuild sizes only, the compose defaults are back to 3 GiB / 2,600 MiB), because the owner measured that 465,668 elements failed the one-transaction rebuild at 2,600 MiB and passed at 3,300 MiB with a 4 GiB heap and the need grows linearly; 511,121 projects to ≈ 3,620 MiB, so 4,000 MiB keeps ~10 % headroom (a 6 GiB heap was rejected: too much for the 16 GB machine) (`infrastructure/local_dev.md` "Neo4j memory"). **Not measured:** the 511,121 rebuild itself (the validation machine capped Neo4j at a 1 GiB heap) — the first rebuild on the maintainer's machine records the real need. **Operator steps (owner's app, after merge; not run here):** `make backup`, `make ceap-v2 YEARS="2020 2021"`, `make ceaps YEARS="2020 2021"`, `make graph-v2 GRAPH_ARGS=--report`, then `make graph-v2` with the backend and frontend stopped. The maintainer's live app and its ports were not touched. Tests: new ingestion `test_quota_source_layout.py` (10 tests); `make test-isolated` 2026-11-11: backend 328 passed / 1 skipped, ingestion 289 passed / 1 skipped.
- [x] **Indicator downloads — Excel (.xlsx) workbooks, the primary download** (ADR-027, extending ADR-026; maintainer call "Q1 yes" to the CSV fix plan's Excel question, plus an owner report that the PR 43 CSV opened in the Google Sheets app on Android shows mojibake headers (`ï»¿Tipo de paga…`, `CÃ¢mara`: that importer reads the UTF-8 BOM file as Windows-1252); no migration; the CSV columns and the indicator logic are unchanged). **Built:** `GET /indicators/{code}/export.xlsx` and `/{row_key}/evidence.xlsx`: sheet "Dados" is the CSV table with typed cells (money `"R$" #,##0.00`, percentages `0.0`, integers, dates `dd/mm/yyyy`, months `mm/yyyy`, CNPJ and amendment codes as text, never a formula; bold frozen header, autofilter, column widths) and sheet "Sobre este arquivo" is the LEIA-ME (generated-at, indicator, rule, thresholds, filters, sources with load dates, how to open, disclaimer); `app/indicator_xlsx.py` with `openpyxl==3.1.5` in write-only mode (bounded memory, built off the event loop); `app/indicator_csv.py` now defines columns once (`Column(header, kind, get)`) for both formats and builds the LEIA-ME as blocks (the CSV bytes are unchanged; the CSV LEIA-ME gains a bullet on wrong accents). Page: "Baixar planilha (Excel)" is the primary button, the CSV is "Baixar CSV (usuários avançados de planilhas)", each row offers "Baixar evidências (Excel)", all with the PR 43 progress, confirmation and error behaviour, plus a help note on accents; a saved `.csv` blob is typed `text/csv;charset=utf-8` (`typedBlob` in `lib/download.ts`). **Tests:** `backend/tests/test_indicators_xlsx.py` (opens every list and evidence workbook with openpyxl: headers, cell types and number formats, cell-by-cell parity with the CSV, frozen bold header, autofilter, widths, second sheet with the provenance and the disclaimer, CNPJ as text, formula safety, memory and time for 12.5k rows), unit `download.spec.ts` / `indicators.spec.ts`, gate spec `indicadores.spec.ts` (the Excel buttons, their states and errors). **Not measured:** the build time of the largest real list on the maintainer's data; the Google Sheets Android rendering of the `.xlsx` and of the retyped CSV was not checked on a device.
- [x] **Neo4j serving vs rebuild memory** (follow-up to PR A1 #42; no schema change, no ADR, loader logic untouched). **Why:** PR A1 made the compose defaults the rebuild sizes (5 GiB heap / 4,000 MiB pool); serving the app at that size made Neo4j hold ≈ 6 GB, a 16 GB dev machine went into swap, `earlyoom` killed the Vite dev server and the app stopped loading; restarted at heap 3g / pool 2,600m Neo4j used ≈ 1.5 GB and everything served. **Built:** `docker-compose.yml` defaults are the **serving** sizes again (heap 3g, transaction pool 2600m, page cache 768m; `NEO4J_HEAP_MAX` / `NEO4J_TX_MEMORY_MAX` still override); `make graph-v2` (so `make data-v2`) runs the rebuild at `GRAPH_HEAP_MAX` (default 5g) / `GRAPH_TX_MEMORY_MAX` (default 4000m) — exported for both an explicit `docker compose up -d --no-deps --wait neo4j` and the `compose run ingestion` (so `compose run` finds Neo4j already configured and does not recreate it) — and an `EXIT` trap recreates Neo4j with the original environment (serving sizes) afterwards, also after a failed rebuild or Ctrl-C; `GRAPH_ARGS=--report` does not resize. **Tests:** `scripts/tests/test_makefile_graph_v2.py` (fake `docker` on `PATH`; sizes seen by the recreate, the run and the restore, failure paths, overrides, `--report`); the same flow verified by hand on a throwaway Compose project (Neo4j capped at 1 GiB): one recreate to the rebuild size, none between it and the run, one back to the serving size after a failed rebuild. **Docs:** `infrastructure/local_dev.md` "Neo4j memory" (serving vs rebuild table, measured numbers, how to raise the rebuild sizes), the PR A1 entry above, `data/data_freshness_2026-11.md`, `architecture/graph_schema.md`. **Not measured:** the 511,121 rebuild itself (the validation machine capped Neo4j at 1 GiB); the maintainer's live Neo4j was not touched — an `.env` still setting `NEO4J_HEAP_MAX=5g` would keep serving at 5 GiB (delete it).

- [x] **Journalism layer, phase B — PR B1: Receita Federal CNPJ registry + QSA loader** (ADR-028; maintainer calls CC-2 option A, Q1 A — a natural person's CPF is shown exactly as the Receita masks it — and Q2 A — no automatic partner ↔ parliamentarian matching before CC-4). **Built:** migration **018** (`supplier_registry`, `supplier_partner`, `registry_lookup`; supplier foreign keys `ON DELETE CASCADE`; CHECK constraints that refuse any partner document that is not the RFB mask), `ingestion/pipelines/rfb_cnpj_reader.py` (pure, header-less quoted latin-1 CSV, per-line layout check, only the minimum columns parsed) and `rfb_cnpj_loader.py` (WebDAV `PROPFIND` of the RFB public share, newest `YYYY-MM` by default, one ZIP at a time downloaded, size-checked, parsed and deleted, filtered to the suppliers' CNPJ roots; one reconciled `replace_partition` of the three tables, source `rfb_cnpj`, with a privacy gate that rolls back on any CPF-like digit run), `make rfb [RFB_SNAPSHOT=…]` (not in `make data-v2`), `enrichment.partners` in `profiles.yaml`/`profiles.py` (default true in every profile). **Verified on real lines (2026-11-11, one partition of the 2026-10 release):** the layout (7 / 30 / 11 / 2 columns; the plan's layout PDF is not in the share), that a legal-entity partner's document is an 8-digit CNPJ root (the plan assumed 14 digits), that 62 % of the sampled companies are MEIs whose `razao_social` embeds a full CPF (masked before storing; `data/data_quality.md` B4), and 100 % label coverage of the status, size, nature, qualification, CNAE and municipality codes. **Measured:** the reader parses ≈ 610 k lines/s (a 342 MB ZIP in 8 s), but the share served ≈ 1.4 MB/s here, so a 7.5 GB run is download-bound (hours, not the plan's 10–25 min). **Not done / not measured:** nothing was loaded into the maintainer's app (the first real `make rfb` — its row counts, runtime, `pg_total_relation_size` for the Stage 2 size check, `names_cpf_masked`, `unknown_lookup_codes`, `suppliers_without_registry` — is a separate operator step); nothing read the tables when B1 was built (the API and company page are PR B2, built below; the S5 indicator = PR B3, *planned*). The alphanumeric-CNPJ risk (R6) is unchanged: no supplier has one yet.
- [x] **Journalism layer, phase B — PR B2: Receita Federal registry and QSA in the API and on the company page** (ADR-028 §6–§7 — no new ADR, no migration; maintainer calls Q1 A and Q2 A). **Built:** `GET /companies/{cnpj}` and `GET /suppliers/{id}` carry `registry` (`RegistryCard`, `queries/suppliers.py`; `null` when the supplier has no `supplier_registry` row), and the new `GET /companies/{cnpj}/partners` / `GET /suppliers/{id}/partners` (`queries/partners.py`, `PartnerPage`: `total`, `snapshot`, `items[]` of `kind`, `name`, `document`, `qualification`, `entry_date`; `limit` ≤ 200 / `offset`; entry date ascending, NULL last; a known supplier without partners is an empty 200, an unknown one 404) serve the QSA **as stored** — a natural person's document is the Receita's mask `***123456**`, never a CPF, and neither `partner_name_norm` nor the row hash is served. Frontend: the company/supplier page gains the sections "Cadastro na Receita Federal" (`components/company/RegistrySection.tsx`: razão social, início de atividade, situação cadastral badge, capital social, porte, natureza jurídica, CNAE principal, município-UF, matriz/filial, snapshot) and "Quadro societário (QSA)" (`PartnersSection.tsx`, own paged query, only for a supplier with a registry) with the note "CPF parcialmente ocultado pela Receita Federal; dados do cadastro público, na forma publicada pelo próprio cadastro. Snapshot AAAA/MM."; `formatPartnerDocument` formats only the mask (`***.123.456-**`) and refuses anything else, so a complete CPF can never reach the screen; no partner links to a person (Q2 A); the footer names the Receita Federal among the sources. **Tests:** `backend/tests/test_v2_registry.py` (real PostgreSQL, sentinel registry + five partners in `v2_sentinels`: card shape, null card for a supplier outside the release, NULL fields, order, mask verbatim, no 11-digit run in any natural-person field, item keys, paging bounds, empty page vs 404, 422 path validation), `frontend/tests/unit/registry.spec.ts` (formatter, labels, snapshot/capital formats, wording), four gates in `company.spec.ts` in the six viewport/theme projects (API answers served by the test: card + QSA, no registry → no sections and no partners request, empty partners, a leaked full CPF is never rendered; axe and layout clean). **Not done / not measured:** the real-data acceptance (`/companies/05802590000190` on the maintainer's data once `make rfb` has run) and the Docker visual baselines — the `company` screen of `tests/visual/screens.spec.ts` shows the new sections once the maintainer's data carries the registry, so `make visual-baselines` is part of the operator step after the first `make rfb`.
- [x] **RFB loader: quoted fields with line breaks, and no re-download on retry** (ADR-029, which replaces ADR-028's delete-after-parse, its 2.3 GB disk bound and the per-line layout check; no schema change). **Why:** the owner's first live `make rfb RFB_SNAPSHOT=2026-10` (2026-11-12) downloaded Empresas and `Estabelecimentos0.zip` (2.28 GB, ≈ 18 min) and failed on line 15,315,205 of the ESTABELE member: the real files hold quoted fields (addresses) that contain line breaks, so the line-based reader saw a continuation line and raised `layout changed (no quoted cnpj_basico)`; nothing was written, and the loader had deleted the ZIP, so a retry would have paid the download again. **Built:** `rfb_cnpj_reader.iter_member_lines` assembles a record from physical lines by quote parity (a doubled quote keeps the parity; at most `MAX_RECORD_LINES` = 50 lines; an unclosed quote at the end of a member or beyond the cap is a `RfbFormatError`; a joined record is column-checked even when its root is skipped, so a stray quote cannot swallow the records after it), for Empresas, Estabelecimentos, Socios and the lookups; the per-record prefix pre-filter and `csv`-only-on-kept-records design, the privacy gates and every other behaviour are unchanged; the `*_rows` stats now count records. `WebDavRelease` keeps the ZIPs in `ingestion/.cache/rfb/<YYYY-MM>/` and reuses a cached ZIP whose size equals the share listing; `load_from_share` deletes them only after a successful load (a failure or exception leaves them). **The disk promise changed:** ≤ 2.3 GB at a time → up to the whole release (7.5 GB) until the load succeeds (docs: `infrastructure/local_dev.md`, `data/etl_pipeline.md`, `data/data_sources.md`, the `make rfb` comment). **Tests:** `test_rfb_cnpj_reader.py` (the failing record's shape with the `";"` continuation, doubled quotes and CRLF, in Empresas, Estabelecimentos, Socios and a lookup; skipped records with breaks still counted; garbage after joining still a layout change; unterminated and runaway quotes; a stray undoubled quote in a skipped-root record raises instead of swallowing the supplier records after it), the fixture release now contains a broken address and doubled-quote names so every loader test reads them, and `test_rfb_cnpj_loader.py` (a failed run keeps its ZIPs and the retry downloads none again, a wrong-size cached ZIP is fetched again, a complete one is reused without a request); `make test-isolated` green. **Not done / not measured:** the real `make rfb` has still not completed on the maintainer's data (rerun it after this merges); on a synthetic 2 M-line Estabelecimentos ZIP the reader's cost of the quote count per line is 1.6 s against 1.2 s before (≈ 1.2 M against 1.7 M lines/s, no matches), so the ≈ 610 k lines/s measured on a real ZIP stays the order of magnitude; it was not re-measured on a real ZIP.
- [x] **Journalism layer, phase B — PR B3: indicator "Fornecedor com início de atividade recente"** (journalism plan PR B3, approved 2026-11-11; ADR-024 extended, no new ADR; depends on PR B1/B2, the Receita Federal registry). **Built:** migration **019** (materialised view `indicator_inicio_recente`, unique `row_key`; no table changes), the eighth entry of the indicators registry (`code` `inicio_recente`, grain supplier, thresholds 365 days and R$ 80,000; source `rfb_cnpj` listed in its LEIA-ME), `pipelines/v2_read_model.py` refreshes it with the other indicator views (stats `indicator_rows_inicio_recente`), the API row gains `opening_date`, `first_payment_month`, `days_to_first_payment` (`null` for the other indicators), CSV and Excel columns and an evidence query over the same 365-day window, the `/indicadores` table columns (data-driven catalogue; no new page), and the exact rule in `data/indicators_methodology.md` ("`inicio_recente` in detail"). **Rule:** a for-profit company in the registry whose first amendment or quota payment month begins on or after the opening month and at most 365 days after `opening_date`, with at least R$ 80,000 in payments within those 365 days (`payer_count` = distinct persons and collective authors in the window). **Choices made inside the plan's rule (documented, not new decisions):** payments are monthly, so a payment is dated by the first day of its month; a first payment before the opening month excludes the supplier (the opening date cannot describe it); the for-profit test reads the CGU nature, else the registry nature (so quota-only suppliers can qualify; `supplier.legal_nature` is untouched, ADR-028). **Tests:** `test_migration_019.py` (exact sentinel rows: 100 days gives a row, 400 days none, the 80,000 threshold, nonprofit, no registry, payment before opening, quota-only, amendments + quota), the eight-indicator API/CSV/Excel/evidence parametrised tests, the read-model refresh test in `ingestion/tests/test_v2_read_model.py`; the `/indicadores` gate spec expects eight cards (not run: it needs a live stack with real indicator rows). **Not done / open:** the mandatory disclaimer's list of sources (CGU, Câmara, Senado) does not name the Receita Federal although this indicator reads its registry — extending that verbatim text touches every surface and test that quotes it and is left for the maintainer (ADR-024 §7: add a source when its loader ships); refresh time of the new view is not measured at the maintainer's data scale and it lists rows only after `make rfb` has loaded a release; the visual baselines were not regenerated (no screen changed shape; the table of the new indicator is new content).
- [x] **Editorial dataviz phase 1 (frontend foundation, money trail & indicators scatter)** (frontend-only, zero backend changes). **Built:** semantic chart tokens `--chart-1..6` (≥ 4.5:1) and `--chart-neutral` (≥ 3:1) in light and dark themes (`frontend/src/index.css`, `tokens.spec.ts`); `React.lazy()` route code splitting in `frontend/src/main.tsx` isolating `cytoscape` (`GraphExplorer`) and `recharts` (`BarChart`) out of the initial chunk; `d3-sankey`, `d3-scale`, `d3-array` added; 3-column Money Trail Sankey (`components/amendments/AmendmentFlowChart.tsx`, `lib/amendmentFlow.ts`) on `/emendas/:code` flagging payment intermediaries (`00000000000191` Banco do Brasil, individual aggregates) and rendering linked convênios with dashed strokes as *valor pactuado* without summing into payments (collapses to a 3-stage vertical flow below `640px` or when zero positive payments); interactive threshold-annotated scatter plot (`components/indicators/IndicatorScatter.tsx`, `lib/indicatorChart.ts`) on `/indicadores` supporting all 8 indicators with colorblind-safe legal-nature shapes and static visual legend, deterministic jitter on discrete axes, tap-to-pin entity detail, and capped top-200 fetching for large indicators (`recorrencia` ~12k rows, `fora_da_uf` ~5.5k rows). **Not in phase 1:** macro timeline, peer beeswarm, UF map, small multiples, insight cards, and backend aggregations (planned for phases 2–3).
- [x] **Editorial dataviz phase 2 (macro timeline & peer distribution beeswarm — Mission M3)** (no schema migration). **Built:** `GET /api/v1/stats/timeline` (`queries/stats.py`: `amendment_payment` by payment year × 5 types + `quota_expense` by year × house, signed líquido BRL, `partial` flag when the latest year ends before December) and `GET /api/v1/people/{person_id}/peer-distribution` (`queries/people.py`: same-house peers from `person_current_mandate` + `person_totals`, `metric=amendments|quota|total`, `period=all|active`, quantiles `min`/`p25`/`median`/`p75`/`p90`/`max`, midpoint percentile rank and `ratio_to_median`); lazy-loaded `MacroTimelineChart` (`components/dashboard/MacroTimelineChart.tsx`, `lib/timelineChart.ts`) on `/` with 4-step tap/click guided narrative, `Valores (R$)` / `Participação (%)` toggle, partial-year caveat, tap-to-inspect year breakdown and Cota scale comparison; lazy-loaded `PeerBeeswarmChart` (`components/people/PeerBeeswarmChart.tsx`, `lib/peerDistribution.ts`) on `/people/:id` with deterministic `dodgeY` beeswarm layout, P25–P75 IQR band, median rule, highlighted person, metric/period toggles, tap-to-inspect peer chip and neutral wording (ADR-024). **Not in phase 2:** UF map, mandate timeline, small multiples, insight cards, treemap (phase 3).
- [x] **Indicator "Sócio ou dirigente comum a entidades pagas pelo mesmo parlamentar" (`dirigente_comum`, indicator pilot #1)** (maintainer approval 2026-11-28 after the indicator pilot #1 of 2026-11-20; **ADR-031**). **Built:** migration **022** (materialised view `indicator_dirigente_comum`, unique `row_key`; no table changes): a natural person of the QSA keyed by normalised name + the Receita's masked document in ≥ 2 CNPJ roots paid by the same person, pairs grouped per person and exact entity set, R1 (same group: name stem or common legal-entity partner) and R2 (federated or philanthropic network anchor by name) excluded, the timeline gate (entry by the month of the first payment, every entity), per-entity money, concentration and payment path (`convenio` / `direto`; row `misto` when both); the ninth registry entry (sources `cgu_amendments`, `rfb_cnpj`, `v2_read_model`; legal-nature filter matches any entity), `IndicatorRow.entities[]`, `entity_count`, `partner_count`, `payment_path`, CSV/Excel columns, evidence (the person's payments to every entity of the set), the `/indicadores` table cell listing the entities with share and path and a scatter mapping (smallest share × money, no threshold rule); `v2_read_model` refreshes it (`indicator_rows_dirigente_comum`). Rules and limits in `data/indicators_methodology.md` ("`dirigente_comum` in detail"). **Privacy:** no column, field, cell or label carries a partner's name, document, qualification or entry date (tested). **Validated on the maintainer's data (read-only, Receita snapshot 2026-11):** at the pilot's author grain the SQL reproduces the pilot exactly (938 pairs / 590 groups; R1 −204 groups / −382 pairs; R2 −36 / −36; 350 groups / 520 pairs left; 261 pairs of 113 authors pass the gate); at the view's person grain **191 groups, 113 parliamentarians, 261 passing pairs**, 7 groups convênio-only and 30 with every entity ≥ 80 % concentrated; the top cases match the pilot's. `REFRESH MATERIALIZED VIEW CONCURRENTLY indicator_dirigente_comum` took ≈ 2.7 s on a copy of that data (two runs, 2.77 s and 2.73 s). **Tests:** `test_migration_022.py` (exact sentinel rows: a passing set, entry in / after the payment month, a homonym, no document, R1 stem, R1 corporate partner, R2 APAE, one person through both houses, no partner data in any column), the nine-indicator API/CSV/Excel/evidence parametrised tests plus row, filter, CSV and evidence tests, the QSA-correction refresh test in `ingestion/tests/test_v2_read_model.py`, the frontend unit tests; the `/indicadores` gate spec expects nine cards. **Not done / open:** the disclaimer's list of sources still omits the Receita Federal (maintainer decision pending since B3); R1/R2 are name heuristics with known misses (thematic networks) and false positives; the QSA has no history; no payment-path filter (the path is a column); the CPF-hash work and case-level investigations are separate tasks; visual baselines not regenerated.
- [x] **Legislator CPF visible-digits keyed hash for QSA homonymy disambiguation** (ADR-032; maintainer decision 2026-11-28). **Built:** ADR-032 (purpose, LGPD art. 6/7/46 reasoning, keyed HMAC-SHA256 format, env-only secret `CPF_MASK_HMAC_KEY`, retention, internal-only query access, why raw digits are never stored); migration **021** (`person.cpf_mask_hash CHAR(64)`, nullable, `ck_person_cpf_mask_hash`, partial non-unique index `idx_person_cpf_mask_hash WHERE cpf_mask_hash IS NOT NULL`); `ingestion/pipelines/cpf_mask.py` (`get_cpf_mask_hmac_key`, `validate_hmac_key`, `cpf_mask_hash_from_cpf`, `cpf_mask_hash_from_masked_doc`, `matches_partner_document`, and `match_legislator_partners` against `supplier_partner.partner_document` in Python with constant-time comparison and zero digit/secret logging); `camara_identity_loader` + `identity_resolution` updated to compute/store/rotate `person.cpf_mask_hash` (with `--refresh-cpf-mask` for cache backfill and key rotation, preserving existing digests when no key is set; Senado-only persons stay `NULL`). **Tests:** `backend/tests/test_migration_021.py`, `ingestion/tests/test_cpf_mask.py`, extended `test_camara_identity_loader.py` and `test_identity_resolution.py` (synthetic sentinel data only). **Out of scope:** new public indicators, UI badges, case investigations. **Operator step on live stack:** after `make migrate`, set `CPF_MASK_HMAC_KEY` in `.env` (`openssl rand -hex 32`) and run `camara_identity_loader --refresh-cpf-mask`.

---

## Blocked / Not Started

- [x] **Closed by P3-7:** the broken-upstream `ceap_api_fetcher` (Câmara API `/despesas` returns empty data) was removed with the legacy loaders; CEAP refresh uses the annual ZIPs (`ceap_v2_loader`).
- [x] **Resolved by P3-6:** amendments 2025–2026 and every non-Especiais type are served by default (`DATA_READ_SOURCE=v2`); they appear in the app of any stack that loaded them with `make data-v2` (since P3-7 there is no legacy read at all).
- [ ] Roadmap Stage 2 (formerly Build Phase 5) — cloud deployment, deliberately deferred until Stage 1 is done (maintainer decision 2026-10-05). The only hard requirement is $0/month; ADR-008 (Vercel + Cloud Run + Supabase + AuraDB Free) is the current candidate, to be re-checked against free-tier reality at deploy time. Earlier revisions of this file said "Render"; ADR-008 rejects Render, so that would need a superseding ADR.
- [ ] CI/CD is partially built: `.github/workflows/docs-consistency.yml` runs the docs consistency check on pull requests, and `ci.yml` (2026-12-21) runs `make test-isolated` plus the frontend build and unit tests, with jobs skipped while the repository is private ($0/month); `deploy.yml`, `etl.yml` and `keepalive.yml` remain planned.
- [ ] Combined deputy ranking (mission M1: amendments + CEAP) — not built (mission M3 peer baselines built in editorial dataviz phase 2).
- [ ] Manual-review bucket of ambiguous homonyms from deputy identity resolution — left as visible duplicates by design (ADR-010); revisit only with a safe disambiguation signal (e.g. birthdate)
- [x] **Closed by P3-7:** the amendment-side `deputies.state` beneficiary-UF bug (ADR-010) went with the legacy `deputies` table; v2 takes UF from the mandate.
- [x] **Closed by P3-7:** the latent Python/SQL normalisation divergence of the legacy identity merge (`find_merge_pairs` vs `resolve_canonical_id`) and the ADR-015 operator-sequencing gap (`ceap_graph_loader.sync_payer_counts`) went with the legacy loaders and graph; the v2 graph carries `payer_count` from `supplier_totals` on every rebuild.
- [x] `frontend/vite.config.ts` follows the repo-root `BACKEND_PORT` for the
  `/api` and `/health` dev-server proxy targets, including remapped `.env`
  ports.

---

## Open Questions

**Q4:** Amendments 2025–2026 scope: Keep only *Transferências Especiais* (as today), or expand to all emenda types (*Bancada*, *Comissão*, *Relator*, *Finalidade Definida*)? See `docs/data/data_freshness_2026-10.md`. | **Blocking:** Amendments 2025-2026 ingestion adapter | **Status:** Resolved — 2026-10-07 (see answer)
**Q5:** Non-deputy authors (e.g., *Bancadas*, "RELATOR GERAL"): Should we exclude them entirely, or model them as a separate author type in the graph? See `docs/data/data_freshness_2026-10.md`. | **Blocking:** Amendments 2025-2026 ingestion adapter | **Status:** Resolved — 2026-10-07 (see answer)
**Q6:** Senators: They currently appear as amendment authors labelled as deputies. Should we ingest Senado CEAPS and introduce a distinct senator author type? See `docs/data/data_freshness_2026-10.md`. | **Blocking:** Full author type modeling | **Status:** Resolved — 2026-10-07 (see answer)

**Owner answers (2026-10-07):**
- **Q4 →** ingest **all** emenda types, but keep each type clearly separable in the database and in the app, so a deployment can load only a subset (e.g. only *Transferências Especiais*) if a free-tier database is too small; the local app stays complete.
- **Q5 →** model non-deputy authors as **another author type**; first investigate where these authors come from in the source data.
- **Q6 →** model **senator** as an author type; a person can hold deputy and senator mandates over time, so identity must be reconciled across chambers (person + mandate model).

> Format when adding: **Q[N]:** question | **Blocking:** what it blocks | **Status:** Open / Resolved — date

---

## Resolved Questions (history)

**Q1 — Neo4j feasibility:** AuraDB Free confirmed viable at 23.5% capacity (46,973 / 200,000 nodes+rels). Resolved 2026-04-08.

**Q2 — Data freshness SLA:** Daily GitHub Actions cron with quality gate (CNPJ checksum + row count drift ≤ 20%). Resolved 2026-04-08. *(Note 2026-10-05: decided but not implemented — there is no `.github/workflows/` and no drift gate in `ingestion/pipelines/`; all loads are run manually.)*

**Q3 — Deputy name matching:** CSV already contains numeric Câmara IDs — no fuzzy matching needed for amendments. Resolved 2026-04-08. *(Note 2026-10-05: the premise was later found wrong — the amendments CSV's author codes are SIOP ids, not Câmara ids; resolved by ADR-010/011/012 name matching in Build Phase 4.5.)*

---

## Next Action

Direction: `context/roadmap.md` (revised 2026-10-05). Work Stage 1 in order:

1. **Stage 1b** — mission M1 (combined ranking) on the refined data (mission M3
   peer baselines built in editorial dataviz phase 2).
2. **Stage 1d** — AI summaries (mission M7).
3. **Stage 1e** — visual and UX polish.
4. **Stage 2** — cloud deployment ($0/month target).
