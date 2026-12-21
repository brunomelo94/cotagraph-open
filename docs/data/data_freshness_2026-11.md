---
id: data-freshness-2026-11
title: "Quota history 2020–2021 — load evidence (2026-11)"
type: data
status: current
tags: [data, freshness, ceap, ceaps, quota, backfill, 2020, 2021, graph-budget]
related: [data/data_freshness_2026-10, data/data_sources, data/etl_pipeline, architecture/graph_schema, infrastructure/local_dev]
created: 2026-11-11
updated: 2026-11-12
summary: "What loading Câmara CEAP and Senado CEAPS for 2020 and 2021 produced (journalism layer PR A1): source layouts, reconciled partitions, mandate attachment, supplier and graph-size growth, database size, and the operator steps for the maintainer's app."
---

# Quota history 2020–2021 — load evidence (2026-11)

Journalism layer PR A1 (maintainer call CC-1 option A). The quota loaders needed **no code change** to
read 2020 and 2021 (only the `Makefile` `YEARS` default moved from 2022–2026 to 2020–2026); the
amendments were already loaded for 2020–2026. Everything below was measured on 2026-11-11 by loading
every year the loaders fetch into an empty throwaway PostgreSQL (identity legislatures 52–57,
quota 2020–2026, amendments 2020–2026 `full`), so the figures of 2026 move with the daily source
refresh. The maintainer's live app was not touched.

## Sources (verified 2026-11-11)

| Source | Rows | Layout |
| --- | ---: | --- |
| `https://www.camara.leg.br/cotas/Ano-2020.csv.zip` (5,377,575 bytes) | 167,144 | 32 columns, identical to 2021 and to the committed fixture |
| `https://www.camara.leg.br/cotas/Ano-2021.csv.zip` (6,879,883 bytes) | 218,761 | same |
| `…/senadores/despesas_ceaps/2020` (6,237,743 bytes) | 14,088 | 13 keys |
| `…/senadores/despesas_ceaps/2021` (7,586,007 bytes) | 16,827 | same |

`ingestion/tests/test_quota_source_layout.py` freezes both layouts, so an upstream change that would
break a re-run of 2020–2021 fails a test.

## Reconciled partitions (`dataset_partition`)

All four partitions: `status = ok`, `source_rows = persisted_rows`, `source_sum_brl = persisted_sum_brl`.

| Source | Year | Rows | Net (R$) | Negative rows | Rows without date |
| --- | --- | ---: | ---: | ---: | ---: |
| `ceap` (Câmara) | 2020 | 167,144 | 173,306,497.84 | 4,522 | 6,262 |
| `ceap` (Câmara) | 2021 | 218,761 | 210,084,487.88 | 7,912 | 6,455 |
| `ceaps` (Senado) | 2020 | 14,088 | 20,414,601.90 | 0 | 0 (1 invalid date) |
| `ceaps` (Senado) | 2021 | 16,827 | 25,020,323.84 | 0 | 0 (1 invalid date) |

- **Mandates:** every Câmara 2020 row with an `ideCadastro` (166,752 of 167,144) attaches to a
  legislature-56 mandate; 2021 likewise (217,903 of 218,761). `mandate_legislature_fallback` is **0**
  for both years (the 2023 boundary is the only place it is non-zero: 44 rows). The 392 + 858
  unattached rows are the leadership quotas without `ideCadastro` (they carry a `holder_label`; none is
  without a label). Senado: `mandate_period_fallback` 153 rows in 2020 and 10 in 2021 (senators whose
  mandate period does not cover the competence month; counted, attached to the nearest mandate).
- **Document quirks (data_quality.md A12):** 16,431 (2020) and 16,908 (2021) Câmara rows carry
  `ideDocumento = 0`; all are kept (the loaders are row-faithful).
- **`alphanumeric_cnpj_rows`:** absent (zero) in every partition of 2020–2026 (data_quality.md A15).
- Read model: every loader exits 0 only after `refresh_after_load` (prune, refresh of
  `supplier_totals`, `person_current_mandate`, `person_totals` and the indicator views, reconcile)
  passed; `GET /meta/data-profile` reports `quota_periods` `2020–2026` for both houses.

## Growth

| Measure | Value |
| --- | --- |
| `quota_expense` rows | 1,522,678 over 2020–2026 (Câmara 1,394,317; Senado 128,361); 2020–2021 are 416,820 of them (27 %; the plan estimated ≈ 330 k) |
| Suppliers appearing in 2020–2021 quota | 31,418 (Câmara 27,394; Senado 4,024), 9,444 of them only there |
| `full` graph (combined nodes + relationships) | **511,121** (116,633 + 394,488); 465,668 on the maintainer's graph of the same day; `pix` 292,770 (refused); `free_tier` 85,886 (window 2026) — see `architecture/graph_schema.md` |
| PostgreSQL | whole database 1,118 MB with every table and index of the full range; `quota_expense` 409 MB table + 264 MB indexes (673 MB); the 2020–2021 share is ≈ 184 MB pro rata (the plan estimated ≈ +60 MB) — relevant to the Supabase 500 MB limit of Stage 2 (unmeasured against the deployed database) |

## Operator steps on the maintainer's app (after the PR is merged)

```bash
make backup
make ceap-v2 YEARS="2020 2021"        # ~1 min (the default YEARS is now 2020–2026)
make ceaps YEARS="2020 2021"          # seconds; each run ends with the read-model refresh
make graph-v2 GRAPH_ARGS=--report     # expect `full` ≈ 511k combined (the exact number moves daily)
make graph-v2                         # one-transaction rebuild; see infrastructure/local_dev.md "Neo4j memory"
```

`make graph-v2` runs Neo4j at the rebuild sizes (a 5 GiB heap and a 4,000 MiB transaction pool,
`GRAPH_HEAP_MAX` / `GRAPH_TX_MEMORY_MAX`) for its own run only and restores the small serving sizes
(compose defaults: 3 GiB heap, 2,600 MiB pool) afterwards, even when it fails; the compose defaults are
no longer the rebuild sizes. Stop the backend and frontend during the rebuild on a 16 GB machine. The
rebuild memory of 511,121 elements is a projection from the maintainer's measurement at 465,668, not a
measurement; record the real figure in `infrastructure/local_dev.md` if the first rebuild needs a
different value. The deployed `free_tier` graph is windowed and unaffected.
