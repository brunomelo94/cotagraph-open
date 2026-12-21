---
id: data-dictionary
title: "Data Dictionary — Column Definitions"
type: data
status: current
tags: [data-dictionary, columns, schema, ceap, amendments, camara-api, company-totals]
related: [data/data_sources, architecture/database_schema, architecture/graph_schema]
created: 2026-04-07
updated: 2026-11-28
summary: "Column-level mapping from each ingested source to the Data foundation v2 tables and graph (identity APIs, CEAP / CEAPS → quota_expense, CGU amendments → author / amendment / amendment_payment, the v2 read model, the indicator views, the v2 graph projection, the Receita Federal registry + QSA), plus the source-field record of the legacy loaders and tables removed in P3-7 (§§ 1–5, historical)."
---

# Data Dictionary

> **§§ 1–5 are historical (P3-7).** They map sources to the legacy loaders (`amendments_loader`,
> `ceap_zip_loader`, `ceap_api_fetcher`, `ceap_graph_loader`), tables (`deputies`, `beneficiaries`,
> `amendments`, `ceap_expenses`, `company_totals`) and the legacy `:Deputy` graph, all removed in P3-7
> (migration 014, `retire_legacy_graph`). They stay as the record of the source fields and of known
> legacy defects; the current mappings are §§ 6–12.

The v2 mappings (§§ 6–13) are verified against `ingestion/pipelines/` and migrations 009–021.
Table/DDL detail lives in `architecture/database_schema.md`; graph detail in
`architecture/graph_schema.md`.

## 1. `emendas_por_favorecido_partidos.csv` — Amendments (legacy, removed in P3-7)

**Path:** `<local CSV, removed in P3-7>` (mounted as `$CSV_PATH`)  
**Source:** CGU Portal, enriched by an external script (`src/insert_parties.py`, not in this repo)  
**Read by:** `amendments_loader.py`

| Column | Type | Maps to | Notes |
| --- | --- | --- | --- |
| `Código da Emenda` | str | `amendments.amendment_code` | Float-formatted (e.g., `202445000000.0`); cast to int string. A program code, not a per-row key (`data_quality.md` A4) |
| `Código do Autor da Emenda` | int | `deputies.camara_id` / `amendments.deputy_camara_id` | **SIOP author code, not a Câmara id** (ADR-010). Remapped to the canonical Câmara id by normalised name at load time (`resolve_canonical_id`); unmatched authors keep the SIOP id |
| `Nome do Autor da Emenda` | str | `deputies.name`, `deputies.name_aliases` | Most frequent name per author code is canonical; all variants go to `name_aliases` |
| `Número da emenda` | int | — | Not stored |
| `Tipo de Emenda` | str | `amendments.amendment_type`, `SENT_AMENDMENT.amendment_type` | All rows: `"Emenda Individual - Transferências Especiais"` |
| `Ano/Mês` | int | `amendments.year_month`, `amendments.year` | Format `YYYYMM`; year = `value // 100` |
| `Código do Favorecido` | str | `beneficiaries.cnpj_cpf`, `amendments.beneficiary_cnpj` | Zero-padded to 14 digits and checksum-validated (`validate_cnpj`); invalid rows are skipped |
| `Favorecido` | str | `beneficiaries.name` | |
| `Natureza Jurídica` | str | `beneficiaries.legal_nature` | Stored verbatim (e.g. `"Estado ou Distrito Federal"`); no reclassification |
| `Tipo Favorecido` | str | — | Always `"Pessoa Jurídica"`; not stored |
| `UF Favorecido` | str | `beneficiaries.uf` — **and also `deputies.state`** | The CSV has no deputy UF, so the loader writes the beneficiary's UF into `deputies.state` (known bug, `context/status.md`; in CGU-ZIP mode, deputy state is derived from `mandate.uf`) |
| `Município Favorecido` | str | `beneficiaries.municipality` | Plain text; no IBGE code |
| `Valor Recebido` | int | `amendments.amount_brl` | Integer **centavos** → divided by 100. Rows ≤ 0 dropped. Rows sharing (author, CNPJ, amendment code, year_month) are summed |
| `siglaPartido` | str | `deputies.party` | Party acronym (26 unique) |

**Profiling summary (2026-04-08, raw CSV):** 36,590 rows, 798 author codes,
5,434 beneficiaries, 8 zero-value rows (0.02%), 0 blank codes. Payment years
span 2020 to 2024 (rows per year: 2020 1,625; 2021 4,538; 2022 3,727;
2023 15,184; 2024 11,516 — re-profiled 2026-10-05), so the file is not
2024-only.

---

## 2. CEAP Annual Files (`Ano-{year}.csv` inside the ZIP) → legacy `ceap_expenses` (removed in P3-7; v2: § 7)

**URL:** `http://www.camara.leg.br/cotas/Ano-{year}.csv.zip`  
**Read by:** `ceap_zip_loader.py` → `ceap_transform.normalize_zip_row` / `extract_deputies`

| Column | Maps to | Notes |
| --- | --- | --- |
| `ideCadastro` | `ceap_expenses.deputy_camara_id`, `deputies.camara_id` | Real Câmara id |
| `txNomeParlamentar` | `deputies.name` | Only when seeding a deputy not yet present |
| `sgPartido` | `deputies.party` | Seeding only |
| `sgUF` | `deputies.state` | Seeding only (the deputy's real UF) |
| `txtDescricao` | `ceap_expenses.expense_category` | |
| `txtFornecedor` | `ceap_expenses.supplier_name` | |
| `txtCNPJCPF` | `ceap_expenses.supplier_cnpj` | Kept only if it is a valid 14-digit CNPJ; **CPFs and invalid values become NULL** (not stored) |
| `datEmissao` | `ceap_expenses.expense_date` | First 10 chars (`YYYY-MM-DD`), stored as text |
| `vlrLiquido` | `ceap_expenses.amount_brl` | Net reimbursed value (parsed with `parse_brl`) |
| `numMes` | `ceap_expenses.month` | |
| `numAno` | `ceap_expenses.year` | |
| `ideDocumento` | `ceap_expenses.camara_document_id` | With `deputy_camara_id`, the upsert key (`uq_ceap_document`) |
| — | `ceap_expenses.source` | Literal `'zip'` |

`vlrDocumento`, `vlrGlosa`, `txtNumero`, `cpf`, `numLegislatura`,
`txtDescricaoEspecificacao` are not stored.

---

## 3. Câmara API (legacy `ceap_api_fetcher`, removed in P3-7)

### `GET /deputados`

Only `id` is used (list of active deputies to fetch). Names, photos and
party are **not** stored from this endpoint; `deputies.photo_url` exists in
the schema but no loader writes it.

### `GET /deputados/{id}/despesas` → `ceap_transform.normalize_api_record`

| Field | Maps to |
| --- | --- |
| (path `id`) | `ceap_expenses.deputy_camara_id` |
| `tipoDespesa` | `expense_category` |
| `nomeFornecedor` | `supplier_name` |
| `cnpjCpfFornecedor` | `supplier_cnpj` (valid CNPJ only, else NULL) |
| `valorLiquido` | `amount_brl` |
| `ano` / `mes` | `year` / `month` |
| `dataDocumento` | `expense_date` (first 10 chars) |
| `codDocumento` | `camara_document_id` |
| — | `source = 'api'` |

---

## 4. `company_totals` (legacy materialised view, migrations 004 → 005 → 007; dropped by 014)

One row per CNPJ appearing in `amendments` or `ceap_expenses` (excluding the
checksum-valid sentinel `00000000000000`). Refreshed by every loader that
writes amendments or CEAP.

| Column | Meaning |
| --- | --- |
| `cnpj` | 14-digit CNPJ (unique index) |
| `name` | Name from the money-dominant side: `beneficiaries.name` if `amendment_brl >= ceap_brl`, else the CEAP `supplier_name` (fallback to whichever exists) |
| `amendment_brl` | Sum of `amendments.amount_brl` |
| `ceap_brl` | Sum of `ceap_expenses.amount_brl` |
| `total_brl` | `amendment_brl + ceap_brl` |
| `payer_count` | Distinct deputies paying this CNPJ across amendments **and** CEAP |
| `is_shared` | `payer_count > 1` |

Indexes: `cnpj` (unique), `total_brl`, `payer_count`, trigram on `name` and
on `upper(immutable_unaccent(name))` (search, ADR-014).

---

## 5. Neo4j Property Quick Reference (legacy model, removed in P3-7)

Legacy graph model used by today's public API until P3-6 (`:Deputy` and `:Beneficiary {cnpj_cpf}`; `:Party`, `:State`, `:Municipality` were removed — ADR-013). For the Data foundation v2 graph projection (`:Person`, `:CollectiveAuthor`, `:Beneficiary:Supplier`, pair-aggregated `[:SENT_AMENDMENT]` and `[:PAID_VIA_QUOTA]`), see the authoritative reference in `architecture/graph_schema.md` § "Data foundation v2 graph projection".

| Element | Natural key | Properties |
| --- | --- | --- |
| `:Deputy` | `camara_id` (int) | `name`, `party` |
| `:Beneficiary` | `cnpj_cpf` (str, 14 digits) | `name`; amendment-sourced: `legal_nature`, `uf`, `municipality`; CEAP-sourced: `source = 'ceap'`; all: `payer_count` (unified, from `company_totals`, ADR-015) |
| `[:SENT_AMENDMENT]` | (`amendment_code`, `year_month`) per deputy/beneficiary pair | `amount_brl`, `year`, `amendment_type` |
| `[:PAID_VIA_CEAP]` | one per deputy/supplier pair | `total_brl`, `expense_count`, `years` (list) |

---

## 6. Identity APIs (v2)

### Câmara

* `/deputados?idLegislatura=N&itens=100&pagina=P&ordem=ASC&ordenarPor=id` (paginated list; repeats an id per status change; last row gives `siglaPartido` / `siglaUf` → `mandate.party` / `uf`, `nome` → `mandate.display_name` per legislature, legislature dates → `start_date` / `end_date`).
* `urlFoto` (list row; the fallback) and `/deputados/{id}` `ultimoStatus.urlFoto` (preferred) → `person_identity.photo_url` of the `camara` identity (`normalize_photo_url`: https and `.leg.br` only, else NULL; ADR-025). The URL is hotlinked, never downloaded.
* `/deputados/{id}` (details): `nomeCivil` → `person.civil_name`, `ultimoStatus.nomeEleitoral` → `display_name`, `dataNascimento` → `birth_date` (parsed with `parse_birth_date`: 1900-01-01..today, else NULL), `cpf` → `person.cpf_hash` (SHA-256 of 11 digits) and, when `CPF_MASK_HMAC_KEY` is set, `person.cpf_mask_hash` (keyed HMAC-SHA256 of positions 4–9 + `normalize_civil_name(nomeCivil)`, ADR-032; raw `cpf` is stripped before disk caching).

### Senado

* `/senador/lista/legislatura/{n}`
* `/senador/{code}`: `IdentificacaoParlamentar.UrlFotoParlamentar` → `person_identity.photo_url` of the `senado` identity (the source serves `http://`; upgraded to https, ADR-025), `NomeCompletoParlamentar`, `NomeParlamentar` (→ `mandate.display_name` of each kept mandate), `DadosBasicosParlamentar.DataNascimento` (→ `birth_date` via `parse_birth_date`, not `parse_source_date`, whose 1990–2100 window is for expense dates).
* `/senador/{code}/mandatos`: `Mandato.{CodigoMandato, UfParlamentar, PrimeiraLegislaturaDoMandato.NumeroLegislatura, Exercicios, Partidos}`. (Only mandates with at least one `Exercicio` starting on/after 2003-02-01 are kept).

---

## 7. CEAP → quota_expense (v2)

ZIP file `Ano-{year}.csv` from `http://www.camara.leg.br/cotas/Ano-{year}.csv.zip`.
Rows with invalid dates are kept (date mapped to NULL). Refunds (`vlrLiquido < 0`) are kept.

| Column | Maps to | Notes |
| --- | --- | --- |
| `ideCadastro` | `_member` | Used to resolve to `mandate_id` |
| `txNomeParlamentar` | `holder_label` | Only if `ideCadastro` is blank (e.g. leadership quotas) |
| `codLegislatura` / `nuLegislatura` | `_legislature` | `codLegislatura` preferred; fallback to start year of `nuLegislatura` |
| `numAno` | `year` | |
| `numMes` | `month` | Invalid months mapped to NULL |
| `datEmissao` | `expense_date` | Parsed with `parse_source_date` |
| `txtDescricao` | `category` | |
| `txtDescricaoEspecificacao` | `specification` | |
| `txtCNPJCPF`, `txtFornecedor`, `txtDescricao` | `_supplier` | Used to resolve `supplier_id` (supplier dimension) |
| `txtNumero` | `document_number` | |
| `indTipoDocumento` | `document_type` | |
| `numParcela` | `installment` | |
| `ideDocumento` | `source_document_id` | |
| `vlrDocumento` | `gross_brl` | |
| `vlrGlosa` | `glosa_brl` | |
| `vlrLiquido` | `net_brl` | |
| `vlrRestituicao` | `refund_brl` | |

**Deliberately not stored:** `cpf` (member), `txtPassageiro`, `txtTrecho`, `nuCarteiraParlamentar`, `numSubCota`, `numEspecificacaoSubCota`, `numLote`, `numRessarcimento`, `datPagamentoRestituicao`, `nuDeputadoId`, `urlDocumento`, and the CPF values embedded in `txtCNPJCPF`.

---

## 8. Senado CEAPS → quota_expense (v2)

URL: `https://adm.senado.gov.br/adm-dadosabertos/api/v1/senadores/despesas_ceaps/{year}`

| Column | Maps to | Notes |
| --- | --- | --- |
| `id` | `source_document_id` | |
| `tipoDocumento` | `document_type` | |
| `ano` | `year` | |
| `mes` | `month` | |
| `codSenador` | `mandate_id` | Senado `CodigoParlamentar`; resolved to the Senate mandate covering the competence month (staging key `_member`). |
| `tipoDespesa` | `category` | |
| `cpfCnpj`, `fornecedor`, `tipoDespesa` | `_supplier` | Used to classify and assign supplier ID. |
| `documento` | `document_number` | |
| `data` | `expense_date` | |
| `valorReembolsado` | `net_brl` | Only the reimbursed value exists; `gross_brl`, `glosa_brl`, and `refund_brl` are `NULL`. |

**Not stored:** `detalhamento` (often contains passenger/staff names), and the raw CPF values of individuals. `nomeSenador` is stored only as `holder_label` for rows without `codSenador`; CPFs embedded in `fornecedor` (MEI names) are masked.

---

## 9. CGU amendments → author / amendment / amendment_payment (v2)

### PorFavorecido and per-emenda columns

The single `EmendasParlamentares.zip` holds three CSVs (latin-1, `;`-separated, values in decimal-comma): `EmendasParlamentares_PorFavorecido.csv` (payments), `EmendasParlamentares.csv` (per-emenda attributes) and `EmendasParlamentares_Convenios.csv` (convênios, ADR-023; read since migration 015, see "Convênios → amendment_convenio" below). The convênios CSV measures agreement values, a different money concept from a payment.

From `EmendasParlamentares_PorFavorecido.csv` (13 columns, order matters):
- `Código da Emenda`: 12 digits; `amendment_code` (NULL if `Sem informação`).
- `Código do Autor da Emenda`: `author_code`.
- `Nome do Autor da Emenda`: `author_name`.
- `Número da emenda`: `number`.
- `Tipo de Emenda`: `type` (slugified to 5 categories).
- `Ano/Mês`: `payment_month` (first day of month).
- `Código do Favorecido`: `beneficiary_code`.
- `Favorecido`: `beneficiary_name`.
- `Natureza Jurídica`: `legal_nature`.
- `Tipo Favorecido`: `beneficiary_type`.
- `UF Favorecido`: `uf`.
- `Município Favorecido`: `municipality`.
- `Valor Recebido`: `value` (parsed from decimal-comma).

Placeholders like `Sem informação`, `S/I`, `-1`, and blank become `NULL`. `Código do Favorecido` and `Favorecido` are classified in memory and never stored for individuals (masked CPF / names of `Pessoa Fisica`).

From `EmendasParlamentares.csv` (per-emenda columns read to get attributes for an amendment code, picking the row with the largest `Valor Pago`):
- `Código da Emenda`
- `Localidade de aplicação do recurso`
- `Nome Função`
- `Nome Subfunção`
- `Valor Pago`

### Author codes

Code ranges mapped to `author.kind`:
- **Bancada:** 7102-7128. Extracts `UF` from the name.
- **Comissão:** 5001-5099 and 6000-6099.
- **Relator:** 8100 and -99.
- **Unknown:** `S/I`.
- **Person:** Any other integer. Mapped to `deputy`, `senator`, or `person_unresolved`.

`X (EX-PARLAMENTAR Y, ...)` names: the holder of the code is `Y` (the ex-member); `X` (the successor) is kept per payment row. "Plain names" are the rows without `EX-PARLAMENTAR`; they win for the author's `display_name`, and ex-names are used only when the code has no plain name.

### Stored columns and rules
Every `amendment` / `amendment_payment` column of migration 011 is listed. Migration 011 also changes:
- `author.person_id` / `author.house` (`camara` | `senado`): set for kinds `deputy` / `senator`, NULL for collective kinds and `person_unresolved`; `author.mandate_id` dropped (ADR-021). `author.kind` ∈ `deputy`, `senator`, `bancada`, `comissao`, `relator`, `unknown`, `person_unresolved`.
- `supplier.legal_nature`, `supplier.uf`, `supplier.municipality`: the CGU `Natureza Jurídica`, `UF Favorecido` and `Município Favorecido` of CNPJ favorecidos (the latest non-NULL value loaded; `legal_nature` only when it decided the kind); NULL for CEAP-only suppliers and individual aggregates.
- `amendment.id`: surrogate key.
- `amendment.code`: the 12-digit `Código da Emenda`, or a synthetic code `SI-` + the first 8 hex characters of the sha256 of `type|author_code|number|payment year` for emendas the CGU lists as `Sem informação`. A collision between two different keys raises `CguFormatError` and aborts the load.
- `amendment.synthetic_code`: boolean, true if code is synthetic.
- `amendment.type`: the type with most money (resolves multi-type codes).
- `amendment.author_id`: resolved author.
- `amendment.year`: digits 1-4 of `Código da Emenda`, or the payment year for `Sem informação`.
- `amendment.number`: from PorFavorecido.
- `amendment.function`, `amendment.subfunction`, `amendment.locality`: joined from `EmendasParlamentares.csv`.
- `amendment.created_at`, `amendment.updated_at`: timestamps (`now()` default).
- `amendment_payment.id`: surrogate key (bigint).
- `amendment_payment.amendment_id`: the `amendment` row of the payment's emenda code (or synthetic code), looked up by code at load time.
- `amendment_payment.payment_month`: `Ano/Mês` (first of month).
- `amendment_payment.type`: the actual type of the payment row (preserves type for multi-type codes).
- `amendment_payment.beneficiary_supplier_id`: resolved supplier.
- `amendment_payment.beneficiary_masked`: true for any individual favorecido: code starting with `*`, `Tipo Favorecido` starting with `PESSOA FISICA`, or a plain 11-digit code.
- `amendment_payment.beneficiary_type`: `Tipo Favorecido` through `optional_text` (e.g., "Inscrição Genérica"; the placeholders `''`, `-1`, `S/I`, `Sem informação` become NULL).
- `amendment_payment.uf`: kept only when exactly 2 letters A-Z (after upper-casing), else NULL.
- `amendment_payment.municipality`: through `optional_text` (placeholders become NULL).
- `amendment_payment.value_brl`: parsed decimal-comma value (negative/zero allowed).
- `amendment_payment.indicated_by_name`: the successor name `X` of `X (EX-PARLAMENTAR Y, ...)`, else NULL.
- `amendment_payment.indicated_by_person_id`: the single person whose exact name matches `X` and who has a mandate in force in `payment_month`; NULL otherwise (no match, several matches or no mandate in force).
- `amendment_payment.source_file`: file name.
- `amendment_payment.source_row_hash`: `row_hash(source_file, line_key, ordinal)` (sha256): the n-th identical line of the file gets ordinal n, so repeated lines stay distinct; repeats are counted as `duplicate_rows`.
- `amendment_payment.loaded_at`: load timestamp (`now()` default).

### Convênios → amendment_convenio

From `EmendasParlamentares_Convenios.csv` (12 columns, exact header required; one row = one (emenda, convênio) pair), migration 015, ADR-023:
- `Código da Emenda`: 12 digits → `amendment_id` (looked up by `amendment.code`); `Sem informação` rows are skipped (`skipped_no_code`: the file has no author code, so no synthetic code can be derived), as are codes with no `amendment` row (`skipped_no_amendment`: pre-2020 emendas, or types the profile does not load).
- `Tipo de Emenda`: `type` (the row's own slug; four of the five types occur, never Transferências Especiais as a rule, and it can differ from `amendment.type` for two-type codes).
- `Número Convênio`: `convenio_number`, text, 6 characters as published (298 distinct numbers are not purely numeric, e.g. `1AAQKR`); a blank number is a `CguFormatError`.
- `Convenente`: `convenente_name` (whitespace collapsed, otherwise as published). **There is no convenente CNPJ in the file.**
- `convenente_supplier_id` (derived, not a source column): the supplier among the same amendment's company / public-entity payees whose canonical name or alias equals the convenente name after `clean_supplier_name` and accent folding, only when exactly one matches; else NULL (`supplier_dim.match_convenente`).
- `Objeto Convênio`: `object_description` (whitespace collapsed; blank → NULL). `Nome Função` / `Nome Subfunção` / `Localidade do gasto`: `function` / `subfunction` / `locality` (placeholders → NULL).
- `Data Publicação Convênio`: `published_date`, strictly `dd/mm/yyyy` (blank → NULL, anything else is a `CguFormatError`). `Código Função` and `Código Subfunção` are not stored.
- `Valor Convênio`: `value_brl`, decimal-comma. The **agreement value, not a payment**: repeated on every row of a convênio shared by several emendas, never summed into amendment money; a blank value is a `CguFormatError`.
- `source_file` (the CSV name), `source_row_hash` (same `RowHasher` rule as payments), `loaded_at` (`now()` default).

---

## 10. v2 read model (migrations 012 and 013, P3-1 / P3-5)

Derived, not loaded: columns and indexes are in `architecture/database_schema.md` § "v2 read model".
Data rules that matter when reading them:

- **`supplier_totals`** — money is signed (CEAP/CEAPS refunds and CGU estornos lower the totals);
  `quota_brl` is the líquido Cota parlamentar of both houses, split into `quota_camara_brl` /
  `quota_senado_brl` (ADR-022 CC-3). A payer is a person, a non-person author or a quota holder
  label: a person who authored amendments and also spent quota with the same supplier, or sat in
  both houses, counts once. `name` never shows a glued 12+ digit number (the refresh refuses to
  publish one), except for a supplier the source names only by its CNPJ. Every kind is present;
  `graph_eligible` marks the CC-2 graph suppliers.
- **`person_current_mandate`** — the person's latest mandate, so a deputy who became a senator is
  listed as a senator of the Senado UF (e.g. "Efraim Filho": Senado, PB, `houses = {camara,senado}`).
- **`amendment_mandate`** — the mandate an amendment belongs to (ADR-021 §2); `covered = false`
  when no mandate was in force on 1 November of the year before (nearest mandate used); NULL
  mandate for collective and unresolved authors.
- **`person_totals`** (migration 013) — one row per person: signed amendment money of all the
  person's authors (both houses) plus the líquido quota of all the person's mandates (both houses),
  so a cross-house person has one total. Unresolved and collective authors have no person and never
  count here (they are authors, CC-5). Reconciled with the facts at every read-model refresh.

---

## 11. Neo4j graph projection (v2, P3-2)

Derived read model built by `ingestion/pipelines/v2_graph_loader.py` (`make graph-v2`, ADR-020, ADR-022). Schema, node labels (`:Person`, `:CollectiveAuthor`, `:Beneficiary:Supplier`), relationship types (`[:SENT_AMENDMENT]`, `[:PAID_VIA_QUOTA]`), constraints, and 6-step rebuild algorithm are documented authoritatively in `architecture/graph_schema.md` § "Data foundation v2 graph projection (P3-2 — ADR-020, ADR-022)".

---

## 12. Indicator views (migrations 016, 019 and 022, PRs A5 and B3, ADR-024, ADR-031)

Derived, not loaded: rules, thresholds and public titles are in `indicators_methodology.md`; DDL in
`architecture/database_schema.md` § "Indicator views". Money columns are signed `numeric(18,2)` BRL;
`year` is the payment year; every view has `row_key` (unique) and `rank` (by the view's money measure,
within the year where there is one). `legal_nature_group` is `legal_nature_group(supplier.legal_nature,
supplier.kind)`: `for_profit | nonprofit | public | unknown`. `supplier_uf` is `supplier.uf`;
`author_uf` / `party` / `house` come from `person_current_mandate` for a person (collective authors:
`author.uf`), except `fora_da_uf.author_uf`, the UF of the mandate of the amendment.

| View | Columns beyond `row_key`, `rank`, `legal_nature_group`, `supplier_uf`, `author_uf` |
| --- | --- |
| `indicator_sobreposicao` | `supplier_id`, `amendment_brl`, `quota_brl`, `total_brl`, `payer_count`, `amendment_payer_count`, `quota_payer_count`, `years[]` (no `author_uf`) |
| `indicator_autor_unico` | `supplier_id`, `year`, `person_id` (the top author), `party`, `house`, `total_brl` (supplier's year), `top_brl`, `share_pct` (`numeric(5,1)`), `payer_count` |
| `indicator_concentracao_autor` | `person_id`, `year`, `supplier_id` (the top beneficiary), `party`, `house`, `total_brl` (person's year), `top_brl`, `share_pct`, `beneficiary_count` |
| `indicator_concentracao_coletiva` | `supplier_id`, `year`, `author_id` (the top collective author), `author_kind` (`bancada`/`comissao`/`relator`), `total_brl`, `top_brl`, `share_pct`, `payer_count` |
| `indicator_cota_compartilhada` | `supplier_id`, `year`, `houses[]`, `person_ids[]`, `payer_count`, `total_brl`; `author_uf` is the shared UF |
| `indicator_fora_da_uf` | `person_id`, `supplier_id`, `year`, `party`, `house`, `total_brl` (money outside the UF); `author_uf` is the (smallest) mandate UF that differs from `supplier_uf` |
| `indicator_recorrencia` | `person_id` or `author_id` (collective; the other is NULL), `author_kind` (`person` or the collective kind), `supplier_id`, `party`, `house`, `years[]`, `year_count`, `total_brl` |
| `indicator_inicio_recente` (019) | `supplier_id`, `opening_date` (`supplier_registry.opening_date`), `first_payment_month` (first day of the month of the supplier's first amendment or quota payment), `days_to_first_payment` (that day minus `opening_date`, never negative), `amendment_brl`, `quota_brl`, `total_brl` (payments whose month begins within 365 days of the opening date), `payer_count`, `years[]` (payment years of that window); no `author_uf`; `legal_nature_group` is read from `coalesce(supplier.legal_nature, supplier_registry.legal_nature)` and `supplier_uf` from `coalesce(supplier.uf, supplier_registry.uf)` |
| `indicator_dirigente_comum` (022) | `person_id` (the parliamentarian), `supplier_id` (the lead entity: most money from the person), `party`, `house`, `years[]` (payment years of the person's money to the set), `first_payment_month`, `entity_count`, `root_count` (distinct CNPJ roots), `partner_count` (shared QSA natural persons who pass the timeline gate; a count, never a name or document), `total_brl` (the person's signed payments to the entities, all loaded years), `share_pct` (smallest concentration of the set), `payment_path` (`convenio` / `direto` / `misto`), `legal_nature_groups[]` (distinct groups of the set; the legal-nature filter matches any), and arrays in the order of the person's money: `entity_supplier_ids[]`, `entity_paid_brl[]`, `entity_share_pct[]` (the person's money over all the amendment money the entity received), `entity_payment_paths[]` (`convenio` / `direto`), `entity_legal_nature_groups[]`; `legal_nature_group` and `supplier_uf` are the lead entity's, both with the registry fallback of `indicator_inicio_recente` |

Rules that matter when reading them: suppliers are graph-eligible only (never an individual aggregate,
`unidentified` or Banco do Brasil); `person_unresolved` and `unknown` authors never appear; a person with
both a deputy and a senator author is one `person_id`; a quota-only supplier's `legal_nature_group` is
`unknown` (it has no CGU nature) unless it is a `public_entity` (`indicator_inicio_recente` and `indicator_dirigente_comum` are the
exceptions: they fall back to the registry nature, ADR-028). Each refresh logs
`indicator_rows_<code>` and `indicator_refresh_ms` in the `v2_read_model` partition stats.

## 13. Receita Federal CNPJ release → supplier_registry / supplier_partner / registry_lookup (migration 018, ADR-028)

Source columns and file layout are in `data_sources.md` § 2a; DDL in `architecture/database_schema.md` § "Migration 018". Rules in
`rfb_cnpj_loader.build_rows`. A supplier is matched by its CNPJ's 8-digit root (`cnpj_basico`); a supplier whose root is not in `Empresas` gets no row.

| Table.column | Source (file: column) | Rule |
| --- | --- | --- |
| `supplier_registry.legal_name` | Empresas: `razao_social` | `mask_cpf_runs` (MEI names embed a CPF) |
| `.legal_nature_code` / `.legal_nature` | Empresas: `natureza_juridica` → `Naturezas.zip` | label NULL (counted) when the code is not in the lookup |
| `.share_capital_brl` | Empresas: `capital_social` | decimal comma → `NUMERIC(18,2)`; blank → NULL |
| `.company_size_code` / `.company_size` | Empresas: `porte` | `00` Não informado, `01` Microempresa, `03` Empresa de pequeno porte, `05` Demais |
| `.is_headquarters` | Estabelecimentos: `identificador_matriz_filial` | `true` when `"1"` (head office), `false` when `"2"` (branch), `NULL` if own establishment is absent (ADR-030) |
| `.registration_status_code` / `.registration_status` / `.registration_status_date` | Estabelecimentos: `situacao_cadastral`, `data_situacao_cadastral` | from the supplier's own establishment; `01` Nula, `02` Ativa, `03` Suspensa, `04` Inapta, `08` Baixada; date `yyyymmdd`, `0`/blank → NULL |
| `.opening_date` | Estabelecimentos: `data_inicio_atividade` | **the head office's** (`identificador_matriz_filial = '1'`) date when available, else own establishment's (ADR-030) |
| `.cnae_main_code` / `.cnae_main` / `.cnae_secondary_codes` | Estabelecimentos: `cnae_fiscal_principal` → `Cnaes.zip`, `cnae_fiscal_secundaria` (comma list) | from the supplier's own establishment; secondary codes kept as codes only |
| `.uf`, `.municipality_code` / `.municipality` | Estabelecimentos: `uf`, `municipio` → `Municipios.zip` | from the supplier's own establishment; the RFB's municipality code is its own (TOM), not IBGE's |
| `.snapshot`, `.source_row_hash` | the release folder `YYYY-MM`; sha-256 of the Empresas + Estabelecimentos lines and the CNPJ | |
| `supplier_partner.partner_kind` | Socios: `identificador_de_socio` | `1` → `legal_entity`, `2` → `natural_person`, `3` → `foreign`; any other value fails the run |
| `.partner_name`, `.partner_name_norm` | Socios: `nome_socio` | `mask_cpf_runs`; `normalize_civil_name` for the norm (the CC-4 matching key; nothing matches on it yet) |
| `.partner_document` | Socios: `cnpj_cpf_do_socio` | natural/foreign: only the mask `***123456**`; legal entity: 8 or 14 digits; else NULL (counted `partner_documents_rejected`) |
| `.qualification_code` / `.qualification` | Socios: `qualificacao_do_socio` → `Qualificacoes.zip` | |
| `.entry_date` | Socios: `data_entrada_sociedade` | `yyyymmdd`, `0`/blank → NULL |
| `registry_lookup` | `Cnaes`, `Naturezas`, `Qualificacoes`, `Motivos`, `Municipios` | `(snapshot, kind, code) → label`, `kind` ∈ `cnae`, `natureza`, `qualificacao`, `motivo`, `municipio` |

Read by: the API (PR B2) — `supplier_registry` as the `registry` card of `GET /companies/{cnpj}` / `/suppliers/{id}`, `supplier_partner` as `GET …/partners` (name, kind, document as stored, qualification, entry date; `partner_name_norm`, `source_row_hash` and `loaded_at` are never served) — and the company page; `registry_lookup` only at load time (its labels are denormalised into the registry rows).

Not read: `qualificacao_responsavel`, `ente_federativo`, `nome_fantasia`, `motivo_situacao_cadastral` (the `motivo` lookup is stored for later), `pais`,
all address, phone and e-mail columns, the representative columns and `faixa_etaria` of Socios, and `Simples.zip`. Several suppliers can share a root
(a headquarters and its branches): each gets its own registry row and its own copy of the partners (the hash includes the supplier's CNPJ).
