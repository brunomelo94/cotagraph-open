---
id: data-freshness-2026-10
title: "Data Freshness and Sources Audit (2026-10)"
type: data
status: current
tags: [data, freshness, audit, 2026, ceap, amendments, cgu, camara]
created: 2026-10-06
updated: 2026-10-08
summary: "Summary of the October 2026 data freshness audit. Covers current local state, upstream Câmara and CGU availability, the broken CEAP API, the CGU amendments ZIP format differences, and recommended refresh procedures."
---

# Data Freshness and Sources Audit (2026-10)

This document summarizes the findings from the October 2026 data freshness audit (the original working files were local-only and are not in the repository).

## 1. What is loaded and what is stale (Local Audit)

*   **CEAP**: 885,112 rows loaded, covering 2022 to 2026. Refreshed via annual ZIPs on 2026-10-06. The `/despesas` API is not used as it currently returns empty upstream. The Câmara Ano-2026 CEAP ZIP's latest expense date was 2026-10-02 (Last-Modified 2026-10-05).
*   **Amendments**: 36,067 rows loaded, covering 2020 to 2024 (R$ 20.69 billion). 2025 and 2026 are entirely missing from the legacy `amendments` table (the v2 tables hold every type for 2020–2026 since 2026-10-08, see § "v2 Phase 2 load"; the app reads them only after the 1a″ P3 switch-over). The only load occurred on 2026-04-09. (The CGU emendas ZIP has 103,869 rows for 2025 and 82,571 for 2026 (partial, payment months through 202609) in EmendasParlamentares_PorFavorecido.csv).
*   **Deputies**: 1,010 deputies (`select count(*) from deputies`, 2026-10-06; an earlier audit split of 117 SIOP-space + 890 Câmara-space ids summed to 1,007 and was not re-derived).
*   **Graph**: 172,623 nodes and relationships (27,770 nodes + 144,853 relationships, measured 2026-10-06).

## 2. Upstream Sources and Freshness

### Câmara dos Deputados (CEAP)
*   **API (`/despesas`)**: The Câmara Open Data API `GET /deputados/{id}/despesas` currently returns empty data for every deputy and year. It is unusable for incremental updates.
*   **ZIPs**: The annual bulk ZIPs (e.g., `https://www.camara.leg.br/cotas/Ano-2026.csv.zip`) work and are regenerated daily. Ano-2026 covers expenses up to recent dates. This is the recommended refresh procedure for CEAP.

### Senado (CEAPS)
*   **Source**: Senators' CEAPS is a separate source from the Senado API (e.g., `https://adm.senado.gov.br/adm-dadosabertos/api/v1/senadores/despesas_ceaps/{year}`).
*   **Freshness**: unverified. An earlier note claimed a daily refresh, but it was not checked against the source.

### CGU Portal da Transparência (Amendments)
*   **Single ZIP**: The recommended source for amendments is the single CGU ZIP: `https://portaldatransparencia.gov.br/download-de-dados/emendas-parlamentares/UNICO`.
*   **Coverage**: Contains data from 2014-2026, including the missing 2025-2026 data.
*   **Format Differences** (vs. the current local CSV loader):
    *   Encoding is `latin-1` (not `utf-8-sig`).
    *   Separator is `;` (not `,`).
    *   Values use decimal-comma reais (not integer centavos).
    *   No `siglaPartido` (party) column.
    *   ~22% of rows have masked CPFs or junk favorecido codes (need to be dropped).
    *   For *Transferências Especiais*, the favorecido is sometimes Banco do Brasil, not the actual municipality.
*   **Transferegov Alternative**: Transferegov API (`https://api.transferegov.gestao.gov.br/transferenciasespeciais/`) is a viable alternative for *Transferências Especiais* as it carries the actual beneficiary CNPJ instead of the bank. (UNVERIFIED joins to execution stages).

## 3. Recommended Refresh Procedures

1.  **CEAP**: Use the annual ZIP loader. Do not rely on `ceap_api_fetcher` until the upstream API is fixed. Run `python -m pipelines.ceap_zip_loader --years <years>` followed by `make ceap-graph`.
2.  **Amendments**: Transition to the single CGU ZIP (`UNICO`). A new adapter will be needed in `amendments_loader.py` to handle the format differences (latin-1, `;`, decimal-comma, no party column). Decide on the scope of amendment types to ingest (currently only *Transferências Especiais*).
3.  **Senators / Other Authors**: Decide whether to ingest Senado CEAPS and how to model non-deputy amendment authors (e.g., Bancadas, Comissões, Relator Geral).

*(Note: Data points not explicitly verified with live queries during the audit are marked UNVERIFIED in the original reports.)*


## v2 research (2026-10-07)

Measured for step 1a″ (design spec of 2026-10-07, not in the public copy; ADR-018, ADR-019).

### CEAP data quality (current loader)
- Upsert key `(deputy, ideDocumento)` collapses ~72k rows / R$ 10.2 M over 2022–2026 (2022 R$ 3.34 M = 1.51 %, 2023 R$ 2.42 M, 2024 R$ 2.27 M, 2025 R$ 1.74 M, 2026 R$ 0.42 M); about half are airline fare + fee lines sharing a document id, the rest `ideDocumento=0`. Explains the 2022 sync_log vs table gap exactly (24,017 rows).
- Rows with `vlrLiquido ≤ 0` (refunds) are dropped: net CEAP overstated by ~R$ 27 M (2.5 %).
- No deletes on reload: the 2025 file went 200,061 → 169,785 → 200,061 rows across loads; the table matches none.
- R$ 223.8 M (20 %) of CEAP has no CNPJ (R$ 185 M airline tickets: TAM/LATAM, GOL, AZUL); ~1.8k rows/year are CPF suppliers.
- 11,217 CNPJs carry more than one name; 26,590 rows have digits/hyphens glued to the name.
- `expense_date` is VARCHAR(10); 500 rows undated, one dated 2002.
- Neo4j still holds the `00000000000000` sentinel node (2 edges); otherwise PG and Neo4j agree.

### Amendments (CGU single ZIP, snapshot of 2026-10-01)
- Files: per-emenda (94,627 rows), convênios (85,313), per-favorecido (826,056 rows, R$ 280.9 bn, 2014–2026-09).
- Types: Finalidade Definida, Transferências Especiais (from 2020), Bancada, Comissão, Relator.
- Author codes: persons 1048–4560 and 9010–9235; bancadas 7102–7128 (one per UF); comissões 5001–5037 and 6000–6014; relator-geral 8100 (and -99 under Comissão); `S/I` unknown (~50k rows, R$ 26.7 bn, mostly before 2020). One author per emenda; "apoiadores" exist only in the Portal's web UI.
- Loadable paid rows 2020–2026: Especiais only 52,094 (5,533 beneficiaries; ~+16k graph relationships); all individual types 300,630 (~+265k relationships, over the AuraDB Free cap); all identified authors 478,053.
- Traps: all person favorecidos have masked CPFs; Banco do Brasil `00000000000191` is favorecido on R$ 93.9 bn (33 %, mostly pre-2025); 988 negative rows (R$ −41.9 M); 67k rows with emenda code "Sem informação".

### Identity across houses
- Câmara `/deputados/{id}`: CPF (unmasked, unique), civil name, birth date for all 2,079 ids since legislature 52; ids are stable across legislatures. `/mandatosExternos` has no ids (corroboration only).
- Senado `/senador/{code}`: civil name, birth date, no CPF, no Câmara link; CEAPS `codSenador` = Senado code.
- 120 people held both offices (legislatures 52–57): exact normalised civil name + birth date finds 117 uniquely, token match + birth date 3 more; name-only matching is wrong 12/127 times.
- SIOP author codes are per mandate (51 people changed code when changing house, e.g. Alan Rick 3036 → 4394); no public SIOP→Câmara/Senado table exists.
- The 117 unmerged SIOP rows: 43 people with both mandates, 57 senators only, 13 ex-deputies, 4 homonyms; none collective.

### v2 Phase 1 load (2026-10-08)

First real load of the v2 tables (migration 009) from the live sources of 2026-10-08, via `camara_identity_loader`, `senado_identity_loader`, `ceap_v2_loader --years 2022..2026` and `ceaps_loader --years 2022..2026`. Pre-load backup: `~/cotagraph-backups/pre_v2_p1_2026-10-08.dump` (18.4 MB). Legacy tables were verified unchanged afterwards (`deputies` 1,010; `ceap_expenses` 885,112 rows / R$ 1,115,017,884.21; `amendments` 36,067). Every `dataset_partition` row is `ok` and persisted rows and sums equal the source.

**Identity**

| Check | Measured | Research expectation |
| --- | --- | --- |
| Câmara identities / persons with CPF hash / distinct hashes | 2,079 / 2,079 / 2,079 | 2,079 |
| Câmara mandates | 3,817 | n/a |
| Senado identities kept | 391 (of 739 listed codes, 348 skipped) | ≈ 408 kept |
| Senado mandates | 446 | n/a |
| Cross-house links | 102 `civil_name_birth` + 3 `civil_name_tokens_birth` = 105 | ≈ 103 + ≤ 3 |
| Persons | 2,365 | ≈ 2,381 |
| Open `identity_review` | 0 | ≈ 0 |

Known pairs 178836/5672, 73924/3830, 178897/5732 and 141422/4642 link as the same person (civil name + birth date) and 204472/5112 (Medeiros) by tokens; the false friends 74036/945 (Álvaro Dias) and 204573/5523 (Otto Alencar vs his son) stay separate.

Why 391 and not 408: the research counted every code with at least one `Exercicio` (408 of 739). The loader additionally drops mandates whose exercises all ended before 2003-02-01 (the start of legislature 52). Exactly 17 senators fall in that gap (for example José Alencar, Roberto Freire, Paulo Hartung, José Eduardo Dutra, Paulo Souto, Luiz Estevão, Tasso Rosado): they appear in the legislature-52 list only for a mandate that had already ended, and none can have CEAPS rows from 2022. So 739 listed = 391 kept + 17 old-exercise + 331 never exercised (suplentes who never took office, the research number). The 408 / 17 / 391 split was reproduced from the HTTP cache.

**CEAP v2 (Câmara) per year** (independently counted ZIP rows = source rows = persisted rows)

| Year | Rows | Net sum (R$) | Positive with deputy | Non-positive | Refunds (R$) | Leadership rows | Undated | Mandate fallback |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2022 | 209,552 | 219,492,247.79 | 205,408 | 3,517 | −3,020,572.11 | 627 | 6,440 | 0 |
| 2023 | 232,754 | 245,526,552.41 | 221,668 | 10,231 | −10,719,000.19 | 855 | 6,950 | 44 |
| 2024 | 232,918 | 250,384,311.66 | 220,216 | 11,799 | −13,705,619.89 | 903 | 10,313 | 1 |
| 2025 | 209,080 | 240,409,411.25 | 200,061 | 8,082 | −9,849,494.59 | 937 | 8,675 | 0 |
| 2026 (partial) | 113,330 | 136,570,662.62 | 112,268 | 528 | −1,192,982.98 | 534 | 2,554 | 0 |

Positive-with-deputy, non-positive, refunds and leadership counts equal the research figures exactly. `duplicate_rows` and `year_mismatch` are 0 in every year. "Undated" is empty `datEmissao` (`null_dates`); `invalid_dates` is 0 in every year (the one 2002 date is kept as valid). The 45 fallback rows (R$ 8,286.29) are the legislature-label mismatches at the 2023 boundary (`data_quality.md` A16); the first attempt on 2023/2024 failed on them with `MissingMandateError`, previous state intact, and succeeded after the controller-approved fallback.

Supplier kinds (Câmara, 2022–2026): company 931,686 rows / 52,461 suppliers; public_entity 3,640 / 149; individual_aggregate 8,516 rows / 428 per-mandate aggregates (net R$ 36.03 M, no name stored; LGPD check: 0 rows with a name); unidentified 53,742 rows (positive R$ 7.46 M); airline_no_cnpj 50 rows / 3 airlines (LATAM R$ 294,045.27, GOL R$ 50,007.76, AZUL R$ 3,763.51; R$ 347,816.54 in total). Dirty-name check: one supplier whose name is its CNPJ (08951145000260; the source gives no name), no glued digits.

**Legacy `ceap_expenses` vs v2 per year**

| Year | Legacy rows | v2 rows | Δ rows | Legacy sum (R$) | v2 net (R$) | Δ net (R$) |
| --- | --- | --- | --- | --- | --- | --- |
| 2022 | 181,391 | 209,552 | +28,161 | 218,262,574.78 | 219,492,247.79 | +1,229,673.01 |
| 2023 | 204,915 | 232,754 | +27,839 | 252,869,106.22 | 245,526,552.41 | −7,342,553.81 |
| 2024 | 202,179 | 232,918 | +30,739 | 260,783,439.92 | 250,384,311.66 | −10,399,128.26 |
| 2025 | 186,951 | 209,080 | +22,129 | 247,376,840.19 | 240,409,411.25 | −6,967,428.94 |
| 2026 | 109,676 | 113,330 | +3,654 | 135,725,923.10 | 136,570,662.62 | +844,739.52 |
| Total | 885,112 | 997,634 | +112,522 | 1,115,017,884.21 | 1,092,383,185.73 | −22,634,698.48 |

v2 has more rows in every year (recovered `ideDocumento=0` rows, leadership rows) and R$ 22.6 M lower net over 2022–2026, with refunds of R$ −38.49 M subtracted. Net is lower in 2023–2025 but higher in 2022 and 2026, where the recovered rows outweigh the refunds. The research's "−R$ 27 M refunds / +R$ 10.2 M recovered" are estimates from the legacy audit and are not exactly reproduced per year; the table above is the measured comparison.

The research figure "R$ 185 M airline tickets without CNPJ" is a legacy-loader artefact, not a property of the source: the legacy loader lost the airlines' CNPJs, so legacy `ceap_expenses` 2022–2026 holds R$ 223,844,818.13 with no CNPJ (TAM R$ 111.2 M, GOL R$ 45.8 M, AZUL R$ 28.2 M); v2 attributes those airline rows by CNPJ (first-load files: TAM R$ 99.9 M, GOL R$ 44.7 M, AZUL R$ 31.8 M on passage categories), so only 50 rows / R$ 0.35 M are `airline_no_cnpj`, and the v2 `unidentified` bucket held R$ 0.87 M net (R$ 7.46 M positive before refunds) in the first load.

**Reload of 2026-10-08 (final-review privacy fix) - upstream Câmara files changed.** All ten quota partitions were reloaded after `mask_cpf_runs` was added (backup of the first-load state: `~/cotagraph-backups/pre_v2_p1_fix_2026-10-08.dump`, 96.8 MB). The Câmara republished its annual CEAP ZIPs between the two loads (`Last-Modified` 2026-10-08 06:22 UTC; the first load ran at 03:23 UTC): the current files hold fewer rows, almost no refunds and different row content, so every `source_row_hash` changed. The loader behaved correctly (every partition `ok`, rows and sums equal the *current* source); the first-load numbers above (and the legacy comparison and airline figures below) describe the earlier files and are kept as the measured first load, **not** as the current DB. The Senado CEAPS reload is identical except 2025 (net R$ 37,349,995.72, -R$ 104.80 vs the first load). Current Câmara state:

| Year | Rows | Net sum (R$) | Positive | Non-positive | Refunds (R$) | Leadership rows | Undated | Mandate fallback |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2022 | 183,612 | 198,744,675.78 | 181,901 | 1,711 | -1,461,422.66 | 627 | 6,115 | 0 |
| 2023 | 175,140 | 203,073,790.02 | 175,039 | 101 | -89,517.17 | 855 | 6,203 | 20 |
| 2024 | 174,699 | 212,343,765.19 | 174,652 | 47 | -42,590.29 | 903 | 9,455 | 0 |
| 2025 | 171,081 | 215,107,517.23 | 171,046 | 35 | -27,252.50 | 937 | 7,841 | 0 |
| 2026 (partial) | 113,137 | 138,164,692.31 | 113,129 | 8 | -17,505.64 | 535 | 2,063 | 0 |

Current supplier kinds (all quota rows): company 854,567 rows / 56,040 suppliers; public_entity 5,131 / 165; individual_aggregate 8,516 / 428; unidentified 44,982 rows (net R$ 11.75 M); airline_no_cnpj 50 / 3. Whether the Câmara's reduced files are a deliberate correction or a publication defect is not known; on 2026-10-08 the republished files were **accepted as authoritative** (ADR-019: mirror the latest publication). The first-load state survives only in `~/cotagraph-backups/pre_v2_p1_fix_2026-10-08.dump`; re-check the source around 2026-10-22.

**Re-check of 2026-10-27 — the Câmara restored the full files.** Recount of the current annual ZIPs on the host (plain `csv` + `Decimal` over `vlrLiquido`; files deleted after counting; all `Last-Modified` 2026-10-27 06:34 UTC):

| Year | Rows | Net sum (R$) | Refunds (R$) | vs first load (2026-10-08 03:23 UTC) |
| --- | --- | --- | --- | --- |
| 2022 | 209,552 | 219,492,247.79 | −3,020,572.11 | identical |
| 2023 | 232,754 | 245,526,552.41 | −10,719,000.19 | identical |
| 2024 | 232,918 | 250,384,311.66 | −13,705,619.89 | identical |
| 2025 | 209,081 | 240,347,478.45 | −9,911,427.39 | +1 row, −R$ 61,932.80 (late corrections) |
| 2026 | 118,851 | 142,416,786.73 | −1,388,381.72 | +5,521 rows (running year; last expense 2026-10-26) |

The reduced files of 2026-10-08 06:22 UTC were therefore a temporary publication state, not a correction. The current DB still holds that reduced state (table above); **reload `quota_expense` (Câmara, 2022–2026) when the Docker stack is available** — under ADR-019 the latest publication is mirrored, so this is a plain `make ceap-v2` reload, no rule change. Keep re-checking the source before each reload.

**CEAPS (Senado)** (rows and sums equal the source, every year `ok`)

| Year | Rows | Net sum (R$) | Senators (mandates) | Negative rows | Invalid dates | Mandate period fallback |
| --- | --- | --- | --- | --- | --- | --- |
| 2022 | 16,804 | 27,323,307.63 | 97 | 0 | 0 | 32 |
| 2023 | 18,822 | 29,024,400.29 | 106 | 69 | 5 | 5 |
| 2024 | 21,430 | 32,238,122.82 | 88 | 57 | 4 | 29 |
| 2025 | 23,808 | 37,350,100.52 | 83 | 72 | 1 | 5 |
| 2026 (partial) | 14,713 | 23,476,169.41 | 89 | 9 | 0 | 10 |

2025 matches the research (23,808 rows, 83 senators). No `MissingMandateError`. 48 distinct persons with CEAPS rows were also Câmara deputies.

### v2 Phase 2 load (2026-10-08)

First real load of the amendment tables (migration 011: `author`, `amendment`, `amendment_payment`, beneficiaries in `supplier`) with `cgu_amendments_loader --years 2020..2026 --profile full`, run 15:48–15:52 UTC. Pre-load backup: `~/cotagraph-backups/pre_v2_p2_2026-10-08.dump` (85.3 MB; table data verified for `amendments`, `quota_expense`, `person`, `mandate`, `supplier`, `author`). CGU file: `EmendasParlamentares.zip` (32,473,292 bytes, `Last-Modified` Thu, 08 Oct 2026 02:49:05 GMT; the CSV members are dated 2026-10-07 16:32), i.e. a newer snapshot than the 2026-10-01 one the plan's prototype measured.

Before the load, `make identity` was re-run from the HTTP cache to fill `mandate.display_name`: 3,817 / 3,817 Câmara and 446 / 446 Senado mandates have a name; both identity partitions `ok`; persons 2,365, cross-house links 105 and open reviews 0, all unchanged from Phase 1.

Legacy tables and Neo4j were verified unchanged after all runs (row counts, sums and an md5 of every row of `deputies`, `amendments`, `beneficiaries`, `ceap_expenses`, `company_totals`): `deputies` 1,010; `amendments` 36,067 / R$ 20,695,281,025.25; `beneficiaries` 5,434; `company_totals` 57,798; `ceap_expenses` 885,112 / R$ 1,115,017,884.21; `quota_expense` 913,246 / net R$ 1,116,846,436.40; Neo4j 27,771 nodes / 144,853 relationships.

**Reconciliation.** Every `dataset_partition` row is `ok` (`siop_authors` 1,451 codes, `cgu_amendment_dim` 53,598 codes, `cgu_amendments` 2020…2026 with `source_rows = persisted_rows` and equal sums). An independent recount of the ZIP (plain `csv` + `Decimal`, not the loader's reader) equals the per-year/type query below exactly, in every cell.

| Year | Finalidade definida | Transf. especiais | Bancada | Comissão | Relator | Year total |
| --- | --- | --- | --- | --- | --- | --- |
| 2020 | 41,666 / 8,581,171,393.44 | 1,625 / 621,218,088.00 | 6,142 / 5,603,120,158.33 | 3,056 / 390,543,342.16 | 126,800 / 8,495,326,165.18 | 179,289 / 23,691,379,147.11 |
| 2021 | 27,601 / 7,453,829,377.44 | 4,538 / 1,995,705,659.25 | 6,409 / 5,323,090,620.94 | 937 / 172,013,043.85 | 41,584 / 10,234,388,726.07 | 81,069 / 25,179,027,427.55 |
| 2022 | 32,878 / 8,962,840,767.38 | 3,727 / 1,618,756,806.50 | 10,100 / 5,651,385,314.72 | 321 / 164,629,432.64 | 11,085 / 11,529,531,458.58 | 58,111 / 27,927,143,779.82 |
| 2023 | 38,701 / 13,143,198,865.12 | 15,184 / 8,777,147,744.50 | 12,952 / 6,278,430,187.24 | 1,386 / 274,687,625.69 | 7,397 / 4,381,121,410.15 | 75,620 / 32,854,585,832.70 |
| 2024 | 34,378 / 14,614,475,578.34 | 11,516 / 7,682,452,727.00 | 19,886 / 6,903,461,997.71 | 2,567 / 8,263,229,467.79 | 2,711 / 1,795,756,282.67 | 71,058 / 39,259,376,053.51 |
| 2025 | 58,213 / 17,312,727,928.55 | 9,214 / 6,896,254,216.50 | 25,393 / 9,773,733,599.59 | 10,121 / 8,632,836,671.04 | 928 / 892,306,718.38 | 103,869 / 43,507,859,134.06 |
| 2026 (partial) | 50,136 / 14,571,933,447.72 | 6,342 / 4,556,541,052.80 | 16,289 / 7,558,397,027.40 | 9,988 / 8,054,439,321.86 | 637 / 392,367,713.23 | 83,392 / 35,133,678,563.01 |

Rows / R$. Total 2020–2026: **652,408 rows, signed R$ 227,553,049,937.76** (positive R$ 227,585,543,143.58; negative R$ −32,493,205.82 in 785 rows; 2,320 zero rows; 0 duplicate lines).

**Deviation from the plan's prototype (2026-10-01 snapshot): upstream, 2026 only.** 2020–2025 equal the prototype exactly in every cell. 2026 has +821 rows (Finalidade +584, Bancada +209, Comissão +26, Especiais +2, Relator 0) and +R$ 74,830,153.49: the CGU republishes the file daily and payments of the running year keep arriving. The independent recount of this snapshot shows the same 2026 figures, so the difference is in the source, not the loader. The other figures below that differ from the prototype are consistent with those 821 new 2026 rows (8 more negative and 6 more zero rows, 49 more amendments, beneficiary kinds summing to +821).

Per-year row stats (`dataset_partition.stats`):

| Year | Negative rows (R$) | Zero rows | Synthetic-code rows | Masked-CPF rows | Successor rows | Successor without person |
| --- | --- | --- | --- | --- | --- | --- |
| 2020 | 152 (−2,623,042.25) | 469 | 6,026 | 90,225 | 0 | 0 |
| 2021 | 92 (−6,706,708.17) | 252 | 1,939 | 16,223 | 0 | 0 |
| 2022 | 103 (−2,602,539.73) | 247 | 611 | 6,681 | 0 | 0 |
| 2023 | 86 (−777,322.11) | 282 | 242 | 14,073 | 0 | 0 |
| 2024 | 107 (−2,148,999.59) | 369 | 158 | 11,872 | 0 | 0 |
| 2025 | 151 (−13,537,737.43) | 387 | 87 | 12,739 | 223 | 34 |
| 2026 | 94 (−4,096,856.54) | 314 | 47 | 8,267 | 360 | 105 |

**Legacy cross-check.** Transferências Especiais 2020–2024, positive value, beneficiary with a valid CNPJ: **36,582 rows / R$ 20,695,281,025.25 = the legacy `amendments` sum exactly** (legacy has 36,067 rows because its composite key merged rows).

**Loadable paid rows with an identified author** (value > 0, valid CNPJ, author not `S/I`): 478,396 / R$ 222,345,706,630.20. Prototype 477,933 / R$ 222,275,413,001.54 (+463 rows, consistent with the 2026 growth); the research's 478,053 used a slightly different author filter.

**Authors** (1,451 codes): deputy 1,181 (Câmara), senator 187 (Senado), `person_unresolved` 4, comissão 49, bancada 27 (all with UF, `bancada_without_uf` 0), relator 2, unknown 1; `suspect_collective_names` 0. The first run linked 1,368 person codes by name + mandate window (`siop_name_window`; 0 by tokens) and opened 4 `identity_review(siop)` rows; later runs reuse the sticky `person_identity(siop)` links (`linked_siop_identity`) and open none. Open reviews (as predicted): `2611` (`no_name_match`), `3672` and `3843` (`multiple_window_matches`, the two "PEDRO (PINHEIRO) CHAVES" homonyms, candidate persons 1316 / 2889), `4491` (`no_name_match`). Known codes check out: 2449 → Câmara / 4270 → Senado (Efraim Filho); 1935 and 4309 → two different persons (Átila Lira, persons 1164 and 1403); 3036 → Câmara / 4394 → Senado (Alan Rick); 1130 → Câmara / 3787 → Senado (Davi Alcolumbre); 4084 Weverton, 4096 Irajá and 4269 Dr. Hiran → Senado; 7125 bancada; 5048 comissão; -99 relator; `S/I` unknown.

**Amendments:** 53,598 codes (prototype 53,549; +49), 28 synthetic `SI-` codes, 56 codes with two types, 53,568 with a function; `codes_without_attributes` 2, `codes_with_several_attribute_rows` 58. Derived mandates of person-authored amendments (`mandate_for_amendment`, loader code): 50,725 covered by a mandate, 52 nearest (prototype ≈ 50,680 / 52).

**Beneficiaries** (rows / R$): public_entity 261,649 / 195,128,947,885.08; company 224,098 / 30,617,711,835.53; individual_aggregate 160,080 / 601,842,477.37 (= `beneficiary_masked` rows; 419 per-author aggregates); unidentified 6,581 / 1,204,547,739.78. Banco do Brasil (`00000000000191`) is `public_entity` with note "intermediário de pagamento (Banco do Brasil)": 32,981 rows / R$ 74,739,897,913.44 in 2020–2026 (prototype 32,942 / R$ 74.74 bn).

**Successors** ("EX-PARLAMENTAR" rows, `data_quality.md` A20): `successor_rows` 583 (2025: 223, 2026: 360), 444 with `indicated_by_person_id`; `successor_unresolved` 139 (2025: 34, 2026: 105); 16 distinct successor names.

**Privacy checks** (all as required): masked rows not on the aggregate supplier 0; every masked row has `beneficiary_type` "Pessoa Fisica" (160,072) or empty (8) and the aggregate supplier; "Pessoa Fisica" rows on any other supplier 0; `individual_aggregate` suppliers with another name, a CNPJ, aliases, legal nature, UF or municipality 0 (the 419 amendment aggregates are keyed `individual:author:<id>`; the other 428 are the Phase 1 CEAP aggregates); CPF-like patterns (11-digit run, `***.ddd.ddd-**`, `ddd.ddd.ddd-dd`) in any `supplier` text column 0 and in `amendment_payment` text columns 0; the loader logs contain no masked CPF. The ZIP was deleted after the last run (`ingestion/.cache/cgu/` empty).

**Profile switch (same snapshot).** `--profile pix --zip …`: every year `ok` with profile `pix`; `amendment_payment` held only `transferencia_especial`, 52,146 rows / R$ 32,148,076,294.55 (prototype 52,144; +2 Especiais in 2026); `skipped_profile_rows` 177,664 / 76,531 / 54,384 / 60,436 / 59,542 / 94,655 / 77,050 for 2020…2026; 48,533 amendments pruned, 5,065 left (all Especiais). Back to `--profile full` on the same ZIP: identical state to the first full run — same `source_row_hash` set (md5 of the sorted hashes equal), 652,408 rows, R$ 227,553,049,937.76, the same 53,598 amendment codes with the same type/author/year, 1,451 authors, 4 open reviews, 0 amendments pruned. Suppliers left without rows by the switch are not pruned (Phase 3).
