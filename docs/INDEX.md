---
id: index
title: "Document Index — Cotagraph"
type: context
status: current
tags: [index, navigation]
updated: 2026-12-30
summary: "Master index of all documentation files in cotagraph/docs/. One-line description per file. Maintained by hand."
---

# Cotagraph — Document Index

Start with `AGENT_START_HERE.md`. Every other file is listed below.
This index is maintained by hand: when you add, rename or remove a file
under `docs/` (including a new ADR), update the matching table here in the
same change.

---

## Entry Points

| File | Description |
| --- | --- |
| `AGENT_START_HERE.md` | First file every agent reads. Routes by agent type. Hard rules. |
| `INDEX.md` | This file. |

---

## context/

| File | Description |
| --- | --- |
| `context/status.md` | **Living doc and single source of truth for project state.** Current phase, done/in-progress/blocked, branch/merge state, next action. |
| `context/project_overview.md` | What Cotagraph is, why it exists, who uses it. |
| `context/roadmap.md` | Original four-phase roadmap. Its phase numbering differs from the labels used in `status.md`. |

---

## architecture/

| File | Description |
| --- | --- |
| `architecture/README.md` | **Ten-minute tour for a first-time reader:** the problem, one load end to end, five decisions with their costs, reading order for the code. |
| `architecture/system_overview.md` | Layered component diagram and narrative for the full system. |
| `architecture/graph_schema.md` | Neo4j node types, edge types, properties, and key Cypher patterns. |
| `architecture/database_schema.md` | PostgreSQL tables, materialised views, constraints, and migration strategy. |
| `architecture/api_contracts.md` | REST endpoints served by `backend/app/routers`: params, response shapes, error behaviour. |
| `architecture/frontend_components.md` | Frontend component tree, routing, data fetching, and Cytoscape.js integration. |
| `architecture/domain_model.md` | Ubiquitous language (code term ↔ pt-BR source/UI term ↔ anti-terms), bounded contexts and the context map. Strategic DDD only. |

### architecture/adr/

| File | Description |
| --- | --- |
| `architecture/adr/README.md` | Every ADR by subject, with what still holds today (in use, amended, superseded, never deployed). |
| `architecture/adr/ADR-001-neo4j.md` | Neo4j chosen over PostgreSQL CTEs for graph traversal. |
| `architecture/adr/ADR-002-postgresql.md` | PostgreSQL as source of truth alongside Neo4j. |
| `architecture/adr/ADR-003-fastapi.md` | FastAPI chosen over Django, Flask, Node.js. |
| `architecture/adr/ADR-004-react-vite.md` | React + Vite + TypeScript chosen over Angular. |
| `architecture/adr/ADR-005-cytoscapejs.md` | Cytoscape.js chosen over D3-force and vis-network. |
| `architecture/adr/ADR-006-search-first-ux.md` | Search-first UX: empty graph on load, progressive disclosure. |
| `architecture/adr/ADR-007-ingestion-separation.md` | ETL runs as a separate Docker container. |
| `architecture/adr/ADR-008-free-tier-cloud.md` | Chosen free-tier cloud stack: Vercel, Cloud Run, Supabase, AuraDB Free, Upstash. |
| `architecture/adr/ADR-009-testing-strategy.md` | TDD/BDD layers: unit + integration (real DBs, no mocks) + E2E Playwright. |
| `architecture/adr/ADR-010-deputy-identity-resolution.md` | Canonical deputy identity: migrate SIOP amendment-author ids onto real Câmara ids. |
| `architecture/adr/ADR-011-deputy-identity-match-key-errata.md` | Errata to ADR-010: the identity match key is name-only, not name+UF. |
| `architecture/adr/ADR-012-accent-insensitive-identity.md` | Accent-insensitive identity match key (`upper(unaccent(name))`). |
| `architecture/adr/ADR-013-graph-model-and-company-aggregates.md` | Graph model: Party/State/Municipality nodes removed, shared-supplier (2+ payer) loading, `company_totals` view. |
| `architecture/adr/ADR-014-postgres-trigram-search.md` | `GET /search` uses PostgreSQL `pg_trgm` + `immutable_unaccent` instead of Elasticsearch. |
| `architecture/adr/ADR-015-unified-beneficiary-payer-count.md` | `:Beneficiary.payer_count` is the unified `company_totals` count (supersedes ADR-013's F4 note). |
| `architecture/adr/ADR-016-design-system-and-visual-identity.md` | Design system on shadcn/ui + Radix with domain tokens; "Arquivo" identity; light + dark themes; UX gates. |
| `architecture/adr/ADR-017-remove-redis-until-needed.md` | Remove Redis from the stack until a measured caching need arises (partially supersedes ADR-008). |
| `architecture/adr/ADR-018-person-mandate-author-identity.md` | Person → mandate → author identity, Câmara↔Senado by civil name + birth date (supersedes ADR-010/011/012). |
| `architecture/adr/ADR-019-faithful-loads-and-data-profiles.md` | Row-faithful replace-by-partition loads, supplier dimension, data profiles (full/pix/free_tier) and graph budget guard. |
| `architecture/adr/ADR-020-backend-thin-routers-query-modules.md` | Backend layering: HTTP-only routers over per-domain query modules; shared rules once; no generic repository/DI. |
| `architecture/adr/ADR-021-amendment-authors-person-house.md` | Amendment authors reference a person and a house (amends ADR-018); CGU beneficiary rules. |
| `architecture/adr/ADR-022-v2-switch-over-and-graph-projection.md` | Data foundation v2 switch-over: v2 read model, one server-side read switch, rebuilt graph projection under the 190k budget, staged legacy retirement; maintainer calls CC-1–CC-6; amendments record CC-6 (graph window), P3-6 (the switch) and P3-7 (legacy retirement: read path, loaders, tables and graph removed). |
| `architecture/adr/ADR-023-amendment-convenios-and-external-links.md` | CGU convênios as `amendment_convenio` (agreement values, never payments), the in-amendment name-only convenente match (no CNPJ in the source), and external deep links to official portals built in one backend module (links planned). |
| `architecture/adr/ADR-024-concentration-indicators.md` | Concentration and recurrence indicators: a new supporting context (materialised views refreshed with the read model), neutral titles and the mandatory disclaimer, exclusions (masked individuals, unidentified, payment intermediary, unresolved authors), documented thresholds, legal-nature groups, provenance exports; maintainer call CC-5. |
| `architecture/adr/ADR-025-official-parliamentarian-photos.md` | Official photos of deputies and senators stored as a URL on `person_identity.photo_url` (https, `.leg.br` only; never an image file), read by one rule (the current mandate's house), hotlinked through one Avatar component with an initials fallback, shown only beside a person's name. |
| `architecture/adr/ADR-026-indicator-downloads-clean-csv-and-readme.md` | Indicator downloads: the CSV is a pure pt-BR table (header on line 1, per-indicator columns, translated enums, spreadsheet-safe CNPJ and amendment codes); provenance, filters, sources and the disclaimer move to a companion LEIA-ME text; the page downloads through a button with progress, confirmation and error feedback. Supersedes the export placement of ADR-024 §7-§8. |
| `architecture/adr/ADR-027-indicator-excel-downloads.md` | Indicator downloads as a typed Excel workbook (.xlsx; openpyxl write-only; sheet "Dados" with typed cells, sheet "Sobre este arquivo" with the LEIA-ME), reusing the CSV's column definitions; Excel is the primary download and the CSV the secondary option; the CSV blob is saved as text/csv;charset=utf-8. Extends ADR-026. |
| `architecture/adr/ADR-028-rfb-registry-enrichment-and-qsa-privacy.md` | Receita Federal CNPJ registry + QSA for the suppliers (`supplier_registry`, `supplier_partner`, `registry_lookup`): enrichment that never reclassifies a supplier, the 7.8 GB monthly release streamed from the RFB WebDAV share and pre-filtered, CPFs stored only as the Receita's own mask (CHECK constraints + a rollback gate; MEI names masked), data minimisation (representative, age bracket, addresses not stored), no person matching before CC-4, the `enrichment.partners` profile knob; maintainer call CC-2 option A (Q1 A, Q2 A). |
| `architecture/adr/ADR-029-rfb-multiline-records-and-zip-cache-until-success.md` | Builds on ADR-028 after the first live `make rfb` failed, replacing its delete-after-parse (Decision 2), its 2.3 GB disk bound and the per-line framing of its layout check: the RFB's quoted fields may hold line breaks (records assembled by quote parity, bounded, still streaming and loud on a real layout change) and the downloaded ZIPs are kept in `ingestion/.cache/rfb/<YYYY-MM>/` until the load succeeds (reused when the size equals the share listing; the disk bound is the 7.5 GB release). |
| `architecture/adr/ADR-030-rfb-own-establishment-and-matriz-flag.md` | Partially supersedes ADR-028 §3: identifies the head office via `identificador_matriz_filial == '1'` instead of order `0001`, derives `is_headquarters` from it, and stores status, CNAE, UF and municipality from the supplier's own establishment while keeping `opening_date` from the head office. |
| `architecture/adr/ADR-031-shared-partner-indicator.md` | Indicator `dirigente_comum` (indicator pilot #1, maintainer approval 2026-11-28): a QSA natural person, keyed by normalised name and the Receita's masked document, shared by entities paid by the same parliamentarian; groups per parliamentarian and entity set, R1/R2 exclusions, timeline gate, per-entity concentration and payment path; partner-to-partner matching only, and rows carry only a count of shared partners. |
| `architecture/adr/ADR-032-legislator-cpf-mask-hash.md` | Stores a keyed HMAC-SHA256 digest (`person.cpf_mask_hash`, migration 021) of each legislator's six visible middle CPF digits and normalised civil name using local env secret `CPF_MASK_HMAC_KEY`, populated by `camara_identity_loader` and matched in Python against `supplier_partner.partner_document` (`***dddddd**`) without storing or logging raw digits. |


---

## data/

| File | Description |
| --- | --- |
| `data/data_sources.md` | External sources (CGU/SIOP amendments CSV, Câmara CEAP ZIPs and API) with URLs, formats, and local paths. |
| `data/data_freshness_2026-10.md` | Findings from the October 2026 data freshness audit, upstream availability, and refresh recommendations. |
| `data/data_freshness_2026-11.md` | Quota history 2020–2021 (journalism layer PR A1): source layouts, reconciled partitions, mandate attachment, growth, graph size and operator steps. |
| `data/data_dictionary.md` | Column-level mapping from each source to the PostgreSQL tables and Neo4j properties. |
| `data/data_quality.md` | Data quality findings, compliance decisions (LGPD, licence), and integrity checks. |
| `data/indicators_methodology.md` | The nine indicators (seven of concentration and recurrence, one of recent start of activity, one of a QSA partner shared by entities paid by the same parliamentarian): public pt-BR titles, grain, rules and thresholds, exclusions, legal-nature groups, the never/always wording table and the mandatory disclaimer text (ADR-024, ADR-026, ADR-027, ADR-031). |
| `data/etl_pipeline.md` | The ingestion pipelines in `ingestion/pipelines/`: what each writes, run order, idempotency. |
| `data/v2_read_source_parity_2025.md` | P3-3 side-by-side parity of every API route under `DATA_READ_SOURCE=legacy` and `v2` on 2025 data, with each expected difference explained. |
| `data/p3_5_rehearsal_2026-11.md` | P3-5 switch-over rehearsal: full-range load, P1/P2 reconciliation, per-profile graph projection vs the 190,000 budget (CC-6 evidence), graph rebuild memory, side-by-side legacy vs v2, flag test both directions, backup/restore, review follow-ups m2/m3/m5/n-6. |

---

## infrastructure/

| File | Description |
| --- | --- |
| `infrastructure/local_dev.md` | How to run the stack locally: Docker Compose services, ports, Makefile targets, tests. |
| `infrastructure/free_tier_stack.md` | Planned free-tier production services (ADR-008), usage limits, and upgrade paths. |
| `infrastructure/deployment.md` | Planned cloud deployment (Cloud Run + Vercel). |

---

## diagrams/

| File | Description |
| --- | --- |
| `diagrams/all_diagrams.md` | Mermaid diagrams: logical arch, ERD, graph model, ETL, deployment, CI/CD, sequence, components, user journey. |

---

## process/

| File | Description |
| --- | --- |
| `process/documentation.md` | **Documentation discipline (read first):** docs-as-memory rules, enforcement layers, and the machine-readable code→docs map. |
| `process/claude_code_setup.md` | Claude Code configuration: layered CLAUDE.md, drift hook, commit gate, permissions, skills. |
| `process/backend_guide.md` | How the backend wires together: request flow, models, DB connections, migrations. |
| `process/testing_strategy.md` | How tests are actually run (backend, ingestion, Playwright), real-DB rules, and planned layers. |
| `process/cicd_pipeline.md` | GitHub Actions CI (built), planned CD, and branch strategy. |
| `process/collaboration.md` | Agent workflow: spec/plan first, save everything to docs, cost-zero constraint. |
| `process/localization.md` | Language decision: English for code/docs, Portuguese for frontend UI. |
| `process/version_strategy.md` | Version verification and AI knowledge-gap mitigation; installed-version reference. |
| `process/ux_review_rubric.md` | Agent UX review rubric covering heuristics, project rules, and human fallback. |
