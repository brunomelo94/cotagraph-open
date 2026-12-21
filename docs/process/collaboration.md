---
id: process-collaboration
title: "Agent Workflow"
type: process
status: current
tags: [collaboration, agents, design-first, conventions, cost, language]
created: 2026-04-07
updated: 2026-10-05
summary: "How the project is built with AI coding agents and what they must respect: spec and plan before code, TDD, save everything to docs/ immediately, cost-zero constraint, English for code and docs, Portuguese UI."
---

# Agent Workflow

Rules for AI agents working on Cotagraph with the maintainer.

---

## Design Before Code

**Rule:** Non-trivial work starts with an approved design, then a written
plan, then code — never code first.

**Why:** the design is understood and agreed before code is written, so agents implement a decision instead of inventing one. Architectural decisions are debated and documented in `architecture/adr/` before (or, at the latest, alongside) the code that depends on them.

**How it works in practice (the workflow used since the CEAP phase):**

1. **Brainstorm → spec.** Options, trade-off tables and questions, not code.
   The approved spec is written as a dated design document,
   usually on a `design/*` branch.
2. **Plan.** A task-by-task implementation plan, also dated.
   (Specs and plans are working documents and are not part of this public copy.)
3. **Implement task by task with TDD** on a `feat/*` or `fix/*` branch.
   Per-task briefs, reports and review diffs stay in local, gitignored working notes.
4. **Whole-branch code review → fix wave.** Findings are fixed one commit
   each (commit subjects carry the finding id, e.g. `(C5)`), and summarised
   in a `final-fix-report.md`.
5. **Record the outcome** in `context/status.md` (and an ADR for any
   architectural decision).

Do not start the next step without the maintainer's explicit approval of the previous one.

---

## Save Everything to `docs/` Immediately

**Rule:** Any decision, diagram, data finding, or architectural rationale produced in a session must be written to a file in `cotagraph/docs/` in the same response where it appears.

**Why:** Chat history is ephemeral. Multiple agents work on this project across sessions. If it's not in `docs/`, it doesn't exist.

**How to apply:**

- Mermaid diagrams → `docs/diagrams/all_diagrams.md`
- New architectural decision → new file in `docs/architecture/adr/`
- Data quality finding → `docs/data/data_quality.md`
- Status change → update `docs/context/status.md`
- New ADR or any new doc → also update `docs/INDEX.md` (maintained by hand)

---

## ADRs Are Immutable Once Decided

**Rule:** Do not modify a decided ADR. Add a new ADR that supersedes it.

**Why:** Decisions have context at the time they're made. Overwriting loses that history. A superseding ADR explains what changed and why.

**Format:** new ADR in `docs/architecture/adr/ADR-0NN-*.md` whose title says what it supersedes (e.g. ADR-011 "Partially Supersedes ADR-010", ADR-015 superseding one clause of ADR-013). The only edit made to the older ADR in practice has been a one-line "Partially superseded by ADR-0NN" pointer under its Status heading; its decision text stays untouched.

---

## Cost Constraint Is Hard

**Rule:** Infrastructure must cost $0/month (hard constraint in the repo-root `CLAUDE.md`). Propose free-tier alternatives before paid services.

**Why:** This is a personal project. Staying close to free is a hard requirement, not a preference.

**See:** `infrastructure/free_tier_stack.md` for chosen services.

---

## Language

**Rule:**

- All code: English (variable names, function names, comments, commit messages)
- All documentation in `docs/`: English
- All agent communication: English
- Frontend user-facing text: Portuguese (hardcoded in components today; no i18n library)
- Database values: preserve original language (Brazilian government data is in Portuguese)

**See:** `process/localization.md` for full i18n plan.

---

## Do Not Mock Databases in Integration Tests

**Rule:** Integration tests must use real PostgreSQL and Neo4j — today the local Docker Compose databases, with sentinel ids and guard fixtures (not testcontainers). No mocks.

**Why:** Mock/prod divergence caused false positives in prior experience. Real DB behavior differs in constraint enforcement and driver behavior.

**See:** `process/testing_strategy.md` for full testing strategy.

---

## Debate Piece by Piece

**Rule:** When presenting architecture options, present them one section at a time and wait for the maintainer's input before moving to the next.

**Why:** the maintainer takes part in each architectural decision. Architecture is a conversation, not a document to hand over.

---

## Secrets and GitHub access

No tokens or credentials belong in any repo file (including local, gitignored notes). For GitHub API access use
the `gh` CLI's own authentication or an environment variable. Local-only
default passwords (`localdev_only`) in `.env.example` and
`docker-compose.yml` are intentional dev defaults, not secrets.
