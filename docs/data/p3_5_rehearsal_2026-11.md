---
id: data-p3-5-rehearsal-2026-11
title: "P3-5 Switch-over Rehearsal — full-range load, graph budget, flag test, restore"
type: data
status: current
tags: [data-v2, p3, rehearsal, graph-budget, cc-6, parity, rollback, restore, read-source]
related: [adr-022-v2-switch-over-and-graph-projection, architecture/graph_schema, architecture/api_contracts, data/etl_pipeline, data/v2_read_source_parity_2025, infrastructure/local_dev]
created: 2026-11-08
updated: 2026-11-08
summary: "Measurements of the P3-5 rehearsal (ADR-022) on 2026-11-08: every year the loaders fetch loaded into fresh v2 and legacy tables, P1/P2 reconciliation and an independent SQL recount, per-profile graph projection against the 190,000 budget (neither pix nor free_tier fits on the full range), side-by-side legacy vs v2 with only expected differences, the DATA_READ_SOURCE flag test both directions, a backup/restore rehearsal, and the review follow-ups m2/m3/m5/n-6. A measurement on one date, not live state."
---

# P3-5 rehearsal — 2026-11-08

Evidence for the switch-over plan (ADR-022, PR row P3-5: *snapshot reload, rebuild, side-by-side,
flag test*; acceptance *P1/P2 reconciliation and graph budget captured; API/Playwright green before
and after the flag; rollback tested*). P3-6 (flip the default) needs this report's projection for
every profile and the CC-6 call; P3-7 (legacy retirement) needs a successful restore. Numbers are
measurements on this date and machine, not live state (that is `context/status.md`).

## Verdict

| Check | Result |
| --- | --- |
| P1/P2 reconciliation (17 partitions) | **exact**: source = persisted = independent SQL recount, rows and BRL |
| Graph projection, independent recount | **identical** to `v2_graph_loader --report` for all three profiles |
| Graph budget on the full range (190,000) | **`pix` 246,848 and `free_tier` 275,374 do not fit**; `full` 464,822 (local only) |
| Full-range `full` graph build | fails in one Neo4j transaction at ≤ 1.7 GiB transaction memory; **builds at 2.6 GiB** (heap 3 GiB, container peak 4.05 GiB, ≈ 37 s) |
| Side-by-side legacy vs v2 | only expected differences; legacy-comparable v2 = legacy in **every year 2020–2026** and for **899 of 899** people |
| Flag test legacy → v2 → legacy | **green**: backend 237/237 and gates 242 + 96 skipped (legacy) / **338/338** (v2) / 242 + 96 skipped (legacy again); two harness defects found and fixed |
| Backup / restore | **proven**: restored copies have identical fingerprints; on the restored 2025 copy the rebuilt graph equals the recorded projection version and backend 237/237 + gates 338/338 pass |
| m2 `/search` speed | fixed: `q=ma` 280 ms → 16 ms (`person_totals`, migration 013) |
| m3 `free_tier` leaderboard | fixed: year view now uses the graph's pairs (1,150 of 1,178 people diverged) |
| m5 id-space collision | 1 SIOP code = another person's Câmara id; **0** of them a legacy URL; asserted by parity check & test |
| n-6 visual baselines | regenerated (legacy UI, the current default): 10/12 failing before, 12/12 passing twice after; P3-6 must regenerate under v2 |

**Maintainer decisions this report feeds (not taken here):** the CC-6 deploy profile/window (neither
budgeted profile fits the full range; `free_tier` fits only for 2024–2026), and whether to replace the
single-transaction graph rebuild with a batched/staged one (a change to ADR-022's atomic rebuild).

## 1. Method

- Own compose project `cotagraph-p35` (remapped ports), migrations 001–013, one Neo4j at a time
  (heap 2 GiB, page cache 512 MiB, transaction pool 1.7 GiB after the 1 GiB cap failed, § 3).
- **Full-range database** (`cotagraph`): every year/legislature the loaders already fetch —
  `camara_identity_loader` + `senado_identity_loader` (legislatures 52–57), `ceap_v2_loader` and
  `ceaps_loader` 2022–2026, `cgu_amendments_loader` 2020–2026 (`full`), and the legacy
  `amendments_loader --cgu-zip --years 2020…2026`, `ceap_zip_loader 2022…2026`,
  `merge_deputy_identities`, `ceap_graph_loader`. Both models read **one** CGU snapshot
  (`EmendasParlamentares.zip` of 2026-11-07, `--zip`). All SQL-side measurements use this database.
- **2025 database** (`cotagraph_2025`, same server): the same loaders for 2025 only, used for every
  step that needs a v2 graph (flag test, gates, restore graph rebuild, visual baselines), because the
  full-range graph cannot be built (§ 3). Its `full` projection is 158,241 (1,024 `:Person`, 64
  `:CollectiveAuthor`, 45,942 suppliers; 63,928 + 47,283 rels; R$ 43,578,485,192.67), built and
  reconciled in ≈ 12 s.
- Load time (full range): identity ≈ 6 min (≈ 2.5k Câmara/Senado API calls), quota ≈ 2.5 min,
  amendments ≈ 2 min, legacy ≈ 4 min.

## 2. P1/P2 reconciliation

Latest successful `dataset_partition` row per partition against an independent SQL recount of the
facts (`count(*)`, `sum(net_brl)` / `sum(value_brl)` per year): **equal for all 17 partitions**.

| Source | Year | Rows (source = persisted = recount) | BRL (source = persisted = recount) |
| --- | ---: | ---: | ---: |
| `ceap` (Câmara) | 2022 | 209,552 | R$ 219,492,247.79 |
| | 2023 | 232,754 | R$ 245,526,552.41 |
| | 2024 | 232,918 | R$ 250,384,311.66 |
| | 2025 | 209,081 | R$ 240,347,478.45 |
| | 2026 | 122,503 | R$ 148,724,864.58 |
| `ceaps` (Senado) | 2022 | 16,804 | R$ 27,323,307.63 |
| | 2023 | 18,822 | R$ 29,024,400.29 |
| | 2024 | 21,449 | R$ 32,222,131.01 |
| | 2025 | 23,866 | R$ 37,279,316.30 |
| | 2026 | 16,274 | R$ 26,582,428.19 |
| `cgu_amendments` | 2020 | 179,289 | R$ 23,691,379,147.11 |
| | 2021 | 81,069 | R$ 25,179,027,427.55 |
| | 2022 | 58,111 | R$ 27,927,143,779.82 |
| | 2023 | 75,620 | R$ 32,854,585,832.70 |
| | 2024 | 71,058 | R$ 39,259,376,053.51 |
| | 2025 | 103,869 | R$ 43,507,859,134.06 |
| | 2026 | 85,585 | R$ 35,419,573,323.31 |

Identity: 2,365 persons (2,079 Câmara identities, 391 Senado identities, 286 new senators; 105
senators linked to a deputy by civil name + birth date), 4,263 mandates (3,817 Câmara, 446 Senado),
1,451 SIOP author codes (1,181 deputy, 187 senator, 49 comissão, 27 bancada, 2 relator, 4
`person_unresolved`, 1 unknown), 4 open `identity_review` rows. Read model: `supplier_totals` 106,500
suppliers = facts (R$ 229,095,851,736.37), 105,650 graph-eligible; `person_totals` reconciled; refresh
≈ 5 s.

## 3. Graph projection per profile (CC-6) and the 190,000 budget

`v2_graph_loader --report` and an independent SQL recount written from the documented rules
(`graph_schema.md`, `profiles.yaml`; not from the loader code) agree on every count:

| Profile | `:Person` | `:CollectiveAuthor` | Suppliers | Nodes | `[:SENT_AMENDMENT]` | `[:PAID_VIA_QUOTA]` | Rels | **Combined** | ≤ 190,000 | Projected BRL |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | ---: |
| `full` | 1,446 | 83 | 105,578 | 107,107 | 203,168 | 154,547 | 357,715 | **464,822** | — | R$ 152,477,147,949.40 |
| `pix` | 1,029 | 1 | 61,873 | 62,903 | 29,398 | 154,547 | 183,945 | **246,848** | **no** | R$ 33,337,815,843.11 |
| `free_tier` | 1,306 | 75 | 68,623 | 70,004 | 50,823 | 154,547 | 205,370 | **275,374** | **no** | R$ 124,752,896,881.17 |

- `make graph-v2 DATA_PROFILE=free_tier` refused before touching Neo4j: exit 2,
  `GraphBudgetExceededError … 275374 (budget 190000)`, an `error` row in `dataset_partition`, prior
  graph kept (the refusal path works).
- The quota pairs (154,547, every profile keeps all of them) alone are 81 % of the budget; amendment
  pairs are 29k (`pix`) / 51k (`free_tier`).
- **What-if windows** (the same recount restricted to payment/quota years; the loaders have no such
  window today, so this is a planning number, not a supported mode):

| Window (amendments and quota) | `full` | `pix` | `free_tier` |
| --- | ---: | ---: | ---: |
| 2025 only | 158,241 | 84,287 | 96,283 |
| 2024–2026 | 298,120 | 166,205 | **188,355** (fits, 1,645 to spare) |
| 2023–2026 (legislature 57) | 358,186 | 207,418 | 231,261 |
| 2022–2026 (all quota years) | 412,584 | 244,541 | 270,024 |

The 2025 window equals the 2025 database's measured projection exactly (158,241 / 84,287 / 96,283).

### Transaction memory of the atomic rebuild

Step 4 of the rebuild (ADR-022) deletes the old v2 namespace and writes the new one in **one** Neo4j
transaction, so its memory grows with old + new graph size:

| Build | `dbms.memory.transaction.total.max` | Result |
| --- | ---: | --- |
| full range `full`, 464,822 (over an empty v2 namespace) | 716.8 MiB (70 % of a 1 GiB heap) | `MemoryPoolOutOfMemoryError` |
| same | 950 MiB (1 GiB heap) | `MemoryPoolOutOfMemoryError` |
| same | 1.7 GiB (2 GiB heap; container peak 2.64 GiB) | `MemoryPoolOutOfMemoryError` |
| same (final attempt, § 8) | 2.6 GiB (3 GiB heap; container peak 4.05 GiB) | **ok**, ≈ 37 s |
| 2025 `full`, 158,241 replacing 158,241 | 400 MiB / 716 MiB / 900 MiB | `MemoryPoolOutOfMemoryError` |
| same | 1.1 GiB | ok |
| 2025 `free_tier`, 96,283, replacing the 158,241 `full` graph | 716 MiB | `MemoryPoolOutOfMemoryError` |
| 2025 `free_tier`, 96,283, first build (empty) and then refresh (96k → 96k) | 716 MiB | ok, ok |

**The full-range `full` graph cannot be built atomically under ~2 GiB of transaction memory.** Every
failure rolled back and left the prior graph live (logged as `error` rows). A deploy-sized
`free_tier` graph (~96k) builds and refreshes under a 1 GiB heap's default pool; a ~190k one (the
2024–2026 window) would need roughly 1–1.3 GiB by the 2025 proportion, not measured.

**Option for later (maintainer decision, not done here):** a batched or staged rebuild — write the new
projection under a staging label/version in batches of committed transactions, reconcile it, then
switch readers (version property or label swap) and delete the old one in batches. It bounds memory
by the batch size, but readers could see a partial graph during a direct batched replace, so ADR-022
§ 3's "one transaction, prior graph kept on failure" would need a superseding ADR (staged version +
atomic pointer switch keeps the guarantee at the cost of 2× graph size during the swap, which the
AuraDB 200k cap does not allow near the budget).

A final attempt at heap 3 GiB / pool 2.6 GiB **succeeded** (§ 8): the full-range `full` graph needs between 1.7 and 2.6 GiB of transaction memory.

## 4. Side-by-side legacy vs v2 (full range)

`backend/scripts/read_source_parity.py` (real routers through ASGI, source forced per request) on the
full-range database. Only expected differences:

| Area | legacy | v2 | Why (expected) |
| --- | ---: | ---: | --- |
| Amendments (all endpoints) | 43,290 rows / R$ 25,635,725,218.27 | 654,601 rows / R$ 227,838,944,698.06 | legacy = Especiais of Câmara-resolved deputies, positive, valid CNPJ; v2 = all 5 types, senators, collective/unresolved authors, signed. **Legacy-comparable v2 subset = legacy exactly, in every payment year 2020–2026** (table below) |
| Per person | 915 legacy ids → 899 people | 899 people | all 915 legacy ids resolve under v2 (0 404s); 16 people had two legacy ids; legacy amendments = v2 Especiais subset for **899 of 899**; 7 legacy deputies now show as senators (current mandate, cross-house) |
| Cota parlamentar | CEAP R$ 1,128,081,442.15 | R$ 1,256,907,038.31 | v2 adds CEAPS (Senado, R$ 152.4 M), nets refunds (−R$ 38.7 M, 33,936 rows), keeps every line of multi-line documents (legacy keeps one row per deputy + document id; recovered rows: 968,697 v2 positive rows vs 894,522 legacy), leadership rows without mandate (3,884 rows / R$ 4.8 M, no person) |
| Years / types | amendments 2020–2026, Especiais only | 2020–2026, five types | — |
| Banco do Brasil `00000000000191` | 214 rows / R$ 11,947,362.71 (Especiais) | 33,076 rows / R$ 74,744,420,059.85 | payment intermediary; in v2 facts and totals, `graph_eligible = false`, `in_graph = false` (CC-2) |
| Companies (50 largest legacy) | — | all present | v2 totals/payers grow (Senado, other types, collective authors); `/payers.total = payer_count` for all 50 |
| Search | `deputy` items | `person` / `author` items | bench and committee authors become searchable |

| Payment year | legacy rows | legacy BRL | v2 legacy-comparable rows | v2 legacy-comparable BRL | v2 all rows | v2 all BRL |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2020 | 1,346 | R$ 525,405,499.00 | 1,346 | R$ 525,405,499.00 | 179,289 | R$ 23,691,379,147.11 |
| 2021 | 4,062 | R$ 1,783,917,842.70 | 4,062 | R$ 1,783,917,842.70 | 81,069 | R$ 25,179,027,427.55 |
| 2022 | 3,259 | R$ 1,431,309,154.50 | 3,259 | R$ 1,431,309,154.50 | 58,111 | R$ 27,927,143,779.82 |
| 2023 | 12,874 | R$ 7,045,201,344.50 | 12,874 | R$ 7,045,201,344.50 | 75,620 | R$ 32,854,585,832.70 |
| 2024 | 9,268 | R$ 6,002,379,230.00 | 9,268 | R$ 6,002,379,230.00 | 71,058 | R$ 39,259,376,053.51 |
| 2025 | 7,400 | R$ 5,329,158,577.38 | 7,400 | R$ 5,329,158,577.38 | 103,869 | R$ 43,507,859,134.06 |
| 2026 | 5,081 | R$ 3,518,353,570.19 | 5,081 | R$ 3,518,353,570.19 | 85,585 | R$ 35,419,573,323.31 |

| Quota year | legacy CEAP rows / BRL | v2 Câmara positive (mandate) rows / BRL | v2 Câmara refunds | v2 Senado | v2 líquido total |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 2022 | 181,391 / R$ 218,261,440.36 | 205,408 / R$ 221,600,317.42 | R$ −3,020,572.11 | R$ 27,323,307.63 | R$ 246,815,555.42 |
| 2023 | 204,915 / R$ 252,869,093.20 | 221,668 / R$ 255,290,365.64 | R$ −10,719,000.19 | R$ 29,024,400.29 | R$ 274,550,952.70 |
| 2024 | 202,181 / R$ 260,785,504.64 | 220,216 / R$ 263,071,831.36 | R$ −13,705,619.89 | R$ 32,222,131.01 | R$ 282,606,442.67 |
| 2025 | 186,951 / R$ 247,376,840.19 | 200,061 / R$ 249,120,385.36 | R$ −9,911,427.39 | R$ 37,279,316.30 | R$ 277,626,794.75 |
| 2026 | 119,084 / R$ 148,788,563.76 | 121,344 / R$ 149,315,708.45 | R$ −1,388,381.72 | R$ 26,582,428.19 | R$ 175,307,292.77 |

The v2 graph leaderboard (§ 5 of the script) is empty on the full-range database (no v2 graph could
be built there); on the 2025 database it matches `data/v2_read_source_parity_2025.md`.

## 5. Flag test — `DATA_READ_SOURCE` legacy → v2 → legacy

On the 2025 database with its `full` v2 graph, one running stack. Each phase recreates only the
backend with the new value (`docker compose up -d --no-deps backend`; the setting is process-wide,
read at start), waits for `/health` to report it, then runs the backend suite (API sentinel tests),
a live HTTP smoke on the published port, and the whole gate suite (`unit`, `missions`, the six
`gates-*` projects, `--workers=1`) through **one vite dev server that is never restarted**.

| Phase | `/health.read_source` | backend pytest | Gates (338) | Smoke |
| --- | --- | --- | --- | --- |
| 1 legacy | `legacy` | 237 passed | 242 passed, 96 skipped (v2-only flows), 0 failed | `/meta/data-profile` 404, `/people/1` 404, legacy routes 200 |
| 2 v2 | `v2` | 237 passed | **338 passed**, 0 failed | `/meta/data-profile` 200, every route 200 |
| 3 legacy | `legacy` | 237 passed | 242 passed, 96 skipped, 0 failed | identical to phase 1 |

No restart-order or cache issue on the server: the backend holds no cache, the vite proxy needs no
restart, and phase 3 equals phase 1. The first run of this test found and fixed two harness defects
(both in this PR):

- the backend `client` fixture inherited the process read source, so under a v2 process **45**
  legacy contract tests called v2 (P3-6's default flip would have hit this); it now pins `legacy`
  like `v2_client` pins `v2`;
- the gates' `findAuthor` helper scanned author ids 1–400 one request at a time; with the full
  identity range the first unresolved author is id 147 of 1,066 and the scan hit the 30 s test
  timeout (12 failures: 2 unresolved-author flows × 6 projects; ≈ 300 ms per request through
  Playwright's `localhost` on this machine vs 2 ms on `127.0.0.1`). It now scans in concurrent batches
  to the last id.

**An open browser tab across a flip** (the app caches the `/meta/data-profile` answer for 5 minutes,
`useDataSource`):

| Direction | What the open tab does | After a reload |
| --- | --- | --- |
| legacy → v2 (the P3-6 switch) | keeps the legacy UI; a click on `/deputies/204379` shows the person (legacy-named routes answer under both sources) | `/deputies/204379` redirects to `/people/1568` (CC-1) |
| v2 → legacy (a rollback) | keeps the v2 UI; a click on `/people/894` shows "Parlamentar não encontrado" (`/api/v1/people/894` 404) | still "Parlamentar não encontrado": `/people/…`, `/authors/…`, `/suppliers/…` are v2-only URLs |

So rolling back after P3-6 is safe for data but breaks every v2-only link shared while v2 was live
(they 404 until the flag is v2 again); the legacy-named URLs keep working both ways.

## 6. Backup and restore rehearsal

Scripted as make targets for P3-6/P3-7 (`backup`, `restore`, `db-fingerprint`, `restore-serve`;
runbook in `infrastructure/local_dev.md` § "Backup and restore"). The graph is not dumped: the
recorded graph projection version (latest successful `v2_graph` row, in the dump and in its
`.fingerprint.tsv`) is rebuilt from the restored database and compared.

| Step | Full-range database | 2025 database |
| --- | --- | --- |
| `make backup` (custom `pg_dump` + fingerprint) | 139 MB, ≈ 9 s | 27 MB, ≈ 2 s |
| `make restore` into a new database | `cotagraph_restore_full`, ≈ 22 s | `cotagraph_2025_restore`, ≈ 5 s |
| fingerprint (schema 013, row counts of every table/view, fact money, partitions, graph version) | **identical** | **identical** |
| recorded graph projection version | none (no full-range graph could be built at backup time) | id 24: `full`, 158,241, R$ 43,578,485,192.67 |
| `make restore-serve` (graph rebuilt from the restored copy, backend on it) | — | version 67: `full`, **158,241, R$ 43,578,485,192.67 = recorded** |
| app on the restored copy (`DATA_READ_SOURCE=v2`) | — | backend **237 passed**; smoke all 200; gates **338 passed** |
| `make up` | — | backend back on `POSTGRES_DB`; postgres/neo4j not recreated |

Found while scripting: `make migrate` cannot target a restored database by `POSTGRES_DB` alone,
because Alembic reads `DATABASE_URL_SYNC` (from `.env`) first; the runbook says so (a dump of the
current head needs no migration).

## 7. Review follow-ups

### m2 — v2 people search speed

`GET /search?q=…&limit=10` under v2 on the full-range database, median of 5 (ASGI, real databases):

| q | before (laterals) | after (`person_totals`) |
| --- | ---: | ---: |
| `ma` | 280 ms | **16 ms** |
| `a` | 539 ms | 112 ms (authors part; the typeahead starts at 2 characters) |
| `de` | 97 ms | 30 ms |
| `silva` | 16 ms | 12 ms |

Cause: the people sub-query computed amendment and quota totals (two laterals over 654k payments and
1.1M quota rows) for **every** name match before the `LIMIT` (445 matches for `%ma%`, 326 ms). Fix:
materialised view `person_totals` (migration 013, one row per person, refreshed and reconciled by
`v2_read_model` with the other views), now the single home of the person-total rule for the list,
person profile and search (`PERSON_TOTALS_JOIN`).

### m3 — `free_tier` leaderboard with and without a year

Measured on the full-range facts with the `free_tier` pair rule: before the fix, for **1,150 of 1,178**
people the sum of their year views differed from their all-years graph total (R$ 18.75 bn more in the
year views), and the 2025 top 10 changed order (e.g. rank 1 and 2 swapped). Fix: the year view now
reads the pairs the graph holds for that year (`[:SENT_AMENDMENT]` edges whose `years` contain it) and
sums that year's PostgreSQL payments of exactly those pairs, so the profile's rule applies to both
views without copying `profiles.yaml` into the backend, and a node's years add up to its graph total
(`test_top_spenders_one_year_counts_only_pairs_the_graph_holds`).

### m5 — SIOP-space legacy ids vs real Câmara ids

With identities of legislatures 52–57, **1** SIOP author code equals the Câmara id of a different
person: code `3155` (CARLOS MELLES, legislatures 52–55) = Câmara id `3155` (Bispo Gê Tenuta,
legislature 53). **0** such codes are a legacy `deputies` id (915 ids after the identity merge, 137 of
them SIOP-space), so no legacy `/deputies/{id}` URL opens the wrong person; `/deputies/3155` was never a
legacy URL and opens the real Câmara deputy 3155. `read_source_parity.py` § 3 now prints and asserts
this count (failing with non-zero exit if `legacy_id > 0` via `count_camara_id_collisions`), and automated
backend test `test_camara_id_collisions_rule` verifies the 0-collision invariant on clean data and on a
deliberate collision.

### n-6 — visual baselines

`make visual-compare` against the committed baselines on the rehearsal data (2025 database, legacy
read source, the current default): **10 of 12 failed** (dashboard, deputies, deputy, company, search
open; only the graph screen matched), confirming n-6. `make visual-baselines` regenerated them (vite
bound to the Docker bridge address only), then `make visual-compare` passed **12/12 twice**. The
images are the legacy UI; under `DATA_READ_SOURCE=v2` the same compare fails 12/12 (P3-4 changed copy
and layout), so P3-6 must regenerate the baselines after flipping the default.

## 8. Final full-range graph attempt (heap 3 GiB, pool 2.6 GiB)

One measurement attempt allowed after everything else, at heap 3 GiB and
`dbms.memory.transaction.total.max` = 2.6 GiB, started with 8.3 GB of host memory available (≥ 5 GB;
"available" = free + reclaimable cache; 1.8 GB was strictly free), over an empty v2 namespace:

- **ok**: 464,822 / 464,822 entities, R$ 152,477,147,949.40 = projection (in-transaction
  reconciliation passed), ≈ 37 s end to end;
- Neo4j container peak **4.05 GiB**; host available memory never below 4.6 GB.

So the full-range `full` graph needs between 1.7 GiB (failed) and 2.6 GiB (passed) of transaction
memory in one transaction — about 4 GiB of container memory. Neo4j was set back to a 1 GiB heap
afterwards.

## 9. Addendum 2026-11-08 — windowed `free_tier` graph (CC-6 = option B)

After this rehearsal the maintainer chose option B (ADR-022 amendment 2026-11-08): `free_tier` with a
rolling latest-year **graph** window (`graph.window.latest_years: 1`); atomic rebuild unchanged.
Measured on a fresh isolated stack (`cotagraph-gw`, Neo4j 1 GiB heap / 512 MiB page cache) with
identity 56–57 and 2025 **and** 2026 loaded through the v2 loaders (`supplier_totals` 62,023
suppliers, 61,604 graph-eligible; every row computed with the loader's `project_v2_graph` in one
REPEATABLE READ snapshot):

| Projection (2025 + 2026 loaded) | Window | `:Person` | `:CollectiveAuthor` | `:Beneficiary:Supplier` | Nodes | `[:SENT_AMENDMENT]` | `[:PAID_VIA_QUOTA]` | Rels | **Combined** | ≤ 190,000 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `free_tier` (committed profile) | 2026 | 714 | 51 | 29,363 | 30,128 | 13,035 | 42,182 | 55,217 | **85,345** | yes |
| `free_tier`, explicit window `[2025]` (reproduces the P3-2 2025 report) | 2025 | 701 | 59 | 31,537 | 32,297 | 16,704 | 47,283 | 63,987 | **96,284** | yes |
| `free_tier`, `latest_years: 2` (= no window with two years loaded) | 2025–2026 | 766 | 67 | 43,096 | 43,929 | 26,076 | 72,941 | 99,017 | **142,946** | yes |
| `pix`, no window | all | 692 | 1 | 38,014 | 38,707 | 11,453 | 72,941 | 84,394 | 123,101 | yes |
| `full`, no window | all | 923 | 255 | 61,574 | 62,752 | 98,229 | 72,941 | 171,170 | 233,922 | n/a (no budget) |

- The committed `free_tier` window resolves to **2026** (the latest year present with six complete months of data; data through November,
  R$ 25,316,742,922.01 amendments + R$ 166,294,584.60 net quota in the graph) = **85,345** combined.
  The explicit 2025 window gives exactly the **96,284** the P3-2 report measured, so the window
  restricts the same pairs the unwindowed projection holds for that year.
- Real rebuild, `python -m pipelines.v2_graph_loader --profile free_tier` (`window_years [2026]`):
  the first build and a second refresh replacing the graph both pass in-transaction reconciliation
  (85,345 / 85,345, R$ 25,483,037,506.61) on the 1 GiB heap with its default transaction pool,
  ≈ 5–6 s each.
- `GET /meta/data-profile` then reports `graph_profile: "free_tier"`, `graph_window_years: [2026]`,
  `amendment_years: [2025, 2026]` (every other page keeps both years).
- On the full 2020–2026 range the rehearsal numbers above stand (275,374 unwindowed); the window
  turns that into a single-year projection that scales with one year of data, not with the range.
- Anchor rule (maintainer, same day): the newest year anchors the window only once it has 6 complete months
  of data, i.e. its data reaches month 7 (July) or later, otherwise the previous year does (Nov 2026 -> 2026;
  Jan-Jun 2027 -> 2026; from Jul 2027 -> 2027; the exact rule is that the newest year counts once its data
  month >= 7; a year with no month information has data month 0), so the graph does not collapse onto a
  nearly empty new year; 2026 (data through November) is the anchor in the numbers above. The UI caption names the
  year shown.

## Reproduce

Scripts: `backend/scripts/read_source_parity.py` (side-by-side), `backend/scripts/db_fingerprint.sql`
(`make db-fingerprint`, backup/restore check); make targets `backup`, `restore`, `restore-serve`
(`infrastructure/local_dev.md` § "Backup and restore"). The rehearsal's own drivers (load, recount,
flag-test and timing scripts) and raw logs are kept outside the repository with the task evidence.
