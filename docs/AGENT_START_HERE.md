---
id: agent-start-here
title: "Agent Onboarding — Start Here"
type: context
status: current
tags: [onboarding, agents, routing, entry-point]
updated: 2026-10-29
summary: "Entry point for all AI agents working on Cotagraph. Routes to relevant docs by agent type. Read this first, always."
---

# Cotagraph — Agent Start Here

Cotagraph is a full-stack web application that shows how Brazilian federal deputies spend public money through two channels — Emendas Parlamentares (budget amendments) and CEAP (parliamentary expense allowance) — and connects deputies to the companies and public entities they pay, as searchable profiles and an interactive graph.

**Current state:** See `context/status.md` — it is the only source of truth for phase, progress, and branch state. This file deliberately contains no project state.
**Stack:** FastAPI + PostgreSQL + Neo4j (backend), React + Vite + TypeScript + Cytoscape.js (frontend), Python ETL in a separate container (`ingestion/`).
**Language rule:** Code, comments, commits and docs in English. Frontend user-facing text in Portuguese (see `process/localization.md`).

---

## Route by Agent Type

| Agent type | Read first |
| --- | --- |
| Backend | `process/backend_guide.md` → `architecture/domain_model.md` → `architecture/api_contracts.md` → `architecture/database_schema.md` → `architecture/graph_schema.md` → `architecture/adr/` |
| Frontend | `architecture/frontend_components.md` → `architecture/domain_model.md` → `architecture/api_contracts.md` → `process/localization.md` |
| Data / ETL | `data/etl_pipeline.md` → `architecture/domain_model.md` → `data/data_dictionary.md` → `data/data_sources.md` → `data/data_quality.md` |
| Infrastructure | `infrastructure/local_dev.md` → `infrastructure/free_tier_stack.md` → `infrastructure/deployment.md` |
| Any agent | `context/status.md` (open questions, known gaps) and `process/testing_strategy.md` (how to run tests) |

---

## Hard Rules for All Agents

- Read `context/status.md` before starting any work — it defines current phase and what is in scope
- Read `process/documentation.md` once: docs are this project's memory; every change updates the docs it makes false **in the same commit** (docs map + `commit-msg` gate, enable with `make hooks`)
- Do not override a decided ADR — add a new ADR that supersedes it instead
- Do not commit secrets — environment variables only, see `infrastructure/local_dev.md`
- Do not mock databases in integration tests — see `process/testing_strategy.md`
- Fetch current library docs (context7 MCP) before writing code against a library — see the repo-root `CLAUDE.md`
- When you add, rename or remove a doc, update `INDEX.md` by hand in the same change
- Do not put project state (phase, progress, test counts) in this file or `INDEX.md` — it belongs only in `context/status.md`

---

## Key Entry Points

| Need | File |
| --- | --- |
| Why was X chosen? | `architecture/adr/ADR-0NN-*.md` (list in `INDEX.md`) |
| What is the current state? | `context/status.md` |
| What is X called / which context owns it? | `architecture/domain_model.md` |
| What does column X mean? | `data/data_dictionary.md` |
| Where does data come from? | `data/data_sources.md` |
| Which loader writes what, in which order? | `data/etl_pipeline.md` |
| What does the system look like? | `diagrams/all_diagrams.md`, `architecture/system_overview.md` |
| How do I run this locally / run the tests? | `infrastructure/local_dev.md`, `process/testing_strategy.md` |
| How do agents work on this project? | `process/collaboration.md` |
