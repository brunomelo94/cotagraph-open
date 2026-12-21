---
id: ctx-roadmap
title: "Roadmap — Cotagraph"
type: context
status: current
tags: [roadmap, stages, missions, scope]
created: 2026-04-07
updated: 2026-11-28
summary: "Three stages in priority order: (1) useful, stable, beautiful app; (2) free public deployment; (3) observability. Work inside a stage is driven by user missions."
---

# Roadmap — Cotagraph

Order decided by the maintainer on 2026-10-05. Principles in `context/project_overview.md`.
What is done right now lives only in `context/status.md` — this file holds direction, not
state. (The previous four-phase, week-based roadmap of 2026-04 is superseded; it is in git
history.)

## Missions

Each mission is a real question a user must be able to answer end to end. A feature
belongs on this roadmap only if it serves a mission.

| ID | Question | Audience |
| --- | --- | --- |
| M1 | Who spent the most overall (amendments + CEAP combined)? | All |
| M2 | Which deputies paid this company, and how much? | Journalist |
| M3 | Is this deputy's spending high or low compared to peers? | All |
| M4 | Which deputies share the same supplier? | Journalist |
| M5 | I know a company's name or CNPJ — show me everything about it | All |
| M6 | What stands out statistically in this deputy's / company's spending? | Journalist, citizen |
| M7 | Explain this deputy's spending to me in plain Portuguese | Citizen, agent |

M2, M4 and M5 are answered by the Company & Search slice (Overhaul Phase 1).

---

## Stage 1 — Useful, stable, beautiful

**Goal:** the app reliably answers M1–M7 locally, with a UI the owner is proud of.

**1a. Stabilize** — fix known defects before adding features (list kept in `status.md`
Blocked): broken `make ingest`, `last_sync_at` always null, CEAP supplier links that 404
for single-payer suppliers, NodeInfoCard ignoring CEAP money, test tooling missing from
the backend image, `tsc` emitting stray `.js`. Remove what the stack does not need
(Redis, unused `municipalities` table, legacy `GET /graph/{id}`).

**1a′. Design foundation** — new identity "Arquivo" (light + dark), tokens, responsive
shell, shared components and automated UX gates (ADR-016; design spec of
2026-10-05, not in the public copy). Later steps build
on these components.

**1a″. Data foundation v2** (maintainer decision 2026-10-07: refine and audit the data
before building rankings) — person + mandate model reconciling deputies and senators
across chambers; all amendment types kept separable by a data profile (complete
locally, subset such as *Transferências Especiais* only for a size-limited free
database); non-deputy author types (bancada, comissão, relator); Senado CEAPS; data
quality audit; reproducible refresh. Own spec + ADR.

**1b. Answer M1 and M3** — combined amendments + CEAP ranking (sortable, filterable by
year/party/UF) and peer baselines (rank, percentile, median of comparable deputies).

**1c. Anomaly signals (M6)** — transparent, explainable statistics: concentration of a
deputy's money in one beneficiary, spending far above the peer distribution, suppliers
with unusual payer patterns. Each signal shows its formula and numbers.

**1d. AI summaries (M7)** — Claude API generates a plain-Portuguese summary of a deputy
or company profile from the same numbers the page shows, citing them. Cached per entity
and data version so cost stays near zero.

**1e. Visual and UX polish** — design pass over every page, mobile-responsive layout,
accessibility, consistent empty/error/loading states, Playwright missions M1–M7 green.

**Done when:** all seven missions pass as Playwright acceptance tests and the maintainer signs
off on the UI.

---

## Stage 2 — Free public deployment

**Goal:** the app is live at a public URL at $0/month.

- Choose hosting at that time; the only hard requirement is free tier
  (`infrastructure/free_tier_stack.md`, ADR-008 as the current candidate).
- CI (tests on every PR) and an automated data refresh with a quality gate.
- Agent surface: `llms.txt` kept accurate; MCP tools mirroring the public endpoints.
- Fit the Neo4j graph within the free-tier cap (currently 172,623 of 200,000, measured 2026-10-06 after the CEAP refresh).

---

## Stage 3 — Observability

**Goal:** know when ingestion or the API breaks before a user does.

- Loki + Grafana (or a free managed equivalent) for ingestion and API logs/metrics.
- Alerts on failed or drifting data refreshes.

---

## Backlog (no stage yet — needs a mission first)

- Shortest path / connections between two deputies.
- Graph algorithms (PageRank, communities) — note GDS is likely unavailable on AuraDB Free.
- TSE (electoral) and TCU (audit) data sources.
- **Source lineage and contracts** (*planned*, do inside data v2 Phase 3): store source file SHA-256, byte size, `Last-Modified`, `ETag` and URL per `dataset_partition`, and validate schema/header contracts per source before parsing — so silent upstream republications and format shifts are caught and auditable.
- **Upstream diff report per partition** (*planned*, after Phase 3, no stage yet): compute rows added/removed/revised and BRL revised on each partition reload — so upstream corrections or silent row removals (like the October 2026 Câmara CEAP republication) are quantified automatically.
- **Executable data-quality invariants** (*planned*, after Phase 3, no stage yet): run SQL invariant checks after each load — so privacy, reconciliation, and referential-integrity rules are enforced automatically on every refresh rather than only during manual audits.
- **Graph store review** (*planned*, after Phase 3, no stage yet; ADR required): study which graph questions Cotagraph actually needs (multi-hop paths, communities, shared partners/sócios networks) before deciding Neo4j vs PostgreSQL-only — to justify or retire the second database against real query and free-tier constraints.
- **New sources, in order** (*partially implemented*): (1) Receita Federal CNPJ open data filtered to our suppliers (registration status, opening date, CNAE, share capital, QSA sócios) — **implemented** (`ADR-028`, `ADR-029`, `ADR-030`); (2) TransfereGov work plans and amendment execution (including *transferências especiais*); (3) CEIS/CNEP sanctions; (4) explainable Rosie-style quota flags (price outliers per category, irregular CNPJ at purchase date) — to connect payments to company ownership, real execution objects, sanctions, and verifiable red flags.
- **AI pilot for amendment classification** (*planned*, no stage yet; depends on TransfereGov ingestion; ADR required for paid-API exception to the $0 rule and data policy): classify amendment objects by policy area (and flag vague work plans) in batch at ingestion using a structured-decision model (Jev, TypeSafe AI) benchmarked against Gemini free tier on a hand-labelled golden set, storing results with model + prompt version and labelling UI output `"classificação por IA"` — to make free-text amendment plans searchable and auditable without opaque runtime LLM calls.

## Out of scope

- User accounts / saved views.
- Real-time streaming (government sources don't push events).
- Scraped or non-public data.
- State-level legislators (deputados estaduais).
- Data before 2019 (pre-Constitutional Amendment 105).
