---
id: adr-020-backend-thin-routers-query-modules
title: "ADR-020: Backend Layering — Thin Routers over Per-Domain Query Modules"
type: adr
status: decided
tags: [backend, fastapi, architecture, solid, dry]
related: [adr-003-fastapi, adr-018-person-mandate-author-identity, adr-019-faithful-loads-and-data-profiles, spec-data-foundation-v2]
created: 2026-10-07
summary: "FastAPI routers only do HTTP (validate params, call a query function, shape the response). All SQL and Cypher live in per-domain query modules under backend/app/queries/, and shared business rules (unified totals, data-profile filters, entity-id parsing) live in one place each. Applied when the API moves to the v2 tables (Data foundation v2, Phase 3). No generic repository interfaces or DI framework."
---

# ADR-020: Thin Routers over Per-Domain Query Modules

## Status

Decided — 2026-10-07 (maintainer request: keep the code SOLID/DRY without over-engineering).

## Context

The backend has no service or data-access layer (`process/backend_guide.md`). Routers embed their
SQL/Cypher (`companies.py` 16 statements, `search.py` 8, `graph.py` 4) and also validate input and
shape responses. Consequences seen so far: business rules repeated across routers (the unified
amendments + CEAP total had to be fixed in several places, C4 of the Phase 1 review), rules that
can only be tested through the HTTP layer, and routers growing past 200 lines. Phase 3 of Data
foundation v2 rewrites the API on new tables anyway, so the cost of restructuring is lowest now.

## Decision

1. **Routers (`backend/app/routers/*.py`)** handle HTTP only: parameter validation (Pydantic /
   FastAPI), calling query functions, mapping results to response models, HTTP errors.
   No SQL or Cypher text in routers.
2. **Query modules (`backend/app/queries/<domain>.py`)** — e.g. `people.py`, `authors.py`,
   `suppliers.py`, `amendments.py`, `quota.py`, `graph.py`, `search.py`, `meta.py` — own all SQL
   and Cypher for their domain as plain async functions taking a session/driver and returning
   typed rows (dataclasses or Pydantic models). They are tested directly against the real
   databases (no mocking), plus thin router tests for HTTP behaviour.
3. **Shared rules live once:** unified money totals, data-profile filtering (ADR-019),
   entity-id parsing and money/sign conventions get one function each, imported where needed.
4. **No extra abstraction:** no generic repository interfaces, unit-of-work classes or DI
   containers — FastAPI dependencies already provide sessions/drivers. Add a layer only when a
   measured need appears (the project's need-driven principle).

## Consequences

- Phase 3 builds new endpoints in this shape and migrates existing routers as they move to v2
  tables; routers left on legacy tables follow the rule when touched.
- Rules are unit-testable without HTTP; duplication becomes visible in one module per domain.
- Slightly more files; each stays small and single-purpose.
