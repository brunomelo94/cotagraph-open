---
id: process-claude-code-setup
title: "Claude Code Setup — Conventions for a Long-Lived Project"
type: process
status: current
tags: [claude-code, tooling, hooks, conventions, maintainability]
related: [context/status, process/testing_strategy]
created: 2026-08-09
updated: 2026-12-21
summary: "How this repository configures Claude Code: layered CLAUDE.md files, a documentation-drift hook, committed permissions, and project skills. Explains what is automated, what is deliberately manual, and why."
---

# Claude Code Setup

This repository is worked on with AI agents over a long horizon. The configuration
below exists to keep that maintainable — mostly by deciding what *not* to automate.

## Layout

```text
.claude/
├── settings.json                  committed — permissions + hooks
├── settings.local.json            gitignored — personal overrides
├── hooks/
│   └── doc_drift_reminder.py      PostToolUse documentation reminder (reads the docs map)
└── skills/
    ├── stack-up/SKILL.md          start Docker services + frontend (Linux & Windows), verify both
    ├── test-all/SKILL.md          run backend, ingestion, and frontend suites, report honestly
    ├── cotagraph-architecture/SKILL.md  design pre-flight: bounded context, glossary terms, ADR-020 layering, API conventions
    └── (third-party skills are not included in this public copy)

.agents/skills/                    byte-identical copy of .claude/skills/ for Codex/Antigravity (test: scripts/tests/test_skill_mirror.py)

AGENTS.md                          3-line pointer for agents that do not read CLAUDE.md
CLAUDE.md                          cross-cutting rules only
backend/CLAUDE.md                  FastAPI, SQLAlchemy, Alembic, test command
frontend/CLAUDE.md                 React/Vite, Portuguese UI text, the stray-.js trap
ingestion/CLAUDE.md                ETL service, sentinel IDs, the Decimal/Neo4j trap

.githooks/commit-msg               git doc-drift gate (enable: make hooks)
scripts/docs_map.py                parser for the docs map in docs/process/documentation.md
scripts/check_doc_drift.py         the gate itself; tests in scripts/tests/
scripts/tests/test_skill_mirror.py asserts .claude/skills and .agents/skills are byte-identical
scripts/check_docs_consistency.py  structural doc consistency checks (INDEX, updated:, Alembic head, Makefile targets, ADR symmetry)
.github/workflows/docs-consistency.yml  CI workflow running check_docs_consistency.py and scripts/tests
.github/pull_request_template.md   documentation checklist for every PR
.no-mistakes.yaml                  validation pipeline config: test runner and architecture review gate
```

## Layered CLAUDE.md

Per-directory files load **on demand** — when a file in that directory is read —
and they **override** the root. That gives two properties worth having: the root
stays short (adherence degrades on long instruction files), and stack-specific
rules reach the agent exactly when it is working in that stack.

The corresponding cost, documented in Anthropic's guidance and accepted here: the
files drift independently. Review them together at phase boundaries, not never.

## The documentation-drift hook

`PostToolUse` on `Write|Edit`. When a source file covered by the **docs map** in
`docs/process/documentation.md` changes (backend, ingestion, frontend, infra files,
`.claude/` itself), the hook injects a reminder naming the exact docs that describe
that code, plus the standing status.md / ADR rule.

It stays silent for tests, docs, and config. That restraint is the point: a
reminder firing on every TDD cycle becomes a reminder that is ignored.

**What it cannot do.** A hook is a shell command. It cannot write documentation,
and it cannot force the agent to. It surfaces the question at the moment the gap
is created; acting on it remains a judgement call. The hard guarantee is the git
`commit-msg` gate (`.githooks/commit-msg` → `scripts/check_doc_drift.py`, added
2026-10-05): it rejects a commit that stages mapped source but none of its mapped
docs, unless the message carries `Docs-Impact: none — <reason>`. Both layers read
the same map, so they cannot disagree. In addition, `scripts/check_docs_consistency.py`
(run on every PR and push to `master` by `.github/workflows/docs-consistency.yml`)
verifies structural invariants across `docs/` (`INDEX.md` coverage, frontmatter
`updated:` date validity and diff-based bump check against `--base`, Alembic head in `database_schema.md`, Makefile
targets in `local_dev.md`, and ADR supersession/amendment symmetry). Details: `docs/process/documentation.md`.

This exists because it already failed once without it: `status.md` sat a month
stale while four features shipped, and an ADR contradicted its own implementation
in three separate passages.

## Architecture compliance in review

The automated reviewer that gates every PR (the no-mistakes review step) also checks each change
against the project's architecture rules. The instructions live in `.no-mistakes.yaml` under
`review.path_instructions` (one rule scoped to `**`) and point at the same sources agents use
while building: the `cotagraph-architecture` skill (`.claude/skills/cotagraph-architecture/SKILL.md`)
and `docs/architecture/domain_model.md` (owning bounded context, glossary terms, no cross-context
shortcuts); the decided ADRs in `docs/architecture/adr/` (a contradiction needs a new superseding
ADR); data-intensive principles (idempotent re-runnable loads, forward-only migrations, derived
data refreshed from its source of truth, reconciliation against source totals); and Hard-Parts
trade-off discipline (data ownership per context, explicit coupling, trade-offs recorded in an ADR).
Findings must cite the rule, the file and the line.

Like all gate-steering fields, `review.path_instructions` is read only from the default branch, so
a change to it takes effect once merged. It guides the reviewer; it does not replace the whole-codebase
architecture audit, which is a separate piece of work.

## Keeping CLAUDE.md current — deliberately manual

Anthropic's documentation mentions a `Stop`-hook pattern for proposing CLAUDE.md
updates automatically, but does not recommend it. Neither do we, for three
reasons: CLAUDE.md is versioned alongside code, so automated edits produce noisy
commits that resist review; instruction files that only grow eventually cross the
length threshold where the model's adherence drops; and the "learn from
corrections" use case is already served by auto memory.

**The ritual instead:** at the end of a phase, run `/revise-claude-md`, review the
proposed diff, and prune as much as you add. If the agent already does something
correctly without a rule, delete the rule.

## Permissions

`.claude/settings.json` commits the allowlist for commands this project actually
runs — `docker compose`, the two pytest invocations, ordinary git, npm, `gh` —
so routine work does not generate approval prompts. Reading `.env` files is
explicitly denied, matching the no-secrets-in-commits constraint.

Personal overrides belong in `.claude/settings.local.json`, which is gitignored.

## Skills over remembered commands

`stack-up` and `test-all` encode multi-step workflows that were previously
retyped from memory each session — including the parts easy to forget, such as
the frontend running outside Docker and the ingestion suite needing its compose
profile. Skills cost no context until invoked, which is why they are the right
home for procedure, while CLAUDE.md holds only rules.


## Third-party skills (vendored, 2026-10-07; revised 2026-10-29)

> **Public copy:** this repository does not include the third-party skills listed below, their
> `PROVENANCE.md` files or `skills-lock.json`. Install the third-party ones from their upstream
> repositories at the pinned SHAs if you want the same agent setup.

Skills live in `.claude/skills/` and are mirrored byte-for-byte (copies, not symlinks, so they also work on Windows) into `.agents/skills/`, which Codex and Antigravity read. `AGENTS.md` at the repo root points those agents at `CLAUDE.md` and the mirror. `skills-lock.json` (repo root) keeps the content hash the skills CLI writes; each vendored folder also carries a `PROVENANCE.md` with the upstream URL, pinned commit SHA, license, maintainer, review reference and the file holding the project overrides (re-create it on every update; it is not part of upstream). Never edit a vendored `SKILL.md`: disagreements go in the per-directory CLAUDE.md "Third-party skills" lists. Vetted against our ADRs before install (Markdown only, no skill script is ever run).

| Skill | Source @ pinned SHA | Why | Project overrides (in the per-directory CLAUDE.md) |
| --- | --- | --- | --- |
| `fastapi` | fastapi/fastapi (official) `64efa4f` | FastAPI idioms | async SQLAlchemy not SQLModel; ADR-020 layering |
| `supabase-postgres-best-practices` | supabase/agent-skills (official) `c9be0e9` | generic Postgres schema/index/migration guidance | ignore RLS/pooler/platform parts; keep `SERIAL`/`BIGSERIAL` ids |
| `neo4j-modeling-skill`, `neo4j-driver-python-skill` | neo4j-contrib/neo4j-skills (official) `39247b9` | graph modeling, Python driver v6 | Neo4j 5 Community; our driver/test-loop rules |
| `tanstack-query-best-practices` | DeckardGer/tanstack-agent-skills (community) `b2fc14c` | TanStack Query v5 patterns | QueryState, 404 no-retry |
| `vercel-react-best-practices` | vercel-labs/agent-skills (official Vercel) `1a2c79d` | re-render, rendering, JS and bundle performance for the Cytoscape-heavy SPA | skip `server-*`, `rendering-hydration-*`, `client-swr-dedup`, `next/dynamic` (client-only Vite SPA, ADR-004) |

Project-owned skills: `stack-up`, `test-all` and `cotagraph-architecture`. `cotagraph-architecture` is the main defence against naming and boundary drift between memoryless agents: it makes every change name its bounded context, glossary term and governing ADR, using `architecture/domain_model.md` (strategic DDD only; tactical DDD is ruled out by ADR-020 §4).

Rejected (conflicts):
- shadcn (Base UI defaults vs ADR-016 Radix), wshobson python-testing-patterns (DB mocking), Tailwind design-system (palette/dark-mode conflict with ADR-016), webapp-testing and wispbit Alembic (not applicable).
- `neo4j-cypher-skill` (requires `CYPHER 25` / Neo4j 2025+, ships DB-connecting scripts; re-evaluate only if the local image moves to Neo4j 2025.x).
- wshobson `api-design-principles` (its `page`/`page_size`, error envelope, auth and GraphQL defaults would drift `api_contracts.md`; the compatible parts were adapted into `cotagraph-architecture`) and `postgresql-table-design` (duplicates Supabase and bans the `CHAR(n)`/`SERIAL` the v2 schema uses).
- Community FastAPI skills: Mindrally `fastapi-python`, datamktkorea `fastapi-best-practices` (unlicensed), affaan-m/ECC `fastapi-patterns`, wshobson `fastapi-templates` (service/repository/DI/hexagonal layouts that ADR-020 §4 forbids and/or SQLite test databases the no-mock rule forbids).
- DDD skills: sickn33 `domain-driven-design` (viability check adapted), wondelai `domain-driven-design`, tech-leads-club `domain-analysis`, ciembor `domain-driven-design` (tactical DDD that contradicts ADR-020).

### Installing and updating a vendored skill

- **Install:** `DISABLE_TELEMETRY=1 npx skills add https://github.com/<owner>/<repo>/tree/<branch>/<skill-path> -a claude-code -a codex --copy -y` (`codex` and `antigravity` both use `.agents/skills/`). The CLI cannot check out a commit SHA (`tree/<SHA>` fails), so **diff the result against the raw files at the pinned SHA** (`raw.githubusercontent.com/<owner>/<repo>/<SHA>/<path>`) and overwrite with the SHA version on any difference (the CLI also skips files such as `metadata.json`). Then write `PROVENANCE.md` in both copies.
- **When:** at each phase boundary, alongside the `/revise-claude-md` ritual. Never automatically: an auto-update is a supply-chain path into every agent's instructions.
- **How:** for each vendored skill, `gh api repos/<owner>/<repo>/compare/<pinned>...<HEAD> --jq '.files[].filename' | grep '^<skill-path>/'`. If anything changed, read the changed files **in full** and re-run the security pattern scan (commands, URLs, `allowed-tools`, scripts, imperative "OBEY/always-on" phrasing) and the fit check against the per-directory overrides. Then re-vendor at the new SHA, refresh `PROVENANCE.md`, keep `.agents/skills/` identical and commit with this doc updated. `DISABLE_TELEMETRY=1 npx skills check` is a quick "anything new?" signal.
