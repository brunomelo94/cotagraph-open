---
id: arch-system-overview
title: "System Overview — Cotagraph Architecture"
type: architecture
status: decided
tags: [architecture, overview, components, layers]
related: [architecture/graph_schema, architecture/database_schema, architecture/api_contracts, architecture/frontend_components, diagrams/all_diagrams]
created: 2026-04-07
updated: 2026-12-11
summary: "Four layers as built: React SPA → FastAPI → PostgreSQL (source of truth, pg_trgm search) + Neo4j (derived graph) → Python ingestion jobs run manually. Runs locally via Docker Compose; cloud deployment (ADR-008) not yet done."
---

# System Overview — Cotagraph Architecture

## Layers (as built)

```text
1. Client     — React 19 + Vite + TypeScript + TanStack Query + Cytoscape.js (browser SPA)
2. API        — FastAPI (async), REST under /api/v1
3. Data       — PostgreSQL 17 (source of truth + search) · Neo4j 5 (derived graph)
4. Ingestion  — Python pipelines in a separate container, run on demand
```

External sources feed Layer 4 only. The browser never talks to a database directly.

**Where it runs today:** locally, via `docker-compose.yml` (services `postgres`, `neo4j` with APOC, `backend`, and `ingestion` under the `ingestion` profile). The Vite dev server (port 3000) proxies `/api` and `/health` to the backend on port 8000. Cloud deployment (Phase 5) has **not** been done; the planned free-tier target is in ADR-008 and `docs/infrastructure/free_tier_stack.md`.

## Layer responsibilities

### Layer 1 — Client

- **React 19 + Vite 6 + TypeScript**, Tailwind CSS 4, Radix/shadcn-style UI primitives, Recharts and D3 for charts, `React.lazy()` route code splitting.
- **react-router-dom 7** routes: `/`, `/people`, `/deputies`, `/people/:personId`, `/deputies/:camaraId`, `/authors/:authorId`, `/emendas/:code`, `/indicadores`, `/companies`, `/companies/:cnpj`, `/suppliers/:supplierId`, `/graph`, `/graph/:entityId` (plus dev-only `/__ds`).
- **TanStack Query** for all server state (default `staleTime` 60s, `retry: 1` except 404). No global client-state library.
- **Cytoscape.js** (built-in `cose` layout) renders `/graph/expand` responses.
- Graph controls (`limit`, `edge_type`, `max_payers`, `scope`) live in URL search params; the last graph URL is kept in `localStorage` for the `TopBar` / `MobileNav` "Grafo" link.
- Search-first entry (ADR-006): `SearchBox` in the `TopBar` (and `MobileNav` search dialog below 1024px) → person/deputy, author, company or supplier page.

Details: `architecture/frontend_components.md`.

### Layer 2 — API (FastAPI)

- Routers (HTTP only, ADR-020): `stats`, `deputies` (Câmara compatibility aliases), `search`, `companies`, `graph`, `people`, `authors`, `amendments`, `suppliers`, `indicators` (catalogue, rows, CSV tables, Excel workbooks and LEIA-ME texts of the ADR-024 indicator views, ADR-026, ADR-027), `meta` (+ `GET /health`). SQL/Cypher lives in the per-context query modules in `backend/app/queries/`. Contracts: `architecture/api_contracts.md`.
- One read source: the v2 tables, read model and graph projection (ADR-022 §1). The legacy read path and the `DATA_READ_SOURCE` switch were removed in P3-7.
- PostgreSQL via SQLAlchemy async + asyncpg; Neo4j via the async Python driver.
- Startup (`lifespan`) pings Neo4j and PostgreSQL, retrying connection errors (including PostgreSQL's 57P03 "starting up") with capped backoff, without a deadline by default (`STARTUP_WAIT_SECONDS=0`; a positive value sets one) — a database still booting (e.g. after a host reboot) delays startup instead of killing it; the app does not start on a non-transient error such as bad credentials, or once a positive deadline passes.
- `GET /companies/{cnpj}` (and `GET /suppliers/{id}`) degrades `in_graph` to `null` on a Neo4j outage instead of failing.
- The profile carries the Receita Federal `registry` card and `GET /companies/{cnpj}/partners` (`/suppliers/{id}/partners`) serves the QSA, both read from the PostgreSQL tables of ADR-028 (`queries/suppliers.py`, `queries/partners.py`); nothing from the registry is in Neo4j.
- No auth, no server-side caching, CORS allows `http://localhost:3000`. OpenAPI docs at `/docs`.

### Layer 3 — Data

| Store | Role | Notes |
| --- | --- | --- |
| PostgreSQL | Source of truth. **Data foundation v2 tables** (migrations 009, 011; 015: `amendment_convenio`; 017: `person_identity.photo_url`; 018: the Receita Federal registry + QSA tables `supplier_registry`, `supplier_partner`, `registry_lookup`, ADR-028; 021: `person.cpf_mask_hash`, ADR-032): `person`, `person_identity`, `mandate`, `author`, `identity_review`, `supplier`, `quota_expense`, `amendment`, `amendment_payment`, `amendment_convenio`, `dataset_partition`; **v2 read model** (migrations 012, 013, 016, 019, 022): `supplier_totals`, `person_current_mandate`, `person_totals`, the nine indicator views (ADR-024, ADR-031), `amendment_mandate`, `mandate_for_amendment()`, `legal_nature_group()`, and accent-insensitive trigram search (`pg_trgm` + `immutable_unaccent`, ADR-014). The legacy tables (`deputies`, `beneficiaries`, `amendments`, `ceap_expenses`, `sync_logs`, `company_totals`) were dropped by migration 014 (P3-7) | `architecture/database_schema.md` |
| Neo4j | Derived graph, rebuilt from PostgreSQL: the v2 projection (`:Person`, `:CollectiveAuthor`, `:Beneficiary:Supplier`, pair-aggregated `:SENT_AMENDMENT` and `:PAID_VIA_QUOTA`; P3-2), sized for AuraDB Free's 200k cap for the limited profiles. The legacy graph was removed in P3-7 | `architecture/graph_schema.md` |

There is no Elasticsearch — search is PostgreSQL (ADR-014 supersedes the earlier plan). Redis has been removed (ADR-017).

### Layer 4 — Ingestion

Separate container (`ingestion/`), plain Python + SQLAlchemy + neo4j driver + httpx. Run via `make data-v2` (`make identity`, `make ceap-v2`, `make ceaps`, `make amendments-v2`, `make graph-v2`) for the v2 tables and graph projection, or `docker compose run --rm ingestion python -m pipelines.<module>`. The legacy loaders were removed in P3-7; `retire_legacy_graph.py` (`make retire-legacy-graph`) is the one-off command that removed their graph. The ingestion container mounts host paths for HTTP JSON caching (`.cache`) and data profiles (`profiles.yaml`). **No ingestion scheduler exists.**

| Pipeline | Source | Writes |
| --- | --- | --- |
| `camara_identity_loader.py` | Câmara open-data API v2 (`/deputados?idLegislatura=N`, `/deputados/{id}`) | PG v2 `person` (with `cpf_mask_hash`, ADR-032), `person_identity` (with official photo URL, ADR-025), `mandate`, `identity_review`, `dataset_partition` (ADR-018) |
| `senado_identity_loader.py` | Senado open-data API (`/senador/lista/legislatura/{n}`, `/senador/{code}`, `/mandatos`) | PG v2 `person`, `person_identity` (with official photo URL, ADR-025), `mandate`, `identity_review`, `dataset_partition` (ADR-018) |
| `ceap_v2_loader.py` | Câmara annual ZIPs `camara.leg.br/cotas/Ano-{year}.csv.zip` | PG v2 `supplier`, `quota_expense` (`house='camara'`), `dataset_partition` (replace by year, ADR-019) |
| `ceaps_loader.py` | Senado CEAPS API (`adm.senado.gov.br .../despesas_ceaps/{year}`) | PG v2 `supplier`, `quota_expense` (`house='senado'`), `dataset_partition` (replace by year, ADR-019) |
| `cgu_amendments_loader.py` | CGU single ZIP `EmendasParlamentares.zip` (uses `siop_authors.py` module for SIOP author resolution) | PG v2 `author`, `person_identity(siop)`, `identity_review(siop)`, `supplier`, `amendment`, `amendment_payment`, `amendment_convenio`, `dataset_partition` (replace by payment year, then convênio partition, ADR-019/021/023) |
| `v2_read_model.py` | PostgreSQL (`amendment_payment`, `quota_expense`, `supplier`, `author`) | PG v2 `supplier_totals`, `person_current_mandate`, `person_totals` and nine indicator MVs, fact-orphan pruning, glued-digit and indicator-eligibility gates, reconciliation (`make read-model-v2`, ADR-022, ADR-024) |
| `v2_graph_loader.py` | PostgreSQL v2 tables and MVs | Neo4j v2 namespace (`:Person`, `:CollectiveAuthor`, `:Beneficiary:Supplier`, `[:SENT_AMENDMENT]`, `[:PAID_VIA_QUOTA]`), `dataset_partition` (`make graph-v2`, ADR-020/022) |

Data foundation v2 loaders replace partitions atomically, reconcile row counts and BRL sums against the source, and record every attempt in `dataset_partition`. The graph is written only by `v2_graph_loader` (`UNWIND` batches inside one transaction).

## Cross-cutting concerns

- **Caching:** browser only (TanStack Query). No Redis caching.
- **Errors:** API uses FastAPI's default `{"detail": ...}`; ETL failures are recorded in `dataset_partition` (`status = 'error'`).
- **Security:** no secrets in code; env vars via `.env` / Compose; no direct DB access from the browser; all data is public.
- **Idempotency:** replace-by-partition and UPSERT (`ON CONFLICT`) in PostgreSQL, a full rebuild of the Neo4j projection — loaders are safe to re-run.
- **Consistency gap:** the read-model views (`supplier_totals`, `person_current_mandate`, `person_totals`, indicator views) and the graph lag the facts until the end-of-load refresh and `make graph-v2` run (see `docs/context/status.md`).
- **Agent surface:** `frontend/public/llms.txt` documents entity ids and API routes for LLM agents.

## Full diagram

See `diagrams/all_diagrams.md` — Diagram 1 (Logical Architecture).
