---
id: process-cicd-pipeline
title: "CI/CD Pipeline — GitHub Actions"
type: process
status: planned
tags: [cicd, github-actions, deployment, testing, branch-strategy]
related: [architecture/adr/ADR-008-free-tier-cloud, infrastructure/deployment, process/testing_strategy]
created: 2026-04-07
updated: 2026-12-21
summary: "Branch conventions in use today, the built CI workflow (`ci.yml`: backend, ingestion and frontend suites; runs only while the repository is public) and the planned CD (Cloud Run + Vercel on merge to master) and scheduled ETL."
---

# CI/CD Pipeline — GitHub Actions

> **Status (2026-12-21):** two workflows exist. `docs-consistency.yml` runs the
> docs check on every PR. `ci.yml` runs `make test-isolated` (backend and
> ingestion against a throwaway PostgreSQL + Neo4j stack) and the frontend
> typecheck, build and unit tests on PRs and pushes to `master`; its jobs are
> skipped while the repository is private, so the project stays at $0/month.
> The backend and ingestion suites use synthetic sentinel fixtures on an
> empty database, so CI needs no seed data. The `ci.yml` design under
> "Planned workflows" below is the earlier plan; CD, ETL and keepalive remain planned.

## Branch Strategy (in use)

| Branch | Purpose |
| --- | --- |
| `master` | Default/integration branch (not `main`). |
| `feat/*` | Feature branches. |
| `fix/*` | Bug-fix branches. |
| `chore/*` | Maintenance (deps, docs, infra). |
| `design/*` | Design specs and implementation plans before code. |

`master`'s history is linear (no merge commits). While the repository is private
`ci.yml` is skipped, so only the docs check gates a merge. The merge state of open branches is tracked in
`context/status.md`.

---

## Planned workflows

### `.github/workflows/ci.yml` — on every PR to `master`

Constraints the design must respect:

- Backend and ingestion tests need **real PostgreSQL 17 + Neo4j 5 (APOC)**
  — no mocks. In CI that means `services:` containers, migrated with
  `alembic upgrade head` (001–022; see `architecture/database_schema.md`). Many backend tests assert against the
  real dataset (e.g. specific CNPJs), so CI also needs a seed strategy (a
  fixture dataset or test rewrites) before they can pass on an empty database.
- The backend test dependencies are the `test` extra in
  `backend/pyproject.toml` (`pip install -e "backend/[test]"`); there is no
  `dev` extra and no ruff/mypy configuration yet.
- The frontend has no `type-check` or `test` npm script; typecheck with
  `npx tsc --noEmit` (never plain `tsc -b` — see `infrastructure/local_dev.md`).
- There is no frontend Dockerfile; only `backend/` and `ingestion/` build images.
- Path filters should use `on.pull_request.paths` or a paths-filter action
  (`github.event.pull_request.changed_files` is a count, not a list).

```yaml
name: CI
on:
  pull_request:
    branches: [master]

jobs:
  backend:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:17
        env: { POSTGRES_DB: cotagraph, POSTGRES_USER: cotagraph, POSTGRES_PASSWORD: localdev_only }
        ports: ["5432:5432"]
      neo4j:
        image: neo4j:5-community
        env: { NEO4J_AUTH: neo4j/localdev_only, NEO4J_PLUGINS: '["apoc"]' }
        ports: ["7687:7687"]
    env:
      DATABASE_URL: postgresql+asyncpg://cotagraph:localdev_only@localhost:5432/cotagraph
      NEO4J_URI: bolt://localhost:7687
      NEO4J_PASSWORD: localdev_only
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: '3.13' }
      - run: pip install -e "backend/[test]" psycopg2-binary
      - working-directory: backend
        run: alembic upgrade head
      # TODO: seed data the backend tests depend on
      - working-directory: backend
        run: python -m pytest tests/

  frontend:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with: { node-version: '20' }
      - run: npm ci
        working-directory: frontend
      - run: npx tsc --noEmit
        working-directory: frontend
```

### `.github/workflows/deploy.yml` — on push to `master`

See `infrastructure/deployment.md` for the Cloud Run deploy step and the
gaps (CORS, `--reload` in the image, migrations) that must be closed first.
The frontend needs no job: Vercel's GitHub integration deploys `master`.

### `.github/workflows/etl.yml` — scheduled ETL

See `infrastructure/deployment.md` → "ETL in Production". Loaders run in
module mode (`python -m pipelines.<module>` from `ingestion/`): identity, then
the v2 quota and amendment loaders, then `pipelines.v2_graph_loader` (ADR-022).
Every loader downloads its own inputs, so the workflow needs no local file.

---

## Path Filters — Saving CI Minutes

| Changed path | Jobs that should run |
| --- | --- |
| `backend/**` | backend |
| `frontend/**` | frontend |
| `ingestion/**` | ingestion tests (to be added; same DB services as backend) |
| `docs/**` | nothing |
| push to `master` | deploy |

---

## Secrets Required (when CD exists)

Set in GitHub → Settings → Secrets → Actions:

| Secret | Used in |
| --- | --- |
| `GCP_SA_KEY` | deploy.yml — gcloud auth |
| `GCP_PROJECT_ID` | deploy.yml |
| `DATABASE_URL` | etl.yml, deploy.yml (injected to Cloud Run) |
| `NEO4J_URI` | etl.yml, deploy.yml |
| `NEO4J_PASSWORD` | etl.yml, deploy.yml |

Never put secrets in code or committed `.env` files.
