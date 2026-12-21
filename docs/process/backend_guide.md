---
id: process-backend-guide
title: "Backend Guide — How Everything Wires Together"
type: process
status: current
tags: [backend, fastapi, sqlalchemy, neo4j, alembic, learning]
updated: 2026-12-11
summary: "Practical explanation of how the backend works: request flow, models, database connections, migrations, and why each library was chosen."
---


> **Layering (ADR-020, applied in P3-3):** routers are HTTP-only (validate params, call a query
> function, return its result); all SQL/Cypher lives in `backend/app/queries/`: the per-context
> modules `people.py`,
> `authors.py`, `amendments.py`, `quota.py`, `suppliers.py`, `partners.py`, `search.py`, `graph.py`, `stats.py`,
> `meta.py`, `external_links.py` (Portal/TransfereGov URL builders, ADR-023 §5), and the shared
> `entity_ids.py` (one parser for public ids) and `errors.py`
> (`NotFound` → 404 and `InvalidEntityId` → 400, mapped once in `main.py`). v2 query functions
> return Pydantic models that are the response contracts. There is one read source, v2 (the legacy
> read path, `queries/legacy.py`, the ORM models and `DATA_READ_SOURCE` were removed in P3-7) — see
> `architecture/api_contracts.md` § Read source. Snippets below that show SQL in a router illustrate
> SQLAlchemy usage; in this repo that SQL now lives in the query modules.
>
> **Person photos (ADR-025):** `queries/people.py` owns the one rule for a person's official photo URL (`photo_url_sql` for SQL readers, `photo_urls` for the Neo4j-backed ones: the current mandate's house wins); list, detail, search, supplier payers, graph expansion and top spenders all call it, so a new person-shaped response adds `photo_url` through it instead of re-deriving the rule.

# Backend Guide — How Everything Wires Together

This document explains the backend from the ground up. It assumes you know Python but may not know FastAPI, SQLAlchemy, or Neo4j. Every concept is tied to real code in this repo.

---

## The Big Picture

A request comes in, hits a router function, which gets database connections injected, runs queries, and returns data. That's it.

```
HTTP Request
    ↓
FastAPI (app/main.py)         ← routes registered here
    ↓
Router function (HTTP only)   ← app/routers/{stats,deputies,graph,search,companies,people,authors,amendments,suppliers,meta}.py
    ↓
Dependency injection          ← app/dependencies.py supplies db sessions and the Neo4j session
    ↓
Query function                ← app/queries/<context>.py (plain async functions, typed results)
    ↓
SQLAlchemy (PostgreSQL)        ← v2 tables + supplier_totals / person_current_mandate / person_totals
Neo4j driver                  ← graph queries: relationships, paths
    ↓
HTTP Response (JSON)
```

---

## FastAPI

FastAPI is the web framework. It handles routing, request parsing, and response serialization.

**Why FastAPI over Flask/Django?**
- Async-native — our DB drivers (asyncpg, neo4j async) need `async/await`
- Auto-generates OpenAPI docs at `/docs` for free
- Dependency injection built in (explained below)

**How a route works:**

```python
# app/routers/stats.py
@router.get("/summary")
async def stats_summary(db: AsyncSession = Depends(get_db)):
    return await stats.summary(db)          # app/queries/stats.py runs the SQL
```

- `@router.get("/summary")` — registers this function to handle `GET /summary`
- `async def` — this function is async so it doesn't block while waiting for the DB
- `db: AsyncSession = Depends(get_db)` — FastAPI calls `get_db()` and injects the result
- The return value is automatically serialized to JSON

**Routers vs the main app:**

`main.py` is the entry point. Routers are groupings of related endpoints. You register each router with a prefix:

```python
# app/main.py
for module in (stats, deputies, graph, search, companies, people, authors, amendments, suppliers, meta):
    app.include_router(module.router, prefix="/api/v1")
```

So `/summary` defined in `stats.router` becomes `/api/v1/stats/summary` after the prefix chain
(`/api/v1` from main + `/stats` from the router prefix + `/summary` from the route).

---

## Dependency Injection — How DB Connections Get Into Routes

This is the most important pattern to understand.

`Depends(get_db)` tells FastAPI: "before calling this route function, call `get_db()` and pass the result as `db`." FastAPI also handles cleanup after the request finishes.

```python
# app/dependencies.py

async def get_db() -> AsyncGenerator[AsyncSession]:
    async with async_session() as session:
        yield session          # ← session is alive here (during the request)
                               # ← after yield, the `async with` closes the session
```

This is a generator function. `yield` is the point where FastAPI calls your route. Everything after `yield` runs as cleanup when the request is done. The `async with` block ensures the session is closed even if the route raises an exception.

Same pattern for Neo4j:

```python
async def get_neo4j():
    async with neo4j_driver.session() as session:
        yield session
```

The driver is a module-level singleton (created once when the module loads). Each request gets a fresh *session* from the driver's connection pool — like checking out a connection, using it, and returning it.

---

## PostgreSQL + SQLAlchemy

### Why SQLAlchemy?

Raw SQL works, but SQLAlchemy gives you:
- Parameter binding (no string-formatted SQL) and row mapping
- Composable query building — add filters without string concatenation
- Connection pooling
- Async support via `asyncpg`

The stack is: **SQLAlchemy Core** (`text()` queries) → **asyncpg** → **PostgreSQL**.
SQLAlchemy translates your Python queries to SQL. asyncpg sends that SQL to Postgres over the wire asynchronously.

### No ORM models

The backend has no ORM model classes: the legacy ones (`app/models.py`) went with the legacy tables in
P3-7. Every query module runs hand-written SQL with `sqlalchemy.text(...)` against the v2 tables and
the materialised views migrations 012/013/016/019/022 create (`supplier_totals`, `person_current_mandate`,
`person_totals`, and the nine indicator views), refreshed by the ingestion loaders, not by the API. The schema lives in the
migrations (`architecture/database_schema.md`).

```python
# app/queries/stats.py (shape of every query module)
_SUMMARY = text("SELECT count(*) AS suppliers, coalesce(sum(total_brl), 0) AS total FROM supplier_totals")

async def summary(session: AsyncSession) -> StatsSummary:
    r = (await session.execute(_SUMMARY)).one()
    ...
```

Bind values with `:name` parameters (`text("... WHERE person_id = :p")`, `{"p": person_id}`); write a
cast as `CAST(:n AS regclass)`, not `:n::regclass` (the `::` confuses the bind-parameter parser).

`.all()` on the result is important — it eagerly loads all rows into memory and closes
the server-side cursor. Forgetting it and iterating lazily can leave connections in a dirty state.

### Sessions

A session tracks the database connection for one logical unit of work (one request). It has:
- A connection from the pool
- A transaction (started automatically on first query)

For read-only endpoints like ours, we never explicitly commit — the session just closes.
For write endpoints, you'd `await session.commit()` before the response goes out.

---

## Neo4j + the Graph Driver

### Why Neo4j alongside PostgreSQL?

PostgreSQL is great for tabular data and aggregates. But "which parliamentarians share the same
suppliers?" is a graph traversal — it involves following edges. In SQL this needs multiple
self-joins that get slow fast. In Neo4j it's one Cypher query.

Our graph is the v2 projection, rebuilt from PostgreSQL: `:Person`, `:CollectiveAuthor` and
`:Beneficiary:Supplier` nodes, with one pair-aggregate `SENT_AMENDMENT` (author → supplier) and one
`PAID_VIA_QUOTA` (person → supplier) relationship per endpoint pair. Only graph-eligible suppliers are
nodes (CC-2), and a limited profile may hold only the latest year (CC-6). Traversing 2 hops from a
person gives their suppliers *and* everyone who shares them. See `architecture/graph_schema.md`.

### The Driver and Sessions

```python
# app/dependencies.py
neo4j_driver = AsyncGraphDatabase.driver(
    settings.neo4j_uri,
    auth=(settings.neo4j_user, settings.neo4j_password),
)
```

The driver is created once. It manages a connection pool to Neo4j. Each request opens a session
from the driver, runs Cypher, and closes the session — same lifecycle as a SQLAlchemy session.

### Writing Cypher

Cypher is Neo4j's query language. It looks like ASCII art of a graph:

```cypher
-- "find all people and sum the amendment money they sent"
MATCH (p:Person)-[r:SENT_AMENDMENT]->(s:Supplier)
RETURN p.name, sum(r.value_brl) AS total
ORDER BY total DESC LIMIT 20
```

- `(p:Person)` — a node with label `Person`, bound to variable `p`
- `-[r:SENT_AMENDMENT]->` — a directed relationship of type `SENT_AMENDMENT`, bound to `r`
- `(s:Supplier)` — the target node
- Properties are accessed with dot notation: `p.name`, `r.value_brl`

In Python:

```python
result = await neo4j.run(
    "MATCH (p:Person)-[r:SENT_AMENDMENT]->(s:Supplier) "
    "RETURN p.name, sum(r.value_brl) AS total ORDER BY total DESC LIMIT $limit",
    limit=20
)
records = await result.data()   # list of dicts
```

`$limit` is a parameter — always use parameters, never string-format values into Cypher
(same SQL injection risk).

### APOC

APOC is a plugin that adds utility procedures to Neo4j. No API endpoints currently use it. The
endpoint the UI uses, `GET /graph/expand/{entity_id}`, is plain Cypher: one hop, one
aggregated edge per neighbour, bounded by `limit` and optionally filtered by `max_payers`
(read from the supplier node's `payer_count`, ADR-015).

---

## Alembic — Database Migrations

### What is a migration?

A migration is a versioned script that changes the database schema. When you add a column,
create a table, or add an index, you write a migration — not SQL you run by hand.

**Why not just run SQL manually?**  
Because every environment (local, staging, production) needs to apply the same changes in
the same order. Migrations make this reproducible and trackable in git.

### How Alembic works in this project

```
backend/
  alembic/
    versions/
      001_initial_schema.py                      ← legacy deputies, beneficiaries, municipalities, amendments, sync_logs (dropped by 008/014)
      002_ceap_expenses.py                       ← legacy ceap_expenses (dropped by 014)
      003_text_search_extensions.py              ← pg_trgm / unaccent extensions
      004_company_totals.py                      ← legacy company_totals materialised view (dropped by 014)
      005_company_totals_names_perf.py           ← faster names CTE
      006_immutable_unaccent_search.py           ← immutable_unaccent() + trigram indexes
      007_company_totals_money_dominant_name.py  ← money-dominant company name, sentinel CNPJ excluded
      008_drop_municipalities.py                 ← drop unused municipalities table
      009_data_foundation_v2.py                  ← data foundation v2 (phase 1): person, person_identity, mandate, author, identity_review, supplier, quota_expense, dataset_partition
      010_mask_cpf_in_names.py                   ← mask CPFs embedded in legacy supplier/beneficiary names, refresh company_totals
      011_amendments_v2.py                       ← amendments v2 (phase 2): author -> person + house (ADR-021), supplier beneficiary attributes, amendment, amendment_payment, seed 'S/I' author
      012_v2_read_model.py                       ← v2 read model (P3-1, ADR-022): mandate_for_amendment() + amendment_mandate view, supplier_totals / person_current_mandate MVs, display-name and graph-eligibility functions, indicated-by index
      013_person_totals.py                       ← person_totals MV (P3-5 m2): a person's signed amendment + quota money, read by list/profile/search
      014_drop_legacy_tables.py                  ← P3-7 legacy retirement, DESTRUCTIVE: drops company_totals + the five legacy tables; guarded by app/legacy_retirement.py (fresh matching backup, not the live DB); downgrade = empty structure only
      015_amendment_convenio.py                  ← amendment_convenio (ADR-023): CGU convênio rows, agreement values, derived convenente match
      016_indicator_views.py                     ← concentration and recurrence indicators (PR A5, ADR-024): 7 materialised views, legal_nature_group(), indicator_amendment_flow
    env.py                    ← tells Alembic how to connect (forces the sync `postgresql+psycopg2://` driver)
  alembic.ini                 ← config (points to the versions folder)
```

Each migration file has two functions:
- `upgrade()` — applies the change (add table, column, index)
- `downgrade()` — reverses it

Alembic tracks which migrations have run in a `alembic_version` table in your DB.

### Common commands

```bash
# Run all pending migrations (bring DB to latest)
docker compose exec backend alembic upgrade head

# Roll back one migration
docker compose exec backend alembic downgrade -1

# See migration history
docker compose exec backend alembic history

# See current version applied to DB
docker compose exec backend alembic current

# New, hand-written migration (there are no models to autogenerate from)
docker compose exec backend alembic revision -m "add column X to table Y"
```

### The workflow when you change the schema

1. `alembic revision -m "describe the change"`, then rename the file and set `revision` /
   `down_revision` to the hand-numbered scheme (`"001"` … `"014"`).
2. Write `upgrade()` and `downgrade()` by hand (`op.create_table`, `op.execute` for views, functions
   and indexes). `env.py` has no `target_metadata`, so autogenerate is off.
3. If ingestion writes the table, mirror it in `ingestion/pipelines/v2_schema.py` (SQLAlchemy Core).
4. `alembic upgrade head`, add a `tests/test_migration_NNN.py`, update `architecture/database_schema.md`
   ("Current head").
5. Commit the migration, the mirror and the docs together. A destructive migration needs a guard and a
   runbook (see migration 014 and `infrastructure/local_dev.md`).

---

## Cache

No cache layer (ADR-017). Redis was removed from the running stack. Reintroduce only with a measured caching need.

---

## The Lifespan — Startup and Shutdown

```python
# app/main.py
@asynccontextmanager
async def lifespan(app: FastAPI):
    async with lifespan_connections():
        yield
```

FastAPI calls the lifespan context when the app starts and when it shuts down.
`lifespan_connections()` (in `dependencies.py`) runs a test query against each database on
startup. A transient connection error (Neo4j `ServiceUnavailable`/retryable driver errors,
PostgreSQL refused or still starting) is retried by `wait_until_ready()` with exponential backoff
(1 s, 2 s, 4 s … capped at 10 s), logging one `<db> not ready (attempt N: …); retrying in Ns` line
per attempt. PostgreSQL's "database system is starting up" rejection (SQLSTATE 57P03, asyncpg
`CannotConnectNowError`) counts as transient. By default (`STARTUP_WAIT_SECONDS=0`,
`Settings.startup_wait_seconds`) it waits without a deadline; a positive value gives up after that
many seconds. This covers the host-reboot race: Docker restarts containers by restart policy without honouring
compose `depends_on`, and the Neo4j healthcheck probes HTTP (7474), which can answer before Bolt
(7687) does. Under `uvicorn --reload` a failed startup only kills the worker while the container
stays Up, so an unbounded wait is the default. If the error is not transient (bad credentials), or a
positive deadline passes, the app refuses to start instead of silently serving errors.
On shutdown it cleanly closes all connections.

After startup, `GET /health` (defined in `main.py`, outside `/api/v1`) re-checks both databases (PostgreSQL and Neo4j) and
returns `{"status": "ok" | "degraded", "neo4j": bool, "pg": bool}`.

This is how you know at deploy time whether your DB credentials and network config are correct.

---

## How a Real Request Flows — End to End

`GET /api/v1/deputies?party=PT&limit=5`

1. FastAPI matches the path to `list_deputies` in `app/routers/deputies.py`
2. It reads `party=PT` and `limit=5` from the query string
3. It calls `get_db()` (opens an `AsyncSession` from the pool)
4. `list_deputies` delegates to `people.list_people` (the Parlamentares list, CC-1) to run the queries
5. The query function runs the count and paginated select, returning formatted rows
6. `people.as_deputy_page` reshapes it to the compatibility list (`{"total": ..., "items": [...]}`, `state` = `uf`)
7. FastAPI serializes to JSON and sends the HTTP response
8. The `async with async_session()` block in `get_db` exits, closing the session
9. The connection returns to the pool, ready for the next request

---

## File Map

| File | What it does |
|------|-------------|
| `app/main.py` | Creates the FastAPI app, registers routers, lifespan, domain error handlers |
| `app/config.py` | Reads env vars into a `Settings` object (pydantic-settings) |
| `app/dependencies.py` | Creates engine/driver; defines `get_db`, `get_neo4j`, `lifespan_connections` |
| `app/legacy_retirement.py` | Guard of migration 014 (P3-7): what it drops, fresh-matching-backup and live-database checks; `python -m app.legacy_retirement` = `make retire-legacy-plan` |
| `app/routers/stats.py` | `GET /api/v1/stats/summary` |
| `app/routers/deputies.py` | Câmara compatibility aliases: deputy list, detail, amendments and CEAP endpoints answered from the person |
| `app/routers/graph.py` | Top-spenders, `/graph/expand/{entity_id}` (bounded one-hop) |
| `app/routers/search.py` | `GET /api/v1/search` — universal typed search (ADR-006, ADR-014) |
| `app/routers/companies.py` | `GET /api/v1/companies/{cnpj}` (incl. `in_graph`) and `/companies/{cnpj}/payers` |
| `app/routers/people.py` | `GET /api/v1/people` (list), `/people/{id}`, `/people/{id}/amendments`, `/people/{id}/quota` |
| `app/routers/authors.py` | `GET /api/v1/authors/{id}`, `/authors/{id}/amendments` |
| `app/routers/amendments.py` | `GET /api/v1/amendments/{code}` — one amendment with its convênios and official-portal links (ADR-023) |
| `app/routers/indicators.py` | `GET /api/v1/indicators` (catalogue), `/indicators/{code}` (filtered rows), `/indicators/{code}/export.csv` and `/indicators/{code}/{row_key}/evidence.csv` — the CSV tables (ADR-024) —, `/indicators/{code}/export.xlsx` and `/indicators/{code}/{row_key}/evidence.xlsx` — the same tables as Excel workbooks (ADR-027) — and `/indicators/{code}/leia-me.txt`, `/indicators/{code}/{row_key}/leia-me.txt`, the LEIA-ME provenance texts next to them (ADR-026) |
| `app/indicator_csv.py` | The indicator downloads (ADR-026): the CSV as a pure table (UTF-8 BOM, `;`, decimal comma, header on line 1, pt-BR per-indicator columns, formatted CNPJ / amendment code / dates, formula-injection guard), the LEIA-ME as blocks rendered to text (rule, filters, sources, load dates, how to open, disclaimer) and the file names; formatting only, no SQL. A column is a `Column(header, kind, get)` shared by the CSV and the Excel file |
| `app/indicator_xlsx.py` | The indicator Excel downloads (ADR-027): the CSV's columns as typed cells of sheet "Dados" (numbers with `"R$" #,##0.00`, dates, CNPJ and amendment codes as text, bold frozen header, autofilter, widths) and the LEIA-ME blocks as sheet "Sobre este arquivo"; `openpyxl` (pinned, write-only mode); formatting only, no SQL |
| `app/indicator_labels.py` | The pt-BR labels of the enums the downloads show (legal-nature group, author kind, house, amendment type, payment path); parity is covered by backend API tests and Playwright gates |
| `app/routers/suppliers.py` | `GET /api/v1/suppliers/{id}`, `/suppliers/{id}/payers`, `/suppliers/{id}/partners` (the Receita QSA, ADR-028); `routers/companies.py` has the CNPJ aliases of the three |
| `app/routers/meta.py` | `GET /api/v1/meta/data-profile` |
| `app/routers/params.py` | Shared query/path param types (bounded `IdPath`, `YearQuery`, `AmendmentCodePath`, `IndicatorCodePath`, `RowKeyPath`) |
| `app/queries/` | Per-domain query modules (ADR-020): `people.py`, `authors.py`, `amendments.py`, `quota.py`, `suppliers.py` (the profile with its `RegistryCard`, payers), `partners.py` (the QSA of a supplier, ADR-028), `search.py`, `graph.py`, `stats.py`, `meta.py`, `entity_ids.py` (prefixed id parser), `indicators.py` (the indicator registry mirroring `data/indicators_methodology.md`, the rows, the evidence and the provenance of the exports, ADR-024), `external_links.py` (the one home of every Portal da Transparência / TransfereGov URL builder, pure functions, ADR-023 §5) and `errors.py` (domain errors) |
| `alembic/versions/` | Versioned DB migration scripts (001–022; 020 skipped because 021 merged first) |
| `tests/conftest.py` | Test client and DB override (NullPool) |
| `tests/test_*.py` | Integration tests per router/endpoint group, against the real local DBs |
| `tests/v2_sentinels.py` | v2 sentinel scenario (persons, mandates, authors, suppliers, facts in 2099) behind the session fixture `v2_world` (`conftest.py`), which refreshes the read model and guards real v2 rows |
| `tests/indicator_world.py` | Indicator sentinel world (migrations 016, 019 and 022, ADR-024, ADR-031) seeded on top of `v2_sentinels` (the `rc_*` suppliers and their `TEST-2099-10` registry rows are the `inicio_recente` cases; the `dc_*` suppliers, their QSA rows and one convênio are the `dirigente_comum` cases); its module-scoped fixture `iw` is in `conftest.py` and serves `test_migration_016`, `test_migration_019`, `test_migration_022` and `test_indicators_api` |

Full endpoint contracts: `architecture/api_contracts.md`.
