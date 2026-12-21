---
id: arch-domain-model
title: "Domain Model — Ubiquitous Language and Bounded Contexts"
type: architecture
status: current
tags: [ddd, glossary, ubiquitous-language, bounded-contexts, context-map, architecture]
related: [adr-032-legislator-cpf-mask-hash, adr-028-rfb-registry-enrichment-and-qsa-privacy, adr-018-person-mandate-author-identity, adr-019-faithful-loads-and-data-profiles, adr-020-backend-thin-routers-query-modules, adr-021-amendment-authors-person-house, adr-023-amendment-convenios-and-external-links, adr-024-concentration-indicators, architecture/database_schema, architecture/graph_schema, data/data_dictionary]
created: 2026-10-29
updated: 2026-11-28
summary: "The project's ubiquitous language (code term ↔ Portuguese source/UI term ↔ anti-terms) and its bounded contexts with owners, tables, modules and allowed dependencies. Strategic DDD only: no aggregates, repositories or domain events (ADR-020 §4). Facts about columns live in database_schema.md / data_dictionary.md; this doc names things and draws boundaries."
---

# Domain Model — Language and Boundaries

Cotagraph follows money from the federal budget and the parliamentary allowance to the
people who directed it and the organisations that received it. Many agents with no memory
work on it, and its worst past defects were **naming** defects: SIOP authors merged into
Câmara deputies by name (ADR-010–012, superseded by ADR-018), senators shown as "deputados",
"beneficiary" and "supplier" used for the same thing. This doc fixes the words and the
boundaries. Use it before naming a table, column, module, route, component or UI label.

We use **strategic DDD only**: one language, explicit contexts, explicit dependencies.
We do **not** use tactical DDD (aggregates, repositories, factories, domain events, CQRS
frameworks, hexagonal folders, DI containers); ADR-020 §4 rules them out, and rules live in
SQL/Cypher query functions, loaders and database constraints.

## Ubiquitous language

Code is English, UI text is Portuguese (`process/localization.md`). "Avoid" lists terms that
caused or would cause drift.

### Identity

| Code term | Meaning | Source / UI term (pt-BR) | Avoid | Home |
| --- | --- | --- | --- | --- |
| `person` | A human being, once, across houses. Linked across Câmara/Senado by exact normalised civil name + birth date. | pessoa; UI: the person's name | "deputy" for a person; "politician" | ADR-018 §1–2, table `person` |
| `cpf_mask_hash` | Keyed HMAC-SHA256 digest of a legislator's six visible middle CPF digits + normalised civil name (`CPF_MASK_HMAC_KEY`, local env only); settles QSA homonyms against `supplier_partner.partner_document` without storing raw digits. Internal-only, never exposed via API or graph. | — (internal only) | storing raw middle digits, unsalted hash, exposing in API | ADR-032, `person.cpf_mask_hash` (migration 021), `pipelines/cpf_mask.py` |
| `person_identity` | A source id attached to a person (`camara`, `senado`, `siop`) with `confidence` (`exact`/`token`/`manual`) and method; a `camara`/`senado` identity also holds that house's official photo URL (`photo_url`). | — | "alias", "mapping" | ADR-018 §2, ADR-021 §4, ADR-025 |
| `photo_url` / official photo | The house's own portrait of a parliamentarian, stored as a URL only and hotlinked; the current mandate's house wins. Never a file, never for non-person authors or suppliers. | foto oficial | "avatar image" for the data (Avatar is the UI component), "profile picture" | ADR-025 |
| `mandate` | One office of a person in one house for one legislature (house member id, period, party, UF). | mandato; legislatura | "term" (ambiguous), "deputy row" | table `mandate` |
| `house` | `camara` or `senado`. | Câmara dos Deputados / Senado Federal | "chamber" in code | ADR-021 §1 |
| `deputy` / `senator` | A person while holding a Câmara / Senado mandate; also `author.kind` values. Never a synonym for person. | deputado(a) / senador(a); "parlamentar" for both | calling senators "deputados" | ADR-018 Context |
| `author` | Who authored an amendment, one row per SIOP author code. Kinds: `deputy`, `senator`, `person_unresolved`, `bancada`, `comissao`, `relator`, `unknown`. Person kinds point to a person + house, **not** a mandate. | autor da emenda; "Código do Autor da Emenda" | "deputy" for an author; `author.mandate_id` (dropped) | ADR-021 §1, §3 |
| `person_unresolved` | A person code not yet linked; an `identity_review` row is open. **Never shown as a person.** | — | treating it as a deputy | ADR-021 §1, §4 |
| `bancada` / `comissao` / `relator` | Collective authors (state bench with UF, committee, rapporteur-general). Not people. | bancada estadual, comissão, relator-geral | "party" | ADR-021 §3 |
| `identity_review` | Ambiguous identity case waiting for a human; nothing is merged automatically under ambiguity. | — | "auto-merge" | ADR-018 §2 |
| SIOP author code | The budget system's per-author code (`siop_code`); collective codes by range (bancada 7102–7128, comissão 5001–5099 / 6000–6099, relator 8100 / −99, `S/I` unknown). | SIOP (Sistema Integrado de Planejamento e Orçamento) | treating it as a Câmara id | ADR-021 §3 |
| mandate of an amendment | Derived, not stored: the author person's mandate in the author's house in force on the proposal date (1 November of year − 1), else the nearest (`covered = false`). | — | storing it; computing it per endpoint or in Python | ADR-021 §2; SQL function `mandate_for_amendment` + view `amendment_mandate` (migration 012) |
| current mandate | A person's latest mandate (latest start, then legislature); gives the list label, party and UF; `houses` lists every house the person sat in. | parlamentar: Deputado(a) federal · UF / Senador(a) · UF | taking UF from a beneficiary; "deputy" for a senator | MV `person_current_mandate` (migration 012), ADR-022 CC-1 |

### Money

| Code term | Meaning | Source / UI term (pt-BR) | Avoid | Home |
| --- | --- | --- | --- | --- |
| `amendment` | One budget amendment, keyed by its 12-digit code (synthetic `SI-…` codes flagged). | emenda parlamentar; "Código da Emenda" | "grant", "transfer" for the amendment itself | table `amendment`, ADR-021 |
| amendment `type` | One of five slugs: `finalidade_definida`, `transferencia_especial`, `bancada`, `comissao`, `relator`. | "Tipo de Emenda": Emenda Individual – Transferências com Finalidade Definida / Transferências Especiais ("emendas Pix") / Emenda de Bancada / de Comissão / de Relator | free-text type strings | `ingestion/pipelines/cgu_amendments_reader.py:40-46`, `ck_amendment_type` |
| `amendment_payment` | One CGU "por favorecido" row: money paid in a month to one beneficiary for one amendment. Signed `value_brl`. | "Valor Recebido", "Ano/Mês" | "expense" | table `amendment_payment`, ADR-019 §1 |
| `amendment_convenio` ("convênio") | One CGU convênio row: the agreement (work object) an amendment was applied to, keyed by `convenio_number` (text, 6 characters). Its `value_brl` is the **agreement value ("valor pactuado"), never a payment**, repeated on every row of a shared convênio and never added to amendment money. | convênio; "Número Convênio", "Objeto Convênio", "Valor Convênio" | "payment", "grant", summing `value_brl` into totals | table `amendment_convenio`, ADR-023 |
| `convenente` | The entity that signed the convênio, as named in the CGU file (no CNPJ there). `convenente_supplier_id` links it to a `supplier` only by an exact cleaned-name match among the same amendment's own beneficiaries, else NULL. | Convenente | a global name match to any supplier | `convenente_name`, `convenente_supplier_id`, ADR-023 |
| `supplier_registry` ("registry", "cadastro na Receita") | The Receita Federal's company registry card of a supplier with a CNPJ: legal name, legal nature, share capital, size, opening date, registration status, CNAE, UF, municipality, from one monthly release (`snapshot`). **Enrichment read beside the supplier**: it never changes `supplier.kind`, `canonical_name` or `legal_nature`. A supplier whose own CNPJ is a branch takes the headquarters' establishment data. | cadastro CNPJ, "Dados Abertos do CNPJ", razão social, capital social, porte, situação cadastral | overwriting `supplier` columns with it; "company profile" | table `supplier_registry`, ADR-028 |
| `supplier_partner` ("partner", "sócio", QSA) | One member of a company's *Quadro de Sócios e Administradores*, stored **exactly as the Receita publishes it**: a natural person's document is the Receita's mask (`***123456**`), never a CPF; the normalised name is kept for the later CC-4 matching rule, and nothing is matched to a person yet (the indicator `dirigente_comum` only matches a partner to the same partner of another company, see *shared partner*, ADR-031). | sócio, QSA, quadro societário | "owner" (a partner is not necessarily an owner), "shareholder"; a person link before CC-4 | table `supplier_partner`, ADR-028, `data/data_quality.md` B4 |
| `indicated_by_*` | For "X (EX-PARLAMENTAR Y)" rows: the successor X who directed ex-member Y's emenda money. | EX-PARLAMENTAR | rewriting the author | ADR-021 §5 |
| `quota_expense` | One reimbursed expense of the parliamentary allowance, Câmara or Senado (`house`). | **Cota parlamentar**: CEAP (Câmara, "Cota para Exercício da Atividade Parlamentar") and CEAPS (Senado) | "CEAP" for Senate data; "reimbursement" for the row | table `quota_expense`, ADR-019 |
| `gross_brl` / `glosa_brl` / `net_brl` / `refund_brl` | Document value / disallowed part / net reimbursed / refund, signed, as the source has them (Senado has only net). | vlrDocumento / vlrGlosa / vlrLiquido / vlrRestituicao; Senado `valorReembolsado` | summing gross as "spent" | `data/data_dictionary.md` §7–8 |
| líquido | Displayed money is net (refunds netted). UI labels say "líquido". | líquido | unlabeled totals | ADR-019 Consequences |
| unified total | Amendments + quota for one payer or supplier, computed in **one** shared function. | — | re-deriving the sum per endpoint | ADR-015, ADR-020 §3 |

### Counterparties

| Code term | Meaning | Source / UI term (pt-BR) | Avoid | Home |
| --- | --- | --- | --- | --- |
| `supplier` | The single counterparty dimension for both quota expenses and amendment payments. `kind` ∈ `company`, `public_entity`, `airline_no_cnpj`, `individual_aggregate`, `unidentified`. | CEAP context: **fornecedor**; amendment context: **favorecido / beneficiário** | a second counterparty table; "vendor" | table `supplier`, ADR-019 §3, ADR-021 §6 |
| `company` / `public_entity` | Supplier with a valid CNPJ; CGU "Natureza Jurídica" (CONCLA public-administration group) decides public vs company in either load order. | empresa / ente público | name-heuristic overriding a legal nature | ADR-021 §6 |
| `individual_aggregate` | Masked-CPF people aggregated per mandate (quota) or per author (`individual:author:<id>`). No name, no CPF stored. | Pessoa Física | storing a CPF or a person's name | ADR-019 §3, ADR-021 §6, migration 010 |
| beneficiary (legacy) | The pre-v2 table `beneficiaries` and the Neo4j `:Beneficiary {cnpj_cpf}` nodes, dropped in P3-7. Survives only as the `beneficiary_{cnpj}` compatibility id and the `:Beneficiary` second label of v2 `:Supplier` nodes. | — | using it as a concept in new code | `database_schema.md` "Retired legacy schema", `graph_schema.md` |
| payment intermediary | A CNPJ that receives money on behalf of others (Banco do Brasil `00000000000191`), kept as `public_entity` with a note, excluded from the graph. | — | ranking it as a recipient | ADR-021 §6 |
| supplier totals | Unified signed money per supplier from both facts (amendment + quota, quota split by house), distinct payers (a person counts once across houses and sources), `is_shared`, `graph_eligible`. Replaced the legacy `company_totals` (dropped in P3-7). | Cota parlamentar (líquido) + emendas | "company totals" for v2; unsigned sums | MV `supplier_totals` (migration 012), ADR-022 |
| graph eligibility | Which suppliers may enter the graph: `company`, `public_entity`, `airline_no_cnpj`; never the payment intermediary, `unidentified` or `individual_aggregate`. | — | per-loader filters | `supplier_graph_eligible()` (migration 012), ADR-022 CC-2 |

### Indicators

| Code term | Meaning | Source / UI term (pt-BR) | Avoid | Home |
| --- | --- | --- | --- | --- |
| indicator | A neutral statistical pattern in public data (concentration, overlap, recurrence of payments), one of nine codes, computed as a materialised view. It is never a finding of irregularity. | **Indicador** (page: "Indicadores de Concentração e Recorrência") | "alerta", "sinal de fraude", "risco", "score", "red flag" | MVs `indicator_<code>` (migrations 016, 019, 022), `data/indicators_methodology.md`, ADR-024 |
| indicator payer | Who a payment counts for in an indicator: a person (once across houses and authors) or a collective author (`bancada`, `comissao`, `relator`). `person_unresolved` and `unknown` authors are never a payer. | autor | treating an unresolved author as a person | `indicator_amendment_flow` (migration 016), ADR-024 §5 |
| `legal_nature_group` | `for_profit` / `nonprofit` / `public` / `unknown`, derived from the CGU "Natureza Jurídica" by CONCLA prefixes (`public` equals the loader's `public_entity` rule). | natureza jurídica: Empresas (fins lucrativos), Entidades sem fins lucrativos, Entes públicos, outras ou não informada | a second public/company rule; "type" | SQL function `legal_nature_group` (migration 016), ADR-024 §6 |
| shared partner | A natural person of the QSA found in two or more companies by the composite key **normalised name + the Receita's masked document** (`***123456**`); a registry link between companies, never an identity and never a link to a parliamentarian or any other person. Rows carry only how many there are (`partner_count`). | sócio ou dirigente comum; "vínculo cadastral em base pública" | "laranja", "testa de ferro", naming or exporting the partner, matching by name alone | MV `indicator_dirigente_comum` (migration 022), ADR-031 |
| payment path | How an amendment's money reached an entity of `dirigente_comum`: `convenio` (an amendment of the parliamentarian has a convênio whose convenente is the entity) or `direto` (a federal body paid its own supplier, chosen by its procurement); a set is `misto` when it has both. | Convênio · Pagamento direto · Convênio e pagamento direto | reading a direct payment as the parliamentarian's choice of supplier | `amendment_convenio.convenente_supplier_id` (ADR-023), migration 022, ADR-031 |
| `row_key` | The stable, URL-safe key of one indicator row (unique per view); the handle of a row's evidence. | — | ad-hoc composite ids per router | MVs `indicator_<code>`, ADR-024 §8 |
| indicator disclaimer | The mandatory methodological text shown with every indicator and written at the top of every export: statistical patterns, **not** an accusation, indication or proof. | Aviso legal e metodológico | dropping or shortening it per surface | `data/indicators_methodology.md` (one home) |

### Data platform

| Code term | Meaning | Source / UI term (pt-BR) | Avoid | Home |
| --- | --- | --- | --- | --- |
| partition | The unit replaced atomically and reconciled (a CEAP year, a CEAPS year, a CGU snapshot); logged in `dataset_partition`. | — | "upsert", "incremental merge" | ADR-019 §2 |
| `source_row_hash` | SHA-256 identity of one source row (normalised line + file + ordinal). | — | natural-key upserts | ADR-019 §1 |
| reconciliation | Persisted row count and BRL sum equal the source, or the load rolls back. | — | "best effort" loads | ADR-019 §2 |
| person totals | A person's unified signed money: amendments of all the person's authors (both houses) plus the líquido quota of all the person's mandates (both houses); one total per person, never per mandate or author. | total do(a) parlamentar | summing per legacy deputy id; per-request laterals | MV `person_totals` (migration 013), `queries/people.py` `PERSON_TOTALS_JOIN` |
| read-model refresh | The step every v2 load ends with: prune fact orphans, refresh the migration-012/013/016 views, reconcile `supplier_totals` and `person_totals` with the facts, gate glued-digit names and ineligible indicator suppliers. | — | refreshing views ad hoc | `pipelines/v2_read_model.py`, `make read-model-v2`, ADR-022 §2, ADR-024 |
| data profile | `DATA_PROFILE ∈ {full, pix, free_tier}`: which amendment types and graph pairs a deployment loads, whether the QSA is loaded (`enrichment.partners`, ADR-028), plus a graph budget (190,000 for size-limited targets) and, for `free_tier`, a graph year window (`graph.window.latest_years`, graph only — never limits PostgreSQL-backed reads). | — | hard-coding a type filter | ADR-019 §4, ADR-028 §9, `ingestion/profiles.yaml` |
| graph projection | The Neo4j graph, a **derived, rebuildable read model** of PostgreSQL, shaped by the profile. Never a source of truth. | — | writing facts only to Neo4j | ADR-013, ADR-019 §4, ADR-022 §3–4; `pipelines/v2_graph_loader.py`, `make graph-v2` (P3-2) |
| entity id | Public prefixed ids: `deputy_{camara_id}` (Câmara compatibility alias of a person), `beneficiary_{cnpj}` (supplier with that CNPJ), `person_{id}`, `author_{id}`, `supplier_{id}` (supplier without CNPJ); parsed in one place. | — | parsing ids per router | `backend/app/queries/entity_ids.py`, `api_contracts.md` "Entity ids", ADR-020 §3, ADR-022 §5 |
| read source | The one data model every API endpoint reads: v2 (ADR-022 §1). The `DATA_READ_SOURCE` switch (`legacy` / `v2`) existed from P3-3 to P3-7 and is gone. | — | reintroducing a second read path; per-endpoint or per-request switches | ADR-022 §1, `api_contracts.md` "Read source" |

## Bounded contexts

Subdomain types: **core** = the money-to-people attribution that is the product; **supporting** =
needed and project-specific; **generic** = solved problems, keep thin.

| Context | Type | Owns (PostgreSQL / Neo4j) | Writer (ingestion) | Reader (backend, ADR-020) | Decisions |
| --- | --- | --- | --- | --- | --- |
| **Identity** | core | `person` (incl. internal `cpf_hash` and `cpf_mask_hash`), `person_identity`, `mandate`, `author`, `identity_review` | `camara_identity_loader`, `senado_identity_loader`, `identity_resolution`, `siop_authors`, `cpf_mask` | `queries/people.py` (profiles, amendments, quota, peer distribution), `queries/authors.py`; DB: `mandate_for_amendment`, `amendment_mandate`, `person_current_mandate` (migration 012), `person_totals` (migration 013) | ADR-018, ADR-021, ADR-032 |
| **Amendments** | core | `amendment`, `amendment_payment`, `amendment_convenio` | `cgu_amendments_reader`, `cgu_amendments_loader` | `queries/amendments.py` (list per person/author, `get_amendment` detail with convênios) | ADR-019, ADR-021, ADR-023 |
| **Quota expenses** | core | `quota_expense` | `ceap_v2_loader`, `ceaps_loader` | `queries/quota.py` | ADR-019 |
| **Indicators** | supporting | `indicator_amendment_flow` view; MVs `indicator_sobreposicao`, `indicator_autor_unico`, `indicator_concentracao_autor`, `indicator_concentracao_coletiva`, `indicator_cota_compartilhada`, `indicator_fora_da_uf`, `indicator_recorrencia` (migration 016), `indicator_inicio_recente` (migration 019; also reads the Suppliers context's `supplier_registry` along `supplier_id`), `indicator_dirigente_comum` (migration 022, ADR-031; also reads `supplier_registry` and `supplier_partner` along `supplier_id`, and the Amendments context's `amendment_convenio`); functions `legal_nature_group`, `indicator_amendment_author_uf` (migration 016). Never writes a fact. | refreshed by `v2_read_model` after `person_totals` | `queries/indicators.py` (registry, rows, evidence, provenance), `routers/indicators.py`, `app/indicator_csv.py` + `app/indicator_labels.py` (CSV tables and LEIA-ME texts, PR A6, ADR-026), `app/indicator_xlsx.py` (Excel workbooks, ADR-027) | ADR-024, ADR-026, ADR-027, ADR-031 |
| **Suppliers** | supporting | `supplier`; `supplier_registry`, `supplier_partner`, `registry_lookup` (Receita Federal enrichment, ADR-028); `supplier_totals` MV | `supplier_dim` (called by the quota and amendment loaders; `prune_orphan_suppliers`; read-only `match_convenente` for ADR-023); `rfb_cnpj_loader` / `rfb_cnpj_reader` (registry and QSA of the suppliers that have a CNPJ; reads `supplier`, writes only the three registry tables, ADR-028); `supplier_totals` refreshed by `v2_read_model` | `queries/suppliers.py` (profile + `RegistryCard`), `queries/partners.py` (the QSA; PR B2) | ADR-019 §3, ADR-021 §6, ADR-015, ADR-028 |
| **Graph projection** | supporting | Neo4j nodes/relationships | `v2_graph_loader` (`make graph-v2`, P3-2); `retire_legacy_graph` (one-off P3-7 removal of the legacy graph) | `queries/graph.py` (v2 namespace) | ADR-001, ADR-013, ADR-015, ADR-019 §4, ADR-022 §3–4 |
| **Search** | supporting | `pg_trgm` indexes, `immutable_unaccent`; trigram indexes on `supplier_totals.name` and `person_current_mandate.display_name` (migration 012) | migrations | `queries/search.py` | ADR-014 |
| **Loading platform** | generic | `dataset_partition`, `profiles.yaml`, HTTP cache | `partition_load`, `normalize`, `http_cache`, `profiles`, `v2_read_model`, `v2_graph_loader` | `queries/meta.py` (data profile: profile, graph_profile, types, periods, source state; `GET /meta/data-profile`) | ADR-007, ADR-019, ADR-022 |
| **Exploration (API + UI)** | supporting | none; HTTP contracts and pages | — | `backend/app/routers/*` (HTTP only), `queries/stats.py` (dashboard headline and macro timeline over the Identity and Suppliers read models, amendments and quota), `queries/entity_ids.py`, `queries/external_links.py` (the **one** builder of deep links to the Portal da Transparência / TransfereGov, ADR-023 §5), `frontend/src/*` | ADR-006, ADR-016, ADR-020, `api_contracts.md` |
| **Legacy** (retired in P3-7) | — | none left: `deputies`, `beneficiaries`, `amendments`, `ceap_expenses`, `sync_logs`, `company_totals` dropped by migration 014 (guard `app/legacy_retirement.py`); `:Deputy`, `:Beneficiary {cnpj_cpf}`, `PAID_VIA_CEAP` removed by `retire_legacy_graph` | none (the legacy loaders were deleted) | none (`queries/legacy.py` deleted) | ADR-013, ADR-018 Consequences, ADR-022 §6 / CC-4 |

## Context map (allowed dependencies)

```text
            external sources (Câmara API, Senado API, CGU ZIP/SIOP codes)
                         │  translated at the loader boundary (normalize.py) — anti-corruption layer
                         ▼
   Loading platform ──► Identity ──► Amendments ──┐
   (partitions,         │            ▲            │
    profiles)           └──► Quota ──┤            ├──► Graph projection (derived, rebuildable)
                              expenses│            │
                         Suppliers ◄──┴────────────┘──► Search
                                         │
                                         ├──► Indicators (derived views over Identity, Amendments,
                                         │     Quota expenses and Suppliers; read-only)
                                         ▼
                              Exploration (routers → queries/<context>.py → UI)
```

Rules:

1. **The database schema is the shared contract** between ingestion and backend. They are
   separate build contexts (`docker-compose.yml` `build: ./backend`, `build: ./ingestion`) and
   never import each other. A rule both sides need is defined once **in the database** (view,
   SQL function, column) or once on the side that owns it. Example: the ADR-021 §2 mandate
   rule becomes one SQL function/view in P3, not a copy of `identity_resolution.pick_mandate`.
   Migrations (`backend/alembic/versions/`) are the only way the contract changes.
2. **Sources are translated at the loader boundary.** Source spellings (`vlrLiquido`,
   "Tipo de Emenda", masked CPFs, `S/I`) never travel past the loader. Downstream code sees
   only glossary terms (e.g. the five type slugs, `net_brl`).
3. **Dependencies point one way:** Identity ← Amendments / Quota expenses; Suppliers ← Amendments /
   Quota expenses; everything ← Graph projection, Search and Indicators. Identity never reads money tables;
   Suppliers never reads identity, except the per-mandate/per-author key of
   `individual_aggregate`.
4. **Only Suppliers' functions create or reclassify `supplier` rows** (`supplier_dim`). Other
   loaders call them and do not write `supplier` directly.
5. **Graph projection is downstream only.** Nothing reads Neo4j to decide a PostgreSQL fact;
   the graph is rebuilt from PostgreSQL under the active profile and budget.
6. **Backend reads through its context's query module.** A router imports query functions,
   never another router, and contains no SQL/Cypher (ADR-020 §1). A query module may join another
   context's tables only along published foreign keys (`amendment.author_id`, `author.person_id`,
   `quota_expense.mandate_id`, `*.supplier_id`); shared rules (unified total, profile filter,
   entity-id parsing, money/sign convention) are imported, never re-implemented (ADR-020 §3).
7. **External links have one home.** A URL to an official portal is built only by a pure function of
   `queries/external_links.py` (never concatenated in a router, another query module or a component),
   returns `None` for a key that is not a well-formed identifier, and is never fetched server-side (ADR-023). The frontend renders such a link only through `ds/ExternalLink`, which refuses any host outside `lib/external.ts`.
8. **Legacy is retired.** The legacy tables, graph labels, loaders and read path were removed in P3-7; never reintroduce a dependency on them.
9. **New context, new ADR.** Adding a context or changing an arrow above is an architectural
   decision: write an ADR, then update this doc.
