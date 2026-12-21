---
id: arch-graph-schema
title: "Graph Schema — Neo4j Nodes and Edges"
type: architecture
status: decided
tags: [neo4j, graph, schema, cypher, nodes, edges, auradb-budget]
related: [architecture/adr/ADR-001-neo4j, architecture/adr/ADR-013-graph-model-and-company-aggregates, architecture/adr/ADR-015-unified-beneficiary-payer-count, architecture/adr/ADR-020-graph-interlock-model, architecture/adr/ADR-022-v2-switch-over, architecture/database_schema, diagrams/all_diagrams]
created: 2026-04-07
updated: 2026-11-12
summary: "Neo4j graph model: the Data foundation v2 projection built in P3-2 (:Person, :CollectiveAuthor, :Beneficiary:Supplier, pair-aggregated :SENT_AMENDMENT and :PAID_VIA_QUOTA, CC-2 eligibility, 190k budget gate, 6-step transactional rebuild, CC-6 year window) -- the only graph since P3-7, which removed the legacy :Deputy / :Beneficiary {cnpj_cpf} graph (retire_legacy_graph.py)."
---

# Graph Schema — Neo4j

The graph is a **derived, partial** projection of PostgreSQL, rebuilt (never patched) from the v2
tables by `ingestion/pipelines/v2_graph_loader.py` and sized to fit AuraDB Free's 200,000
nodes+relationships cap for the limited profiles (ADR-001, ADR-008, ADR-022 §3–4).

**Ground truth:** Cypher in `ingestion/pipelines/v2_graph_loader.py` (writer) and
`backend/app/queries/graph.py` / `queries/suppliers.py` (readers).

---

## Retired legacy graph (removed in P3-7)

Until P3-7 Neo4j also held the pre-v2 deputy-centric graph, frozen since the P3-6 switch (CC-4):
`(:Deputy {camara_id})-[:SENT_AMENDMENT]->(:Beneficiary {cnpj_cpf})` (one edge per legacy amendment
row) and `(:Deputy)-[:PAID_VIA_CEAP]->(:Beneficiary)` (one per shared CEAP supplier pair), with the
constraints `deputy_camara_id` and `beneficiary_cnpj`; older stacks could still hold the `:Party` /
`:State` / `:Municipality` scaffolding that ADR-013 removed. It was a projection of the legacy
PostgreSQL tables, which migration 014 drops.

`pipelines/retire_legacy_graph.py` (`make retire-legacy-graph`, run by `make retire-legacy` after the
guarded table drop) deletes every `:Deputy`, scaffolding and non-`:Supplier` `:Beneficiary` node with
their relationships, in batches of 1,000, then drops the constraints and indexes on those labels (or on
`:Beneficiary(cnpj_cpf)`), never a `v2_*` one. It verifies that the v2 node and relationship counts did
not move. Dry run by default; refuses while the legacy tables still exist and on a live-looking
database (runbook: `infrastructure/local_dev.md`). Measured on the 2025 rehearsal copy (P3-7): 580
`:Deputy` + 10,299 legacy `:Beneficiary` nodes, 7,400 `[:SENT_AMENDMENT]` + 27,538 `[:PAID_VIA_CEAP]`
relationships and both constraints removed in about 1 s on a 1 GiB heap; the `free_tier` v2 projection
(32,296 nodes + 63,987 relationships) unchanged.

The API rejects `party_`/`state_`/`municipality_` entity ids with 400 (`app/queries/entity_ids.py`).

---

## Data foundation v2 graph projection (P3-2 — ADR-020, ADR-022)

Built in P3-2 (`ingestion/pipelines/v2_graph_loader.py`, `make graph-v2`). Reads exclusively from the PostgreSQL v2 tables and materialized views (`person`, `person_identity`, `mandate`, `author`, `amendment`, `amendment_payment`, `quota_expense`, `supplier`, `supplier_totals`, `person_current_mandate`); fact loaders never write Neo4j directly.

From P3-2 to P3-7 the v2 namespace (`:Person`, `:CollectiveAuthor`, `:Beneficiary:Supplier` without `cnpj_cpf`) coexisted with the legacy graph; since P3-7 it is the only graph. The API reads it (`backend/app/queries/graph.py`: `GET /graph/expand` and `GET /graph/top-spenders`; ids `person_{id}`, `author_{id}`, `beneficiary_{cnpj}`, `supplier_{id}` — `architecture/api_contracts.md`).

```text
(:Person | :CollectiveAuthor)-[:SENT_AMENDMENT]->(:Beneficiary:Supplier)   one pair-aggregate edge per (author-node, supplier)
(:Person)-[:PAID_VIA_QUOTA]->(:Beneficiary:Supplier)                       one pair-aggregate edge per (person, supplier)
```

Mandates, chambers (`Câmara`, `Senado`), parties, states, and leadership (`holder_label`) quotas remain relational in PostgreSQL (ADR-020).

The Receita Federal registry and partners (`supplier_registry`, `supplier_partner`, migration 018, ADR-028) and the CGU convênios (`amendment_convenio`) also stay relational: they add no node, no edge and nothing to the 190,000 budget, and `v2_graph_loader` reads none of them. Registry properties such as the opening date could be projected onto `:Beneficiary:Supplier` later at no budget cost (a future decision).

### v2 Node labels

#### `:Person`

Covers every parliamentary person (`person.id`) with at least one projected amendment or quota edge.

| Property | Type | Notes |
| --- | --- | --- |
| `person_id` | integer | **Unique key** (constraint `v2_person_id`) |
| `name` | string | Parliamentary display name (`person_current_mandate.display_name`, else latest mandate `display_name`, else `person.display_name`) |
| `roles` | string[] | Sorted subset of `['deputy', 'senator']` from mandates and resolved SIOP author rows |
| `camara_id` | integer \| null | Latest Câmara `deputado` id (indexed by `v2_person_camara_id` for `/deputies/{camara_id}` compatibility, CC-1) |
| `camara_ids` | integer[] | All Câmara member ids linked to this person |
| `party` | string \| null | Current/latest mandate party |
| `uf` | string \| null | Current/latest mandate UF |
| `house` | string \| null | Current/latest mandate house (`'camara'` or `'senado'`) |
| `houses` | string[] | Sorted houses across all mandates |

#### `:CollectiveAuthor`

Covers every non-person or unresolved SIOP amendment author (`author.id` where `person_id IS NULL`) with at least one projected `[:SENT_AMENDMENT]` edge. Unresolved SIOP authors (`kind = 'person_unresolved'`) are always `:CollectiveAuthor`, never `:Person` (ADR-021, CC-5).

| Property | Type | Notes |
| --- | --- | --- |
| `author_id` | integer | **Unique key** (constraint `v2_collective_author_id`) |
| `kind` | string | `'bancada'`, `'comissao'`, `'relator'`, `'unknown'`, or `'person_unresolved'` |
| `name` | string | Author display name |
| `display_name` | string | Same as `name` |
| `uf` | string \| null | State acronym for state bancadas |
| `siop_code` | string | SIOP author code |

#### `:Beneficiary:Supplier`

Every graph-eligible supplier (`supplier_graph_eligible(kind, cnpj)` = true, CC-2) that participates in at least one projected edge carries **both** `:Beneficiary` (compatibility label) and `:Supplier`. v2 supplier nodes set `cnpj` and `natural_key` and never set `cnpj_cpf` (the key of the retired legacy `beneficiary_cnpj` constraint, so the two graphs could coexist until P3-7).

| Property | Type | Notes |
| --- | --- | --- |
| `supplier_id` | integer | **Unique key** (constraint `v2_supplier_id`) |
| `natural_key` | string | **Unique key** (constraint `v2_supplier_natural_key`) |
| `cnpj` | string \| null | **Unique key** when non-null (constraint `v2_supplier_cnpj`); 14 digits for `company`/`public_entity`, `null` for `airline_no_cnpj` |
| `name` | string | Cleaned display name from `supplier_totals.name` / `supplier_display_name(canonical_name)` |
| `canonical_name` | string | Raw canonical name from `supplier` |
| `kind` | string | `'company'`, `'public_entity'`, or `'airline_no_cnpj'` (indexed by `v2_supplier_kind`) |
| `payer_count` | integer | Unified distinct payer count from `supplier_totals.payer_count` |
| `uf` | string \| null | Beneficiary state acronym when known |
| `municipality` | string \| null | Beneficiary municipality when known |

**CC-2 graph eligibility (`supplier_graph_eligible(kind, cnpj)`):**
- **Included:** `kind IN ('company', 'public_entity', 'airline_no_cnpj')` and `cnpj IS DISTINCT FROM '00000000000191'`, provided the supplier has at least one projected edge under the active profile.
- **Always excluded:** Banco do Brasil (`cnpj = '00000000000191'`, federal payment intermediary), `unidentified` (`SEM IDENTIFICACAO`), and `individual_aggregate` (`PESSOA FISICA (AGREGADO POR UF)`).

### v2 Relationship types

#### `[:SENT_AMENDMENT]` (v2 pair aggregate)

`(:Person | :CollectiveAuthor)-[:SENT_AMENDMENT]->(:Beneficiary:Supplier)` — **one signed pair-aggregate edge per `(author-node, supplier)` pair** selected by the active profile's `graph.amendment_pairs` rule (`ingestion/profiles.yaml`). Resolved authors (`author.person_id IS NOT NULL`) aggregate onto their `:Person` node; collective and unresolved authors aggregate onto `:CollectiveAuthor`.

| Property | Type | Notes |
| --- | --- | --- |
| `value_brl` | float | Signed net sum of `amendment_payment.paid_amount_brl` for the pair |
| `edge_count` | integer | Number of underlying `amendment_payment` rows |
| `by_type` | string (JSON) | JSON map `{amendment_type: float}` of signed BRL totals |
| `types` | string[] | Sorted amendment types present on the pair |
| `years` | integer[] | Sorted distinct payment years (`payment_month // 100`) |
| `finalidade_definida_brl` | float | Signed BRL sum for `finalidade_definida` (`0.0` when absent) |
| `transferencia_especial_brl` | float | Signed BRL sum for `transferencia_especial` (`0.0` when absent) |
| `bancada_brl` | float | Signed BRL sum for `bancada` (`0.0` when absent) |
| `comissao_brl` | float | Signed BRL sum for `comissao` (`0.0` when absent) |
| `relator_brl` | float | Signed BRL sum for `relator` (`0.0` when absent) |

#### `[:PAID_VIA_QUOTA]` (v2 pair aggregate)

`(:Person)-[:PAID_VIA_QUOTA]->(:Beneficiary:Supplier)` — **one signed net pair-aggregate edge per `(person, supplier)` pair** from `quota_expense` joined to `mandate` (`mandate_id IS NOT NULL`) for graph-eligible suppliers (both single-payer and multi-payer suppliers are included; leadership `holder_label` rows with `mandate_id IS NULL` stay relational).

| Property | Type | Notes |
| --- | --- | --- |
| `value_brl` | float | Signed net sum of `quota_expense.net_amount_brl` across Câmara and Senado |
| `expense_count` | integer | Number of underlying `quota_expense` rows |
| `by_house` | string (JSON) | JSON map `{"camara": float, "senado": float}` for houses present |
| `houses` | string[] | Sorted houses present on the pair (`['camara']`, `['senado']`, or `['camara', 'senado']`) |
| `years` | integer[] | Sorted distinct expense years |
| `camara_brl` | float | Signed BRL sum for `house = 'camara'` (`0.0` when absent) |
| `senado_brl` | float | Signed BRL sum for `house = 'senado'` (`0.0` when absent) |

### v2 Constraints and indexes

Created idempotently before any v2 write (`ensure_v2_constraints`):

```cypher
CREATE CONSTRAINT v2_person_id IF NOT EXISTS
  FOR (p:Person) REQUIRE p.person_id IS UNIQUE;
CREATE CONSTRAINT v2_collective_author_id IF NOT EXISTS
  FOR (a:CollectiveAuthor) REQUIRE a.author_id IS UNIQUE;
CREATE CONSTRAINT v2_supplier_id IF NOT EXISTS
  FOR (s:Supplier) REQUIRE s.supplier_id IS UNIQUE;
CREATE CONSTRAINT v2_supplier_natural_key IF NOT EXISTS
  FOR (s:Supplier) REQUIRE s.natural_key IS UNIQUE;
CREATE CONSTRAINT v2_supplier_cnpj IF NOT EXISTS
  FOR (s:Supplier) REQUIRE s.cnpj IS UNIQUE;
CREATE INDEX v2_person_camara_id IF NOT EXISTS
  FOR (p:Person) ON (p.camara_id);
CREATE INDEX v2_supplier_kind IF NOT EXISTS
  FOR (s:Supplier) ON (s.kind);
```

### 6-step rebuild algorithm (`pipelines/v2_graph_loader.py`)

1. **Lock & snapshot:** Acquire PostgreSQL session advisory lock `'v2_graph'` (a concurrent run fails fast with `LoadInProgressError`) and open a `REPEATABLE READ` transaction on PostgreSQL. Before projecting, verify read-model freshness (`check_read_model_freshness`): refuse with `ReadModelStaleError` if any active graph-eligible supplier has `payer_count IS NULL` in `supplier_totals` (instructing to run `make read-model-v2` first), leaving the prior graph live.
2. **Exact preflight projection:** Compute the exact `:Person`, `:CollectiveAuthor`, and `:Beneficiary:Supplier` node sets and `[:SENT_AMENDMENT]` / `[:PAID_VIA_QUOTA]` edge sets in memory from the PostgreSQL snapshot before opening a Neo4j write transaction. When the profile has a graph year window (`graph.window.latest_years`, see "Graph year window" below) only the pairs of the window's years are aggregated, and the persons, collective authors and suppliers are derived from those pairs alone.
3. **Budget gate (refusal before mutation):** If the active profile defines a `graph.budget` (`190,000` for `pix` and `free_tier`, leaving a 10,000 safety margin under AuraDB Free's 200,000 cap) and `total_nodes + total_rels` of the (windowed) projection `> budget`, log an `error` row in `dataset_partition` (`source = 'v2_graph'`, `partition_key = 'projection'`) and raise `GraphBudgetExceededError` **before touching Neo4j** (refusal exits with code 2).
4. **Transactional v2 namespace rebuild:** Ensure v2 constraints/indexes (`IF NOT EXISTS`), then inside a single explicit Neo4j transaction delete only stale v2 nodes (`:Person`, `:CollectiveAuthor`, `:Supplier` not in the projected id sets) and existing v2 relationships, `MERGE` the projected nodes, and `CREATE` the projected relationships in `UNWIND` batches. Nodes outside the v2 namespace (the legacy graph until P3-7) are never touched.
5. **In-transaction reconciliation:** Before committing the Neo4j transaction, verify inside the same transaction that:
   - `:Person`, `:CollectiveAuthor`, and `:Beneficiary:Supplier` counts equal the projection;
   - `0` Banco do Brasil (`00000000000191`) or ineligible (`unidentified`, `individual_aggregate`) `:Supplier` nodes exist;
   - `0` `:Person` nodes have `person_id IS NULL`;
   - `[:SENT_AMENDMENT]` edge count, `sum(edge_count)`, total signed centavos, and per-type centavos (`finalidade_definida`, `transferencia_especial`, `bancada`, `comissao`, `relator`) match the projection;
   - `[:PAID_VIA_QUOTA]` edge count, `sum(expense_count)`, total signed centavos, and per-house centavos (`camara`, `senado`) match the projection.
   Any mismatch raises `ReconciliationError` and rolls back the Neo4j transaction so the prior graph stays live.
6. **Publish:** Record the run in `dataset_partition` (`source = 'v2_graph'`, `partition_key = 'projection'`, `profile = <profile>`); `stats.window_years` of that row records the calendar years the graph holds (`null` = every year); `backend/app/queries/meta.py` exposes the latest successful profile as `DataProfile.graph_profile` and the window as `DataProfile.graph_window_years` (`GET /meta/data-profile`).

### Graph year window (CC-6, option B)

A profile may limit **only the graph** to a rolling window of its most recent years: `graph.window.latest_years: N` in `ingestion/profiles.yaml` (`free_tier`: `1`; `full` and `pix`: no window, unchanged). The window is the `N` most recent distinct calendar years present in the loaded `amendment_payment` rows of the profile's types (by payment month) and `quota_expense` rows, so it moves forward by itself when a new year loads and is never a hard-coded year. **Anchor rule:** the newest year anchors the window only once it has 6 complete months of data, i.e. its data reaches month 7 (July) or later — the newest year counts once its data month >= 7 (largest month with a loaded amendment payment `payment_month` or quota expense `month`, else the month of `expense_date`; a year with no month information has data month 0) — otherwise the previous year present does (Nov 2026 → 2026; Jan–Jun 2027 → 2026; from Jul 2027 → 2027); for `N > 1` the years count back from the anchor, and a young newest year with no earlier year is kept (`select_window_years`). Only `[:SENT_AMENDMENT]` and `[:PAID_VIA_QUOTA]` pairs built from rows of those years exist in the graph (so `years` on every relationship lies inside the window, and the `free_tier` pair rule — total ≥ R$ 1 M or an Especial — is applied to the **windowed** pair total); a `:Person`, `:CollectiveAuthor` or `:Beneficiary:Supplier` exists only if a windowed pair reaches it. Search, totals, person/author/supplier pages, the amendment and quota lists and every other PostgreSQL-backed read keep every year; the graph explorer states which year(s) it shows (caption from `graph_window_years`). The window does not change the atomic single-transaction rebuild (ADR-022); it only makes the projection small enough for the 190,000 budget and a 1 GiB Neo4j heap. Measured windowed sizes: "Measured windowed `free_tier` projection" below.

### Measured windowed `free_tier` projection (CC-6 option B)

Measured 2026-11-08 with 2025 and 2026 loaded (`data/p3_5_rehearsal_2026-11.md` § 9): the committed
`free_tier` profile (`latest_years: 1`) resolves to **2026** and projects **85,345** combined
(30,128 nodes: 714 `:Person`, 51 `:CollectiveAuthor`, 29,363 `:Beneficiary:Supplier`; 55,217
relationships: 13,035 `[:SENT_AMENDMENT]`, 42,182 `[:PAID_VIA_QUOTA]`); an explicit `[2025]` window
reproduces the 96,284 of the table below; two years (2025–2026) are 142,946. The rebuild and a
refresh run inside a 1 GiB Neo4j heap's default transaction pool. With the month-7 anchor rule (six complete months) the
window stays on the previous, complete year during the first half of a new year (2026 holds data
through November, so it is the anchor today).

### Measured 2025 v2 projection report (CC-6 evidence)

Measured on 2026-11-07 (`python -m pipelines.v2_graph_loader --report`) against the full 2025 v2 dataset (legislatures 56–57 identities: 1,416 persons, 1,739 mandates; 2025 `ceap_v2`: 209,081 rows / R$ 240,347,478.45; 2025 `ceaps`: 23,866 rows / R$ 37,279,316.30; 2025 `cgu_amendments`: 103,869 rows / R$ 43,507,859,134.06; `supplier_totals`: 46,324 suppliers / R$ 43,785,485,928.81, 45,971 graph-eligible):

| Profile | `:Person` | `:CollectiveAuthor` | `:Beneficiary:Supplier` | Total Nodes | `[:SENT_AMENDMENT]` | `[:PAID_VIA_QUOTA]` | Total Rels | Combined (Nodes + Rels) | Budget | Fits Budget | Projected BRL |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | ---: |
| `full` | 881 | 223 | 45,942 | **47,046** | 63,935 | 47,283 | **111,218** | **158,264** | unlimited | yes | R$ 43,578,485,192.67 |
| `pix` | 652 | 1 | 27,990 | **28,643** | 8,361 | 47,283 | **55,644** | **84,287** | 190,000 | yes | R$ 7,161,941,994.04 |
| `free_tier` | 701 | 59 | 31,537 | **32,297** | 16,704 | 47,283 | **63,987** | **96,284** | 190,000 | yes | R$ 32,670,231,232.13 |

**Excluded vs `full` (what a visitor does not see in the graph for each size-limited profile):**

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

For the 2025 dataset, all three profiles (including `full` at 158,264 combined entities and `free_tier` at 96,284 combined entities) fit comfortably inside the 190,000 AuraDB Free safety budget (CC-6).

### Measured full-range projection (P3-5 rehearsal, CC-6 evidence)

Measured on 2026-11-08 with every year and legislature the loaders fetch (identities of legislatures
52–57: 2,365 persons; quota 2022–2026: 1,104,023 rows; amendments 2020–2026: 654,601 payments), and
recounted by an independent SQL query written from these rules (identical on every count). Details
and per-window counts: `data/p3_5_rehearsal_2026-11.md`.

| Profile | `:Person` | `:CollectiveAuthor` | `:Beneficiary:Supplier` | Total Nodes | `[:SENT_AMENDMENT]` | `[:PAID_VIA_QUOTA]` | Total Rels | Combined | Fits 190,000 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|:---:|
| `full` | 1,446 | 83 | 105,578 | **107,107** | 203,168 | 154,547 | **357,715** | **464,822** | — (unlimited) |
| `pix` | 1,029 | 1 | 61,873 | **62,903** | 29,398 | 154,547 | **183,945** | **246,848** | **no** |
| `free_tier` | 1,306 | 75 | 68,623 | **70,004** | 50,823 | 154,547 | **205,370** | **275,374** | **no** |

- Neither budgeted profile fits on the full range: `[:PAID_VIA_QUOTA]` pairs (154,547, in every
  profile) alone are 81 % of the budget. `make graph-v2 DATA_PROFILE=free_tier` refuses with exit 2
  before touching Neo4j (verified). `free_tier` fits only when amendments and quota are limited to
  2024–2026 (188,355). The maintainer decided (2026-11-08, ADR-022 amendment) on `free_tier` with a latest-year window — see "Graph year window" above.
- **Transaction memory:** step 4 rebuilds the namespace in one Neo4j transaction, so its memory grows
  with the old plus the new graph. Measured: full range `full` (464,822) failed at a 716.8 MiB, 950 MiB
  and 1.7 GiB `dbms.memory.transaction.total.max` (container peak 2.64 GiB) and passed at 2.6 GiB (3 GiB heap, container peak 4.05 GiB, ≈ 37 s); 2025 `full` (158,241
  replacing 158,241) failed at 716 MiB and 900 MiB and passed at 1.1 GiB; 2025 `free_tier` (96,283,
  first build and refresh) passed at 716 MiB (the default pool of a 1 GiB heap). A batched or staged
  rebuild would remove this limit but changes ADR-022's atomic-rebuild guarantee (needs a superseding
  ADR); not changed in P3-5.

### Full-range projection with the quota 2020–2021 (PR A1, measured 2026-11-11)

Measured with `make graph-v2 GRAPH_ARGS=--report` on a throwaway database holding every year the
loaders fetch (identity 52–57; quota **2020–2026**: Câmara 1,394,317 + Senado 128,361 rows; amendments
2020–2026), CGU snapshot and quota files of that day (the 2026 figures move daily). Loading the two
older quota years accounts for most of the growth against the P3-5 table above (`[:PAID_VIA_QUOTA]`
154,547 → 190,861, supplier nodes 105,578 → 115,091; the baseline is three days older, so the daily
2026 refresh of both sources is mixed in).

| Profile | `:Person` | `:CollectiveAuthor` | `:Beneficiary:Supplier` | Total Nodes | `[:SENT_AMENDMENT]` | `[:PAID_VIA_QUOTA]` | Total Rels | Combined | Fits 190,000 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|:---:|
| `full` | 1,461 | 81 | 115,091 | **116,633** | 203,627 | 190,861 | **394,488** | **511,121** | — (unlimited) |
| `pix` | 1,064 | 0 | 71,447 | **72,511** | 29,398 | 190,861 | **220,259** | **292,770** | **no** |
| `free_tier` (window 2026) | 717 | 47 | 29,504 | **30,268** | 13,064 | 42,554 | **55,618** | **85,886** | **yes** |

- The deployed `free_tier` graph is windowed to the latest year, so it does not move with the older
  quota years; `full` grows by 9.8 % (465,668 → 511,121 against the owner's 2020–2026 graph of
  2026-11-11) and `pix` stays refused.
- **Transaction memory of the `full` rebuild:** the plan's estimate of ≈ 530 k was high; the measured
  size is 511,121. At the measured ≈ 7 KiB per element the one-transaction rebuild needs at most
  ≈ 3,620 MiB (the maintainer's machine passed 465,668 at 3,300 MiB with a 4 GiB heap and failed at
  2,600 MiB). This is a projection, not a measurement of the 511,121 rebuild; the rebuild sizes
  (`make graph-v2`: 5 GiB heap, 4,000 MiB pool, restored to the 3 GiB / 2,600 MiB serving defaults
  afterwards) and the procedure to re-measure are in `infrastructure/local_dev.md` "Neo4j memory".
