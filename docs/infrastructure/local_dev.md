---
id: infra-local-dev
title: "Local Development Setup"
type: infrastructure
status: current
tags: [local-dev, docker, docker-compose, setup, makefile]
related: [infrastructure/free_tier_stack, process/testing_strategy, data/etl_pipeline]
created: 2026-04-07
updated: 2026-12-11
summary: "How to run the Cotagraph stack locally: Docker Compose services (PostgreSQL, Neo4j, backend, ingestion), the Vite frontend run outside Docker, ports, env vars, and Makefile targets."
---

# Local Development Setup

Verified against `docker-compose.yml`, `Makefile`, `.env.example` and
`frontend/vite.config.ts` on 2026-11-09 (P3-7).

## Prerequisites

- Docker Engine + Docker Compose v2 (Linux) or Docker Desktop (Windows with WSL2 backend recommended / macOS)
- Git
- Node.js 20+ and npm (the frontend runs outside Docker)
- Python 3.12+ only if you want to run ingestion or consistency scripts outside Docker (the containers use Python 3.13)

---

## Services and Ports

| Service | Where it runs | Host Port (default) | URL / connection | Notes |
| --- | --- | --- | --- | --- |
| React frontend | host (`npm run dev`) | `E2E_PORT` (`3000`) | http://localhost:3000 | Vite dev server; proxies `/api` and `/health` to `localhost:<BACKEND_PORT>` |
| FastAPI backend | compose `backend` | `BACKEND_PORT` (`8000`) | `http://localhost:<BACKEND_PORT>` | `uvicorn --reload`; `app/`, `alembic/`, `tests/` are bind-mounted, and `docs/` read-only (a backend test compares the indicator registry with `docs/data/indicators_methodology.md`) |
| FastAPI docs | compose `backend` | `BACKEND_PORT` (`8000`) | `http://localhost:<BACKEND_PORT>/docs` | OpenAPI UI |
| Health check | compose `backend` | `BACKEND_PORT` (`8000`) | `http://localhost:<BACKEND_PORT>/health` | Reports `neo4j`/`pg` booleans |
| PostgreSQL 17 | compose `postgres` | `PG_PORT` (`5432`) | `postgresql://cotagraph:localdev_only@localhost:5432/cotagraph` | Volume `pgdata` |
| Neo4j 5 Community (+APOC) | compose `neo4j` | `NEO4J_HTTP_PORT` (`7474`) / `NEO4J_BOLT_PORT` (`7687`) | http://localhost:7474 (Browser), `bolt://localhost:7687` | User `neo4j`, password `localdev_only`; volume `neo4jdata` |
| Ingestion | compose `ingestion` (profile `ingestion`) | — | — | Runs on demand, exits after completion |

There is no Elasticsearch service — search uses PostgreSQL `pg_trgm` (ADR-014).

---

## Makefile Targets

```bash
make up          # docker compose up -d — postgres, neo4j, backend (NOT the frontend)
make down        # docker compose down
make logs        # tail logs from all services
make migrate     # alembic upgrade head inside the backend container (-T, migrations 001–022; 014 refuses on a database whose legacy tables hold rows — see "Legacy retirement runbook (P3-7)")
make identity    # data v2: Câmara then Senado identity loaders (LEGISLATURES optional, default 52..57; first run ~2k HTTP calls, cached in ingestion/.cache; re-run if Senado returns transient HTTP 503)
make ceap-v2     # data v2: Câmara CEAP ZIPs -> quota_expense, replace by year (YEARS, default 2020..2026)
make ceaps       # data v2: Senado CEAPS JSON -> quota_expense, replace by year (YEARS, default 2020..2026)
make amendments-v2  # data v2: CGU amendments ZIP -> author, amendment, amendment_payment, amendment_convenio; replace by payment year, then convênio partition (AMENDMENT_YEARS, default 2020..2026; DATA_PROFILE, else the container default full; always load all years for full production loads; extra loader flags in AMENDMENT_ARGS, e.g. AMENDMENT_ARGS=--keep-zip or AMENDMENT_ARGS="--zip /app/.cache/cgu/EmendasParlamentares.zip")
make rfb            # data v2 (ADR-028): Receita Federal CNPJ registry + QSA of the suppliers; streams the newest monthly release (7.5 GB, one ZIP at a time through ingestion/.cache/rfb/<YYYY-MM>/; the ZIPs stay there until the load succeeds so a retry never downloads them again, so allow ≈ 8 GB free; download-bound: allow hours on a slow link) and keeps only the supplier universe; needs the suppliers loaded first; NOT part of data-v2 (RFB_SNAPSHOT=2026-10 picks a month; RFB_ARGS="--dir PATH --snapshot 2026-10" reads ZIPs already downloaded)
make read-model-v2  # data v2: prune fact-orphaned suppliers/authors, refresh MVs (supplier_totals, person_current_mandate, person_totals, 9 indicator views), reconcile, gate glued names and ineligible indicator suppliers (every v2 loader already ends with it)
make graph-v2    # data v2: rebuild Neo4j v2 graph projection (:Person, :CollectiveAuthor, :Beneficiary:Supplier, :SENT_AMENDMENT, :PAID_VIA_QUOTA) for DATA_PROFILE with 190k budget check and in-tx reconciliation; pass GRAPH_ARGS=--report to print counts across full / pix / free_tier without touching Neo4j; runs Neo4j at the larger rebuild memory (GRAPH_HEAP_MAX=5g, GRAPH_TX_MEMORY_MAX=4000m) and restores the serving sizes afterwards, even if the rebuild fails (see "Neo4j memory")
make data-v2     # identity, then ceap-v2, then ceaps, then amendments-v2, then graph-v2 (identity must come first)
make backup      # pg_dump -Fc of DB (default cotagraph) + its .fingerprint.tsv to BACKUP_DIR (from .env or default ./backups, gitignored); see "Backup and restore"
make db-fingerprint  # print DB's fingerprint (DB=cotagraph): schema version, row counts, fact money, recorded graph projection version
make restore     # DUMP=<file.dump> [RESTORE_DB=cotagraph_restore]: createdb + pg_restore into a NEW database (refuses an existing one)
make restore-serve  # [RESTORE_DB=...] [DATA_PROFILE=...]: rebuild the v2 graph from RESTORE_DB, then recreate the backend on it (`make up` points it back)
make retire-legacy-plan   # P3-7, read-only: what migration 014 would drop (relations, rows, sizes), whether its guard accepts the newest DB-*.dump, and the legacy graph retire-legacy-graph would delete
make retire-legacy        # P3-7, DESTRUCTIVE: alembic upgrade 014 with the newest $(DB)-*.dump (or LEGACY_DUMP=<file>) mounted read-only for the guard, then retire-legacy-graph; see "Legacy retirement runbook (P3-7)"
make retire-legacy-graph  # P3-7, DESTRUCTIVE: delete the legacy Neo4j graph (pipelines.retire_legacy_graph --apply); refuses while the legacy tables exist
make test        # backend pytest -v (-T, no ingestion, no frontend tests; passes on an empty migrated DB via sentinel fixtures — see process/testing_strategy.md)
make test-isolated  # backend + ingestion suites on a throwaway Compose project (unique name, no host ports, no .env needed, small Neo4j memory), removed afterwards even on failure; what validation pipelines run — see process/testing_strategy.md "Throwaway stack"
make test-frontend  # frontend: tsc --noEmit, then `npm run test:gates` (unit + missions + UX gates; needs the stack and dev server up — see process/testing_strategy.md)
make visual-baselines # run visual tests inside Docker with --update-snapshots (host port E2E_PORT, default 3000)
make visual-compare   # run visual-light and visual-dark snapshot comparisons inside Docker (host port E2E_PORT, default 3000)
make hooks            # git config core.hooksPath .githooks — enable the doc-drift commit-msg gate (docs/process/documentation.md)
make psql        # psql interactive shell inside the postgres container
make neo4j-shell # cypher-shell interactive shell inside the neo4j container (uses NEO4J_PASSWORD from .env or default localdev_only)
make health      # curl http://localhost:$(BACKEND_PORT)/health (no host Python needed)
```

---

## Environment Variables

Copy `.env.example` to `.env` (both `backend` and `ingestion` load it via
`env_file`, and Docker Compose + `Makefile` read host ports and paths from it). The template's keys:

```bash
# PostgreSQL
POSTGRES_DB=cotagraph
POSTGRES_USER=cotagraph
POSTGRES_PASSWORD=localdev_only
PG_PORT=5432

# Neo4j
NEO4J_AUTH=neo4j/localdev_only
NEO4J_URI=bolt://neo4j:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=localdev_only
NEO4J_HTTP_PORT=7474
NEO4J_BOLT_PORT=7687
# Optional Neo4j SERVING memory overrides (compose defaults shown; see "Neo4j memory" below).
# `make graph-v2` raises them for its own run only: GRAPH_HEAP_MAX / GRAPH_TX_MEMORY_MAX.
# NEO4J_HEAP_INITIAL=1g
# NEO4J_HEAP_MAX=3g
# NEO4J_PAGECACHE=768m
# NEO4J_TX_MEMORY_MAX=2600m

# Backend
BACKEND_PORT=8000
DATABASE_URL=postgresql+asyncpg://cotagraph:localdev_only@postgres:5432/cotagraph
DATABASE_URL_SYNC=postgresql://cotagraph:localdev_only@postgres:5432/cotagraph
SECRET_KEY=dev_secret_key_change_in_production

# Frontend
VITE_API_URL=http://localhost:8000

# Backups (host path; override in .env, e.g. ~/cotagraph-backups)
BACKUP_DIR=./backups

# Ingestion
DATA_PROFILE=full
# Optional local secret for keyed HMAC of legislators' 6 visible CPF digits + normalised civil name (ADR-032).
# Generate with: openssl rand -hex 32  (never commit a real secret; leave empty when not populating cpf_mask_hash)
CPF_MASK_HMAC_KEY=
```

Notes:

- `docker-compose.yml` overrides `DATABASE_URL` and `NEO4J_*`
  for the containers (the ingestion container gets a plain `postgresql://`
  URL, the backend an `postgresql+asyncpg://` one).
- `PG_PORT`, `NEO4J_HTTP_PORT`, `NEO4J_BOLT_PORT`, and `BACKEND_PORT` control
  only the published **host** ports; inside the Compose network the services
  always talk to `postgres:5432`, `neo4j:7687`, and `:8000`.
- `BACKUP_DIR` (default `./backups`, gitignored) is where `make backup` writes `.dump` files and where
  `make retire-legacy` looks for the newest one. On the owner's Windows setup, set
  `BACKUP_DIR=~/cotagraph-backups` in `.env`. (`DATA_DIR` / `CSV_PATH` and the ingestion
  `/data` mount served only the removed legacy CSV loader; P3-7 dropped them — an old `.env` line is
  harmless.)
- `VITE_API_URL` is read by `frontend/src/api/client.ts` as an optional API
  base (default: empty, i.e. same-origin `/api/v1/...` through the Vite
  proxy). The Vite config loads `BACKEND_PORT` from the repo-root `.env`
  (or the process environment, which takes precedence) so the proxy follows
  the backend's published host port; it defaults to `8000`.
- `SECRET_KEY` is read by `backend/app/config.py` but nothing uses it yet.
- `CPF_MASK_HMAC_KEY` (optional, ingestion only; ADR-032) is the local secret used to compute `person.cpf_mask_hash` (keyed HMAC-SHA256 of positions 4–9 of a deputy's CPF + normalised civil name) and match against `supplier_partner.partner_document`. Generate with `openssl rand -hex 32`, keep only in `.env` (gitignored, never committed, never passed to the public backend/frontend). Leave empty when not running homonym disambiguation; re-run `docker compose run --rm ingestion python -m pipelines.camara_identity_loader --refresh-cpf-mask` to backfill existing cached deputies or rotate the key.
- There is no read-source setting since P3-7: the API reads only v2 (ADR-022 §1;
  `architecture/api_contracts.md` § Read source). A `.env` copied from an older `.env.example` may still
  say `DATA_READ_SOURCE=…`; the backend ignores it — delete the line. An old `.env` may also still say
  `DATA_PROFILE=full`, which is the current default.
- `DATA_PROFILE` (`full` default, unchanged by P3-6: the local app is the full-graph journalism
  workbench; `free_tier` and `pix` stay selectable) is the profile `make amendments-v2` / `make graph-v2`
  use when no `--profile` is given; `ingestion/profiles.yaml` `default:` is the same value. **A deployment
  sets `DATA_PROFILE=free_tier` explicitly** in its deploy configuration (CC-6 option B). Only the graph
  differs between `free_tier` and `full` (PostgreSQL keeps every type and year in both).

### Neo4j memory

The graph rebuild (ADR-022 §3) deletes the old v2 namespace and writes the new one in **one**
transaction, so its memory grows with graph size (the old plus the new graph are both held), roughly
linearly: about 7 KiB of transaction memory per node-or-relationship. Measurements:

| Graph (`full`) | Combined size | Transaction memory |
| --- | ---: | --- |
| 2025 only | 158,241 | fails at 900 MiB, passes at 1.1 GiB (P3-5) |
| 2020–2026 with quota 2022–2026 | 464,822 – 465,668 | fails at ≤ 1.7 GiB (P3-5) and at 2,600 MiB (dev machine, 2026-11-11); passes at 2.6 GiB (P3-5, a first build, heap 3 GiB) and at **3,300 MiB with a 4 GiB heap** (dev machine, 2026-11-11) |
| 2020–2026 with quota 2020–2026 (PR A1) | **511,121** (116,633 nodes + 394,488 relationships; measured with `make graph-v2 GRAPH_ARGS=--report` on a full 2020–2026 load, 2026-11-11) | **projected ≈ 3,620 MiB** (3,300 MiB × 511,121 / 465,668, an upper bound because 3,300 MiB was not the minimum that passes; *not measured*: the validation machine capped Neo4j at a 1 GiB heap) |

**Serving vs rebuild sizes.** Serving the app and rebuilding the graph need very different memory, so
the two have separate sizes:

| | Heap | Transaction memory | Page cache | Neo4j container RSS (16 GB dev machine, `full` graph) |
| --- | ---: | ---: | ---: | --- |
| **Serving** (`docker-compose.yml` defaults, what `make up` runs) | 3 GiB | 2,600 MiB | 768 MiB | **≈ 1.5 GB** (measured 2026-11-11) |
| **Rebuild** (`make graph-v2` / `make data-v2`, `GRAPH_HEAP_MAX` / `GRAPH_TX_MEMORY_MAX`) | 5 GiB | 4,000 MiB | 768 MiB | up to **≈ 6 GB** (measured with the 5 GiB heap held while serving) |

Why not one size: with the 5 GiB heap as the always-on default, the live Neo4j grew to ≈ 6 GB while
serving, the 16 GB machine went into swap, the memory guard (`earlyoom`) killed the Vite dev server and
the app stopped loading; restarting Neo4j at the 3 GiB / 2,600 MiB sizes put it back at ≈ 1.5 GB with
everything served. So the **serving defaults stay small** and **the large size exists only while a
rebuild runs**. The rebuild size is ~10 % headroom over the projected ≈ 3,620 MiB need at the same
transaction/heap ratio (≈ 0.8) as the setting that worked at 465k (a larger heap was rejected for the
16 GB machine). Transaction memory is allocated on the heap, so the heap must stay above the pool.

**What `make graph-v2` does** (`data-v2` ends with it): it exports the rebuild sizes for the explicit
`docker compose up -d --no-deps --wait neo4j` **and** for the `docker compose run ingestion ...`
(`compose run` recreates `neo4j` from whatever env it sees when the container's config differs, so both
must see the same values — the recreate is done once, up front, and the run then finds Neo4j already
configured), and when it ends it recreates Neo4j once more with the original environment — the serving
sizes: the compose defaults, an `.env` override, or your own exported `NEO4J_HEAP_MAX` /
`NEO4J_TX_MEMORY_MAX` — on success, on a failed rebuild (the make error is the rebuild's own exit
status), and on Ctrl-C / `TERM` (shell `EXIT` trap). Neo4j restarts twice, ≈ 30 s each (the data is on
the volume). `make graph-v2 GRAPH_ARGS=--report` only reads PostgreSQL and does not resize anything.
Behaviour check (no containers: a fake `docker` on `PATH` records the sizes each call sees):
`scripts/tests/test_makefile_graph_v2.py`; the same flow was also checked by hand on a throwaway Compose
project with Neo4j capped at 1 GiB (the sizes after a failed rebuild equal the serving sizes).
During a rebuild the container peak can reach ≈ 6 GB, so on a 16 GB machine stop the frontend/backend
(or any other large process) while it runs and start them again afterwards; Neo4j is back at its small
size by then. `make restore-serve` (`--no-deps`) does **not** resize: it builds on whatever Neo4j is
running, so use `make graph-v2` for a full-size rebuild.

**The owner's first full rebuild after the 2020–2021 quota load is the real measurement** (the 511,121
figure is a projection; the validation machine capped Neo4j at a 1 GiB heap). **To raise the rebuild
sizes** (if it fails with `MemoryPoolOutOfMemoryError`), pass them on the command line instead of
editing defaults, e.g. `make graph-v2 GRAPH_HEAP_MAX=6g GRAPH_TX_MEMORY_MAX=4800m` (keep the pool at
about 0.8 × the heap or lower, and about 1.25 × the pool for the heap), and record the figure that
passed here and in `architecture/graph_schema.md`; the only alternatives are a window on `full` (an
ADR-022 amendment) or a staged rebuild (a superseding ADR). Override the **serving** sizes per machine
with `NEO4J_HEAP_INITIAL`, `NEO4J_HEAP_MAX`, `NEO4J_PAGECACHE` and `NEO4J_TX_MEMORY_MAX` (environment or
`.env`; an old `.env` value of `NEO4J_HEAP_MAX=5g` keeps Neo4j at 5 GiB while serving — delete it); a
small test stack can use `NEO4J_HEAP_MAX=1g NEO4J_PAGECACHE=512m NEO4J_TX_MEMORY_MAX=716m` and then only
builds `free_tier` graphs (the `make test-isolated` stack does exactly this; it never runs `make
graph-v2`). The deployed `free_tier` graph is sized by its budget (190,000) and the latest-year window,
not by these local defaults.

**Run `make graph-v2 GRAPH_ARGS=--report` first** after loading more years: it prints the real
combined size without touching Neo4j.

**Never commit `.env`** — it is in `.gitignore`. Use `.env.example` for the template.

---

## Ingestion data mounts

Every loader downloads its own inputs (see `data/data_sources.md`); nothing reads a host data
directory (the `/data` mount and the maintainer's local amendments CSV served only the legacy `amendments_loader`,
removed in P3-7).

The `ingestion` service mounts `./ingestion/.cache:/app/.cache` to cache identity API JSON
responses (from `http_cache.py`), redacted CEAPS JSON, the CGU ZIP, and (while `make rfb` runs) the Receita Federal ZIPs of the release being loaded under `.cache/rfb/<YYYY-MM>/` (kept until the whole `make rfb` load succeeds, so a failed run can be retried without downloading again, then deleted: the whole release is 7.5 GB, so keep ≥ 8 GB free; after an abandoned failed run, `rm -rf ingestion/.cache/rfb/<YYYY-MM>` as root). On
Linux the container runs as `root`, so files written under
`ingestion/.cache/` are root-owned on the host; to clear the cache without
`sudo`, delete them inside the container:

```bash
docker compose run --rm -T ingestion rm -rf /app/.cache/*
```

(On Windows/macOS, you can also delete `ingestion/.cache/` directly.)

It mounts `./ingestion/profiles.yaml:/app/profiles.yaml:ro` to provide data profiles config.

---

## Running ingestion

### Full dataset (all years and legislatures)

```bash
make data-v2                   # runs: make identity, make ceap-v2, make ceaps, make amendments-v2, make graph-v2
# one module directly (profile `ingestion` is activated when the service is targeted by `run`):
docker compose run --rm ingestion python -m pipelines.cgu_amendments_loader --years 2025
```

### Small-scope load (one recent year — fast local bring-up)

`make data-v2` defaults to legislatures 52–57, CEAP/CEAPS 2020–2026, and
amendments 2020–2026. On a new machine, you can load a single recent year
(`2025`) and recent legislatures (`56 57`) in ~5–6 minutes (all downloads
happen inside the container):

```bash
# 1. Identity for legislatures 56–57 (~3 min Câmara, ~1 min Senado; cached in ingestion/.cache/http).
#    If Senado returns a transient HTTP 503 that exhausts retries, simply re-run — the cache resumes.
make identity LEGISLATURES="56 57"

# 2. v2 quota, amendment, and graph projection for 2025 (or all at once: make data-v2 LEGISLATURES="56 57" YEARS=2025 AMENDMENT_YEARS=2025)
make ceap-v2 YEARS=2025
make ceaps YEARS=2025
make amendments-v2 AMENDMENT_YEARS=2025 AMENDMENT_ARGS=--keep-zip
make graph-v2
```

*(Note: subset-year `cgu_amendments_loader` runs are convenient for local
bring-up, though some SIOP authors whose mandates predate legislatures 56–57
will remain `person_unresolved`; for full production data, load all legislatures
and `AMENDMENT_YEARS="2020 2021 2022 2023 2024 2025 2026"` — see
`data/etl_pipeline.md`.)*

Order and idempotency are documented in `data/etl_pipeline.md`.

---

## Frontend

```bash
cd frontend
npm install
npx playwright install chromium   # first time only — required for Playwright gate/mission tests
npm run dev                       # http://localhost:3000
npx tsc --noEmit                  # typecheck — do NOT run plain `tsc` / `tsc -b`
```

`frontend/tsconfig.json` sets `noEmit: true` and `npm run build` runs
`tsc --noEmit && vite build`, so typechecking no longer writes `.js` files
into `frontend/src`. Stray `.js` left from older runs can still shadow
`.tsx` sources in Vite; if an edit has no effect, delete
`frontend/src/**/*.js` / `*.js.map` (gitignored) and restart `npm run dev`.
Also: `npm run typecheck`, `npm run test:unit`, `npm run test:gates` (or `make test-frontend` from repo root).

### Remote access (Tailscale, optional)

The Vite dev server accepts `*.ts.net` hosts so `sudo tailscale serve --bg 3000` gives a tailnet-only HTTPS URL; the client already uses relative `/api` and `/health` paths through the Vite proxy, so no API URL setting is needed.

### Visual baselines

Visual tests inside Docker (ensuring identical font rendering across OSes) are driven by the Makefile targets `make visual-baselines` and `make visual-compare`. See the visual testing documentation in [Testing Strategy — TDD + BDD](../process/testing_strategy.md#frontend-visual-tests-docker).

---

## Linux and Multi-Instance Notes

- **Port collisions & multiple worktrees:** If host port `5432` (or `7474`, `7687`, `8000`) is already held by another container/service, set `PG_PORT=15432` (and optionally `COMPOSE_PROJECT_NAME=cotagraph-dev`) in `.env`. No `docker-compose.override.yml` is required for ports. A worktree's `.env` / `docker-compose.override.yml` are read by every plain `docker compose` command run there: a rehearsal stack must pin its own project, files and env (`-p`, `-f`, `--env-file`) and never reuse the live app's.
- **Using `docker-compose.override.yml` (gitignored):** If you do use an override file to remap ports, note that Docker Compose *appends* `ports` lists by default; use the `!override` YAML tag (`ports: !override`) to replace the base port mapping instead of binding both ports. Volume mounts with the same target path automatically replace the base mount.
- **Root-owned cache files:** Containers run as `root`, so `ingestion/.cache/*` is root-owned on Linux. Clear it via `docker compose run --rm -T ingestion rm -rf /app/.cache/*`.
- **Playwright browser binary:** Run `cd frontend && npx playwright install chromium` once before running `make test-frontend` or `npm run test:gates`.

---

## First Run Sequence

```bash
git clone https://github.com/brunomelo94/cotagraph-open
cd cotagraph-open
cp .env.example .env
make up                        # ~30 s first time; wait for healthchecks
make migrate                   # PostgreSQL schema + v2 read model (001–022; on a fresh database 014 drops the empty legacy tables)
# Option A — small-scope self-downloading load (one year; the API reads the v2 model since P3-6):
make data-v2 LEGISLATURES="56 57" YEARS=2025 AMENDMENT_YEARS=2025
# Option B — full load (v2 2020–2026 partitions; the graph needs the free_tier window, see "Switch-over runbook"):
make backup                    # optional pg_dump into BACKUP_DIR (default ./backups)
make data-v2                   # runs: make identity, make ceap-v2, make ceaps, make amendments-v2, make graph-v2
cd frontend && npm install && npx playwright install chromium && npm run dev
# open http://localhost:3000   — dashboard
# open http://localhost:7474   — Neo4j Browser
```

How to run the test suites: `process/testing_strategy.md`.

On the full range (Option B) the `full` graph is 511,121 elements (464,822 before the 2020–2021 quota, PR A1) and its one-transaction rebuild needs an estimated ≈ 3,620 MiB of Neo4j transaction memory at most (see "Neo4j memory"); `pix` (292,770, no window) exceeds the 190,000 budget and is refused (`data/p3_5_rehearsal_2026-11.md`, `data/data_freshness_2026-11.md`). `free_tier` now carries a rolling latest-year graph window (ADR-022 amendment 2026-11-08), so on the same range its graph is one year (2025: 96,284; 2026: 85,886 with 2020–2026 loaded, measured 2026-11-11) and builds within a 1 GiB Neo4j heap; `full` and `pix` have no window. The deployed `free_tier` is set explicitly with `DATA_PROFILE=free_tier` (the code default stays `full`).

---

## Backup and restore

Rehearsed in P3-5 (`data/p3_5_rehearsal_2026-11.md`); P3-6 takes a pre-switch backup this way, and the
P3-7 legacy drop requires a fresh one (its guard checks the dump and its fingerprint) — after the drop a
restore into a new database is the only rollback. PostgreSQL is the source of truth and
Neo4j is a projection, so a backup is a PostgreSQL dump plus the **recorded graph projection version**
(the latest successful `v2_graph` row of `dataset_partition`, inside the dump and in its fingerprint);
the graph is rebuilt from the restored database, not dumped.

```bash
make backup                                   # no loader running; writes BACKUP_DIR/cotagraph-<stamp>.dump + .fingerprint.tsv
make restore DUMP=backups/cotagraph-<stamp>.dump RESTORE_DB=cotagraph_restore   # into a new database
make db-fingerprint DB=cotagraph_restore > /tmp/restored.tsv
diff backups/cotagraph-<stamp>.fingerprint.tsv /tmp/restored.tsv   # must print nothing
make restore-serve RESTORE_DB=cotagraph_restore   # rebuild the v2 graph from it (DATA_PROFILE as deployed) + backend on it
make health                                   # then run `make test` and the gates against it
make up                                       # back to POSTGRES_DB (the live database)
```

- `restore-serve` adds one `v2_graph` row to the restored database; its `persisted_rows` /
  `persisted_sum_brl` must equal the recorded version's in the backup fingerprint.
- Do not run `make migrate` against a restored database by passing `POSTGRES_DB` alone: Alembic reads
  `DATABASE_URL_SYNC` first (from `.env`), which still names the live database. A dump of the current
  head needs no migration.
- A dump taken before the P3-7 drop restores at revision 013 with the legacy tables; the current backend
  serves it (it reads only v2). `make migrate` on such a copy stops at 014 (its legacy tables hold rows)
  unless you retire them again with `make retire-legacy`.
- `restore` never overwrites: `createdb` fails if `RESTORE_DB` exists. Drop a rehearsal copy with
  `docker compose exec -T postgres dropdb -U cotagraph cotagraph_restore` when done.
- Rehearsal timings (2026-11-08, this machine): the 2020–2026 database dumps to 139 MB in ≈ 9 s and
  restores in ≈ 22 s with an identical fingerprint.

---

## Switch-over runbook (P3-6)

Done (PR #31, 2026-11-08): the `DATA_READ_SOURCE` default moved from `legacy` to `v2`, legacy writes
stopped (CC-4 option B) and the rollback was a flag flip. Since P3-7 there is no flag and no legacy
data: the backup and smoke steps below still apply to any deploy, the rollback is the restore in the
legacy retirement runbook.

1. Load and verify the v2 data: `make data-v2 DATA_PROFILE=free_tier` for a deployment (its graph is
   limited to the rolling latest-year window; PostgreSQL keeps every year; the default stays `full` for
   the local app). It must end with `v2_graph projection ok` — the budget check (190,000) refuses an
   oversized graph before touching Neo4j. A local machine that builds the `full` profile needs the
   Neo4j memory above.
2. Backup with no loader running: `make backup` (custom-format `pg_dump` plus `.fingerprint.tsv`, in
   `BACKUP_DIR`). Keep the file name, and note the last line of the fingerprint,
   `graph_projection_version` — the recorded graph projection version (id, profile, entities, BRL) a
   rebuilt graph is compared with.
3. Deploy: pull the release, `make migrate`, set `DATA_PROFILE=free_tier` for a deployment, then
   `make graph-v2` if the data changed, and recreate the backend: `docker compose up -d --no-deps backend`.
   Open browser tabs keep the old UI until their 5-minute `/meta/data-profile` cache expires or a reload.
4. **Smoke checks** (all must pass; keep the output):
   `docker compose exec -T backend python - < backend/scripts/switch_smoke.py` prints one line per check
   and exits 1 on any failure (including a database still unreachable after `STARTUP_WAIT_SECONDS`, 60 s
   by default for this script): `/health` reports both databases; the current URLs answer — deputy detail
   and amendments (`/deputies/{camara_id}`), company by CNPJ (`/companies/{cnpj}`), graph top spenders and
   `/graph/expand/deputy_{camara_id}`, search, stats; `/meta/data-profile` shows the `graph_profile`, the
   newest loaded amendment year and **every loaded amendment type**; and the **senator correctness
   smoke**: a senator who never sat in the Câmara has role `senator`, the UF of the current Senado
   mandate, and amendment and quota totals equal to a recount from the fact tables (not from the
   `person_totals` view), with all quota money in the Senado column.
5. `make test` (backend) and, from `frontend/`, `npm run test:gates -- --workers=1` (one browser suite
   at a time) with `BACKEND_PORT`/`E2E_PORT` of the stack under test. Regenerate the Docker visual
   baselines with `make visual-baselines` on the maintainer's dataset (they are not part of `test:gates`).

---

## Legacy retirement runbook (P3-7)

Drops the frozen legacy tables (`company_totals`, `amendments`, `ceap_expenses`, `deputies`,
`beneficiaries`, `sync_logs`; migration 014) and the legacy Neo4j graph (`retire_legacy_graph`), ADR-022
CC-4 option B. **Destructive**: migration 014's downgrade recreates the empty structure only, so after it
rollback is **restore-from-backup into a new database and redeploy**. Merging the P3-7 release and running
this on real data are separate, explicit decisions, taken only after the verified v2 refresh. Nothing
runs it automatically: not app start, not `make data-v2`; `make migrate` on a database with legacy rows
stops at 014 with the guard's refusal.

**Order for the live data (mandatory)**

1. **Verified v2 refresh first** (the "one verified v2 refresh" CC-4 requires): `make data-v2` (or its
   steps) on the stack being retired, ending with `v2_graph projection ok` and every new
   `dataset_partition` row `ok`; then the smoke checks (`switch_smoke.py`, all green) and, for the live
   app, a look at the pages. Do not continue on a failed or partial refresh.
2. **Fresh backup**, with no loader running: `make backup`. Rehearse its restore now (it is the rollback):
   `make restore DUMP=<that dump> RESTORE_DB=cotagraph_restore`, `make db-fingerprint DB=cotagraph_restore`
   must equal the dump's `.fingerprint.tsv`, then drop the copy.
3. **Plan**: `make retire-legacy-plan` prints every legacy relation with its rows and size, whether the
   guard accepts the newest `$(DB)-*.dump` in `BACKUP_DIR`, and the legacy graph (nodes, relationships,
   constraints) with the v2 counts it keeps. Its graph half reports "the legacy PostgreSQL relations still
   exist" until step 4 — expected.
4. **Drop**: `make retire-legacy` — on the maintainer's live app add `LEGACY_DROP_ALLOW_LIVE=1` (see the guard
   below), e.g. `LEGACY_DROP_ALLOW_LIVE=1 make retire-legacy`. It runs `alembic upgrade 014` in a one-off
   backend container with the dump's directory mounted read-only at `/backups`, which prints what it drops
   and drops it in one transaction, then `make retire-legacy-graph`, which deletes the legacy graph in
   batches and checks the v2 projection counts did not move.
5. **Verify**: `make retire-legacy-plan` now says "nothing to drop" and shows zero legacy nodes;
   `make db-fingerprint` shows `alembic_version 014` and no legacy relation; `switch_smoke.py`,
   `make test` and the gates pass. Delete any `DATA_READ_SOURCE` line from `.env`. Keep the pre-drop dump.

**The guard** (`backend/app/legacy_retirement.py`, used by migration 014; mirrored in
`pipelines/retire_legacy_graph.py`)

| Check | Refuses unless | Override (throw-away stacks / the decided live run) |
| --- | --- | --- |
| Backup | every legacy relation is empty (a fresh stack), or `LEGACY_DROP_BACKUP` (set by `make retire-legacy`) names a custom-format dump (`PGDMP`) at most `LEGACY_DROP_BACKUP_MAX_AGE_HOURS` (default 24) old whose `.fingerprint.tsv` equals this database now (same `alembic_version`, same row count for every listed table and view) | `LEGACY_DROP_SKIP_BACKUP_CHECK=1` |
| Live-looking target | the database is not named `cotagraph` (the app's default, used by the maintainer's live app) or holds no real (non-`ZZTEST`) data | `LEGACY_DROP_ALLOW_LIVE=1` |
| Order (graph step) | the legacy PostgreSQL relations are gone (014 ran with its guard) | `LEGACY_DROP_SKIP_BACKUP_CHECK=1` |

A refusal changes nothing (the migration's transaction rolls back before any drop; the graph command
raises before any delete) and lists every reason. Rehearsal stacks should use their own database name
(`POSTGRES_DB`) and project; the live-looking check is the backstop, not the isolation.

**Rollback after the drop** — restore the pre-drop dump into a new database and redeploy:
`make restore DUMP=<pre-drop dump> RESTORE_DB=cotagraph_restore`; its `make db-fingerprint` must equal
the dump's fingerprint; `make restore-serve RESTORE_DB=cotagraph_restore` rebuilds the v2 graph from it
and recreates the backend on it (point `POSTGRES_DB` at it in `.env` to keep it). The restored copy is
at revision 013 with the legacy tables, and the current release serves it from v2. Serving the legacy
read path again would mean redeploying a pre-P3-7 release (the P3-6 merge, `668e66a`) with
`DATA_READ_SOURCE=legacy` and rebuilding its legacy graph with that release's loaders
(`ALLOW_LEGACY_WRITES=1`).

**Rehearsed** on an isolated stack in P3-7 (`context/status.md`): the 2025 rehearsal database (legacy
and v2), a v2 refresh, `make backup`, the plan, `make retire-legacy`, the backend and ingestion suites and
the gates on the dropped schema, and the restore of the pre-drop dump into a new database with an
identical fingerprint.
