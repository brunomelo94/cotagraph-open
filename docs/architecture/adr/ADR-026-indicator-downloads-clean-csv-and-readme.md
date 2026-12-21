---
id: adr-026-indicator-downloads-clean-csv-and-readme
title: "ADR-026: Indicator Downloads — a Clean CSV Table and a LEIA-ME"
type: adr
status: decided
tags: [indicators, exports, csv, frontend, ux, journalism]
related: [adr-024-concentration-indicators, adr-020-backend-thin-routers-query-modules, data/indicators_methodology, architecture/api_contracts]
created: 2026-11-11
summary: "The indicator CSVs are pure tables (header on line 1, pt-BR per-indicator columns, translated enums, spreadsheet-safe identifiers); the provenance, filters, sources and the mandatory disclaimer move to a companion LEIA-ME text download offered next to each CSV and shown on the page; the page downloads through a button with progress, confirmation and error feedback. Supersedes the placement rules of ADR-024 §7 and §8 for exports."
---

# ADR-026: Indicator Downloads — a Clean CSV Table and a LEIA-ME

## Status

Decided — 2026-11-11. Maintainer request: after testing the indicator downloads on `/indicadores` the owner
found the format and the lack of feedback "not good". Maintainer calls on the resulting plan: an `.xlsx`
download is wanted as a **separate follow-up** (not part of this decision) and the provenance moves out
of the CSV into a companion LEIA-ME (option "a"). Supersedes ADR-024 §7 ("written at the top of every CSV
export") and §8 (what the export carries and where) for the exports only; everything else in ADR-024 stands.

## Context

PR A6 wrote ten `# ` comment lines above the header row. Excel, LibreOffice and Google Sheets do not treat
`#` as a comment, so the sheet opened with prose in column A and the header on row 11, which broke
filters, sorting and pivots. The columns were a union of all seven indicators' fields with English
internals (`row_key`, `payer_entity_id`, `legal_nature_group`, `source_row_hash`), most blank per
indicator; enums were raw codes; CNPJ and amendment codes were bare digits a spreadsheet turns into
numbers; lists were `2020|2021`; and the page offered plain `<a download>` links that give no feedback
while a file is generated, none on success and none on failure.

## Decision

1. **The CSV is a table and nothing else.** UTF-8 BOM, `;`, decimal comma, header on line 1, one record
   per line. Columns are Portuguese, per indicator, and only those the indicator uses (the columns of
   its table on the page). Enums use the page's pt-BR labels through one backend mapping
   (`app/indicator_labels.py`, with parity covered by the backend API tests and the Playwright gates).
   CNPJ is written `00.000.000/0000-00` and an amendment code `2020-3927-0001` (text a spreadsheet will
   not convert); dates are `dd/mm/aaaa`, months `mm/aaaa`, year lists `2020, 2021`. No internal id is a
   user column (`row_key`, entity ids, the author's SIOP code). The evidence CSV keeps `Arquivo de
   origem` and `Identificador da linha na fonte` (the source row hash) because that is its purpose.
2. **The evidence file's columns follow the indicator**: amendment-only, quota-only, or — for
   `sobreposicao`, which has both — one table with `Tipo de pagamento` and single shared columns
   (period, who paid, who received, one `Valor (R$)`) so a spreadsheet can sum it.
3. **A companion LEIA-ME text** (`GET …/leia-me.txt`, same filters as the export; also per evidence row)
   carries what used to be the comment block: the indicator and its rule and thresholds, the filters in
   use (Portuguese names and values), the sources with their load dates, how to open the file, when it
   was generated, and the mandatory disclaimer verbatim. The page shows the same text on request.
4. **File names are readable and carry no internal id**: `cotagraph_<indicador>_<filtros>_<aaaa-mm-dd>.csv`
   and `cotagraph_evidencias_<indicador>_<autor>_<beneficiario>_<aaaa-mm-dd>.csv`; the LEIA-ME is the same
   stem plus `_LEIA-ME.txt`. The date is the Brazilian calendar day.
5. **The page downloads through a button, not a link**: it fetches the file and saves it, shows
   "Gerando arquivo…" and stays inactive meanwhile, then confirms with the row count (`X-Row-Count`
   header) or explains the failure in Portuguese; all in an `aria-live` region. Before the click it
   states how many rows the file holds and under which filters.
6. **The disclaimer is still mandatory on every surface that shows an indicator**: the CSV no longer
   carries it (a table cannot), so the LEIA-ME is offered beside every CSV button and the page text next
   to the buttons names it.

## Consequences

- A downloaded CSV loads as a table everywhere (checked with Python `csv` and `pandas.read_csv(sep=';',
  decimal=',')` in the backend tests). A reader who saves only the CSV loses the disclaimer; the page,
  the LEIA-ME next to the button and the file name's indicator keep it one click away.
- The backend test image gains `pandas` (test only).
- Backward compatibility: the CSV schemas changed (a deliberate break; nothing consumed them).
- `.xlsx` (typed columns, provenance in a second sheet) is a follow-up; it will reuse the same column
  definitions.
