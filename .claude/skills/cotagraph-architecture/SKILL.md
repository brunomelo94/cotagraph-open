---
name: cotagraph-architecture
description: Cotagraph design pre-flight. Use BEFORE adding or renaming a table, column, migration, loader, query module, endpoint, response field, graph label, page or UI label, and when making any architecture, layering, API-design or domain-modelling decision (including DDD, "where should this live", "service/repository layer"). Names the bounded context, the glossary term and the ADR that governs the change.
---

# Cotagraph architecture pre-flight

Facts live in the docs; this skill is the procedure. Read the linked doc sections, do not rely
on memory, and stop to write an ADR when the answer is "none of the existing contexts/rules".

## 1. Place the change (required)

Open `docs/architecture/domain_model.md` and answer in your plan or PR:

1. **Context:** which bounded context owns it (Identity, Amendments, Quota expenses, Suppliers,
   Graph projection, Search, Loading platform, Exploration). If two seem to, you are about to
   take a cross-context shortcut: re-read the context map rules.
2. **Terms:** every new name (table, column, function, route, field, component, Portuguese
   label) uses the glossary term, and none of the "Avoid" terms. A concept missing from the
   glossary is added to `domain_model.md` in the same commit.
3. **Governing ADR:** list the ADRs that constrain it (`docs/INDEX.md` lists them). If your
   change contradicts a decided ADR, stop: propose a superseding ADR instead (never edit one).

## 2. Layering checks

- Backend (ADR-020): router = HTTP only; SQL/Cypher only in `backend/app/queries/<context>.py`
  as plain async functions returning typed rows; shared rules imported from their one home.
  **Do not add** service classes, generic repositories, unit-of-work, DI containers, domain
  event buses or hexagonal `domain/ infra/` folders, even if another skill suggests them.
- Ingestion (ADR-007, ADR-019): source fields are translated at the loader; writes go through
  replace-by-partition with reconciliation; `supplier` rows only via `supplier_dim`.
- Backend never imports ingestion and vice versa; a rule both need lives in the database
  (view/SQL function) or a migration. Neo4j is a projection rebuilt from PostgreSQL.
- Never reintroduce the legacy tables/labels dropped in P3-7 (`deputies`, `beneficiaries`,
  `amendments`, `ceap_expenses`, `sync_logs`, `company_totals`, `:Deputy`, `:Beneficiary {cnpj_cpf}`,
  `PAID_VIA_CEAP`) or a second read path; `:Beneficiary` survives only as the second label of v2
  `:Supplier` nodes.

## 3. API conventions (facts in `docs/architecture/api_contracts.md`)

- Read-only, public, unauthenticated JSON under `/api/v1`. Resources are plural nouns
  (`/companies/{cnpj}/payers`); no verbs in paths.
- Lists return `{"items": [...]}` with `limit`/`offset` (validated ranges) and a **deterministic**
  `ORDER BY` (money desc plus a unique tiebreaker). Do not introduce `page`/`page_size`, cursors
  or a different envelope without an ADR.
- Errors use FastAPI's default `detail` shape: 400 bad entity id, 404 unknown entity,
  422 validation. No custom error envelope.
- Response fields use glossary terms, show money as signed net (`líquido`) BRL, never expose
  CPFs or individual names, and respect the active data profile.
- API shape does not mirror tables: expose context concepts (person, author, supplier), not
  join rows. A changed endpoint updates `api_contracts.md` and `frontend/public/llms.txt` in
  the same commit (docs map).

## 4. Before you finish

- Tests against the real databases with sentinel ids (`process/testing_strategy.md`); no mocks.
- Docs the change made false are updated in the same commit (`process/documentation.md`).
- A new context, a changed dependency arrow or a new cross-cutting rule → new ADR +
  `domain_model.md` update.
