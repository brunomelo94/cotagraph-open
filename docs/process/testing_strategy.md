---
id: process-testing-strategy
title: "Testing Strategy — TDD + BDD"
type: process
status: decided
tags: [testing, tdd, bdd, pytest, playwright, real-databases]
related: [architecture/adr/ADR-009-testing-strategy, process/cicd_pipeline, infrastructure/local_dev]
created: 2026-04-07
updated: 2026-12-21
summary: "How tests are actually written and run today (pytest against the real local PostgreSQL + Neo4j with sentinel ids, Playwright mission tests), the no-DB-mock rule, and the parts of ADR-009's planned pyramid that do not exist yet."
---

# Testing Strategy — TDD + BDD

ADR-009 (decided) describes a three-layer pyramid (unit / integration with
testcontainers / E2E). The project has converged on a different, simpler
practice. Part 1 documents what actually exists (verified 2026-10-05); Part 2
keeps the planned layers that are not built yet. Formally replacing ADR-009's
testcontainers decision would need a new superseding ADR.

---

## Part 1 — Current practice

### Rules (non-negotiable)

- **TDD:** write the test first, watch it fail, then implement.
- **No database mocking.** Tests talk to real PostgreSQL and Neo4j.
  Overriding a FastAPI dependency to *simulate an outage* (e.g. a test
  makes `get_neo4j` raise to test a graceful degradation) is allowed: it fakes the failure, not the database.
- **Real-data tests must derive expected values from an independent query, never hard-code live totals** (data refreshes would break them).
- **Tests must pass before claiming completion.**

### What the suites are

| Suite | Location | Runner | Talks to |
| --- | --- | --- | --- |
| Backend API | `backend/tests/` (10 modules) | pytest + pytest-asyncio, httpx `ASGITransport` client | Live local PostgreSQL + Neo4j from Docker Compose |
| Ingestion | `ingestion/tests/` (10 modules) | pytest | Live local PostgreSQL + Neo4j from Docker Compose |
| Acceptance (missions) | `frontend/tests/missions.spec.ts` | Playwright (`@playwright/test`, chromium) | Running dev frontend at `localhost:3000` → backend → real data |

There are **no** testcontainers, **no** Vitest / React Testing Library
tests, and **no** frontend unit tests. Test counts live in
`context/status.md`, not here.

### How the shared databases are kept safe

There is no per-test database: tests run against the same local
PostgreSQL/Neo4j that hold the real dataset. Isolation comes from:

- **Sentinel ids** — test rows use reserved id ranges (e.g. Câmara/SIOP ids in the
  `999xxxx` range, sentinel CNPJs) and are deleted in teardown. (Until P3-7 the backend also seeded
  legacy `deputies`/`company_totals`/`:Deputy` sentinels; they went with the legacy tables.)
  - **v2 conventions:** `person.civil_name_norm` starts with `ZZTEST`, birth dates `1900-01-0x`, `cpf_hash` of `999000000xx`; `person_identity.source_id` / `mandate.house_member_id` / `identity_review.source_id` start with `999`; supplier CNPJs start with `999` and pass checksum; `quota_expense.source_file` and `dataset_partition.partition_key` start with `TEST-`.
  - **Phase 2 additions:** `author.siop_code` starts with `999` (person codes `9991`…) or `-999`; collective sentinel codes come from `SENTINEL_AUTHOR_RULES` in `tests/siop_fixtures` (bancada `999102–999128`, comissão `999501–999699`, relator `999810` and `-999`); fixture amendments use `year = 2099`, `amendment_payment.source_file` starts with `TEST-`, payment months are `2099-xx-01`. The unknown author `S/I` is a real row seeded by migration 011, not sentinel data: tests may only upsert it with its own values. Supplier `individual:author:<id>` of a sentinel author is a sentinel.
  - **Phase 3 additions (P3-1):** `backend/tests/v2_sentinels.py` defines the v2 test world (deputies, senator, dual-house member, collective author, unresolved author, suppliers, 2099 facts); `backend/tests/conftest.py` provides the `v2_world` session fixture, which seeds this scenario, refreshes the read model (`supplier_totals`, `person_current_mandate`, `person_totals`), and guards non-sentinel v2 rows against mutation.
  - **Phase 3 additions (P3-3):** the v2 world also seeds `person_identity` rows (Câmara ids `9990601`/`9990603`, Senado ids, with `photo_url` values for `test_v2_photos.py`: a Câmara photo, none, and both houses for the cross-house person) for the compatibility URLs; the session fixture `v2_graph` projects the world into the v2 Neo4j namespace (`:Person`, `:CollectiveAuthor`, `:Beneficiary:Supplier`, every name `ZZTEST…`) and asserts the non-sentinel v2 graph is unchanged at teardown; the `v2_client` fixture is an HTTP client with that world seeded and projected (`client` is a plain client for tests that need no data). `test_v2_only.py` fails if a router contains SQL or Cypher (ADR-020) or if a read-source switch reappears (P3-7).
  - **P3-7 additions:** `test_migration_014.py` asserts the legacy relations are gone at head and exercises the drop guard (`app/legacy_retirement.py`: empty → allowed, data without / with a stale, non-custom, mismatched or fingerprint-less backup → refused, matching fresh dump → allowed, live-looking database → refused without `LEGACY_DROP_ALLOW_LIVE`) inside a transaction that is always rolled back; `ingestion/tests/test_retire_legacy_graph.py` runs the graph cleanup only in its sentinel-scoped mode (`name_prefix='ZZTEST'`, no schema drop) and fails if any real node or relationship changed.
  - **PR B3 addition (migration 019):** the same indicator world also seeds the `rc_*` suppliers with `supplier_registry` rows (snapshot `TEST-2099-10`, opening dates 100 and 400 days before the 2099-03 payments, a nonprofit, a quota-only supplier whose nature comes from the registry, a mixed amendment + quota supplier, a payment before the opening date, and one outside the release); `test_migration_019.py` asserts the exact rows of `indicator_inicio_recente`, and `test_v2_read_model.py` drives a registry correction through a refresh.
  - **`dirigente_comum` addition (migration 022, ADR-031):** the indicator world also seeds the `dc_*` suppliers (registry legal names with distinct stems, `TEST-2099-10` QSA rows: shared partners entering before, in and after the 2099-03 payment month, a homonym with other masked digits, a partner without a document, a common legal-entity partner, an APAE, one person paying through both houses' authors) and a convênio naming `dc_a`; `test_migration_022.py` asserts the exact rows of `indicator_dirigente_comum` and that no column carries a partner name or document, `test_indicators_api.py` its rows, filters, CSV columns and evidence, and `test_v2_read_model.py` drives a QSA entry-date correction through a refresh.
  - **PR A5 additions (ADR-024):** `backend/tests/indicator_world.py` seeds a second sentinel world **on top of** the base v2 world (persons `ZZTEST IND …`, authors and mandates `99907xx`, supplier CNPJs `999070xx`, amendments `ZZTESTIND…` of year 2099 with payments in 2097–2099, `TEST-backend-indicators` source files), so the exact numbers the older tests assert never move; `test_migration_016.py` has its module-scoped fixture, asserts every indicator on exact sentinel rows (one passing and several single-reason failing cases per threshold, the exclusions and `legal_nature_group` on real nature strings) and removes only its own rows afterwards. `ingestion/tests/test_v2_read_model.py` covers the refresh stats, the CONCURRENTLY refresh replacing rows when facts change, the SQL-vs-loader parity of the `public` nature group and the eligibility gate; the ingestion `v2_engine` teardown now also refreshes any indicator view left holding a deleted sentinel and fails if one stays stale.
  - **PR A6 additions (ADR-024):** `backend/tests/test_indicators_api.py` tests the indicators API and CSV exports over the same indicator world (its fixture `iw` moved to `conftest.py`), plus extra sentinel rows seeded in the file's own module fixture (an unresolved author paying a supplier, a masked-individual payment inside a parliamentarian's total, two convênios on one amendment, `dataset_partition` rows with key `TEST-API-2099`) and removed afterwards. Every list assertion filters on `year=2099`. It checks the catalogue, each indicator's exact sentinel rows, every filter, 404/422 behaviour, the CSV contract (ADR-026: BOM, `;`, decimal comma, header on line 1 with no comment lines, the exact pt-BR header list of each indicator and of the three evidence column sets, no internal id as a header, translated enums, formatted CNPJ, `dd/mm/aaaa` / `mm/aaaa` / `2020, 2021` formats, file names), a parser test per file (Python `csv` rectangular check and `pandas.read_csv(sep=';', decimal=',')` — `pandas` is a test dependency of the backend image — proving each file loads as a table with the expected headers and numeric money columns), the LEIA-ME texts (rule, filters in Portuguese, sources and load dates from `dataset_partition`, the disclaimer verbatim, the same filters as the CSV, the same errors), evidence rows against an independent SQL recount and their sums against the row total, that unresolved authors and masked individuals are never named, and (it needs `./docs` mounted in the backend container) that the registry equals `docs/data/indicators_methodology.md`.
  - **ADR-027 additions (Excel downloads):** `backend/tests/test_indicators_xlsx.py` tests the `.xlsx` indicator list and evidence workbooks against the same indicator sentinel world (headers, cell types, number formats, frozen bold header, autofilter, column widths, formula-injection guards, sheet "Sobre este arquivo" with provenance and disclaimer, cell-by-cell parity with the CSV, and bounded memory and generation speed on 12.5k rows).
- **Real-data guard fixtures** — the opt-in `v2_engine` fixture in `conftest.py` cleans up sentinels before/after each test and fails the test if any non-sentinel row changed (checking both counts and content checksums).
- **NullPool** — `backend/tests/conftest.py` builds the test engine with
  `poolclass=NullPool` and overrides `get_db`, so asyncpg connections never
  leak across pytest's event loop; pytest runs on a session-scoped loop
  (`asyncio_default_test_loop_scope = "session"` in `backend/pyproject.toml`)
  so the module-level Neo4j driver stays usable.

**Warnings:**

- `pipelines.retire_legacy_graph` is a global mutator outside its test mode: run it for real only
  through the legacy retirement runbook (`infrastructure/local_dev.md`), never from a test.
- A test fixture once wrote a real company's CNPJ with a truncated name and
  corrupted the legacy company aggregate (Overhaul Phase 0 fix F1). Never use a real
  CNPJ or real deputy id as test data.
- Point every suite at an isolated stack (own compose project, ports and database name). The P3-7
  drop guard refuses a database named `cotagraph` with real data, but tests do not rely on it.

### Running the tests

**Expected data scope per suite:**
- **`make test` (`backend/tests/`) and `ingestion/tests/`:** Expect only a running, migrated stack (`make up && make migrate`). Both suites seed their own sentinel fixtures and clean them up in teardown, so they pass on an **empty migrated database** as well as when partial (e.g. single-year) or full real data is loaded. Both expect the database at the Alembic head (the tree's newest migration — `test_alembic_env` reads it from the migration directory; the legacy tables are gone, `amendment_convenio` exists and, since migration 017, `person_identity.photo_url`, since migration 018 the registry tables).
- **`make test-frontend` (`frontend/tests/`):** `npm run test:unit` needs no backend or database; `missions` and `gates-*` run against the live stack, which serves v2 (`make data-v2`-loaded data). The gates still discover the source the way the app does (`tests/helpers/readSource`: `GET /meta/data-profile` 200 = v2, 404 = the pre-P3-7 legacy source, which no backend serves any more) and would skip the v2-only flows under legacy. They expect the pinned records resolved through the v2 model (deputy `69871` → a person, shared supplier `07319323000191`) plus at least one senator, a person with mandates in both houses, a bancada and a comissão author and an unresolved author, a person with two amendment types and the named airline LATAM (the v2 flows find them through the API, `tests/helpers/v2-data.ts` — authors by a concurrent scan of the dense author ids — and skip with a reason when the loaded data has none). Non-existent entity checks use sentinel IDs (`99999999`, `99999999000191`) and out-of-int32 ids (`99999999999`, a not-found page, never a retry loop).

```bash
# Stack must be up: make up (and make migrate on a fresh database)

# Backend (what CLAUDE.md requires before claiming completion)
docker compose exec backend python -m pytest tests/
make test                      # same suite, -v

# Ingestion
docker compose run --rm ingestion python -m pytest tests/

# Playwright acceptance (needs the frontend dev server on :3000 and the backend on :8000)
cd frontend
npx playwright install chromium   # first time only
npx playwright test

# Frontend typecheck (no emit — see infrastructure/local_dev.md)
cd frontend && npx tsc --noEmit
```

### Throwaway stack (`make test-isolated`)

`make test-isolated` runs the backend and ingestion suites without touching any running stack:
it starts its own Compose project (`cotagraph-test-<epoch>-<pid>`, from `docker-compose.yml` plus
the `docker-compose.test.yml` overlay), publishes **no host ports**, ignores `.env` (everything
it needs is set in the recipe), uses the small Neo4j memory settings (`NEO4J_HEAP_MAX=1g`,
`NEO4J_PAGECACHE=512m`, `NEO4J_TX_MEMORY_MAX=716m`), runs `alembic upgrade head` and both suites on
the empty migrated databases, and always removes the project, its volumes and images afterwards
(exit trap; a SIGKILL leaves the `cotagraph-test-*` project behind to `docker compose -p <name> down -v`).
Run one at a time (one Neo4j). It does not run the frontend suites, whose gates need a live stack
and browsers.

Validation pipelines (no-mistakes) test in a scratch checkout with no `.env`, so `.no-mistakes.yaml`
points `commands.test` at this target and tells the test agent to use no other Compose project;
no-mistakes reads `commands:` from the default branch, so it applies once merged.

**Backend image caveat:** The `backend/Dockerfile` installs test dependencies alongside runtime dependencies. The image is dev-only today; Stage 2 deployment will split a production image.

CI (`.github/workflows/ci.yml`) runs `make test-isolated` and the frontend unit tests while the repository is public; otherwise all suites run locally (see `process/cicd_pipeline.md`).

### Acceptance tests ("missions")

`frontend/tests/missions.spec.ts` encodes UX-audit missions as end-to-end
checks against real data: M5 (find a company by name → profile), M2 (which
deputies paid this company), M4 (two deputies sharing a supplier reachable
from one company page). Mission M1 (combined amendments + CEAP ranking) is not
built and has no test. Mission **M3** (peer baselines, editorial dataviz phase 2): compare a parliamentarian against same-house peers with median, IQR, and percentile rank on the profile's peer beeswarm card. Mission **M6** (journalism plan A7, "what stands out statistically"): navigation → an indicator with its disclaimer → a supplier's page, plus a real download of the list's CSV (a clean table) and of its LEIA-ME (carrying the disclaimer); it skips when no indicator rows are loaded.

---

### Frontend UX gates

Playwright projects defined in `frontend/playwright.config.ts` (ADR-016):

| Project | What it runs |
| --- | --- |
| `unit` | `tests/unit/*` — pure checks, no browser. Includes the design-rule scan: `tests/helpers/design-rules.ts` (`checkSource`) flags raw Tailwind palette classes, hex colours, arbitrary `text-[13px]` sizes and `indicator` colour use outside `ds/Indicator`, `ds/Logo`, `shell/TopBar`, `graph/GraphCanvas` across `src/pages` and `src/components`. `components/ui/` and files whose first line is exactly `// ds-legacy` are skipped (the checker supports this, but no file has the pragma now). Unit tests also cover dataviz calculations: `timeline-chart.spec.ts` (stacked macro timeline scales, percent conversions, and narrative steps) and `peer-distribution.spec.ts` (beeswarm dodgeY layout, quantile interpolation, percentile rank). |
| `missions` | `tests/missions.spec.ts` — acceptance missions at 1280x900. |
| `gates-{phone,tablet,desktop}-{light,dark}` | `tests/gates/*` at 360x780 / 768x1024 / 1280x900 in light and dark colour schemes. Existing gate specs: `shell`, `ds-basics`, `ds-data`, `helpers`, `deputy` (including `PeerBeeswarmChart` / `peer-beeswarm-card`, metric and period toggles), `company`, `deputies`, `dashboard` (including `MacroTimelineChart` / `macro-timeline-card`, unit toggle, step navigation), `graph`, plus the v2 specs `v2-parlamentares` (senator, cross-house person, bancada/comissão and unresolved authors, search groups, type filter, supplier without CNPJ, house filter) and `data-profile` (years, types, period and graph notes follow the data profile — proven with a served 2031 profile —, graph copy, `edge_type=ceap` URLs) and `photos` (official photos on every placement; v2 only) and `amendment` (the `/emendas/:code` page: convênios with their official-portal links — https, allow-listed host, `target="_blank"`, `rel="noopener noreferrer"`, "abre em nova aba" —, the no-convênio empty state, the author's photo, not-found for an unknown or malformed code, and the code links on the person page; it finds its records through the API and skips with a reason when no convênios are loaded; no test fetches an external URL). The `missions` project adds mission **A4** (person page → amendment → convênio and portal link). Unit `tests/unit/external-links.spec.ts` pins the host allow-list and `amendmentHref` / `convenenteHref`. Gate spec `indicadores` (the `/indicadores` page, journalism plan A7: the nine cards and the full disclaimer, the disclaimer present and not dismissable on every indicator, neutral wording over the rendered page, the legal-nature filter narrowing the table to the API's count, filters restored from the URL, a filter an indicator lacks ignored, the download buttons — real downloads whose CSV is a clean table with a readable file name, the LEIA-ME next to it with the disclaimer, the row count and filters summary before the click, the LEIA-ME readable on the page, and the button states (progress and inactive while generating, confirmation with the row count, a Portuguese error with retry for a 5xx, a refused request and a network failure, the `aria-live` region present before it speaks; run against canned answers through `page.route`) —, rows linking to supplier/person/author pages, the nav entry; it finds its data through the API and skips with a reason when no indicator rows are loaded) and mission **M6**. Unit `tests/unit/indicators.spec.ts` pins the wording policy (forbidden stems), the legal-nature labels, the URL ↔ API filter mapping, the download and LEIA-ME paths, the filters summary and the year options; `tests/unit/download.spec.ts` pins the download messages and the file-name / row-count header parsing (parity with backend enum labels is covered by backend API tests and the Playwright gates). Photo tests never reach the houses' servers: `tests/helpers/photos.ts` injects `photo_url` into the real API responses and answers every `*.leg.br` request itself (grey PNG, or 404 for a removed photo) — also the Docker visual specs, so baselines stay deterministic and offline. |
| `visual-{light,dark}` | `tests/visual/*` — visual baselines and comparisons at 1280x900 against known snapshots. Comparisons (`--project=visual-*` without `--update-snapshots`) must run inside the same pinned Playwright Docker container image. |

Gate tests use three main helpers (`tests/helpers/gates.ts` wraps them into `expectGates`):
- **axe** (`seriousA11yViolations`): Runs Axe with WCAG 2.0 A/AA, 2.1 AA, and 2.2 AA tags. Flags only violations with `serious` or `critical` impact.
- **layout lint** (`layoutIssues`): Checks the DOM geometry for page overflow (`scrollWidth > innerWidth`), clipped text (`scrollWidth > clientWidth` on elements with `overflow: hidden`/`clip`), and text overlapping (`area > 4` px and >10% of the smaller bounding box). Exclusions: `.sr-only`, `text-overflow: ellipsis`, and layered elements (`fixed`, `absolute`, `sticky`).
- **graph labels** (`graphLabelOverlaps`): Checks for intersecting rendered bounding boxes of visible Cytoscape node labels. Requires `window.__cy` (passed via `?e2e=1` in the URL).

Run: `npm run test:unit` (fast), `npm run test:gates` (all projects) or `make test-frontend`
(typecheck + gates). Environment: `BASE_URL` overrides the target; `E2E_PORT` (default 3000) sets
the dev-server port Playwright starts or reuses (`reuseExistingServer`), so parallel git
worktrees can each test their own code on a different port; `BACKEND_PORT` (the vite proxy target,
see `frontend/vite.config.ts`) picks which backend — and so which read source — the run talks to.
Run the gates once per read source (two backends on two ports). The full suite is heavy: with other
stacks running on the same machine use `--workers=2`, or the 5 s `expect` timeouts flake.

### Frontend visual tests (Docker)

Visual baseline testing ensures identical font rendering across OSes by running the `visual-{light,dark}` projects inside Docker.
- **Prerequisites:** Vite must be running on the host with `--host` on the chosen port (e.g. `npx vite --port 3140 --strictPort --host`). `E2E_PORT` must be set to the same port as Vite (default 3000) for both make targets, e.g. `E2E_PORT=3140 make visual-compare`. The Makefile adds `--add-host=host.docker.internal:host-gateway` (needed on native Linux, harmless on Docker Desktop).
- **Commands:** 
  - `make visual-baselines`: Regenerates baselines (`--update-snapshots`).
  - `make visual-compare`: Runs comparison against existing baselines.
- **Snapshots folder:** Snapshots are saved in `frontend/tests/visual/screens.spec.ts-snapshots/` (the default path).
- **Image boundary:** The `-linux` snapshots are OS-specific and only compare reliably inside the same Playwright image (`mcr.microsoft.com/playwright:v1.62.1-noble`).
- **Data dependence:** Visual tests use live data. Baselines must be regenerated if structural data changes alter the layout.

---

## Part 2 — Planned layers (ADR-009, not built)

- **Frontend unit tests** with Vitest + React Testing Library (component
  behaviour, API client URL construction, error handling).
- **Pure-function unit tests** beyond today's (`test_common.py` already covers CNPJ validation and BRL parsing).
- **Ephemeral databases** (testcontainers or a dedicated test Compose
  project) so tests stop sharing the real local dataset — would remove the
  need for guard fixtures and make CI possible.
- **BDD-style E2E** against a deployed environment once Build Phase 5
  exists. Example scenario kept from the original plan:

```gherkin
Feature: Deputy graph exploration

  Scenario: Shareable URL preserves graph state
    Given I have opened the graph for deputy_3795 with limit=10
    When I copy the URL and open it in a new tab
    Then the graph shows the same centre node and neighbours
```

- **CI execution** with path filters (backend changes → backend suite, etc.)
  — see `process/cicd_pipeline.md`.
