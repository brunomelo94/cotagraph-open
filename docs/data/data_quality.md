---
id: data-quality
title: "Data Quality, Compliance & Integrity"
type: data
status: current
tags: [data-quality, data-integrity, compliance, lgpd, cnpj, validation, identity]
related: [data/data_sources, data/data_dictionary, context/status]
created: 2026-04-07
updated: 2026-11-28
summary: "Data quality findings (amendments CSV profiling 2026-04-08, plus later findings: SIOP vs Câmara ids, sentinel CNPJ, company naming), compliance decisions (LGPD, CGU license), and the integrity checks that are actually implemented vs only designed."
---

## A. Data Quality — Validation Results (2026-04-08)

### A1. CNPJ Validation — ALL VALID

**Finding:** All 5,434 unique `Código do Favorecido` values pass the CNPJ modulo-11 checksum after zero-padding to 14 digits. Zero invalid codes. Zero CPFs. All beneficiaries are `Pessoa Jurídica`.

**Code length distribution:** 9 digits (1), 10 digits (9), 11 digits (6), 12 digits (25), 13 digits (1,780), 14 digits (3,613).

**Decision:** Left zero-pad all codes to 14 digits in ETL. No records need to be dropped for invalid codes.

---

### A2. Valor Recebido Unit — CENTAVOS

**Finding:** Values are integers representing centavos (1/100 of BRL).

- Grand total as reais: R$ 2 trillion (absurd)
- Grand total as centavos: **R$ 20.7 billion**. *(Correction 2026-10-05: this is not a 2024-only figure. The `Ano/Mês` column spans 2020-2024 — by year: 2020 R$ 0.62B, 2021 R$ 2.00B, 2022 R$ 1.62B, 2023 R$ 8.78B, 2024 R$ 7.68B, re-profiled from the CSV.)*
- Largest single row: R$ 17.2M (Município de Macapá) — plausible for a municipal transfer

**Decision:** Divide by 100 in ETL. Store as `DECIMAL(15,2)` in PostgreSQL, as float in Neo4j edge properties.

---

### A3. Deputy Name/ID Discrepancy — TRIVIAL

**Finding:** 808 unique names map to 798 unique IDs. Two separate issues:

1. **5 names map to 2 IDs each** — deputies who served multiple legislatures (different `camara_id` per term):

   - "ALAN RICK" → IDs 3036, 4394
   - "BETO FARO" → IDs 2152, 4266
   - "ATILA LIRA" → IDs 1935, 4309
   - "EFRAIM FILHO" → IDs 2449, 4270
   - "LAERCIO OLIVEIRA" → IDs 2608, 4274

2. **15 IDs map to 2 name variants** — typos, abbreviations, name changes:

   - ID 4181: "NELSINHO TRAD" / "NELSINHO TRAD FILHO"
   - ID 3924: "JUNIO AMARAL" / "CABO JUNIO AMARAL"
   - ID 2532: "PAULO PEREIRA DA SILVA" / "PAULINHO DA FORCA"
   - (10 more similar cases)

**Decision:**

- Group by `Código do Autor da Emenda` (ID), not name.
- Use the most frequent name as canonical display name.
- Store all variants in a `name_aliases` text array (for search/autocomplete).
- Multi-legislature deputies: treat each `camara_id` as a separate node. They are technically different mandates.

> **Superseded premise (2026-07):** these "IDs" turned out to be SIOP
> amendment-author codes, not Câmara ids. Once CEAP data (real Câmara ids)
> was loaded, the same person appeared twice. Resolved by name-based
> identity merging — see A8 and ADR-010/011/012.

---

### A4. Código da Emenda — NOT A PER-ROW KEY

**Finding:** Only **168 unique** `Código da Emenda` values across 36,590 rows. This is a budget program/type code (e.g., `202443000000.0`), not a unique amendment identifier. Multiple deputies send money to multiple beneficiaries under the same emenda code.

**Decision:** The natural key for a row (and for Neo4j edge deduplication) is the composite: `(Código do Autor da Emenda, Código do Favorecido, Código da Emenda, Ano/Mês)`. Use this as the `MERGE` key when creating `:SENT_AMENDMENT` edges.
**(v2: see A20)**

---

### A5. Zero-Value Rows — NEGLIGIBLE

**Finding:** 8 out of 36,590 rows (0.02%) have `Valor Recebido = 0`. No negative values.

**Decision:** Filter `Valor Recebido <= 0` before loading. 8 rows is negligible.
**(v2: see A20)**

---

### A6. Beneficiary Deduplication

**Strategy unchanged:** CNPJ (zero-padded to 14 digits) is the natural key. Two records with the same CNPJ but different names: keep the longest name as canonical. Log discrepancies.

---

### A7. State Governments as Beneficiaries

Top beneficiaries include state governments (e.g., "ESTADO DE MINAS GERAIS", "ESTADO DA BAHIA"). `Natureza Jurídica` is stored verbatim in `beneficiaries.legal_nature` (e.g., `"Estado ou Distrito Federal"`). They are ordinary `:Beneficiary` nodes; the `:State` nodes and `:LOCATED_IN` edges originally planned were removed from the graph (ADR-013). Such public entities are large hubs — `/graph/expand`'s `max_payers` filter exists to suppress them.

---

### A8. Two deputy id spaces (SIOP vs Câmara) — RESOLVED with known residue

**Finding (2026-07):** the amendments CSV's author codes are SIOP ids; CEAP
uses real Câmara ids. The same person was stored twice.

**Decision:** ADR-010 (migrate to the Câmara id), ADR-011 (match key is
name-only — amendment-side `deputies.state` is a beneficiary UF), ADR-012
(accent-insensitive key). Strict 1:1 matches only; homonyms stay as visible
duplicates. Residue: 117 SIOP-sourced deputy rows remain unmerged
(senators, ex-deputies, ambiguous names), and their `deputies.state` still
holds a beneficiary UF (open item in `context/status.md`).

**v2 (Phase 1):** Identity resolution now matches `civil_name_norm` + `birth_date` across houses, and `cpf_hash` within Câmara (ADR-018). Ambiguous matches go to a manual review queue (`identity_review`) instead of being merged automatically. The old `deputies` merge rules applied only to the legacy tables, dropped in P3-7.

### A9. CNPJ `00000000000000` passes the checksum — EXCLUDED

**Finding (2026-08):** all-zeros satisfies the modulo-11 checksum and appears
in CEAP data, merging unrelated suppliers into one fake shared company.

**Decision:** excluded from `company_totals` (migration 007). Of the ten
repeated-digit 14-digit strings, only all-zeros both passes and occurs.

### A10. Company display name across sources — MONEY-DOMINANT SIDE

**Finding (2026-08):** picking `min(name)` across `beneficiaries` and CEAP
`supplier_name` mislabelled 45 amendment-dominant companies (e.g. a
municipality shown under a hotel's name).

**Decision:** `company_totals.name` comes from the side carrying more money
(migration 007).

### A11. Test fixtures must never use real identifiers

**Finding (2026-08):** a test inserted a real airline's CNPJ with a truncated
name and never cleaned it up, corrupting `company_totals`' displayed name.

**Decision:** sentinel ids/CNPJs only, plus real-data guard fixtures
(`process/testing_strategy.md`).

### A12. CEAP ZIP loading quirks — ACCEPTED

**Findings (2026-10):**
1. **`ideDocumento = 0` collapse:** `uq_ceap_document` unique constraint is `(deputy_camara_id, camara_document_id)`. Documents with `ideDocumento=0` collapse under this key.
2. **Missing `ideCadastro`:** rows without this field are dropped (these are leadership/party quotas).
3. **Invalid dates:** ~499 rows lack an `expense_date`; some rows have odd dates (e.g. 2002 within the 2024 ZIP).

Correction (2026-10): loss is ~72k rows / R$ 10.2 M, half not `ideDocumento=0`, refunds dropped ~R$ 27 M.

**Decision:** Fixed in v2 tables by `ceap_v2_loader`; the lossy legacy `ceap_expenses` was read until the P3-6 switch and dropped in P3-7.

### A13. Senado CEAPS quirks

**Findings (2026-10):**
1. Future/odd dates inside a year file, or dates without an `expense_date`.
2. Rows without a category (`tipoDespesa`).
3. Mandate chosen by competence month with a counted distance-based fallback (`mandate_period_fallback`).

### A14. v2 name normalisation and supplier-name cleaning

**Finding (2026-10):** Name comparisons and supplier deduplication need robust normalisation.
**Decision:**
- **Civil Names:** `normalize_civil_name` removes accents, punctuation, and multiple spaces, keeping only `A-Z0-9` and single spaces. Examples: `"  José  Antônio D'Ávila-Sá "` -> `"JOSE ANTONIO D AVILA SA"`.
- **Supplier Names:** `clean_supplier_name` first removes CPFs (`mask_cpf_runs`: every standalone 11-digit run and every `###.###.###-##` pattern; 14-digit CNPJs and other numbers are kept), then strips leading CNPJs or codes that are glued to the name, collapses whitespace, and uppercases. Accents are preserved. Examples: `"13347016000117Facebook Servicos Online"` -> `"FACEBOOK SERVICOS ONLINE"`; `"-ENERGISA MT"` -> `"ENERGISA MT"`.
- **Tokens Match:** `tokens_match` checks if a smaller name token set is fully contained in a larger one, ignoring stopwords like "DA", "DE". Used with birth dates to match identities.
- **CPF Hashing:** Raw CPFs and raw visible middle digits are never stored; full 11-digit CPFs are hashed with SHA-256 (`person.cpf_hash`, ADR-018), and positions 4–9 + normalised civil name are stored as a keyed HMAC-SHA256 (`person.cpf_mask_hash`, keyed by local env `CPF_MASK_HMAC_KEY`, ADR-032) for QSA homonymy disambiguation.

### A15. v2 supplier dimension

**Finding (2026-10):** Supplier classification needs to group entities sensibly across the graph, handling airlines, public entities, missing CNPJs, and LGPD rules.
**Decision:**
- **Classification Order:** Supplier inputs are tested strictly in this order: valid CNPJ (company / public entity) -> 11-digit CPF (individual aggregate) -> airline without CNPJ on passage categories -> unidentified bucket. For CGU amendment beneficiaries, see § A18.
- **Kinds:** `company`, `public_entity`, `airline_no_cnpj`, `individual_aggregate`, `unidentified`.
- **Patterns & Known Data:**
  - *Airlines:* "TAM", "LATAM", "GOL", "AZUL", "VOEPASS", "PASSAREDO", "AVIANCA" trigger `airline_no_cnpj` if the `category` indicates a passage (i.e. contains "PASSAGE" after removing accents and uppercasing).
  - *Public Entities:* CNPJs for Banco do Brasil (`00000000000191`), Caixa Econômica Federal (`00360305000104`), and Correios (`34028316000103`) are explicitly mapped. Name regexes match keywords like "PREFEITURA", "MUNICIPIO", "MINISTERIO", "TRIBUNAL", etc., to flag them as `public_entity`.
- **Canonical Names:** The `canonical_name` for a supplier (except individuals and unidentified) is the cleaned variant responsible for the most net money; `aliases` lists all variants, ordered by most money.
- **Alphanumeric CNPJs (risk, not yet seen):** the Receita Federal's alphanumeric CNPJ (IN 2.229, companies registered from July 2026: 12 letters/digits plus two numeric check digits) does not fit `supplier.cnpj` (`CHAR(14)`, `^[0-9]{14}$`) or the numeric `validate_cnpj`, and `classify_supplier` keeps only digits, so such a code would silently land in the `unidentified` bucket. Both quota loaders count the rows whose document field looks like one (`supplier_dim.is_alphanumeric_cnpj` → stats key `alphanumeric_cnpj_rows`, present only when it is above zero, in `dataset_partition.stats`). The 2020–2026 Câmara and Senado quota loads of 2026-11-11 recorded none (2020–2021: PR A1 evidence in `data_freshness_2026-11.md`); the first non-zero count is the signal to plan the schema change. The CGU amendments loader does not count them yet (*planned*; the 2026-11-07 CGU file had none among 654,601 `PorFavorecido` rows of 2020–2026).

### A16. CEAP v2 legislature labels disagree with mandate periods at the 2023 boundary — HANDLED

**Findings (2026-10-08, real load):** the strict `(ideCadastro, legislature)` lookup failed for the 2023 and 2024 ZIPs: 27 pairs, 45 rows, R$ 8,286.29 net. January 2023 rows of deputies who took office in February 2023 are labelled with the old legislature (e.g. 180214, 220550), and later refunds/adjustments of former deputies (e.g. 204556 Marcelo Ramos, 8 rows R$ -13,288.98 in June 2023) are labelled with the new one. Every member involved has a mandate in the other legislature.

**Decision (controller R-P1-7):** exact label match first; otherwise the member's mandate covering the competence month, else the nearest in time, counted per partition as `mandate_legislature_fallback`. Only a member with no Câmara mandate at all fails the load.

### A17. CGU file format (latin-1, decimal comma)

**Finding:** The CGU `EmendasParlamentares.zip` files are latin-1 encoded, `;`-separated, with quoted fields and values in decimal-comma reais. In the 2026-10-01 snapshot, there are no dot-thousands separators.
**Decision:** Handled via a dedicated `cgu_amendments_reader.py` (which expects latin-1 and `;`) and `normalize.parse_brl_comma` for values. `parse_brl_comma` enforces that values are in a decimal-comma format and rejects dot-decimal input (e.g. `1200.50`), whereas `parse_amount` reads `1200.50` as dot-decimal. The reader validates the header exactly; an unexpected header serves as an upstream-change alarm.

### A18. Amendment beneficiaries in the supplier dimension

Amendment favorecidos (CGU) use `classify_beneficiary` and `assign_beneficiary_ids` to reuse the existing `supplier` table:
- **CNPJ:** company vs public entity is decided by the CGU legal nature (CONCLA "Administração Pública" group prefixes: `ORGAO PUBLICO`, `AUTARQUIA`, `FUNDACAO PUBLICA`, `FUNDO PUBLICO`, `CONSORCIO PUBLICO`, `MUNICIPIO`, `ESTADO OU DISTRITO FEDERAL`, `UNIAO`). Known public CNPJs keep their note — e.g. Banco do Brasil `00000000000191` is flagged as an "intermediário de pagamento" (R$ 74.7 bn of 2020–2026 payments in the 2026-10-01 snapshot) and is never graph-eligible (`supplier_graph_eligible`, migration 012, ADR-022 CC-2).
- **Masked CPFs:** mapped to an anonymous `individual_aggregate` per author (`individual:author:<id>`).
- **Junk codes:** mapped to the `unidentified` bucket; the `beneficiary_type` is kept on the amendment payment.
- **Load-order rule:** the CGU legal nature is authoritative and overrides the CEAP heuristic. A CNPJ that the CGU gives without a legal nature keeps whichever kind came first.

### A19. SIOP author codes

- **Two codes per person when changing house:** A member can have multiple SIOP codes if they switch between Câmara and Senado.
- **Several spellings per code:** Resolved by keeping the newest plain name (or most frequent/alphabetical) as the display name.
- **Successor names:** in `X (EX-PARLAMENTAR Y, ...)` the holder of the code is `Y` (the ex-member); `X` (the successor) is kept per payment row to indicate who directed the amendment. Plain names (rows without `EX-PARLAMENTAR`) win for the author's display name.
- **-99 under Comissão:** Handled explicitly as `relator`.
- **Comissão codes beyond the research ranges:** The snapshot has comissões up to 5049 (e.g., 5048 COM. DE INTEGRACAO NACIONAL E DES. REGIONAL), so the ranges are expanded to 5001-5099 and 6000-6099 to avoid misclassifying them as persons.
- **Unresolved person codes:** Unresolved due to ambiguity (homonyms) or name matches outside of every mandate window (e.g., proposal date mismatch). They receive kind `person_unresolved` and an open `identity_review` queue entry instead of being merged incorrectly.

### A20. Amendment rows (synthetic codes, two types, successors)
**Findings and Decisions (v2):**
- **Synthetic codes:** Emendas listed as "Sem informação" are assigned a synthetic code `SI-<hash8>` where the hash covers `type`, `author_code`, `number`, and `payment_year`. Collisions are checked: two different keys producing the same code raise `CguFormatError` and abort the load.
- **Two-type codes:** 56 CGU codes carry two types. The `amendment.type` uses the dominant type (most money, then rows, then name), while `amendment_payment.type` preserves the type from the payment row to allow exact profile filtering and reconciliation.
- **Successor rows:** "EX-PARLAMENTAR" rows attribute the payment to the holder `Y` (the ex-member), but the successor `X` who indicated the money is kept in `indicated_by_name`. If resolved to a person (exact name, mandate in force in the payment month), it's stored in `indicated_by_person_id`. `successor_rows` / `successor_unresolved` counts: recorded by the real load (Task 9), see `data_freshness_2026-10.md`.
- **Negative and zero rows:** In v2, negative (estornos) and zero rows are kept and loaded, preserving full financial fidelity with the source.

### A22. Convênios CSV: no convenente CNPJ, shared and skipped rows — HANDLED (migration 015, ADR-023)

Measured on 2026-11-10 by loading the CGU snapshot of that day (32,610,672 bytes; the convênios member is
26,047,222 bytes) into an empty throwaway database with `make amendments-v2`'s loader, profile `full`,
years 2020–2026 (no identity data loaded, which does not affect these numbers):

- **No convenente CNPJ.** The file has only the convenente name, so `amendment_convenio.convenente_supplier_id` is set only when exactly one company / public-entity beneficiary *of the same amendment* has an equal cleaned name (accents folded). Never a global name match (homonym bodies such as "FUNDO MUNICIPAL DE SAUDE", 422 rows, exist in every state). Of **65,012** persisted rows, **57,649 (88.7 %)** got a link and 7,363 (11.3 %) keep only the name.
- **Skipped rows (counted, never silent).** Of 85,416 file rows: 9,190 have `Sem informação` as the emenda code (no author code in the file, so no synthetic code can be derived) and 11,214 have a code with no `amendment` row (pre-2020 emendas; 5,056 codes). The remaining 65,012 rows cover 19,080 amendments.
- **Shared convênios.** The 65,012 kept rows hold 62,076 distinct convênio numbers; 1,850 numbers appear under more than one emenda (the same agreement value repeats on each row, which is why `value_brl` is never summed; the `sum(value_brl)` of the kept rows, R$ 88,693,078,610.69, is only the reconciliation figure). One bancada code can carry about a hundred convênios (`202460110004` has 147 rows in the file, among them `965689` and `952631` for the Piauí road-works agreement).
- **Alphanumeric numbers.** 296 kept rows have a convênio number that is not purely numeric (`1AAQKR`); the number is text.
- **Duplicates.** The 35 repeated (emenda, convênio) pairs of the file differ in other columns, so no source line is an exact repeat on this snapshot (`duplicate_rows` = 0); the hash ordinal rule would still keep repeats distinct.
- **Format.** Header, the four types present, `dd/mm/yyyy` dates and decimal-comma values were all valid on every row; the reader fails loudly otherwise.
- **Size.** About 37 MB for the table and its indexes on this load.

### A21. Glued CNPJs in supplier names and fact orphans — GATED / PRUNED (P3-1)

- **Glued digits:** `clean_supplier_name` strips only *leading* glued codes, so some canonical
  names still carry a 12–14 digit run inside or after the name (45 company names on the full
  2026-10 load; 3 on the 2025-only verification load, e.g.
  `"VIDA PLAZA LTDA ME CNPJ 19675650000165"`, `"... TRES CORACOES II LTDA 0043951400030 MG"`).
  `supplier` keeps them as loaded; the read side uses `supplier_display_name()` (migration 012),
  which drops every 12+ digit run (with an optional preceding `CNPJ`/`CNPJ:`) — `"VIDA PLAZA LTDA ME"`.
  A name that is only its CNPJ (the source gives no name, e.g. `00530352000159`) is kept. The
  read-model refresh rolls back if any `supplier_totals.name` still carries such a run, so neither
  the aggregate nor the graph built from it can publish one; the raw count is logged as
  `glued_digit_names`.
- **Fact orphans:** partition replaces and profile switches leave `supplier` and `author` rows that
  no fact references. The read-model refresh deletes them before refreshing the aggregate
  (idempotent; seeded `unidentified` and `'S/I'` kept). Counts: `pruned_suppliers`,
  `pruned_authors` in `dataset_partition` (source `v2_read_model`).

### A22. Indicator inputs: legal nature coverage and classification limits (PR A5)

- **Legal nature exists only for amendment beneficiaries.** `supplier.legal_nature` comes from the CGU
  "Natureza Jurídica"; quota-only suppliers have none, so `legal_nature_group` is `unknown` for them
  (`public` only when the supplier is a `public_entity`). The for-profit-only indicators (`autor_unico`,
  `fora_da_uf`) therefore never name a supplier whose nature is unknown.
- **`unknown` is a catch-all.** State-owned companies, cooperatives, notaries, condominiums,
  international bodies and any nature the prefix list does not know are `unknown`. The list follows the
  CONCLA table and the strings seen in the exploration; it has not been checked against the full
  distribution of natures in the loaded data (open item in `status.md`).
- **Masked individuals never reach an indicator**: `individual_aggregate`, `unidentified` and Banco do
  Brasil are excluded by `supplier_graph_eligible`, and the read-model refresh rolls back if a row names
  one (`indicators_methodology.md`, ADR-024 §5).

---

## B. Data Compliance

### B1. LGPD (Lei Geral de Proteção de Dados) — LOW RISK

**Finding:** The amendments CSV contains **zero CPFs**. All 5,434 beneficiaries are `Pessoa Jurídica` (legal entities identified by CNPJ). CNPJs are not personal data under LGPD.

**CEAP data (ingested since Build Phase 4):** CEAP files include supplier
CPFs for individuals. What the code actually does:

- **No raw CPF is stored anywhere** (policy since 2026-10-08, final review of Phase 1):
  - Supplier CPFs (`txtCNPJCPF` / `cpfCnpj` with 11 digits) are never stored;
    `ceap_transform._supplier_cnpj` keeps only valid 14-digit CNPJs. v2 turns individual
    suppliers into one nameless `individual_aggregate` per mandate/holder.
  - **MEI business names embed the owner's CPF** (`NAME 12345678901` or `NAME 123.456.789-01`).
    The business name is public CNPJ-registry data and is kept, but **without the CPF digits**:
    `normalize.mask_cpf_runs` is applied by `clean_supplier_name` (v2 `quota_expense.supplier_name`,
    `supplier.canonical_name`/`aliases`), by the legacy `ceap_transform` loaders, by the legacy
    `amendments_loader` (`Favorecido` → `beneficiaries.name` and `:Beneficiary.name`) and by the raw
    CEAPS copy. Migration 010 masked the CPFs already in `ceap_expenses.supplier_name` (4,093
    rows) and `beneficiaries.name`, and the v2 quota partitions were reloaded. Migration 010 runs
    once, so until 2026-10-28 an `amendments_loader` run after it wrote CPFs again (19
    checksum-valid CPFs in `beneficiaries.name` after a 2025 load); the loader now masks on load,
    and its upsert replaces a stored name that still holds a CPF, so a re-run cleans such rows. Before this fix
    the live DB held 727 checksum-valid CPFs in `supplier.canonical_name`, 1,261 in aliases and
    4,544 rows with a CPF in `quota_expense.supplier_name`.
  - Persons' own CPFs (deputies, from the Câmara API) exist only as an **unsalted SHA-256**
    (`person.cpf_hash`, used for identity matching, never exposed) and — when `CPF_MASK_HMAC_KEY`
    is configured — a **keyed HMAC-SHA256** of positions 4–9 + normalised civil name
    (`person.cpf_mask_hash`, migration 021, ADR-032, used only internally to settle QSA homonyms
    against `supplier_partner.partner_document` without storing or logging raw digits). Neither
    column is ever exposed by the public API, read-model views, exports, or Neo4j; never apply
    either scheme to private individuals.
  - Passenger names (`txtPassageiro`), CEAPS `detalhamento` and the deputy `cpf` CSV column
    are never stored.
  - **Raw source files are not kept:** the cached CEAP ZIPs under `ingestion/.cache/ceap` are
    deleted after a successful partition load (re-download is cheap); the CEAPS JSON copy on
    disk is redacted (no `detalhamento`, CPF marker only, names masked); `http_cache` applies
    `redact` on writes and on cache reads.
- **v2 Note (Amendments):** The CGU file does contain masked-CPF favorecidos (e.g. `***.123.456-**`). In v2, they become an anonymous `individual:author:<id>` supplier. Neither their name, code, nor the masked digits are stored anywhere. The CGU ZIP is deleted only when it was downloaded (no `--zip`), `--keep-zip` is not set and every step was ok; a ZIP passed with `--zip` is never deleted.
- **Legal basis:** CGU/AGU Parecer 00006/2025 establishes that transparency
  is the rule and suppression the exception, but proportionality applies.
  Revisit if individual supplier names become searchable or graph nodes.
- *Neo4j:* the 68 `Beneficiary.name` values that carried CPF digits were masked on 2026-10-08 by a
  one-off maintenance query (not a committed script); a rerun of `ceap_graph_loader` rebuilds the
  names from the already-masked PostgreSQL tables, so the fix is durable.

**v2 (Phase 1):** Individuals are aggregated per mandate (or per leadership holder); see above for names and hashes.

### B2. CGU Data License — NO RESTRICTIONS

**Finding (from [Portal da Transparência Terms of Use](https://portaldatransparencia.gov.br/termos-de-uso)):**

- No formal license (no Creative Commons, no specific open data license)
- No attribution requirement
- No commercial use restriction
- Data is freely available under Brazil's open data policy (Decreto 8.777/2016)
- Access requires no authentication

**Decision:** No legal obligation to attribute, but we add a source footer anyway (not implemented yet — no such footer exists in `frontend/src` as of 2026-10-05; `frontend/public/llms.txt` does name the sources):

> Fonte dos dados: [Portal da Transparência do Governo Federal (CGU)](https://portaldatransparencia.gov.br/) e [Dados Abertos da Câmara dos Deputados](https://dadosabertos.camara.leg.br/)

This builds credibility and is standard practice for transparency tools.

### B3. Câmara API — PUBLIC, RATE-LIMITED

- No auth required
- No terms restricting republication
- Rate-limited (undocumented threshold)

**Decision:** Respect rate limits in the client. Implemented in `ceap_api_fetcher.py`: a fixed delay between requests plus exponential-backoff retry on 5xx/transport errors. The planned Redis caching of Câmara responses was not built (the fetcher instead skips deputies synced within `--since-days`). No compliance issue.

### B4. LGPD for the Receita Federal registry and QSA — STORED AS PUBLISHED, MASKED, GATED (migration 018, ADR-028)

The Receita Federal's monthly CNPJ release (`data/data_sources.md` § 2a) is manifestly public registry data. Enrichment of the
suppliers with it (`supplier_registry`, `supplier_partner`) follows these rules, enforced in code and in the schema:

- **What is stored:** the registry card (company name, legal nature, share capital, size, opening date, status, CNAE, UF, municipality) and
  the QSA exactly as published: the partner's name, kind, qualification, entry date and **document as the Receita masks it**
  (`***123456**` for a natural person or foreign partner; the 8-digit CNPJ root for a legal entity).
- **What is not stored:** the partners' legal representative (name, qualification, masked CPF), `faixa_etaria`, addresses, phones, e-mail,
  trade name, and the `Simples` file. These columns are never parsed into a row object (`rfb_cnpj_reader`), so no code path can write them.
- **MEI names embed a CPF** (as in B1 above, but in the registry's own `razao_social`): in the `Empresas9` partition sampled on 2026-11-11,
  11,079 of 17,916 company names (62 %) carried an 11-digit CPF run, 0 of the 16,396 partner names did. Every stored name goes through
  `normalize.mask_cpf_runs` (`supplier_registry.legal_name`, `supplier_partner.partner_name`; counted as `names_cpf_masked`).
- **A full CPF can never be stored:** the reader keeps a natural person's or foreign partner's document only if it is exactly the mask
  (else NULL, counted as `partner_documents_rejected`); `CHECK` constraints `ck_supplier_partner_masked_document` / `ck_supplier_partner_legal_document`
  refuse any other value at the database; and a **privacy gate** inside the load transaction scans every stored name and every natural-person/foreign
  document for an 11-digit run or a formatted CPF and **rolls the whole load back** (`PrivacyGateError`, an `error` row in `dataset_partition`,
  previous rows kept). Legal-entity documents (CNPJ roots) are not CPFs and are exempt.
- **No cross-joining to unmask.** The only key stored for later matching is `partner_name_norm`; nothing joins a partner to a parliamentarian, staffer or donor
  until the CC-4 composite rule (name **and** the CPF middle six digits, with a "homônimo a verificar" badge for name-only hints) exists.
- **Display (maintainer call Q1 A, built in PR B2):** `GET /companies/{cnpj}/partners` passes the stored document through unchanged and the company page shows a natural person's
  document exactly as the Receita masks it (`***.123.456-**`), with a note that it is the public registry's own published form and the snapshot month. The interface
  formats only that mask (anything else, notably a complete CPF, is never rendered) and shows nothing the Receita does not publish; no partner links to a person (Q2 A).
- **Legal basis:** manifestly public data (LGPD art. 7 §4) processed for public-interest transparency (art. 7 IX), with minimisation (art. 6 III).
  Revisit if partner names become searchable or graph nodes.
- **Verified on real lines (2026-11-11, one partition):** every natural-person document matched the mask (15,822 of 15,822), every legal-entity
  document was an 8-digit root (574 of 574), every status, size, legal-nature, qualification, CNAE and municipality code had a label.
  The first full run on the maintainer's data is not done yet; its counters (`names_cpf_masked`, `partner_documents_rejected`,
  `unknown_lookup_codes`, `suppliers_without_registry`) go to `context/status.md`.

---

## C. Data Integrity Strategy

### C1. Reconciliation Checks (post-load validation)

**Historical (legacy, removed in P3-7):** the table below was `amendments_loader.reconcile()`. The v2
loaders reconcile every partition (source = persisted, row count and BRL, before commit;
`partition_load.py`, ADR-019), the read-model refresh reconciles `supplier_totals` / `person_totals`
with the facts, and the graph rebuild reconciles Neo4j with PostgreSQL inside its transaction
(`data/etl_pipeline.md`). Legacy checks:

| Check | Implementation | Tolerance |
| --- | --- | --- |
| PG total | `SUM(amount_brl)` in `amendments` vs cleaned CSV/ZIP total (scoped to loaded years) | R$ 0.01 |
| Neo4j total | `sum(r.amount_brl)` over `[:SENT_AMENDMENT]` vs cleaned CSV/ZIP total (scoped to loaded years) | R$ 0.01 × row count (float drift) |

On mismatch the run is still committed, but `sync_logs.status = 'error'` and
`error_message` lists the failures. The originally designed node-count,
orphan-edge and row-count checks and the `reconciliation_failed` status were
not implemented (the node-count check also assumed Party/State/Municipality
nodes that no longer exist).

**v2 (Phase 1):** Reconciliation is now enforced per partition with rollback. Replace-by-partition loading checks that the persisted row count and BRL sum exactly match the source. Any discrepancy rolls back the entire partition to its previous state.

### C2. Idempotency

- **Nodes:** `MERGE` on natural key (`camara_id` for deputies, zero-padded CNPJ for beneficiaries)
- **Edges:** `SENT_AMENDMENT` merged on `{amendment_code, year_month}` between a deputy and a beneficiary; `PAID_VIA_CEAP` merged once per pair
- **PostgreSQL:** `INSERT ... ON CONFLICT DO UPDATE` on `uq_amendment_composite` and `uq_ceap_document`

**v2 (Phase 1):** Replace-by-partition replaces upserts for the v2 tables. Each partition (e.g. a year's file) is deleted and re-inserted in a single transaction, guaranteeing idempotency.

**v2 (Phase 2):** Concurrent loads of the same partition/run fail fast instead of interleaving (per-partition transaction lock; the whole CGU run holds the advisory lock `cgu_amendments`).

Full table in `data/etl_pipeline.md`.

### C3. Audit Trail

Every ETL run writes to `sync_logs`:

```text
pipeline_name, started_at, finished_at, status,
rows_read, rows_loaded, rows_skipped, rows_errored,
nodes_created, edges_created, total_value_loaded,
error_message (if any)
```

### C4. Drift Detection (daily cron) — NOT IMPLEMENTED

Designed only; there is no cron, no CGU downloader and no drift check in
`ingestion/pipelines/`. The design, for when a scheduled refresh exists:

- Compare new CSV row count vs. previous run
- Compare new total value vs. previous run
- If delta > 20% on either metric: **skip load**, create a GitHub Issue via `gh issue create`, and alert via sync_log

This prevents loading corrupted or truncated source files.

---

## Summary Table

| Concern | Status | Decision |
| --- | --- | --- |
| CNPJ validation | Implemented | Zero-pad to 14 digits, checksum; invalid rows skipped |
| Valor unit | Implemented | Centavos ÷ 100, `DECIMAL(15,2)` |
| Amendment key | Implemented | Composite (author, CNPJ, amendment code, year_month); duplicates summed |
| Deputy identity (SIOP vs Câmara) | Implemented, residue open | ADR-010/011/012; 117 SIOP rows unmerged |
| Sentinel CNPJ `000…0` | Implemented | Excluded from `company_totals` |
| Company display name | Implemented | Money-dominant side |
| Zero values | Implemented | Filtered out |
| LGPD / CPF | Implemented by omission | CPF numbers never stored; names stored |
| CGU license | Not implemented | Attribution footer planned, absent from the UI |
| Reconciliation | Partial | Amendments totals only (PG + Neo4j) |
| Idempotency | Implemented | Upserts + MERGE on natural keys |
| Audit trail | Implemented | `sync_logs` row per run |
| Drift detection | Not implemented | Design kept in C4 |
| Receita Federal QSA (B4) | Implemented (loader, API and company page) | Stored as published (mask only), CPF runs in names masked, CHECK constraints + rollback gate, no person matching before CC-4 |
| v2 supplier names with a glued CNPJ (A21) | Implemented (read side) | `supplier_display_name()`; refresh refuses leaks |
| v2 fact-orphan suppliers/authors (A21) | Implemented | Pruned by the read-model refresh |
