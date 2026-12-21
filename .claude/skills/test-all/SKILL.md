---
name: test-all
description: Run every Cotagraph test suite (backend, ingestion, and frontend) against the real databases and report honestly. Use before claiming work is complete, before committing, and before opening a PR.
---

# Run all test suites

Backend, ingestion, and full frontend gate suites need the stack running (`stack-up` skill). They use real PostgreSQL
and Neo4j — no mocking, per ADR-009 — so a stopped stack means errors, not
failures.

## Backend

```bash
docker compose exec -T backend python -m pytest tests/ -q
```

Runs inside the already-running backend container (`make test` runs the same suite with `-v`).

## Ingestion

```bash
docker compose --profile ingestion run --rm -T ingestion python -m pytest tests/ -q
```

Profile-gated, one-shot container, removed on exit.

## Frontend

First-time setup requires the Chromium browser binary:

```bash
cd frontend && npx playwright install chromium
```

Pure typecheck + unit checks (no running stack needed):

```bash
cd frontend && npx tsc --noEmit && npm run test:unit
```

Full frontend suite — typecheck + unit (`tests/unit/*`) + acceptance missions (`tests/missions.spec.ts`) + UX/a11y/layout gates across phone, tablet, and desktop in light and dark themes (`tests/gates/*`, 6 gate projects; needs the stack and Vite dev server up on `E2E_PORT`, default `3000`):

```bash
make test-frontend
```

(`make test-frontend` runs `cd frontend && npx tsc --noEmit && npm run test:gates`. Visual snapshot comparisons inside Docker are run separately via `make visual-compare`.)

## Reporting rules

- Quote the actual pass/fail counts from the output. Never assert "tests pass"
  without having run them in this session.
- A test that errors on connection is not a passing test — it is a stopped
  stack. Fix that first, then rerun.
- If tests touched real data, say which rows: the suites use sentinel IDs in the
  `999xxxx` range and clean up in fixtures, so real counts must be unchanged.
