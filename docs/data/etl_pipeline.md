---
id: data-etl-pipeline
title: "ETL Pipeline — Ingestion Flow"
type: data
status: current
tags: [etl, ingestion, pipeline, neo4j, postgresql, idempotency, ceap, amendments]
related: [data/data_sources, data/data_dictionary, architecture/adr/ADR-007-ingestion-separation, architecture/adr/ADR-013-graph-model-and-company-aggregates, architecture/adr/ADR-015-unified-beneficiary-payer-count, architecture/adr/ADR-020-graph-interlock-model, architecture/adr/ADR-022-v2-switch-over]
created: 2026-04-07
updated: 2026-11-28
summary: "The pipelines in ingestion/pipelines/: the Data foundation v2 loaders and modules (camara_identity_loader, senado_identity_loader, ceap_v2_loader, ceaps_loader, cgu_amendments_loader, rfb_cnpj_loader and rfb_cnpj_reader (Receita Federal registry + QSA), siop_authors, identity_resolution, partition_load, supplier_dim, profiles, cgu_amendments_reader, normalize, http_cache, v2_read_model, v2_graph_loader, v2_schema) and the one-off legacy retirement command retire_legacy_graph. The legacy loaders (amendments_loader and its CGU-ZIP bridge, ceap_zip_loader, ceap_api_fetcher, ceap_graph_loader, merge_deputy_identities, prune_graph_scaffolding) were removed in P3-7. PostgreSQL first, then Neo4j; run order, idempotency and dataset_partition. All runs are manual — no scheduler exists."
---

# ETL Pipeline — Ingestion Flow

Verified against `ingestion/pipelines/` on 2026-11-10 (P3-7; read-model refresh extended by PR A5). The pipelines run in
the separate `ingestion` container (ADR-007). PostgreSQL is the source of
truth; Neo4j holds a budgeted subset (ADR-013).

## Pipeline Files (in `ingestion/pipelines/`)

| File | Kind | What it does |
| --- | --- | --- |
| `common.py` | Library | `validate_cnpj` (CNPJ zero-pad + checksum, used by `supplier_dim`). |
| `retire_legacy_graph.py` | One-off command (P3-7) | Removes the legacy Neo4j graph (`:Deputy`, non-`:Supplier` `:Beneficiary`, `:Party`/`:State`/`:Municipality`, their relationships and constraints) and verifies the v2 projection did not move. Dry run by default (`--apply` deletes); refuses while the legacy PostgreSQL tables exist and on a live-looking database. Run by `make retire-legacy` / `make retire-legacy-graph`, never by the refresh chain (`architecture/graph_schema.md`, `infrastructure/local_dev.md`). |
| `profiles.py` | Library (v2) | Data profiles (`ingestion/profiles.yaml`, `DATA_PROFILE`, ADR-019, ADR-020): selects which amendment types a deployment loads, which graph pairs and budget `v2_graph_loader` enforces, and (`enrichment.partners`, ADR-028) whether `rfb_cnpj_loader` loads the QSA. |
| `identity_resolution.py` | Library (v2) | Person identity resolution across Câmara and Senado (ADR-018): CPF hash, exact civil name + birth date, civil-name token subset (≥ 2 tokens) + birth date, else new person; ambiguity opens an `identity_review` row; manual links are never overwritten. |
| `siop_authors.py` | Library (v2) | SIOP amendment-author codes → `author` rows (ADR-018 rule 3 as amended by ADR-021): collective codes by range (`bancada`, `comissao`, `relator`, `'S/I'`), person codes to `person` + `house` via `person_identity(siop)` or name + proposal-date mandate window (ambiguity/no match → `person_unresolved` + open `identity_review`); `prune_orphan_authors` deletes authors no amendment references (the seeded `'S/I'` is kept). The mandate of an amendment is the SQL function `mandate_for_amendment` (migration 012). |
| `camara_identity_loader.py` | Loader (v2) | `--legislatures 52 53 ...` (default 52–57) `[--refresh-cpf-mask]`: Câmara deputies (`/deputados?idLegislatura=N`, `/deputados/{id}`) → `person`, `person_identity`, `mandate` (ADR-018); writes `person_identity.photo_url` (ADR-025) and, when `CPF_MASK_HMAC_KEY` is set, `person.cpf_mask_hash` (keyed HMAC of middle 6 CPF digits + normalised civil name, ADR-032; `--refresh-cpf-mask` bypasses detail cache for backfill/key rotation). |
| `cpf_mask.py` | Library (v2) | Keyed HMAC-SHA256 hashing and QSA matching for legislators' six visible CPF digits (ADR-032): `get_cpf_mask_hmac_key` / `validate_hmac_key`, `cpf_mask_hash_from_cpf`, `cpf_mask_hash_from_masked_doc`, `matches_partner_document`, and `match_legislator_partners` against `supplier_partner.partner_document`; never logs or prints digits or secrets. |
| `senado_identity_loader.py` | Loader (v2) | `--legislatures 52 53 ...` (default 52–57): Senado senators with at least one `Exercicio` running on/after 2003-02-01 → `person`, `person_identity`, `mandate` matched by civil name + birth date (ADR-018); also writes `person_identity.photo_url` from `UrlFotoParlamentar` (upgraded to https; ADR-025). |
| `ceap_v2_loader.py` | Loader (v2) | `--years Y [Y ...]`: Câmara annual CEAP ZIPs → `quota_expense` (`house='camara'`), `supplier`, `dataset_partition`; row-faithful (signed refunds kept, leadership quotas on `holder_label`), replaced and reconciled by year in one transaction (ADR-019). |
| `ceaps_loader.py` | Loader (v2) | `--years Y [Y ...]`: Senado CEAPS JSON (`despesas_ceaps/{year}`) → `quota_expense` (`house='senado'`), `supplier`, `dataset_partition`; replaced and reconciled by year in one transaction (ADR-019). |
| `cgu_amendments_loader.py` | Loader (v2) | `[--years 2020 ... 2026] [--profile full] [--zip PATH] [--keep-zip]`: CGU `EmendasParlamentares.zip` → `author`, `amendment`, `amendment_payment`, `amendment_convenio`, `supplier`, `dataset_partition`; replace by payment year with per-type reconciliation, then the convênio partition, under advisory lock `'cgu_amendments'` (ADR-019, ADR-021, ADR-023). |
| `cgu_amendments_reader.py` | Library (v2) | Pure ZIP/CSV reader for CGU `EmendasParlamentares.zip` (no DB, no network): streams `EmendasParlamentares_PorFavorecido.csv` and `EmendasParlamentares_Convenios.csv` (`iter_convenio_rows`, exact 12-column header, `dd/mm/yyyy` dates) and reads `EmendasParlamentares.csv` attributes using `normalize.parse_brl_comma`. |
| `rfb_cnpj_loader.py` | Loader (v2) | `[--snapshot YYYY-MM] [--profile full] [--dir PATH]` (plus optional `--extra-cnpj` / `--extra-cnpjs-file` + `--extra-out PATH` for private local 0600 JSON export outside the repository with no DB writes, and read-only `--find-name QUERY` candidate lookup): the Receita Federal monthly CNPJ release, streamed from the RFB's WebDAV public share one ZIP at a time (kept until the load succeeds, ADR-029) and pre-filtered to the suppliers' CNPJs → `supplier_registry`, `supplier_partner`, `registry_lookup`, `dataset_partition` (source `rfb_cnpj`); one reconciled `replace_partition` with a privacy gate, under advisory lock `rfb_cnpj` (ADR-028). `make rfb`; not part of `make data-v2`. |
| `rfb_cnpj_reader.py` | Library (v2) | Pure reader of the release's header-less, quoted, latin-1 CSV members (no DB, no network): per-record layout check (a record may span physical lines, ADR-029), `iter_companies`/`iter_companies_by_name`/`iter_establishments`/`iter_establishments_for_roots`/`iter_partners`/`read_lookup`, date and capital parsing, `sanitize_partner_document` (CPF mask only). Only the minimum columns are parsed; layout changes raise `RfbFormatError`. |
| `partition_load.py` | Library (v2) | Replace-by-partition loading with reconciliation, per-partition transaction advisory locks (`partition:<source>:<key>`), whole-run `advisory_lock()`, rollback on mismatch, and `dataset_partition` logging (ADR-019). |
| `supplier_dim.py` | Library (v2) | Supplier dimension (ADR-019, ADR-021): classifies raw supplier fields and CGU amendment beneficiaries (CNPJ company/public entity, anonymous CPF individual aggregate, airline without CNPJ, unidentified), upserts `supplier` rows, and cleans names; `prune_orphan_suppliers` deletes suppliers no fact references (the seeded `unidentified` bucket is kept); `match_convenente` is the read-only name rule that links a CGU convênio's convenente to one of the same amendment's beneficiaries (ADR-023). |
| `normalize.py` | Library (v2) | Pure normalisation helpers for v2 loaders (no I/O): `normalize_civil_name`/`tokens_match`, `mask_cpf_runs`, `clean_supplier_name`, `parse_amount`, `parse_source_date`, `parse_birth_date`, `parse_brl_comma`, `row_hash`/`RowHasher`, `cpf_hash`. |
| `http_cache.py` | Library (v2) | JSON over HTTP with an on-disk cache (`HTTP_CACHE_DIR`, default `/app/.cache` in the container, host `ingestion/.cache/` via compose mount) and a request-rate limit (≤ 10 req/s) for v2 identity APIs. |
| `v2_read_model.py` | Loader step (v2) | Read-model refresh (P3-1, ADR-022, ADR-024): prune fact orphans, refresh `supplier_totals` / `person_current_mandate` / `person_totals` and the nine indicator views, reconcile the 7-tuple and the person totals, gate glued-digit names and ineligible indicator suppliers, log `dataset_partition` (source `v2_read_model`). Called at the end of every v2 loader run when all partition loads in the run succeed; `make read-model-v2` runs it alone. |
| `v2_graph_loader.py` | Graph loader (v2) | v2 Neo4j graph projection (P3-2, ADR-020, ADR-022): 6-step rebuild (advisory lock `v2_graph`, `REPEATABLE READ` preflight projection, 190,000 budget gate before Neo4j write, transactional v2 namespace rebuild with constraints, in-tx reconciliation, `dataset_partition` logging as `v2_graph`) plus `--report` across `full` / `pix` / `free_tier`. Standalone `make graph-v2`; chained at the end of `make data-v2`. |
| `v2_schema.py` | Library (v2) | SQLAlchemy Core mirror of the data-foundation-v2 tables (backend migrations 009, 011, 015, 017, 018 and 021). |

**Removed in P3-7 (legacy retirement, ADR-022 CC-4):** `amendments_loader.py` (legacy CSV / CGU-ZIP
bridge → `deputies`, `beneficiaries`, `amendments`, `:Deputy`, `:Beneficiary {cnpj_cpf}`),
`ceap_zip_loader.py`, `ceap_api_fetcher.py`, `ceap_transform.py` (→ `ceap_expenses`),
`ceap_graph_loader.py` (`[:PAID_VIA_CEAP]`, legacy `payer_count`), `merge_deputy_identities.py` and
`prune_graph_scaffolding.py` (one-time legacy migrations), the `common.require_legacy_writes` guard and
`ALLOW_LEGACY_WRITES`, and the `make ingest` / `make ceap-graph` targets. Their tables and graph are
dropped by migration 014 and `retire_legacy_graph.py`; their code is in git history (before P3-7).

None of the 2026-04 plan's `camara_api_client.py`, `ceap_downloader.py`,
`ceap_parser.py`, `ibge_loader.py` or `neo4j_loader.py` exist. There is no
IBGE load (no loader writes the `municipalities` table) and no fuzzy name
matching (no `rapidfuzz`).

---

## Data foundation v2 — Phase 1 (identity and quota)

### Shared modules

| Module | Role |
| --- | --- |
| `v2_schema.py` | Core mirror of the v2 tables (migrations 009, 011, 015, 017, 018 and 021) and make_engine |
| `normalize.py` | Pure normalisation helpers (civil names, clean supplier names, CPF masking `mask_cpf_runs`, parsing amounts/dates, row hashes, cpf hashing) |
| `http_cache.py` | Cached JSON HTTP client for identity APIs (saves to `.cache/http/`, <=10 requests/s, retries cover 429, 5xx and transport errors) |
| `partition_load.py` | Replace-by-partition loader with reconciliation and rollback; logs attempts to `dataset_partition` |
| `supplier_dim.py` | Supplier dimension: classifies raw supplier fields, upserts supplier rows, keeps names clean |

### Identity loaders

Person identity resolution matches records across Câmara and Senado (ADR-018). Mandates carry the parliamentary name used by SIOP author matching (ADR-021).
Resolution rules are applied in this order:
1. **Same CPF Hash:** Used for Câmara records. Confidence: `exact`, method: `cpf`.
2. **Exact Civil Name + Birth Date:** Normalised civil name match and same birth date. Confidence: `exact`, method: `civil_name_birth`.
3. **Token Match + Birth Date:** Civil-name token subset (>= 2 tokens) and same birth date. Confidence: `token`, method: `civil_name_tokens_birth`.
4. **Source Record:** If no match is found, a new person is created. Confidence: `exact`, method: `source_record`.

**Reviews and Ambiguity:**
Birth dates (both houses) are parsed with `normalize.parse_birth_date` (ISO, plausible range 1900-01-01..today, otherwise NULL). `parse_source_date` (1990-2100) is for expense dates only; using it for births would null most real birth dates and disable rules 2 and 3. Senado exercise dates (mandate start/end) use `parse_mandate_date` (1900-2100), not the 1990 expense clamp.

If more than one candidate matches at any step, or if there is a name match without a birth date, a new person is created, and an `identity_review` row is opened with a status of `open`. Nothing is merged automatically under ambiguity. The review reasons can be: `multiple_exact_matches`, `multiple_token_matches`, or `name_match_without_birth_date`.

**Manual Links:**
A record that already has a `person_identity` row keeps it (the link to the person never moves). The loaders do rewrite `person_identity.photo_url` on every run, for existing identities too, and clear it when the source drops the photo (ADR-025; only https URLs on `.leg.br`, see `normalize.normalize_photo_url`). Manual links (confidence `manual`) are never overwritten by automated loaders.
To resolve a review by hand, run:
```sql
UPDATE person_identity SET person_id = <target_id>, confidence = 'manual', method = 'manual' WHERE source = '<source>' AND source_id = '<source_id>';
UPDATE mandate SET person_id = <target_id> WHERE house = '<source>' AND house_member_id = '<source_id>';
UPDATE identity_review SET status = 'resolved', resolved_at = now(), note = '<reason>' WHERE source = '<source>' AND source_id = '<source_id>' AND status = 'open';
```

**Loaders (CLI, runtime, and cache):**
- `pipelines.camara_identity_loader`: Loads Câmara identities and mandates. Uses cached HTTP (saves to `.cache/http/`, redacts CPFs before write — cache never holds raw CPFs). When `CPF_MASK_HMAC_KEY` is set in the environment, also computes and stores `person.cpf_mask_hash` (ADR-032; pass `--refresh-cpf-mask` to bypass stale pre-ADR-032 detail cache files or rotate the key; stats: `cpf_mask_hashes`, `cpf_mask_hash_missing_in_cache`). CLI: `--legislatures 52 53 ...` (defaults to 52-57; `make identity` accepts `LEGISLATURES="56 57"` for a quick recent-legislatures load). Partition key: `leg<min>-<max>`. Approximate runtime: <1min (cached) / ~5min (first run, ~3min for legs 56–57). Run: `docker compose --profile ingestion run --rm ingestion python -m pipelines.camara_identity_loader`
- `pipelines.senado_identity_loader`: Loads Senado identities and mandates. Uses cached HTTP (saves to `.cache/http/`). CLI: `--legislatures 52 53 ...` (defaults to 52-57; `make identity` accepts `LEGISLATURES="56 57"`). Partition key: `leg<min>-<max>`. Approximate runtime: <1min (cached) / ~5min (first run, ~1min for legs 56–57). If the Senado API returns a transient HTTP 503 that persists past the client retries, simply re-run the command — already-fetched responses are served from `.cache/http/` so the run resumes where it left off. Run: `docker compose --profile ingestion run --rm ingestion python -m pipelines.senado_identity_loader`

### Quota loaders (CEAP, CEAPS)

| Loader | Source | Partition Key | Reconciliation | Stats Keys | CLI |
| --- | --- | --- | --- | --- | --- |
| `ceap_v2_loader` | `http://www.camara.leg.br/cotas/Ano-{year}.csv.zip` | `str(year)` | Row sum and count exactly match the source ZIP; replaces entire year partition | `negative_rows`, `rows_without_mandate`, `duplicate_rows`, `invalid_dates`, `null_dates`, `invalid_months`, `year_mismatch`, `supplier_<kind>`, `alphanumeric_cnpj_rows`, `deleted_rows`, `mandate_legislature_fallback` | `docker compose --profile ingestion run --rm ingestion python -m pipelines.ceap_v2_loader --years Y [Y ...]` |
| `ceaps_loader` | `adm.senado.gov.br despesas_ceaps/{year}` | `str(year)` | Row sum and count exactly match the source JSON; replaces entire year partition | `negative_rows`, `rows_without_mandate`, `duplicate_rows`, `invalid_dates`, `null_dates`, `year_mismatch`, `supplier_<kind>`, `alphanumeric_cnpj_rows`, `deleted_rows`, `mandate_period_fallback` | `docker compose --profile ingestion run --rm ingestion python -m pipelines.ceaps_loader --years Y [Y ...]` |

**CEAP v2 mandate resolution:** a row goes to the member's mandate in the source legislature (`codLegislatura`, else `nuLegislatura` start year). If the member has none there, the mandate covering the competence month (`numAno`/`numMes`), else the nearest in time, is used and counted as `mandate_legislature_fallback` (see `data_quality.md` A16). `MissingMandateError` is raised only for a member with no Câmara mandate at all.

### Reconciliation log (dataset_partition)

Tracks every replace-by-partition attempt (both `ok` and `error`), with a single manual loader assumed; no locking.
- **Columns:** `id`, `source`, `partition_key`, `status` (`ok` or `error`), `source_rows`, `persisted_rows`, `source_sum_brl` (comes from the stager), `persisted_sum_brl`, `profile`, `stats`, `error`, `loaded_at`.
- **`stats` keys:** Extensible JSONB. Standard keys include `deleted_rows`.
- **Empty-partition rule:** If the stager yields 0 rows, it raises an `EmptyPartitionError` (logged as `error` with previous rows kept) to catch parsing bugs, unless the caller explicitly passes `allow_empty=True` to clear the partition.
- **Query latest status per partition:** `SELECT status, error FROM dataset_partition WHERE partition_key = '...' ORDER BY id DESC LIMIT 1`.

### Run order (v2)

The v2 loaders write only the v2 tables (migrations 009/011) and never touch `deputies`, `ceap_expenses` or `amendments`. Order matters: identity first (the quota loaders fail loudly on unknown deputies/senators).

```bash
make backup     # always first: pg_dump -Fc into BACKUP_DIR
make identity   # camara_identity_loader (legislatures 52-57), then senado_identity_loader
make ceap-v2    # --years $(YEARS) (default 2020–2026); one dataset_partition per Câmara file
make ceaps      # --years $(YEARS) (default 2020–2026); one dataset_partition per Senado year
# or all at once: make data-v2     (without make: docker compose run --rm ingestion python -m pipelines.<module> ...)
```

Reruns are idempotent (replace by partition) and reuse `ingestion/.cache/http`. The Câmara ZIP is deleted after a successful partition load (it holds CPFs; re-download is cheap) and kept after a failed one; the CEAPS JSON copy under `.cache/ceaps` is redacted. `pick_mandate` (mandate choice by period) lives in `identity_resolution`. Every attempt is logged in `dataset_partition`.

---

## Run order

The only refresh path is the v2 chain (`make data-v2`; order and per-step targets in
[Run order (v2 with amendments and graph)](#run-order-v2-with-amendments-and-graph)). Every v2 loader
ends with the read-model refresh, and `make graph-v2` rebuilds the graph from PostgreSQL afterwards.

The legacy retirement (`make retire-legacy`: migration 014 + `retire_legacy_graph`) is a one-off,
destructive step, never part of the refresh chain; it runs only after one verified v2 refresh and a
fresh `make backup` (`infrastructure/local_dev.md`, "Legacy retirement runbook (P3-7)").

---

## Idempotency

| Operation | Mechanism |
| --- | --- |
| v2 fact tables (`quota_expense`, `amendment_payment`, `amendment`) | replace by partition inside one transaction, reconciled before commit (ADR-019, `partition_load.py`) |
| Identity (`person`, `person_identity`, `mandate`) | upsert by source identity; manual links never overwritten (ADR-018); `person_identity.photo_url` refreshed on every run (ADR-025) |
| `supplier`, `author` | upsert by natural key / SIOP code; fact-orphans pruned by the read-model refresh |
| Read model (`supplier_totals`, `person_current_mandate`, `person_totals`, nine indicator views) | fully recomputed by `REFRESH MATERIALIZED VIEW CONCURRENTLY` |
| Neo4j v2 projection | rebuilt in one transaction from PostgreSQL (`v2_graph_loader`), never patched |

Re-running any loader from the start is safe.

---

## Schedule

There is **no scheduler**: no GitHub Actions workflow, no cron, no Celery.
Every run is manual. The planned production schedule is in
`infrastructure/deployment.md`; `cgu_amendments_loader` downloads the CGU
`EmendasParlamentares.zip` directly, so fresh-machine loads need no local file.

---

## Checking a load

```bash
make psql        # SELECT source, partition_key, status, loaded_at FROM dataset_partition ORDER BY id DESC LIMIT 10;
make neo4j-shell # MATCH (n) RETURN count(n); MATCH ()-[r]->() RETURN count(r);
curl http://localhost:8000/api/v1/stats/summary
```

Keep the Neo4j total (nodes + relationships) under AuraDB Free's 200,000 for a deployed profile
(see `infrastructure/free_tier_stack.md`).

---

## Data foundation v2 — Phase 2 (amendments)

### Shared modules (Phase 2)
| Module | Role |
| --- | --- |
| `normalize.parse_brl_comma` | Decimal-comma parser (strictly rejects dot-decimals) for CGU files |
| `cgu_amendments_reader.py` | Pure ZIP/CSV reader for CGU 'Emendas Parlamentares' (streams rows, validates headers, maps types) |
| `partition_load.py` | per-partition transaction lock `partition:<source>:<key>`, fail fast as an `error` partition; `advisory_lock` for whole runs, used by the CGU loader as `cgu_amendments` |
| `supplier_dim.py` | Amendment beneficiaries: `nature_kind`, `classify_beneficiary` and `assign_beneficiary_ids` |

### Data profiles
A data profile (`ingestion/profiles.yaml`) determines which amendment types a deployment loads into PostgreSQL, whether the QSA is loaded (`enrichment.partners`, ADR-028), and the rules for graph edges, the Neo4j budget limit and an optional graph year window. The profile is selected by the `--profile` CLI flag (highest priority), then the `$DATA_PROFILE` environment variable, falling back to the `default` key in the YAML file.

The `DATA_PROFILE` used locally is `full` (`.env.example`). The profile used for the partition load is recorded in `dataset_partition.profile`.

**Available profiles (as built):**
| Profile | Types Loaded (Amendment Types) | Graph Pairs (P3-2, `v2_graph_loader`) | Enrichment (ADR-028) |
| --- | --- | --- | --- |
| `full` | `finalidade_definida`, `transferencia_especial`, `bancada`, `comissao`, `relator` | All pairs; no budget limit | `partners: true` |
| `pix` | `transferencia_especial` only | All pairs; budget max 190,000 | `partners: true` |
| `free_tier` | All types | `min_total_brl: 1000000` or `always_types: [transferencia_especial]`; **window `latest_years: 1`** (latest calendar year loaded only); budget max 190,000 | `partners: true` |

`graph.window.latest_years: N` (optional; absent for `full` and `pix`) limits **only the graph** to the `N` most recent distinct calendar years present in the loaded amendment payments (by payment month) and quota expenses, where the newest year counts only once it has 6 complete months of data, i.e. its data reaches month 7 (July) or later, and otherwise the previous year anchors the window (Nov 2026 -> 2026; Jan-Jun 2027 -> 2026; from Jul 2027 -> 2027; the exact rule is that the newest year counts once its data month >= 7; a year with no month information has data month 0; ADR-022 CC-6 option B and anchor rule; `architecture/graph_schema.md` "Graph year window"). PostgreSQL keeps every year for search, totals and every other page. The budget check runs on the windowed projection.

### Amendment authors (SIOP codes)

Collective codes map by documented range: bancada (UF from the name), comissão, relator-geral, and `S/I` (seeded unknown author). Every other integer code is a person code, resolved to a person in this order:
1. An existing `person_identity(siop, code)` link (manual or earlier automatic links survive).
2. Exact normalised name (civil name, person display name or any mandate's parliamentary name) + a mandate in force on the proposal date of at least one of the code's emenda years (emendas to the budget of year Y are filed in October-November of Y-1: 1 November Y-1).
3. The same with a name-token subset (>= 2 tokens).

One fitting person -> author kind `deputy` or `senator` (house = the house whose mandates cover most of the code's years) and a `person_identity(siop)` link. 
Ambiguity, a name match outside every window, or no name match at all (reason `no_name_match`) -> `person_unresolved` + an open `identity_review` row. Nothing is merged under ambiguity.

An operator resolves a code by inserting a manual link and re-running:
```sql
INSERT INTO person_identity (person_id, source, source_id, confidence, method) VALUES (<person_id>, 'siop', '<code>', 'manual', '<who/why>');
```

Known limitation (ADR-021 §4): a manual link resolves the code only if one of that person's
mandates is in force on the proposal date of at least one of the code's emenda years; otherwise
the code stays `person_unresolved` with reason `linked_person_outside_window` — correct the
mandate data instead.

Stats keys (`dataset_partition.stats` of `siop_authors`): `codes`, `reviews_opened`, `reviews_auto_resolved`, `bancada_without_uf`, `suspect_collective_names`, `kind_<kind>`, `linked_<method>` (`siop_identity`, `siop_name_window`, `siop_name_tokens_window`).

### CGU amendments loader

One run loads one CGU snapshot for the payment years asked (default 2020-2026) and the amendment types of the active data profile (`profiles.yaml`, `DATA_PROFILE` / `--profile`).
1. Scans the PorFavorecido CSV once: author observations, amendment specs, source totals.
2. Upserts authors (`siop_authors.write_authors`), then amendments (one transaction, upsert by code, attributes from `EmendasParlamentares.csv`) - both logged in `dataset_partition` (sources `siop_authors` and `cgu_amendment_dim`, both with partition key `EmendasParlamentares.zip`). A failed author or amendment step stops the run before the payment years.
3. Executes one `replace_partition` per payment year (source `cgu_amendments`, key `<year>`): the predicate covers every type of that year, so a profile switch replaces the year cleanly; rows and sums are reconciled in total and per type.
4. Only when every payment-year partition in the run succeeds, prunes amendments left without payments (`prune_orphan_amendments`, which first deletes those amendments' `amendment_convenio` rows) and then loads the convênios (step 5).
5. Convênios (ADR-023): one `replace_partition` of `EmendasParlamentares_Convenios.csv` (source `cgu_convenios`, key `EmendasParlamentares.zip`) for the amendments in the database, reconciled on the kept rows and `sum(value_brl)`; `allow_empty` because the `pix` profile holds no amendment with a convênio. A failure (for instance a changed header or a bad value) is logged as an `error` partition, keeps the previous snapshot's rows and makes the run not ok.
6. When everything was ok, runs the v2 read-model refresh (`refresh_after_load`); deletes the ZIP (`.cache/cgu/EmendasParlamentares.zip`) only when it was downloaded (no `--zip`), `--keep-zip` is not set and every step was ok (it holds masked CPFs and names of individuals); a `--zip` file is never deleted.

- **Lock:** The whole run holds the advisory lock `cgu_amendments`.
- **Partition Key/Predicate:** Key `<year>`, predicate `source_file` + `payment_month` within the year (every type).
- **Stats keys:** Payment partitions use `rows_<type>`, `sum_<type>`, `source_rows_<type>`, `source_sum_<type>`, `skipped_profile_rows`, `negative_rows`, `zero_rows`, `duplicate_rows`, `masked_beneficiary_rows`, `synthetic_code_rows`, `successor_rows`, `successor_unresolved`, `beneficiary_<kind>`, `deleted_rows`. Amendment dimension uses `synthetic_codes`, `multi_type_codes`, `codes_without_attributes`, `codes_with_several_attribute_rows`. The convênio partition uses `file_rows`, `skipped_no_code`, `skipped_no_amendment`, `convenente_matched`, `shared_convenios` (convênio numbers on more than one emenda), `non_numeric_convenio`, `duplicate_rows`, `deleted_rows`.
- **CLI flags:** `--years 2020 ... 2026`, `--profile full`, `--zip PATH`, `--keep-zip`.
- **Runtime:** ≈ 30 s per full pass of the CSV, ≈ 5 min for 2020–2026 (a full 2020–2026 rehearsal on an empty throwaway database, convênios included, took 2 min 40 s on 2026-11-10).

### RFB registry and QSA loader

`make rfb` (ADR-028; `python -m pipelines.rfb_cnpj_loader`) enriches the suppliers that have a CNPJ with the Receita Federal's
monthly open CNPJ release. It needs the suppliers to exist (`make ceap-v2 ceaps amendments-v2` first) and is run by hand, not by
`make data-v2`: a run reads 7.5 GB.

1. Lists the share (`PROPFIND`), picks the newest `YYYY-MM` folder (or `--snapshot`) and plans the ZIPs: `Empresas*`, `Estabelecimentos*`,
   `Socios*` (skipped when the profile sets `enrichment.partners: false`) and the five lookup ZIPs; a missing group stops the run before any download.
2. Reads the supplier universe (`supplier.cnpj IS NOT NULL`) and streams the ZIPs **one at a time**: download to `.cache/rfb/<snapshot>/` (the
   size must equal the listing's `getcontentlength`, three attempts; a complete ZIP already there from an earlier run is reused, not downloaded
   again), parse with `zipfile` + `csv` without extracting. A quoted field may contain line breaks (ADR-029: an address broken over two physical
   lines), so a record is assembled from physical lines by quote parity (at most 50 lines; an unclosed quote is a layout error). Only records
   whose 8-character root is a supplier's are kept (Estabelecimentos: the supplier's own CNPJ plus the head office `identificador_matriz_filial = '1'` of its root), so memory
   holds ~110 k keys. The ZIPs stay on disk until the load succeeded (ADR-029), so the disk holds up to the whole release (7.5 GB) and a retry
   after a failure downloads nothing twice.
3. Builds one `supplier_registry` row per supplier whose root is in `Empresas` (establishment-level status, CNAE, UF and municipality come from the supplier's own CNPJ; `opening_date` comes from the head office so a branch of an old company does not look new; `is_headquarters` comes from `identificador_matriz_filial`; ADR-030), its `supplier_partner` rows as published (document = the RFB mask,
   CPF runs in names masked, `partner_name_norm` stored, nothing matched), and the lookup labels.
4. One `replace_partition` (source `rfb_cnpj`, key = the snapshot) replaces the three tables in one transaction, reconciles the row count and the
   sum of `share_capital_brl`, and runs the **privacy gate** (`assert_no_cpf_runs`: any 11-digit run or formatted CPF in a stored name, or in a
   natural-person/foreign document, rolls everything back as an `error` partition; the previous rows stay). A real snapshot replaces every
   non-sentinel row, a `TEST-` snapshot only sentinel rows.

- **Lock:** advisory lock `rfb_cnpj` for the whole run.
- **Stats keys** (`dataset_partition.stats`): `empresas_rows`, `estabelecimentos_rows`, `socios_rows` (records read; a record with a line break inside a quoted field counts once), `suppliers_total`,
  `suppliers_without_registry`, `branch_suppliers`, `registry_without_establishment`, `partners_natural`, `partners_legal`, `partners_foreign`,
  `partner_documents_rejected`, `names_cpf_masked`, `unknown_lookup_codes`, `lookup_rows`, `partners_skipped` (profile), `folder_last_modified`
  (the share folder's `Last-Modified`: the source lineage of the snapshot), `deleted_rows`.
- **An empty result is an error:** zero registry rows while suppliers with a CNPJ exist (a moved share, a wrong snapshot) is logged as `error`.
- **CLI/make:** `make rfb [RFB_SNAPSHOT=2026-10] [RFB_ARGS="--dir PATH --snapshot 2026-10"]` (`--dir` reads ZIPs already downloaded and never deletes them).
- **Optional extra CNPJs (private local output, no DB writes):** `--extra-cnpj CNPJ` (repeatable) or `--extra-cnpjs-file PATH` (one CNPJ per line, `#` comments allowed), paired with `--extra-out PATH` (must point outside the repository). During the same streaming pass over the release, those companies' registry fields and partners are written atomically to `PATH` with mode `0600` using the same CPF masking and privacy gate (`assert_no_cpf_runs_in_extra`: fails before writing the file if a full CPF-like digit run or malformed partner document is found). `supplier`, `supplier_registry`, `supplier_partner` and `dataset_partition` stay identical to a default run.
- **Read-only candidate lookup:** `--find-name QUERY` (repeatable, with `--dir PATH` or against the WebDAV share) streams only `Empresas*`, `Estabelecimentos*` and `Municipios.zip` and prints matching candidates (`cnpj`, CPF-masked `legal_name`, `status`, `municipality`, `uf`) to stdout for human confirmation. It never connects to PostgreSQL, writes nothing, and never auto-selects a candidate.
- **Retry after a failure:** the ZIPs downloaded so far stay in `ingestion/.cache/rfb/<snapshot>/`; run the same command again and the complete ones (size = the listing's) are reused. A successful load deletes them.
- **Not measured yet:** the full-release runtime, row counts and table sizes on the maintainer's data (the plan estimated ≈ 105 k registry rows,
  250–350 k partners, 100–150 MB, 1 h). Measured on 2026-11-11 with a real ZIP and a 105 k-root stand-in universe: the reader parsed
  `Estabelecimentos1.zip` (342 MB, 4.75 M lines) in 7.8 s (≈ 610 k lines/s), so parsing the ≈ 60–70 M establishment lines costs a few
  minutes of CPU; **the run is download-bound**: that ZIP came down at ≈ 1.4 MB/s from the share on this connection, which would put
  7.5 GB at over an hour (the plan's 10–25 min download estimate assumed ~10 MB/s). Layout and label coverage were also checked on real lines of one
  partition (`data/data_quality.md` § B4). Record the first real run (time, rows, `pg_total_relation_size`) in `context/status.md`.

### Run order (v2 with amendments and graph)

The amendments loader needs the identity tables (SIOP author matching uses person names and the
mandates' parliamentary names), so `make identity` runs first. Fact loaders write only `author`,
`amendment`, `amendment_payment`, `amendment_convenio`, `quota_expense`, `supplier`, `person_identity`, `identity_review`,
and `dataset_partition` (plus the end-of-run read-model refresh); `make graph-v2` builds the v2 Neo4j
projection as a separate step.

```bash
make backup          # always first
make identity        # fills mandate.display_name; reuses ingestion/.cache/http
make amendments-v2   # downloads the CGU ZIP (~32 MB) to .cache/cgu/, loads AMENDMENT_YEARS of DATA_PROFILE
make graph-v2        # builds the v2 Neo4j projection for DATA_PROFILE (or GRAPH_ARGS=--report)
# or everything: make data-v2   (identity, ceap-v2, ceaps, amendments-v2, graph-v2)
```

Variables: `AMENDMENT_YEARS` (default `2020 … 2026`), `DATA_PROFILE` (passed as `--profile` only when set on the make
command line; otherwise the container's `DATA_PROFILE` — compose default `full`, overridable in `.env` — applies), `AMENDMENT_ARGS` (extra amendments loader flags), `GRAPH_ARGS` (extra `v2_graph_loader` flags, e.g. `GRAPH_ARGS=--report`). **Always run all years (2020–2026):** authors' house and
display name and each amendment's dominant type are recomputed from the scanned rows, so a
subset run (`--years 2026`) can mark a sticky SIOP link `person_unresolved` or change a two-type
amendment's type (fix planned in Phase 3). To re-run on the same snapshot (the CGU
republishes the file daily), keep the ZIP and pass it back:

```bash
make amendments-v2 AMENDMENT_ARGS=--keep-zip
make amendments-v2 DATA_PROFILE=pix AMENDMENT_ARGS="--zip /app/.cache/cgu/EmendasParlamentares.zip"
rm ingestion/.cache/cgu/EmendasParlamentares.zip   # a kept or --zip file is never deleted by the loader
```

A profile switch replaces every payment year cleanly (the partition predicate covers every type)
and prunes the amendments left without payments; the read-model refresh that ends the run then
prunes the suppliers and authors left without facts (see "v2 read model refresh" below), and
`make graph-v2` rebuilds the v2 graph projection for the selected profile.

## Data foundation v2 — Phase 3 read model refresh (P3-1)

`pipelines/v2_read_model.py` (ADR-022 §2, ADR-024) keeps the derived objects of migrations 012, 013 and 016 in step with
the facts. Every v2 loader (`camara_identity_loader`, `senado_identity_loader`, `ceap_v2_loader`,
`ceaps_loader`, `cgu_amendments_loader`) calls it at the end of its run **only when all partition
loads in that run succeeded** (so a failed load never prunes or refreshes against partial state)
and exits non-zero when it fails; `make read-model-v2` runs it alone. One REPEATABLE READ transaction:

1. prune suppliers no `quota_expense` / `amendment_payment` row references (left by partition
   replaces and profile switches; `unidentified` kept) and authors no `amendment` references
   (`'S/I'` kept; `person_identity(siop)` links and review rows survive, keyed by code); idempotent;
2. `REFRESH MATERIALIZED VIEW CONCURRENTLY supplier_totals`, `person_current_mandate`, `person_totals`,
   then the nine `indicator_*` views of migrations 016, 019 and 022 (they read `supplier_totals` and
   `person_current_mandate`; `indicator_inicio_recente` also reads `supplier_registry` and `indicator_dirigente_comum`
   `supplier_registry` and `supplier_partner`, loaded by `make rfb`, so they follow the registry of the last release and are
   empty until one is loaded; ADR-024, ADR-031; readers are never blocked);
3. reconcile: the full 7-tuple `(supplier_count, total_brl, amendment_brl, quota_brl, quota_house_split_brl, amendment_payment_count, quota_expense_count)` of the facts must equal `supplier_totals`, and `(persons, person-author amendment BRL and rows, mandate quota BRL and rows)` of the facts must equal `person_totals`, else roll back (ADR-019);
4. gates: no `supplier_totals.name` may still carry a 12+ digit run unless it is the supplier's own
   CNPJ (`data_quality.md` A21), and no indicator row may name an ineligible supplier (individual
   aggregate, `unidentified`, Banco do Brasil), else roll back.

- **Log:** `dataset_partition` source `v2_read_model`, key `supplier_totals`; `source_rows` /
  `persisted_rows` = suppliers in the facts / in the view, sums likewise; `profile` = the profile of
  the live `cgu_amendments` partitions (`mixed` when they differ).
- **Stats keys:** `pruned_suppliers`, `pruned_authors`, `glued_digit_names` (raw canonical names
  the display rule cleans), `graph_eligible_suppliers`, `person_current_mandates`,
  `indicator_rows_<code>` for the nine indicator codes, `indicator_refresh_ms`.
- **Lock:** session advisory lock `v2_read_model` (a second refresh fails fast). A fact load that
  commits a reference to a supplier the prune is deleting makes one side fail on the foreign key,
  never lose data; rerun it.
- **Runtime:** ≈ 2.5 s on a 2025-only load (46,324 suppliers); ≈ 5 s on the 2020–2026 rehearsal load (106,500 suppliers, 2,365 persons; P3-5), before the indicator views. The seven indicator views of migration 016 added ≈ 7 s on a synthetic load of that scale (650,000 payments, 700,000 quota rows; `indicator_refresh_ms`); `inicio_recente` (migration 019) is not yet measured at that scale; `dirigente_comum` (migration 022) refreshes in ≈ 2.7 s on a copy of the maintainer's data (656,172 amendment payments, 191,237 QSA rows; 2026-11-28); the others are not measured on the maintainer's real data.

## Data foundation v2 — Phase 3 graph projection (P3-2)

`pipelines/v2_graph_loader.py` (ADR-020, ADR-022 §3) projects the PostgreSQL v2 tables and
materialized views into the Neo4j v2 graph namespace (`:Person`, `:CollectiveAuthor`,
`:Beneficiary:Supplier`, and pair-aggregated `[:SENT_AMENDMENT]` / `[:PAID_VIA_QUOTA]`; schema in
`architecture/graph_schema.md`). Fact loaders never write Neo4j directly; `make graph-v2` runs the
projection standalone and `make data-v2` chains it last.

1. **Lock & REPEATABLE READ staging:** Acquire PostgreSQL session advisory lock `v2_graph` (fails fast with `LoadInProgressError` if another run is active) and read all v2 staging sets inside a single `REPEATABLE READ` PostgreSQL transaction. Before projecting, verify read-model freshness: if any active graph-eligible supplier has `payer_count IS NULL` in `supplier_totals`, log an `error` partition and exit with code `2` (`ReadModelStaleError`, instructing to run `make read-model-v2` first) before touching Neo4j.
2. **Exact preflight projection:** Compute the exact `:Person`, `:CollectiveAuthor`, and `:Beneficiary:Supplier` node sets (`supplier_graph_eligible(kind, cnpj)` = true and ≥ 1 projected edge, CC-2) and pair-aggregated `[:SENT_AMENDMENT]` (filtered by `profiles.yaml` `graph.amendment_pairs`) and `[:PAID_VIA_QUOTA]` (`mandate_id IS NOT NULL`) edge sets before touching Neo4j. With `graph.window` only rows of the window's years are aggregated (the window is resolved first, `graph_window_years`), the pair rule applies to the windowed totals and nodes follow from the windowed pairs.
3. **Budget gate (refusal before mutation):** If the active profile defines a `graph.budget` (`190,000` for `pix` and `free_tier`) and `total_nodes + total_rels > budget`, log an `error` row in `dataset_partition` (`source = 'v2_graph'`, `partition_key = 'projection'`) and exit with code `2` (`GraphBudgetExceededError`) without opening a Neo4j write transaction.
4. **Transactional v2 namespace rebuild:** Create v2 uniqueness constraints and indexes (`IF NOT EXISTS`), then in a single explicit Neo4j transaction delete only stale v2 nodes (`:Person`, `:CollectiveAuthor`, `:Supplier` not in the projected sets) and existing v2 edges, `MERGE` the projected nodes (`:Supplier` nodes also carry `:Beneficiary` without `cnpj_cpf`), and `CREATE` the projected `[:SENT_AMENDMENT]` and `[:PAID_VIA_QUOTA]` edges in `UNWIND` batches. Legacy `:Deputy` and `:Beneficiary {cnpj_cpf}` nodes and their edges are never deleted or mutated (P3-6 switches the API).
5. **In-transaction reconciliation:** Before committing the Neo4j transaction, verify inside the same transaction that `:Person`, `:CollectiveAuthor`, and `:Beneficiary:Supplier` counts, `[:SENT_AMENDMENT]` count / `sum(edge_count)` / signed centavos / per-type centavos, and `[:PAID_VIA_QUOTA]` count / `sum(expense_count)` / signed centavos / per-house centavos match the projection, and that `0` Banco do Brasil (`00000000000191`), `unidentified`, `individual_aggregate`, or `NULL`-`person_id` nodes exist. Any mismatch raises `ReconciliationError` and rolls back the Neo4j transaction so the prior graph remains live.
6. **Publish:** Log the attempt in `dataset_partition` (`source = 'v2_graph'`, `partition_key = 'projection'`, `profile = <profile>`); `source_rows` / `persisted_rows` record `combined_count` (`total_nodes + total_rels`) and `source_sum_brl` / `persisted_sum_brl` record the signed BRL total across projected amendment and quota edges. `stats.window_years` records the window; `backend/app/queries/meta.py` exposes the latest successful profile on `DataProfile.graph_profile` and the window on `DataProfile.graph_window_years`.

- **CLI flags:** `--profile <full|pix|free_tier>` (defaults to `$DATA_PROFILE` or `profiles.yaml` `default`), `--report` (computes and prints the projection table across `--profiles full pix free_tier` without touching Neo4j), `--profiles P [P ...]`, `--format <markdown|json>`.
- **Refusal exit codes:** `2` on preflight refusal (`GraphBudgetExceededError` when `combined_count > budget`, or `ReadModelStaleError` when `payer_count IS NULL`), leaving the prior graph live.
- **Make targets:** `make graph-v2` (optional `DATA_PROFILE=free_tier`, `GRAPH_ARGS=--report`); `make data-v2` chains `graph-v2` after `amendments-v2`.
- **Stats keys (`dataset_partition.stats` of `v2_graph`):** `profile`, `window_years` (list of calendar years, `null` = no window), `person_nodes`, `collective_author_nodes`, `supplier_nodes`, `total_nodes`, `sent_amendment_rels`, `paid_via_quota_rels`, `total_rels`, `combined_count`, `amendment_payment_count`, `quota_expense_count`, `amendment_brl`, `quota_brl`, `total_brl`, `budget`, `fits_budget`.
- **Runtime (2025 dataset):** ≈ 1.5 s for `--report` across all three profiles; ≈ 5.4 s (`free_tier`) to ≈ 8.5 s (`full`) for a full rebuild + reconciliation.

**Full-range projection (P3-5 rehearsal, 2026-11-08; `data/p3_5_rehearsal_2026-11.md`):** with every
year the loaders fetch (identity 52–57, quota 2022–2026, amendments 2020–2026) `full` = **464,822**,
`pix` = **246,848**, `free_tier` = **275,374** combined — neither budgeted profile fits 190,000
(the 154,547 `[:PAID_VIA_QUOTA]` pairs are in every profile), so `make graph-v2` refuses them (exit 2).
The `full` rebuild fails in one Neo4j transaction with ≤ 1.7 GiB of transaction memory
(`MemoryPoolOutOfMemoryError`) and builds with 2.6 GiB (3 GiB heap, ≈ 37 s); see the report for the
batched/staged rebuild option, a maintainer decision.

**With the quota 2020–2021 (journalism layer PR A1, measured 2026-11-11):** `full` = **511,121**,
`pix` = 292,770 (refused), `free_tier` = 85,886 (window 2026) — tables in `architecture/graph_schema.md`
"Full-range projection with the quota 2020–2021". The `full` rebuild needs an estimated ≈ 3,620 MiB of
transaction memory; `make graph-v2` raises Neo4j memory for its own run (5 GiB heap, 4,000 MiB pool)
and restores the serving sizes (3 GiB / 2,600 MiB) afterwards (`infrastructure/local_dev.md` "Neo4j memory");
run `make graph-v2 GRAPH_ARGS=--report` before the
rebuild after any new year.

**Measured 2025 projection report (`make graph-v2 GRAPH_ARGS=--report`, 2026-11-07):**

| Profile | `:Person` | `:CollectiveAuthor` | `:Beneficiary:Supplier` | Total Nodes | `[:SENT_AMENDMENT]` | `[:PAID_VIA_QUOTA]` | Total Rels | Combined (Nodes + Rels) | Budget | Fits Budget |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|:---:|
| `full` | 881 | 223 | 45,942 | **47,046** | 63,935 | 47,283 | **111,218** | **158,264** | unlimited | yes |
| `pix` | 652 | 1 | 27,990 | **28,643** | 8,361 | 47,283 | **55,644** | **84,287** | 190,000 | yes |
| `free_tier` | 701 | 59 | 31,537 | **32,297** | 16,704 | 47,283 | **63,987** | **96,284** | 190,000 | yes |

### Excluded vs `full` (what a visitor does not see in the graph)
- **`pix` vs `full`:** excludes **18,403 nodes** (`229` `:Person`; `222` `:CollectiveAuthor` — `bancada`: 27, `comissao`: 30, `relator`: 2, `unknown`: 1, `person_unresolved`: 162; `17,952` `:Beneficiary:Supplier` — `company`: 10,157, `public_entity`: 7,795, `airline_no_cnpj`: 0) and **55,574 relationships** (`55,574` `[:SENT_AMENDMENT]` pairs / `79,656` payment rows = **R$ 36,416,543,198.63**; `0` `[:PAID_VIA_QUOTA]` pairs / `0` expense rows = **R$ 0.00**), totaling **R$ 36,416,543,198.63** excluded from the graph:
  - `finalidade_definida`: `39,647` pairs / **R$ 17,205,570,532.60**
  - `transferencia_especial`: `0` pairs / **R$ 0.00**
  - `bancada`: `8,097` pairs / **R$ 9,696,055,920.33**
  - `comissao`: `7,307` pairs / **R$ 8,625,474,651.98**
  - `relator`: `632` pairs / **R$ 889,442,093.72**
- **`free_tier` vs `full`:** excludes **14,749 nodes** (`180` `:Person`; `164` `:CollectiveAuthor` — `bancada`: 0, `comissao`: 11, `relator`: 1, `unknown`: 0, `person_unresolved`: 152; `14,405` `:Beneficiary:Supplier` — `company`: 9,486, `public_entity`: 4,919, `airline_no_cnpj`: 0) and **47,231 relationships** (`47,231` `[:SENT_AMENDMENT]` pairs / `63,482` payment rows = **R$ 10,908,253,960.54**; `0` `[:PAID_VIA_QUOTA]` pairs / `0` expense rows = **R$ 0.00**), totaling **R$ 10,908,253,960.54** excluded from the graph:
  - `finalidade_definida`: `35,096` pairs / **R$ 7,319,603,249.35**
  - `transferencia_especial`: `0` pairs / **R$ 0.00**
  - `bancada`: `6,476` pairs / **R$ 1,278,770,877.98**
  - `comissao`: `5,171` pairs / **R$ 2,139,965,746.98**
  - `relator`: `463` pairs / **R$ 169,914,086.23**
