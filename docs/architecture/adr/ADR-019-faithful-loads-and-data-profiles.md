---
id: adr-019-faithful-loads-and-data-profiles
title: "ADR-019: Row-Faithful Replace-by-Partition Loads, Supplier Dimension, and Data Profiles"
type: adr
status: decided
tags: [ingestion, ceap, amendments, senado, neo4j, profiles, reconciliation]
related: [adr-007-ingestion-separation, adr-013-graph-model-and-company-aggregates, adr-015-unified-beneficiary-payer-count, adr-018-person-mandate-author-identity, spec-data-foundation-v2]
created: 2026-10-07
summary: "Every source row is stored once with signed values, real dates and provenance (row hash); partitions (a CEAP year, a CEAPS year, a CGU snapshot) are replaced atomically and reconciled (source rows and sums = persisted) or rolled back. A supplier dimension makes no-CNPJ spending visible. A DATA_PROFILE (full | pix | free_tier) selects which amendment types and graph pairs a deployment loads, with a graph budget guard, so a size-limited free deployment can run a subset while local stays complete."
---

# ADR-019: Faithful Loads, Supplier Dimension, Data Profiles

## Status

Decided — 2026-10-07.

## Context

A 2026-10-07 audit (design spec of 2026-10-07, not in the public copy) found the
CEAP loader loses ~72k rows / R$ 10.2 M through a too-coarse upsert key, drops refunds (net CEAP
overstated by ~R$ 27 M), never deletes revised rows, stores dates as text, and leaves 20 % of CEAP
money (no CNPJ, mostly airlines) outside companies, search and the graph. The owner decided to
load all amendment types but keep them separable so a free-tier deployment can load a subset
(status.md Q4); all types would exceed the AuraDB Free graph cap (~265k extra relationships).

## Decision

1. **Row fidelity:** one stored row per source row, identified by `source_row_hash`
   (SHA-256 of the normalised raw line + file, ordinal for in-file duplicates). Values are signed;
   gross, glosa, net and refund kept where the source has them; dates are `DATE` (invalid → NULL,
   counted).
2. **Replace by partition:** stage, validate, delete the partition, insert, reconcile (row count
   and BRL sum equal to the source) inside one transaction; any mismatch rolls back. Results are
   logged in `dataset_partition`.
3. **Supplier dimension:** CNPJ suppliers (company / public entity), airline lines without CNPJ
   keyed by normalised name, CPF suppliers aggregated per mandate (no CPF or name stored), and an
   explicit unidentified bucket; canonical name = cleaned, highest-money variant; aliases kept.
4. **Data profiles:** `DATA_PROFILE ∈ {full, pix, free_tier}` (defined in
   `ingestion/profiles.yaml`) selects amendment types loaded and graph pairs written, plus a graph
   budget guard (190,000 nodes+relationships for size-limited targets; none for `full`). The API
   exposes the active profile so the UI shows only loaded types.

## Consequences

- Reloads are reproducible and reconciled; data-quality regressions surface as failed loads.
- Net CEAP figures change (refunds netted) — UI labels say "líquido".
- Local runs are complete; a free deployment chooses `pix` or `free_tier` without code changes.
- Supersedes the "CEAP-only shared suppliers" graph rule of ADR-013 for profile `full`
  (graph inclusion becomes profile-driven); ADR-015's unified payer_count stays.
