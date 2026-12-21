---
id: process-documentation
title: "Documentation Discipline — Keeping Docs True"
type: process
status: current
tags: [documentation, drift, process, agents, definition-of-done]
related: [process/claude_code_setup, process/collaboration, context/status]
created: 2026-10-05
updated: 2026-11-09
summary: "Documentation is the project's most important artifact. Docs change in the same commit as the code they describe. Contains the machine-readable docs map used by the drift hook and the commit-msg gate."
---

# Documentation Discipline

Cotagraph has a long life cycle and is worked on by many different AI agents, none of
which remember previous sessions. **The docs are the project's memory.** A stale doc
does not just fail to help — it actively misleads every agent that reads it. Doc drift is
therefore treated as a **defect of the same severity as a failing test**.

On 2026-10-05 a reconciliation found 22 docs that had drifted from the code (fictional
endpoints, removed graph nodes, never-built pipelines). This file exists so that does not
happen again.

## Rules

1. **Docs are part of "done".** A change that alters behaviour, schema, endpoints, UI,
   commands, dependencies or a decision updates the affected docs **in the same commit**.
   Not "later", not "in a follow-up".
2. **Verify against code, never against memory.** Before stating a fact in a doc (an
   endpoint, a column, a count, a command), check it in the code or by running it.
3. **One fact, one home.** Each fact lives in exactly one doc; others link to it.
   - Project **state** (done / in progress / blocked / next) → only `context/status.md`.
   - **Direction** (mission, stages, missions M1–Mn) → `context/project_overview.md`,
     `context/roadmap.md`.
   - **Decisions** → ADRs in `architecture/adr/` (immutable once decided; supersede with a
     new ADR).
   - **How the system is** → the architecture/data/infra docs mapped below.
4. **Update the frontmatter `updated:` date** of every doc you change.
5. **New doc or ADR → add it to `docs/INDEX.md`** (maintained by hand).
6. **Say what is not built.** If a doc describes something planned, label it *planned* /
   *not built*. A doc must never present a plan as a fact.
7. **No parallel sources of truth.** Do not create notes, memory folders or READMEs that
   restate facts owned by another doc.

## Enforcement

| Layer | What it does | Where |
| --- | --- | --- |
| Agent reminder | After an agent edits a mapped source file, injects the list of docs to check | `.claude/hooks/doc_drift_reminder.py` (PostToolUse) |
| Commit gate | Rejects a commit that stages mapped source files but none of their docs, unless the message carries a `Docs-Impact: none — <reason>` trailer | `.githooks/commit-msg` → `scripts/check_doc_drift.py` |
| CI consistency check | Verifies `docs/INDEX.md` coverage and path existence, frontmatter `updated:` dates (valid `YYYY-MM-DD`, `>= created:` if present, not in the future, and bumped on PRs via `--base` whenever a non-ADR doc's body changes), Alembic head in `database_schema.md`, Makefile targets in `local_dev.md`, and ADR supersession/amendment symmetry | `.github/workflows/docs-consistency.yml` → `scripts/check_docs_consistency.py` (tests in `scripts/tests/test_check_docs_consistency.py`) |
| PR checklist | Reviewer confirms docs were updated | `.github/pull_request_template.md` |
| Periodic audit | At every stage/phase boundary, re-verify docs against code (parallel agents worked well on 2026-10-05) | manual, recorded in `status.md` |

Enable the commit gate once per clone: `make hooks` (runs `git config core.hooksPath .githooks`).

The `Docs-Impact: none — <reason>` escape hatch is legitimate for pure refactors, test-only
changes that happen to touch source, or formatting. The reason is mandatory so the decision
is visible in history. **Never** use `--no-verify` to skip the gate.

## Docs map

Machine-readable: both enforcement scripts parse the table between the markers below.
Paths are `fnmatch` globs relative to the repo root (`*` also matches `/`). Doc paths are
relative to `docs/` unless they start with a top-level directory. A source file may match
several rows; every matched doc is a candidate. Test files (`tests/`, `test_*`, `*.spec.ts`,
`conftest.py`) never trigger the map.

<!-- docs-map:start -->
| Source glob | Docs to check |
| --- | --- |
| `backend/app/routers/*` | `architecture/api_contracts.md`, `process/backend_guide.md`, `frontend/public/llms.txt` |
| `backend/alembic/versions/*` | `architecture/database_schema.md`, `data/data_dictionary.md`, `diagrams/all_diagrams.md` |
| `backend/app/*` | `process/backend_guide.md`, `architecture/system_overview.md` |
| `ingestion/pipelines/*` | `data/etl_pipeline.md`, `data/data_quality.md`, `architecture/graph_schema.md` |
| `frontend/src/pages/*` | `architecture/frontend_components.md` |
| `frontend/src/components/*` | `architecture/frontend_components.md` |
| `frontend/src/main.tsx` | `architecture/frontend_components.md` |
| `frontend/src/dev/*` | `architecture/frontend_components.md` |
| `frontend/src/api/*` | `architecture/frontend_components.md`, `architecture/api_contracts.md` |
| `frontend/src/index.css` | `architecture/frontend_components.md` |
| `frontend/src/theme/*` | `architecture/frontend_components.md` |
| `frontend/src/constants/*` | `architecture/frontend_components.md` |
| `frontend/src/lib/*` | `architecture/frontend_components.md`, `process/localization.md` |
| `frontend/src/hooks/*` | `architecture/frontend_components.md` |
| `frontend/src/utils/*` | `architecture/frontend_components.md`, `process/localization.md` |
| `frontend/playwright.config.ts` | `process/testing_strategy.md` |
| `frontend/package.json` | `process/version_strategy.md` |
| `backend/pyproject.toml` | `process/version_strategy.md`, `process/testing_strategy.md` |
| `ingestion/pyproject.toml` | `process/version_strategy.md` |
| `docker-compose.yml` | `infrastructure/local_dev.md`, `architecture/system_overview.md` |
| `Makefile` | `infrastructure/local_dev.md` |
| `*Dockerfile` | `infrastructure/local_dev.md`, `infrastructure/deployment.md` |
| `.env.example` | `infrastructure/local_dev.md` |
| `.claude/*` | `process/claude_code_setup.md` |
| `.agents/*` | `process/claude_code_setup.md` |
| `.githooks/*` | `process/documentation.md` |
| `scripts/*` | `process/documentation.md` |
<!-- docs-map:end -->

Not every change needs every listed doc — the map says *where to look*, the agent decides
*what is now false*. Independently of the map: finishing a feature or step updates
`context/status.md`, and an architectural decision gets an ADR.
