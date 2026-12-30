# Cotagraph

[![CI](https://github.com/brunomelo94/cotagraph-open/actions/workflows/ci.yml/badge.svg)](https://github.com/brunomelo94/cotagraph-open/actions/workflows/ci.yml)

Cotagraph makes the spending of Brazilian federal legislators explorable. It ingests four official
open-data sources (parliamentary amendments from CGU/SIOP, the Câmara and Senado expense quotas, and
the Receita Federal company registry), resolves each deputy and senator to one identity across them,
and serves the result as searchable pages, statistical indicators and an interactive
legislator → supplier graph.

It runs locally with Docker Compose. It is a personal project, not a production service.

| Dashboard | Indicators |
| --- | --- |
| ![Dashboard: totals and amendments by type per year](docs/img/01-painel.png) | ![Indicators page with the methodological disclaimer](docs/img/02-indicadores.png) |
| **Graph explorer** | **Supplier page** |
| ![Graph of a state caucus (bancada) and the public entities and companies it sent amendments to](docs/img/03-grafo.png) | ![Supplier page with totals by source and per year](docs/img/04-empresa.png) |

## Start here

- **Ten minutes:** the [architecture tour](docs/architecture/README.md) follows one load from the source to the screen, explains the
  five decisions most worth discussing, with what each one costs, and says which files to open first.
- **One decision:** the [decision index](docs/architecture/adr/README.md) lists the 32 records by subject and shows which ones still hold.
- **Straight to the code:** [`partition_load.py`](ingestion/pipelines/partition_load.py) is the transaction every load goes through.

## Engineering highlights

- **Integrating four public sources that disagree.** Each source has its own IDs, names, formats and
  quirks (Latin-1 CSVs with line breaks inside quoted fields, a 7.5 GB monthly registry release over WebDAV, ZIPs,
  REST APIs). Loaders live in [`ingestion/pipelines/`](ingestion/pipelines/) and run as a separate
  container ([ADR-007](docs/architecture/adr/ADR-007-ingestion-separation.md)).
- **Identity resolution across houses.** One person → mandate → author model links Câmara, Senado and
  SIOP authors ([`identity_resolution.py`](ingestion/pipelines/identity_resolution.py),
  [ADR-018](docs/architecture/adr/ADR-018-person-mandate-author-identity.md)), with accent-insensitive
  match keys and the errors found along the way written down as errata
  ([ADR-011](docs/architecture/adr/ADR-011-deputy-identity-match-key-errata.md),
  [ADR-012](docs/architecture/adr/ADR-012-accent-insensitive-identity.md)).
- **Idempotent, reconciled loads.** Every load replaces one partition (source × period) in a single
  transaction, under a lock, and reconciles the stored row count and amount against what was read before it commits
  ([`partition_load.py`](ingestion/pipelines/partition_load.py),
  [ADR-019](docs/architecture/adr/ADR-019-faithful-loads-and-data-profiles.md)). Re-running a load is safe.
- **PostgreSQL as source of truth, Neo4j as a disposable projection.** The graph is rebuilt from
  PostgreSQL in one atomic transaction after each load, so it is always a consistent snapshot of a committed
  PostgreSQL state, though it can lag behind it. That single-transaction rebuild is also the scaling limit today (a 5 GiB heap for ~511k graph
  elements). Neo4j was chosen for path queries; the API currently serves one-hop neighbourhoods, and the
  trade-off is on record
  ([ADR-001](docs/architecture/adr/ADR-001-neo4j.md),
  [ADR-002](docs/architecture/adr/ADR-002-postgresql.md),
  [ADR-022](docs/architecture/adr/ADR-022-v2-switch-over-and-graph-projection.md)).
- **Privacy rules in the pipeline (LGPD).** CPFs embedded in sole-proprietor company names are masked before they
  are stored ([`cpf_mask.py`](ingestion/pipelines/cpf_mask.py)); the registry loader refuses to commit
  any CPF-like digit run; company partners are stored only with the Receita's own mask; legislator
  matching uses a keyed HMAC instead of raw digits
  ([ADR-028](docs/architecture/adr/ADR-028-rfb-registry-enrichment-and-qsa-privacy.md),
  [ADR-032](docs/architecture/adr/ADR-032-legislator-cpf-mask-hash.md)).
- **Thin API layer.** FastAPI routers only validate and delegate to per-domain query modules; domain
  errors map to HTTP status codes in one place
  ([`backend/app/queries/`](backend/app/queries/), [`main.py`](backend/app/main.py),
  [ADR-020](docs/architecture/adr/ADR-020-backend-thin-routers-query-modules.md)).
- **Decisions on record.** 32 architecture decision records in
  [`docs/architecture/adr/`](docs/architecture/adr/README.md), including the ones that were later replaced.

## Design decisions and trade-offs

| Decision | Alternative | Cost accepted |
| --- | --- | --- |
| Replace a whole partition (source × period) per load | Row-level upsert or change data capture | Rewrites unchanged rows (MVCC churn) and keeps no row-level diff between loads |
| Rebuild the Neo4j graph from PostgreSQL in one transaction | Incremental graph updates | The rebuild's memory grows with the graph; the graph lags PostgreSQL between a load and its rebuild |
| Neo4j for the graph | Recursive joins in PostgreSQL | A second store to run; the API serves one-hop neighbourhoods today, which PostgreSQL alone could do |
| Conservative identity matching: ambiguous records become a new person plus an open review row | Fuzzy matching with automatic merges | Some duplicates wait for manual review instead of a wrong merge that is hard to undo |
| No cache layer: Redis removed until a measured need ([ADR-017](docs/architecture/adr/ADR-017-remove-redis-until-needed.md)) | Keep Redis in the stack | Every request hits the databases |

Known limits: a load holds its whole partition in memory while it stages it, the graph rebuild is a
single transaction, and `GET /api/v1/meta/data-profile` reports which partitions and graph window are
loaded, but the graph pages do not yet warn when the graph is behind PostgreSQL.

## Architecture

```mermaid
graph LR
    subgraph Sources["Official open data"]
        CGU["CGU / SIOP<br/>amendments"]
        CAM["Câmara<br/>CEAP + identity"]
        SEN["Senado<br/>CEAPS + identity"]
        RFB["Receita Federal<br/>CNPJ registry"]
    end
    ETL["Ingestion container<br/>Python ETL<br/>replace-by-partition"]
    PG[("PostgreSQL 17<br/>source of truth")]
    NEO[("Neo4j 5<br/>graph projection")]
    API["FastAPI<br/>/api/v1"]
    UI["React 19 + Vite<br/>Cytoscape.js · D3"]
    CGU --> ETL
    CAM --> ETL
    SEN --> ETL
    RFB --> ETL
    ETL --> PG
    ETL -->|"rebuild from PG"| NEO
    PG --> API
    NEO --> API
    API --> UI
```

More diagrams (ERD, graph model, ETL flow, request sequences) are in
[`docs/diagrams/all_diagrams.md`](docs/diagrams/all_diagrams.md).

## Stack

| Layer | Technology |
| --- | --- |
| API | FastAPI (Python 3.13) |
| Relational store | PostgreSQL 17 |
| Graph store | Neo4j 5 (a projection rebuilt from PostgreSQL: person / collective author → supplier) |
| Frontend | React 19 + Vite + TypeScript + Tailwind CSS, Cytoscape.js for the graph, Recharts and D3 for charts |
| Ingestion | Separate Python service/container (see [ADR-007](docs/architecture/adr/ADR-007-ingestion-separation.md)) |
| Local dev | Docker Compose |

## Data scale

Full local load (P3-5 rehearsal, 2026-11; `docs/data/p3_5_rehearsal_2026-11.md`):

- 654,601 amendment payment rows, 2020–2026, all five types (~R$ 228 billion, net of reversals)
- 1,522,678 quota expense rows (Câmara + Senado), 2020–2026 (`docs/data/data_freshness_2026-11.md`)
- 2,365 people (deputies and senators of legislatures 52–57)
- 106,500 suppliers (companies, public entities, airlines, aggregates)

## Quick start

Prerequisites: Docker with Compose v2.24 or newer, `make`, Node.js 22, internet access, and about
16 GB of RAM (the full graph rebuild runs Neo4j with a 5 GB heap). The repository ships no data: the
app starts empty and fills as the loaders download from the official sources. A full `make data-v2`
downloads several GB and takes a while; `make rfb` (company registry) is a separate, larger download.

```bash
cp .env.example .env

# start Postgres, Neo4j, and the backend API
docker compose up -d

# run database migrations
make migrate

# load the data (Câmara/Senado identity, CEAP + CEAPS, amendments, then the Neo4j graph)
make data-v2
```

A `Makefile` also wraps the common commands: `make up`, `make down`,
`make migrate`, `make data-v2`, `make rfb`, `make psql`, `make neo4j-shell`, `make test`.

The frontend runs **outside** Docker:

```bash
cd frontend
npm ci
npm run dev
```

Service URLs:

| Service | URL |
| --- | --- |
| Frontend | http://localhost:3000 |
| API | http://localhost:8000 |
| OpenAPI docs | http://localhost:8000/docs |
| API health check | http://localhost:8000/health |
| Neo4j Browser | http://localhost:7474 |

## Tests

Integration tests run against real PostgreSQL and Neo4j instances, with no database mocking and only
synthetic fixtures ([ADR-009](docs/architecture/adr/ADR-009-testing-strategy.md)). One command starts a
throwaway Compose stack, runs the backend and ingestion suites, and removes the stack:

```bash
make test-isolated
```

The frontend has unit tests, UX gates across six viewport/theme combinations and accessibility checks
(Playwright + axe), plus visual regression in a separate Playwright container:

```bash
make test-frontend
make visual-compare
```

`make test-frontend` and `make visual-compare` drive a running app (`docker compose up` plus
`npm run dev`, with data loaded) and need Playwright's Chromium (`npx playwright install chromium`).
The frontend unit tests alone run with `cd frontend && npm run test:unit`.

## How it was built

I built Cotagraph by orchestrating AI coding agents (Claude Code and others). I decide what gets built
and in what order, set the rules the agents work under, and review and merge the changes; the agents
wrote most of the code. The rules live in [`CLAUDE.md`](CLAUDE.md) and the per-directory `CLAUDE.md`
files: tests first against real databases, an ADR for every architectural decision, an opt-in commit
hook that rejects a change whose docs were not updated, and a docs-consistency check in CI
([`docs/process/documentation.md`](docs/process/documentation.md)).

The first version (2023) was a Node.js/Express + MongoDB API with a Create React App client. This
version replaced it with PostgreSQL as the source of truth, the Neo4j projection, the identity model and
the test suite.

## Data sources

- [Portal da Transparência](https://portaldatransparencia.gov.br/) / SIOP — parliamentary amendments (*emendas parlamentares*)
- [Câmara dos Deputados — Dados Abertos](https://dadosabertos.camara.leg.br/) — CEAP expenses and deputy records
- [Senado Federal — Dados Abertos](https://dadosabertos.senado.leg.br/) — CEAPS expenses and senator records
- [Receita Federal — Dados Abertos do CNPJ](https://dados.gov.br/dados/conjuntos-dados/cadastro-nacional-da-pessoa-juridica---cnpj) — company registry and partners (QSA)

All data used is public, published under Brazil's access-to-information law (Lei 12.527/2011) and
open-data policy (Decreto 8.777/2016). The repository contains no data; the MIT license covers the code
only, and the data remains subject to each source's terms.

## Methodological & legal disclaimer

Cotagraph computes objective, metric-based indicators of budget concentration, recurrence, and supplier activity from official public datasets. Its outputs are statistical patterns, not accusations.

> **Aviso legal e metodológico:** os indicadores apresentados pelo Cotagraph são métricas estatísticas
> calculadas automaticamente a partir de bases públicas oficiais (Portal da Transparência/CGU, Câmara dos
> Deputados e Senado Federal). A presença de um parlamentar, órgão público ou empresa nestes indicadores
> reflete apenas padrões matemáticos de concentração, sobreposição ou recorrência de pagamentos públicos e
> **não constitui acusação, indício ou prova de irregularidade, ilegalidade ou improbidade**. Toda hipótese
> investigativa requer verificação documental primária e contraditório.

See [`docs/data/indicators_methodology.md`](docs/data/indicators_methodology.md) for the full methodology, thresholds, and privacy rules.

## License

MIT — see [LICENSE](LICENSE).
