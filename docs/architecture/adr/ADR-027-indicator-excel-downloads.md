---
id: adr-027-indicator-excel-downloads
title: "ADR-027: Indicator Downloads — a Typed Excel Workbook (.xlsx), the Primary Download"
type: adr
status: decided
tags: [indicators, exports, xlsx, excel, frontend, ux, journalism]
related: [adr-026-indicator-downloads-clean-csv-and-readme, adr-024-concentration-indicators, adr-020-backend-thin-routers-query-modules, data/indicators_methodology, architecture/api_contracts]
created: 2026-11-11
summary: "Every indicator download (the list and the evidence of a row) is also offered as an .xlsx workbook written with openpyxl in write-only mode: sheet 'Dados' with typed cells (R$ numbers, dates, CNPJ and amendment codes as text, bold frozen header, autofilter, widths), sheet 'Sobre este arquivo' with the LEIA-ME. It reuses the CSV's column definitions. The Excel file is the primary download on the page; the CSV is the secondary option for spreadsheet power users and is saved with an explicit text/csv;charset=utf-8 type. Extends ADR-026 (its announced follow-up); changes nothing in the CSV."
---

# ADR-027: Indicator Downloads — a Typed Excel Workbook (.xlsx), the Primary Download

## Status

Decided — 2026-11-11. Maintainer calls: "Q1 yes" to the question of the CSV fix plan "also provide an Excel `.xlsx`
download (typed columns, provenance in a second sheet), in addition to CSV?" (the follow-up announced in ADR-026),
and, after opening the PR 43 CSV on Android, a report that Google Sheets shows mojibake headers (`ï»¿Tipo de
paga…`, `PerÃodo`, `CÃ¢mara`) although the server bytes are correct UTF-8 with BOM: that importer reads the
file as Windows-1252. An `.xlsx` has no text-encoding ambiguity, so it becomes the primary download. Extends
ADR-026; nothing in it is superseded and the CSV columns do not change.

## Decision

1. **An `.xlsx` for every table the page downloads.** `GET /indicators/{code}/export.xlsx` (same filters as
   `export.csv`) and `GET /indicators/{code}/{row_key}/evidence.xlsx`, `Content-Type:
   application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`, the same readable file names with the
   `.xlsx` extension and the same `X-Row-Count` header.
2. **Sheet 1 "Dados" is the CSV's table, typed.** The same headers and rows, from the **same column definitions**
   (`app/indicator_csv.py`: a column is a header, a kind and a getter of the typed value; the CSV formats the
   value by its kind, the workbook writes it as a cell), so the two files cannot drift. Money (`R$`) and
   percentages are numbers (`"R$" #,##0.00`, `0.0`); counts and years are integers (`0`, never `2.099,00`);
   dates are dates (`dd/mm/yyyy`) and months are the first day of the month shown `mm/yyyy`; CNPJ
   (`00.360.305/0001-04`) and amendment codes (`2020-3927-0001`) are **text** (`@`), as every other label and
   identifier. The header row is bold, frozen and under an autofilter; column widths follow the content.
3. **Sheet 2 "Sobre este arquivo" is the LEIA-ME**: the same blocks the text file renders (`readme_blocks`):
   indicator, rule and thresholds, filters, sources with their load dates, generated-at, how to open (the
   workbook's own, not the CSV's) and the mandatory disclaimer. The `.xlsx` is therefore self-contained; the
   standalone LEIA-ME text stays beside the CSV.
4. **Library: openpyxl 3.1.5** (MIT, maintained, pinned) in **write-only mode**: rows stream to a temporary file,
   so the memory held is the row being written, not the sheet (a test bounds the ~12.5k-row list). It also reads
   the file back, which the contract tests use to check headers, types, the second sheet and CNPJ as text. The
   workbook is built off the event loop (`run_in_threadpool`). XlsxWriter was the alternative: equally permissive
   and faster to write, but it cannot read, so tests would need a second library.
5. **Cell safety.** Text is stored as a string, never as a formula (a supplier named `=HYPERLINK(…)` shows as
   text); control characters an `.xlsx` cannot hold are dropped.
6. **The Excel file is the primary download.** On `/indicadores` the first button is "Baixar planilha (Excel)" (the
   bordered one) and the CSV is the secondary option "Baixar CSV (usuários avançados de planilhas)"; each row
   offers "Baixar evidências (Excel)" first. They are the same `DownloadButton` with progress, confirmation of the
   row count and Portuguese errors (ADR-026 §5). A short help note says that the Excel file opens in Excel,
   LibreOffice and Google Planilhas (phone included) and what to do if accents look wrong in a CSV (import it as
   UTF-8, or use the Excel file); the CSV's LEIA-ME says the same.
7. **The CSV is saved with an explicit type.** The page saves a `.csv` as a blob typed `text/csv;charset=utf-8`
   (the bytes, BOM included, are unchanged) so a phone importer is told the encoding rather than guessing.

## Consequences

- One more runtime dependency (`openpyxl==3.1.5`, backend image and `pyproject.toml`), pure Python.
- A new column or a renamed header is edited once, in `indicator_csv.py`, and appears in both files.
- Excel cells hold numbers and dates, not strings: a reader sorts, sums and pivots without converting.
- Not measured: the time to build the largest real list; the synthetic 12.5k-row test bounds memory and time.
