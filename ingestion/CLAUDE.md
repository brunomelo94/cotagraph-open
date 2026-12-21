# Ingestion — Agent Rules

Standalone Python ETL service. Sync SQLAlchemy Core + the sync neo4j driver (not the async stack
used by `backend/`).

---

## Framework and Library Docs

**Mandatory:** Before writing code that uses any library or framework, use context7 MCP to fetch current documentation. Your training data may not match the versions in use.

```
mcp__plugin_context7_context7__resolve-library-id  →  mcp__plugin_context7_context7__query-docs
```

Use context7 for: SQLAlchemy, neo4j Python driver.

---

## Running and Testing

- This service runs under the `ingestion` compose profile and **exits after completion** — it is
  not a long-running service like `backend`.
- Run tests: `docker compose --profile ingestion run --rm ingestion python -m pytest tests/`
- **No DB mocking:** Integration tests use real PostgreSQL and Neo4j.
- Fixtures use sentinel IDs in the `999xxxx` range (e.g. `person_identity.source_id = '9990001'`) so test data
  is unambiguous and safe to clean up without touching real records.

---

## Hard Gotcha: Neo4j Driver Rejects `Decimal`

The neo4j driver raises when handed a Python `Decimal`. Every monetary value must be converted
with `float()` before being passed to a Cypher query parameter or `session.run(...)`. `parse_amount`
/ `parse_brl_comma` in `pipelines/normalize.py` return `Decimal` for precision during transform —
convert to `float` only at the point of writing to Neo4j (see the `float(...)` calls in
`v2_graph_loader.py`'s relationship payloads).

---

## Third-party skills (not included in this public copy) — project rules win

- `supabase-postgres-best-practices`: generic Postgres guidance; ignore RLS/pooler/Supabase-platform parts. Loading rules (replace-by-partition, reconciliation, signed values) come from ADR-019.
- `neo4j-driver-python-skill` / `neo4j-modeling-skill`: Neo4j 5 Community (no `CYPHER 25`, no Enterprise-only features); graph model per ADR-013/015 and the data-v2 spec.
- Tests always use the real databases with sentinel ids — never mocks.
