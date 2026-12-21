# Cotagraph — Agent Rules

## Start Here

1. Read `docs/context/status.md` before writing any code. It is the single source of truth for current phase and what is done.
2. Read `docs/AGENT_START_HERE.md` for routing by agent type (backend, frontend, data, infra).
3. Do not trust your own memory of this codebase — read the relevant docs before proceeding.

---

## Per-Directory Rules

Stack-specific rules (test commands, framework docs to fetch, known gotchas) live next to the
code and load automatically when you read a file there:

- `backend/CLAUDE.md` — FastAPI, SQLAlchemy async, Alembic, Pydantic, neo4j async driver
- `frontend/CLAUDE.md` — React, Vite, TypeScript, Tailwind, Cytoscape.js, TanStack Query
- `ingestion/CLAUDE.md` — sync SQLAlchemy Core ETL, sync neo4j driver

The Claude Code setup itself — permissions, the documentation-drift hook, project skills, and how
CLAUDE.md is kept current — is documented in `docs/process/claude_code_setup.md`.

---

## Testing Rules

- **TDD:** Write the test first. Watch it fail. Then implement.
- **No DB mocking:** Integration tests use real PostgreSQL and Neo4j.
- **Tests must pass before claiming completion.** See the relevant per-directory `CLAUDE.md` for the exact test command.

---

## Language Rules

- Code, comments, commit messages, docs: **English**
- Frontend user-facing text (labels, headings, error messages): **Portuguese**

---

## Documentation Rules — the most important rules in this repo

Docs are this project's memory: it is long-lived and worked on by many agents that remember
nothing between sessions. **Doc drift is a defect as severe as a failing test.** Full rules
and the code→docs map: `docs/process/documentation.md`.

- **Docs are part of done.** A change to behaviour, schema, endpoints, UI, commands,
  dependencies or decisions updates the affected docs **in the same commit**. Use the docs
  map to find them. The `commit-msg` gate rejects commits that skip this (enable with
  `make hooks`); the only escape is a `Docs-Impact: none — <reason>` trailer. Never `--no-verify`.
- **Verify against code, not memory**, before writing any fact into a doc. Label anything
  unbuilt as *planned*.
- **One fact, one home.** State → only `docs/context/status.md`. Direction →
  `context/project_overview.md` + `context/roadmap.md`. Decisions → ADRs. Never embed
  project state in routing documents (e.g. AGENT_START_HERE.md).
- **After finishing a step or feature:** update `docs/context/status.md`.
- **Names and boundaries:** before naming or placing new code, check `docs/architecture/domain_model.md` (skill `cotagraph-architecture`).
- **Any architectural decision:** write an ADR to `docs/architecture/adr/`. Do not keep decisions only in chat.

---

## Hard Constraints

- No DB mocking in integration tests.
- No secrets in commits — env vars only (see `docs/infrastructure/local_dev.md`).
- Infrastructure must remain $0/month (see `docs/infrastructure/free_tier_stack.md`).
- Do not modify a decided ADR — write a new one that supersedes it.
