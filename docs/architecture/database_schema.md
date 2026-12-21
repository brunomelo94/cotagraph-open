---
id: arch-database-schema
title: "Database Schema — PostgreSQL Source of Truth"
type: architecture
status: decided
tags: [postgresql, database, schema, erd, migrations, pg-trgm, legacy-retirement]
related: [architecture/adr/ADR-002-postgresql, architecture/adr/ADR-013-graph-model-and-company-aggregates, architecture/adr/ADR-014-postgres-trigram-search, architecture/graph_schema]
created: 2026-04-07
updated: 2026-11-28
summary: "PostgreSQL schema as built by Alembic migrations 001–022 (020 skipped; 021 merged first): the Data Foundation v2 tables (009, 011; 015: amendment_convenio, the CGU convênio rows), the v2 read model (012: supplier_totals, person_current_mandate, amendment_mandate, mandate_for_amendment; 013: person_totals), the seven concentration and recurrence indicator views and legal_nature_group() (016, ADR-024), the eighth, indicator_inicio_recente, on the registry opening date (019) and the ninth, indicator_dirigente_comum, on a QSA partner shared by entities paid by the same parliamentarian (022, ADR-031), the official photo URL on person_identity (017, ADR-025), the Receita Federal registry and QSA tables supplier_registry, supplier_partner and registry_lookup (018, ADR-028), the internal keyed HMAC person.cpf_mask_hash for QSA homonymy disambiguation (021, ADR-032), the immutable_unaccent() function and pg_trgm search indexes. The legacy deputy-centric tables (deputies, beneficiaries, amendments, ceap_expenses, sync_logs) and the company_totals view were dropped by migration 014 (P3-7). Source of truth; Neo4j is derived from it."
---

# Database Schema — PostgreSQL

PostgreSQL is the **source of truth**. Neo4j is derived from it (and holds only a subset — see `architecture/graph_schema.md`). Loaders write PostgreSQL first, then Neo4j.

**Ground truth:** `backend/alembic/versions/001`–`022` (hand-written; there are no ORM models since P3-7; `020` was skipped because `021` merged first). Current head: **022**.

| Migration | What it does |
| --- | --- |
| 001 | `deputies`, `beneficiaries`, `amendments`, `sync_logs` (and `municipalities`, later dropped) |
| 002 | `ceap_expenses` |
| 003 | `CREATE EXTENSION unaccent`, `pg_trgm` |
| 004 | `company_totals` materialised view + indexes |
| 005 | `company_totals` name CTE rewritten for refresh speed (same rows) |
| 006 | `immutable_unaccent(text)` + accent-insensitive trigram indexes on `company_totals.name` and `deputies.name` |
| 007 | `company_totals` recreated: name taken from the money-dominant source; all-zeros CNPJ excluded; all 5 view indexes recreated |
| 008 | dropped unused `municipalities` table |
| 009 | Data foundation v2 tables (Phase 1) |
| 010 | data-only: masks CPFs embedded in `ceap_expenses.supplier_name` / `beneficiaries.name` (MEI names), then refreshes `company_totals`; downgrade is a no-op (masked digits are never restored) |
| 011 | Amendments v2 tables (author person/house, amendment, amendment_payment, supplier attributes) |
| 012 | v2 read model (P3-1, ADR-022): `mandate_for_amendment()` + view `amendment_mandate` (ADR-021 §2), materialised views `supplier_totals` and `person_current_mandate`, functions `amendment_proposal_date`, `supplier_display_name`, `supplier_graph_eligible`, partial index `idx_amendment_payment_indicated_by` |
| 013 | v2 read model (P3-5 m2): materialised view `person_totals` (a person's signed amendment and quota money, one row per person), read by the Parlamentares list, person profiles and people search instead of per-row laterals |
| 014 | **Legacy retirement (P3-7, ADR-022 CC-4), destructive:** drops `company_totals`, `amendments`, `ceap_expenses`, `deputies`, `beneficiaries`, `sync_logs`. Guarded (`app/legacy_retirement.py`): refuses unless the legacy relations are empty or a fresh matching `make backup` dump is given, and on a live-looking database; run through `make retire-legacy`. The downgrade recreates the empty structure only — data comes back only by `make restore` into a new database |
| 015 | `amendment_convenio` (ADR-023): the convênio rows of the CGU `EmendasParlamentares_Convenios.csv`, one per source line whose emenda code has an `amendment` row; `value_brl` is the agreement value, not a payment; `convenente_supplier_id` is a derived name-only link (NULL when not matched, `ON DELETE SET NULL`); indexes on `amendment_id`, `convenio_number` and (partial) `convenente_supplier_id` |
| 016 | Concentration and recurrence indicators (PR A5, ADR-024): function `legal_nature_group(legal_nature, kind)`, function `indicator_amendment_author_uf()`, plain view `indicator_amendment_flow`, and seven materialised views `indicator_sobreposicao`, `indicator_autor_unico`, `indicator_concentracao_autor`, `indicator_concentracao_coletiva`, `indicator_cota_compartilhada`, `indicator_fora_da_uf`, `indicator_recorrencia` (unique `row_key` each). Derived only: no fact table changes. Revises `015` |
| 017 | `person_identity.photo_url` (ADR-025): nullable `TEXT`, the official photo URL of that house identity (https, `.leg.br` only), rewritten by each identity loader; no index (read through `person_identity.person_id`); never an image file |
| 018 | Receita Federal registry + QSA (ADR-028): `supplier_registry` (one registry-card row per supplier found in the monthly CNPJ release; PK `supplier_id`), `supplier_partner` (the QSA as published: a natural person's document is the RFB mask `***123456**`, enforced by CHECK constraints), `registry_lookup` (cnae, natureza, qualificacao, motivo, municipio, keyed by snapshot). Supplier foreign keys are `ON DELETE CASCADE` (derived rows, replaced as a unit per release). Read by the API and company page (PR B2) |
| 019 | Indicator "início de atividade recente" (PR B3, ADR-024, journalism plan S5): materialised view `indicator_inicio_recente` (unique `row_key`) over the facts and `supplier_registry.opening_date`: for-profit companies whose first amendment or quota payment month begins at most 365 days after the opening date and that received at least R$ 80,000 within those 365 days. Derived only: no table changes; refreshed after the other indicator views. Revises `018` |
| 021 | `person.cpf_mask_hash` (ADR-032): nullable `CHAR(64)` keyed HMAC-SHA256 digest of a legislator's six visible middle CPF digits + normalised civil name (`CPF_MASK_HMAC_KEY`, local env only), `ck_person_cpf_mask_hash` (`^[0-9a-f]{64}$`), and partial non-unique index `idx_person_cpf_mask_hash WHERE cpf_mask_hash IS NOT NULL`. Internal-only (never exposed by the API or read-model views). Revises `019` |
| 022 | Indicator "sócio ou dirigente comum a entidades pagas pelo mesmo parlamentar" (ADR-031, indicator pilot #1): materialised view `indicator_dirigente_comum` (unique `row_key`) over the amendment facts, `amendment_convenio`, `supplier_registry` and `supplier_partner`: a natural person of the QSA (normalised name + masked document) in the QSA of at least two CNPJ roots paid by the same person, grouped per person and set of entities, without same-group (R1) or federated-network (R2) sets, with the timeline gate; per-entity money, concentration and payment path in arrays; no partner name or document in any column. Derived only: no table changes. Revises `021` |

---


## Search support: `immutable_unaccent` + `pg_trgm`

`unaccent()` is `STABLE`, so it cannot appear in an index expression. Migration 006 adds an `IMMUTABLE` wrapper with the dictionary pinned:

```sql
CREATE FUNCTION immutable_unaccent(text) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT
AS $$ SELECT public.unaccent('public.unaccent'::regdictionary, $1) $$;
```

`GET /search` must spell the predicate exactly as the migration-012 index expressions —
`upper(immutable_unaccent(display_name))` on `person_current_mandate`, `upper(immutable_unaccent(name))`
on `supplier_totals` — to hit the trigram indexes (ADR-012, ADR-014).

---

## Migration workflow

Managed with **Alembic**; migrations in `backend/alembic/versions/`, committed to git. Migrations that have run against real data are never edited — changes go in a new revision (e.g. 005 and 007 recreate the view instead of editing 004). Migrations are hand-written (`env.py` has no `target_metadata`, so no autogenerate).

```bash
make migrate                      # docker compose exec backend alembic upgrade head
alembic revision -m "description" # new migration (hand-written SQL for views/functions)
alembic downgrade -1
```

On a database whose legacy tables still hold rows (one created before P3-7), `make migrate` stops at
014: the guard refuses without a fresh backup. Run the legacy retirement runbook instead
(`infrastructure/local_dev.md`, "Legacy retirement runbook (P3-7)"); a fresh stack has empty legacy
tables, so 014 drops them without a backup.

---

## Relationship to Neo4j

Neo4j holds only the v2 projection, rebuilt from the tables below by `pipelines/v2_graph_loader.py`
(`architecture/graph_schema.md`): `person` → `:Person`, non-person `author` → `:CollectiveAuthor`,
graph-eligible `supplier_totals` rows → `:Beneficiary:Supplier`, `amendment_payment` pairs →
`[:SENT_AMENDMENT]`, `quota_expense` pairs → `[:PAID_VIA_QUOTA]`. Fact loaders never write the graph.

---

## Retired legacy schema (dropped by migration 014)

Until P3-7 the database also held the pre-v2 deputy-centric model, frozen since the P3-6 switch
(CC-4 option B) and read by nothing after P3-7 removed the legacy read path:

| Relation | What it was | Replaced by |
| --- | --- | --- |
| `deputies` | one row per Câmara deputy id (SIOP-era duplicates merged, ADR-010/011/012) | `person`, `person_identity`, `mandate` (ADR-018) |
| `beneficiaries` | amendment beneficiaries keyed by `cnpj_cpf` | `supplier` (ADR-021) |
| `amendments` | Especial (Pix) amendment rows, positive values only | `amendment`, `amendment_payment` (all types, signed) |
| `ceap_expenses` | Câmara CEAP lines | `quota_expense` (Câmara + Senado, líquido) |
| `sync_logs` | per-run loader log | `dataset_partition` |
| `company_totals` (materialised view) | legacy company aggregate (amendments + CEAP per CNPJ) | `supplier_totals` |

Their exact DDL is in migrations 001, 002, 004–007 and in migration 014's (structure-only) downgrade;
the data survives only in backups taken before the drop. The legacy Neo4j graph built from them
(`:Deputy`, `:Beneficiary {cnpj_cpf}`, `[:PAID_VIA_CEAP]`, constraints `deputy_camara_id` /
`beneficiary_cnpj`) is removed by `pipelines/retire_legacy_graph.py` (`make retire-legacy-graph`).

---

## Data foundation v2 tables (migration 009 — Phase 1)

> **Note**: These tables are queried via SQL text in `backend/app/queries/` per ADR-020 (no ORM models in `models.py`).

```sql
CREATE TABLE person (
    id SERIAL PRIMARY KEY,
    civil_name TEXT NOT NULL,
    civil_name_norm TEXT NOT NULL,
    display_name TEXT NOT NULL,
    birth_date DATE,
    cpf_hash CHAR(64),
    cpf_mask_hash CHAR(64),                   -- migration 021: keyed HMAC of middle 6 CPF digits + civil_name_norm (ADR-032)
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    updated_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    CONSTRAINT uq_person_cpf_hash UNIQUE (cpf_hash),
    CONSTRAINT ck_person_cpf_hash CHECK (cpf_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_person_cpf_mask_hash CHECK (cpf_mask_hash ~ '^[0-9a-f]{64}$')
);
CREATE INDEX idx_person_name_birth ON person (civil_name_norm, birth_date);
CREATE INDEX idx_person_birth ON person (birth_date);
CREATE INDEX idx_person_cpf_mask_hash ON person (cpf_mask_hash) WHERE cpf_mask_hash IS NOT NULL;

CREATE TABLE person_identity (
    id SERIAL PRIMARY KEY,
    person_id INTEGER NOT NULL REFERENCES person(id),
    source TEXT NOT NULL,
    source_id TEXT NOT NULL,
    confidence TEXT NOT NULL,
    method TEXT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    photo_url TEXT,                           -- migration 017: official photo of this house identity (ADR-025)
    CONSTRAINT uq_person_identity_source UNIQUE (source, source_id),
    CONSTRAINT ck_person_identity_source CHECK (source IN ('camara', 'senado', 'siop')),
    CONSTRAINT ck_person_identity_confidence CHECK (confidence IN ('exact', 'token', 'manual'))
);
CREATE INDEX idx_person_identity_person ON person_identity (person_id);

CREATE TABLE mandate (
    id SERIAL PRIMARY KEY,
    person_id INTEGER NOT NULL REFERENCES person(id),
    house TEXT NOT NULL,
    house_member_id TEXT NOT NULL,
    legislature INTEGER NOT NULL,
    start_date DATE,
    end_date DATE,
    party TEXT,
    uf CHAR(2),
    source_mandate_id TEXT,
    CONSTRAINT uq_mandate_house_member_leg UNIQUE (house, house_member_id, legislature),
    CONSTRAINT ck_mandate_house CHECK (house IN ('camara', 'senado')),
    CONSTRAINT ck_mandate_period CHECK (end_date IS NULL OR start_date IS NULL OR end_date >= start_date)
);
CREATE INDEX idx_mandate_person ON mandate (person_id);
CREATE INDEX idx_mandate_member ON mandate (house, house_member_id);

CREATE TABLE author (
    id SERIAL PRIMARY KEY,
    kind TEXT NOT NULL,
    siop_code TEXT,
    mandate_id INTEGER REFERENCES mandate(id), -- (dropped by 011)
    display_name TEXT NOT NULL,
    uf CHAR(2),
    CONSTRAINT uq_author_siop_code UNIQUE (siop_code),
    CONSTRAINT ck_author_kind CHECK (kind IN ('deputy', 'senator', 'bancada', 'comissao', 'relator', 'unknown')),
    CONSTRAINT ck_author_collective_no_mandate CHECK (kind IN ('deputy', 'senator') OR mandate_id IS NULL) -- (dropped by 011)
);
CREATE INDEX idx_author_mandate ON author (mandate_id); -- (dropped by 011)

CREATE TABLE identity_review (
    id SERIAL PRIMARY KEY,
    source TEXT NOT NULL,
    source_id TEXT NOT NULL,
    candidate_person_ids INTEGER[] DEFAULT '{}' NOT NULL,
    reason TEXT NOT NULL,
    status TEXT DEFAULT 'open' NOT NULL,
    note TEXT,
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    resolved_at TIMESTAMPTZ,
    CONSTRAINT ck_identity_review_source CHECK (source IN ('camara', 'senado', 'siop')),
    CONSTRAINT ck_identity_review_status CHECK (status IN ('open', 'resolved'))
);
CREATE UNIQUE INDEX uq_identity_review_open ON identity_review (source, source_id) WHERE status = 'open';

CREATE TABLE supplier (
    id SERIAL PRIMARY KEY,
    natural_key TEXT NOT NULL,
    cnpj CHAR(14),
    kind TEXT NOT NULL,
    canonical_name TEXT NOT NULL,
    aliases TEXT[] DEFAULT '{}' NOT NULL,
    mandate_id INTEGER REFERENCES mandate(id),
    note TEXT,
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    updated_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    CONSTRAINT uq_supplier_natural_key UNIQUE (natural_key),
    CONSTRAINT uq_supplier_cnpj UNIQUE (cnpj),
    CONSTRAINT ck_supplier_kind CHECK (kind IN ('company', 'public_entity', 'airline_no_cnpj', 'individual_aggregate', 'unidentified')),
    CONSTRAINT ck_supplier_cnpj_digits CHECK (cnpj ~ '^[0-9]{14}$'),
    CONSTRAINT ck_supplier_cnpj_kind CHECK ((cnpj IS NOT NULL) = (kind IN ('company', 'public_entity')))
);
CREATE INDEX idx_supplier_kind ON supplier (kind);

CREATE TABLE quota_expense (
    id BIGSERIAL PRIMARY KEY,
    house TEXT NOT NULL,
    mandate_id INTEGER REFERENCES mandate(id),
    holder_label TEXT,
    year INTEGER NOT NULL,
    month SMALLINT,
    expense_date DATE,
    category TEXT,
    specification TEXT,
    supplier_id INTEGER NOT NULL REFERENCES supplier(id),
    supplier_name TEXT,
    document_number TEXT,
    document_type TEXT,
    installment INTEGER,
    source_document_id TEXT,
    gross_brl NUMERIC(14,2),
    glosa_brl NUMERIC(14,2),
    net_brl NUMERIC(14,2) NOT NULL,
    refund_brl NUMERIC(14,2),
    source_file TEXT NOT NULL,
    source_row_hash CHAR(64) NOT NULL,
    loaded_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    CONSTRAINT uq_quota_expense_row_hash UNIQUE (source_row_hash),
    CONSTRAINT ck_quota_expense_house CHECK (house IN ('camara', 'senado')),
    CONSTRAINT ck_quota_expense_month CHECK (month IS NULL OR month BETWEEN 1 AND 12),
    CONSTRAINT ck_quota_expense_payer CHECK (mandate_id IS NOT NULL OR holder_label IS NOT NULL)
);
CREATE INDEX idx_quota_expense_partition ON quota_expense (house, source_file);
CREATE INDEX idx_quota_expense_mandate_year ON quota_expense (mandate_id, year);
CREATE INDEX idx_quota_expense_supplier_year ON quota_expense (supplier_id, year);
CREATE INDEX idx_quota_expense_house_year ON quota_expense (house, year);

CREATE TABLE dataset_partition (
    id SERIAL PRIMARY KEY,
    source TEXT NOT NULL,
    partition_key TEXT NOT NULL,
    loaded_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    source_rows INTEGER NOT NULL,
    persisted_rows INTEGER NOT NULL,
    source_sum_brl NUMERIC(18,2),
    persisted_sum_brl NUMERIC(18,2),
    profile TEXT DEFAULT 'full' NOT NULL,
    status TEXT NOT NULL,
    stats JSONB DEFAULT '{}'::jsonb NOT NULL,
    error TEXT,
    CONSTRAINT ck_dataset_partition_status CHECK (status IN ('ok', 'error'))
);
CREATE INDEX idx_dataset_partition_key ON dataset_partition (source, partition_key, loaded_at);
```

## Amendments v2 (migration 011 — Phase 2)

Migration 011 amends Phase 1 `author` to point to `person` + `house`, adds `mandate.display_name`, supplier columns, and creates `amendment` and `amendment_payment`.

```sql
-- author: person + house replace the single mandate (ADR-021); order as in the migration
ALTER TABLE author DROP CONSTRAINT ck_author_collective_no_mandate;
ALTER TABLE author DROP CONSTRAINT ck_author_kind;
DROP INDEX idx_author_mandate;
ALTER TABLE author DROP CONSTRAINT author_mandate_id_fkey;
ALTER TABLE author DROP COLUMN mandate_id;
ALTER TABLE author ADD COLUMN person_id INTEGER;
ALTER TABLE author ADD COLUMN house TEXT;
ALTER TABLE author ADD CONSTRAINT fk_author_person FOREIGN KEY (person_id) REFERENCES person(id);
ALTER TABLE author ADD CONSTRAINT ck_author_kind CHECK (kind IN ('deputy', 'senator', 'person_unresolved', 'bancada', 'comissao', 'relator', 'unknown'));
ALTER TABLE author ADD CONSTRAINT ck_author_person CHECK (
    (kind = 'deputy' AND house = 'camara' AND person_id IS NOT NULL) OR
    (kind = 'senator' AND house = 'senado' AND person_id IS NOT NULL) OR
    (kind NOT IN ('deputy', 'senator') AND person_id IS NULL AND house IS NULL)
);
CREATE INDEX idx_author_person ON author (person_id);
INSERT INTO author (kind, siop_code, display_name) VALUES ('unknown', 'S/I', 'SEM INFORMAÇÃO');

-- mandate changes
ALTER TABLE mandate ADD COLUMN display_name TEXT;

-- supplier changes
ALTER TABLE supplier ADD COLUMN legal_nature TEXT;
ALTER TABLE supplier ADD COLUMN uf CHAR(2);
ALTER TABLE supplier ADD COLUMN municipality TEXT;

CREATE TABLE amendment (
    id SERIAL PRIMARY KEY,
    code TEXT NOT NULL,
    synthetic_code BOOLEAN DEFAULT false NOT NULL,
    type TEXT NOT NULL,
    author_id INTEGER NOT NULL REFERENCES author(id),
    year INTEGER NOT NULL,
    number TEXT,
    function TEXT,
    subfunction TEXT,
    locality TEXT,
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    updated_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    CONSTRAINT uq_amendment_code UNIQUE (code),
    CONSTRAINT ck_amendment_type CHECK (type IN ('finalidade_definida', 'transferencia_especial', 'bancada', 'comissao', 'relator')),
    CONSTRAINT ck_amendment_year CHECK (year BETWEEN 2000 AND 2100),
    CONSTRAINT ck_amendment_synthetic_code CHECK (synthetic_code = (code LIKE 'SI-%'))
);
CREATE INDEX idx_amendment_author_year ON amendment (author_id, year);
CREATE INDEX idx_amendment_type_year ON amendment (type, year);

CREATE TABLE amendment_payment (
    id BIGSERIAL PRIMARY KEY,
    amendment_id INTEGER NOT NULL REFERENCES amendment(id),
    type TEXT NOT NULL,
    payment_month DATE NOT NULL,
    beneficiary_supplier_id INTEGER NOT NULL REFERENCES supplier(id),
    beneficiary_masked BOOLEAN DEFAULT false NOT NULL,
    beneficiary_type TEXT,
    uf CHAR(2),
    municipality TEXT,
    value_brl NUMERIC(16,2) NOT NULL,
    indicated_by_name TEXT,
    indicated_by_person_id INTEGER REFERENCES person(id),
    source_file TEXT NOT NULL,
    source_row_hash CHAR(64) NOT NULL,
    loaded_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    CONSTRAINT uq_amendment_payment_row_hash UNIQUE (source_row_hash),
    CONSTRAINT ck_amendment_payment_type CHECK (type IN ('finalidade_definida', 'transferencia_especial', 'bancada', 'comissao', 'relator')),
    CONSTRAINT ck_amendment_payment_month CHECK (extract(day FROM payment_month) = 1)
);
CREATE INDEX idx_amendment_payment_partition ON amendment_payment (source_file, payment_month);
CREATE INDEX idx_amendment_payment_amendment ON amendment_payment (amendment_id);
CREATE INDEX idx_amendment_payment_beneficiary_month ON amendment_payment (beneficiary_supplier_id, payment_month);
CREATE INDEX idx_amendment_payment_type_month ON amendment_payment (type, payment_month);
```

### Migration 015 — `amendment_convenio` (ADR-023)

One row per line of `EmendasParlamentares_Convenios.csv` (inside the CGU ZIP) whose 12-digit emenda
code has an `amendment` row. The source has **no convenente CNPJ**: `convenente_supplier_id` is set
only when exactly one company / public-entity beneficiary *of the same amendment* has an equal
cleaned name, else NULL (`data/data_quality.md` A22). `value_brl` is the convênio's agreement value,
repeated on every row of a convênio shared by several emendas: never summed into amendment money.
Replaced as one partition per CGU snapshot (source `cgu_convenios`, key `EmendasParlamentares.zip`).

```sql
CREATE TABLE amendment_convenio (
    id SERIAL PRIMARY KEY,
    amendment_id INTEGER NOT NULL REFERENCES amendment(id),
    convenio_number TEXT NOT NULL,            -- 6 characters as published; some are not purely numeric
    type TEXT NOT NULL,                       -- the convênio row's own 'Tipo de Emenda' slug
    convenente_name TEXT NOT NULL,
    convenente_supplier_id INTEGER REFERENCES supplier(id) ON DELETE SET NULL,
    object_description TEXT,
    function TEXT,
    subfunction TEXT,
    locality TEXT,
    published_date DATE,
    value_brl NUMERIC(16,2) NOT NULL,         -- "Valor Convênio": agreement value, NOT a payment
    source_file TEXT NOT NULL,
    source_row_hash CHAR(64) NOT NULL,
    loaded_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    CONSTRAINT uq_amendment_convenio_row_hash UNIQUE (source_row_hash),
    CONSTRAINT ck_amendment_convenio_type CHECK (type IN ('finalidade_definida', 'transferencia_especial', 'bancada', 'comissao', 'relator'))
);
CREATE INDEX idx_amendment_convenio_amendment ON amendment_convenio (amendment_id);
CREATE INDEX idx_amendment_convenio_number ON amendment_convenio (convenio_number);
CREATE INDEX idx_amendment_convenio_convenente ON amendment_convenio (convenente_supplier_id) WHERE convenente_supplier_id IS NOT NULL;
```

Read by the API (`GET /amendments/{code}`, convênio lists and counts) and the amendment page (PR A3/A4, ADR-023).


## v2 read model (migration 012 — P3-1)

Derived objects over the v2 facts (ADR-022 §2). Built in P3-1 and read by the API since P3-3 (the
only read source since P3-7). They are refreshed by
`ingestion/pipelines/v2_read_model.py` at the end of every v2 loader run (and by `make read-model-v2`):
prune fact-orphaned `supplier`/`author` rows, `REFRESH MATERIALIZED VIEW CONCURRENTLY` the views
(`supplier_totals`, `person_current_mandate`, `person_totals` from migration 013, and the nine indicator
views from migrations 016, 019 and 022), reconcile `supplier_totals` and `person_totals` with the facts, gate glued-digit names
and ineligible indicator suppliers (`data/etl_pipeline.md`).

### Mandate of an amendment (ADR-021 §2), defined once

```sql
amendment_proposal_date(year integer) RETURNS date    -- make_date(year - 1, 11, 1); IMMUTABLE
mandate_for_amendment(person_id integer, house text, year integer)
    RETURNS TABLE (mandate_id integer, covered boolean)  -- STABLE SQL, inlined by the planner
-- the person's mandates in that house: the one in force on the proposal date (several -> latest
-- start, a NULL start counting as earliest), else the nearest one (covered = false); ties -> lowest id.
-- No row when the person has no mandate in that house.

CREATE VIEW amendment_mandate AS          -- one row per amendment
SELECT a.id AS amendment_id, a.author_id, au.kind AS author_kind, au.person_id, au.house, a.year,
       mm.mandate_id, mm.covered          -- NULL for collective and person_unresolved authors
FROM amendment a JOIN author au ON au.id = a.author_id
LEFT JOIN LATERAL mandate_for_amendment(au.person_id, au.house, a.year) mm ON true;
```

### `supplier_totals` (materialised view)

One row per supplier referenced by `amendment_payment` or `quota_expense` (all kinds, including
`unidentified` and `individual_aggregate`; consumers filter). Money is signed (refunds, estornos).

| Column | Meaning |
| --- | --- |
| `supplier_id`, `natural_key`, `cnpj`, `kind`, `uf`, `municipality` | From `supplier` |
| `name` | `supplier_display_name(canonical_name)`: 12+ digit runs (a glued CNPJ/code, optionally after `CNPJ`/`CNPJ:`) removed, spaces collapsed, and leading/trailing `' -:/'` characters trimmed (`btrim(..., ' -:/')`); a name that is only its CNPJ is kept |
| `amendment_brl` | `sum(amendment_payment.value_brl)`, `numeric(18,2)` |
| `quota_brl`, `quota_camara_brl`, `quota_senado_brl` | `sum(quota_expense.net_brl)`, total and per house (líquido) |
| `total_brl` | `amendment_brl + quota_brl` |
| `amendment_payment_count`, `quota_expense_count` | Fact rows |
| `payer_count`, `amendment_payer_count`, `quota_payer_count` | Distinct payers: `person:<id>` for an author person or a quota mandate's person (one person across houses and sources counts once), `author:<id>` for collective/unresolved authors, `holder:<house>:<label>` for quota rows without mandate |
| `is_shared` | `payer_count > 1` |
| `graph_eligible` | `supplier_graph_eligible(kind, cnpj)`: `company`, `public_entity`, `airline_no_cnpj`, never Banco do Brasil `00000000000191` (ADR-022 CC-2) |
| `amendment_types`, `amendment_years`, `quota_years` | Sorted arrays (`{}` when none) |
| `first_payment_month`, `last_payment_month` | Amendment payment period (NULL when none) |

```sql
CREATE UNIQUE INDEX uq_supplier_totals_supplier ON supplier_totals (supplier_id);   -- REFRESH ... CONCURRENTLY
CREATE UNIQUE INDEX uq_supplier_totals_cnpj ON supplier_totals (cnpj) WHERE cnpj IS NOT NULL;
CREATE INDEX idx_supplier_totals_total ON supplier_totals (total_brl DESC, supplier_id);
CREATE INDEX idx_supplier_totals_payers ON supplier_totals (payer_count DESC, supplier_id);
CREATE INDEX idx_supplier_totals_name_unaccent_trgm
    ON supplier_totals USING gin (upper(immutable_unaccent(name)) gin_trgm_ops);
```

### `person_current_mandate` (materialised view)

One row per person with a mandate: the latest mandate (latest `start_date`, then legislature, then
id) for list labels and filters (party/UF come from this mandate, never from a beneficiary).
Columns: `person_id`, `mandate_id`, `house`, `legislature`, `party`, `uf`, `display_name`
(`mandate.display_name`, else `person.display_name`), `start_date`, `end_date`, `houses` (every
house the person sat in, sorted).

```sql
CREATE UNIQUE INDEX uq_person_current_mandate_person ON person_current_mandate (person_id);
CREATE INDEX idx_person_current_mandate_filters ON person_current_mandate (house, uf, party);
CREATE INDEX idx_person_current_mandate_name_unaccent_trgm
    ON person_current_mandate USING gin (upper(immutable_unaccent(display_name)) gin_trgm_ops);
```

### `person_totals` (materialised view, migration 013)

One row per `person` (zeros when the person has no money), the one home of a person's unified total
(`app/queries/people.py` `PERSON_TOTALS_JOIN`; P3-5 m2: on the 2020–2026 load the per-row laterals
it replaces made `/search?q=ma` take ~0.3 s).

| Column | Meaning |
| --- | --- |
| `person_id` | `person.id` |
| `amendment_brl`, `amendment_count`, `amendment_payment_count` | Signed `amendment_payment.value_brl` of every author linked to the person (both houses), distinct amendments, payment rows |
| `quota_brl`, `quota_camara_brl`, `quota_senado_brl`, `quota_expense_count` | `quota_expense.net_brl` of the person's mandates (líquido), total and per house, rows |
| `total_brl` | `amendment_brl + quota_brl` |

```sql
CREATE UNIQUE INDEX uq_person_totals_person ON person_totals (person_id);   -- REFRESH ... CONCURRENTLY
```

### Indicator views (migrations 016, 019 and 022 — PRs A5 and B3, ADR-024, ADR-031)

Nine materialised views over the facts and the views above (the seven of migration 016, `indicator_inicio_recente` of migration 019, which also reads `supplier_registry`, and `indicator_dirigente_comum` of migration 022, which also reads `supplier_registry`, `supplier_partner` and `amendment_convenio`); rules, thresholds and titles are in
`data/indicators_methodology.md`, columns in `data/data_dictionary.md` § 12. Refreshed by
`v2_read_model` after `person_totals`; every view has `row_key` (unique, for
`REFRESH ... CONCURRENTLY`) and `rank`.

```sql
legal_nature_group(p_legal_nature text, p_kind text DEFAULT NULL) RETURNS text
    -- 'for_profit' | 'nonprofit' | 'public' | 'unknown'; IMMUTABLE; folds accents via public.immutable_unaccent
indicator_amendment_author_uf() RETURNS TABLE (amendment_id, person_id, uf)
    -- UF of the author's mandate of each person-authored amendment, read through amendment_mandate;
    -- SET search_path = public (materialised views populate with a restricted search_path, PostgreSQL 17)
CREATE VIEW indicator_amendment_flow AS ...      -- one row per amendment_payment with payer_kind / payer_key
CREATE UNIQUE INDEX uq_indicator_<code>_row_key ON indicator_<code> (row_key);   -- one per view
```

### Index added to the facts

```sql
CREATE INDEX idx_amendment_payment_indicated_by ON amendment_payment (indicated_by_person_id)
    WHERE indicated_by_person_id IS NOT NULL;   -- only EX-PARLAMENTAR successor rows carry a person
```

No index was added for amendment/payment-month or company periods: EXPLAIN on real data shows
`idx_amendment_payment_amendment` and `idx_amendment_payment_beneficiary_month` already serve them.

### Migration 017 — `person_identity.photo_url` (ADR-025)

One nullable column on the source identity: the official portrait URL published by that house
(`camara`: `ultimoStatus.urlFoto`; `senado`: `UrlFotoParlamentar`), normalised to https and kept only
for `.leg.br` hosts. It is on `person_identity`, not `person`, because a person with a Câmara and a
Senado identity has one photo per house; `queries/people.photo_url_sql` picks the identity of the house
of the person's current mandate. SIOP identities never carry one. Each identity-loader run rewrites it
for every identity it sees (and clears it when the source drops the photo). Downgrade drops the column.

```sql
ALTER TABLE person_identity ADD COLUMN photo_url TEXT;
```

### Migration 018 — `supplier_registry`, `supplier_partner`, `registry_lookup` (ADR-028)

Enrichment of the suppliers that have a CNPJ with the Receita Federal's monthly open CNPJ release, loaded by
`ingestion/pipelines/rfb_cnpj_loader.py` (`make rfb`). **Read, never written back:** `supplier.kind`,
`canonical_name` and `legal_nature` stay the ADR-021 classifier's. All three tables are replaced as one unit per
release (one `replace_partition`, source `rfb_cnpj`, key = the snapshot `YYYY-MM`; a sentinel snapshot `TEST-…`
only replaces sentinel rows). `snapshot` is the release the row came from. Codes and their labels are both stored
(`legal_nature_code`/`legal_nature`, …) so a lookup change never rewrites history. Read by the API (PR B2) — `supplier_registry` as the `registry` card of `GET /companies/{cnpj}` / `/suppliers/{id}`, `supplier_partner` as `GET …/partners` — and the company page (`RegistrySection`, `PartnersSection`); the indicator "início de atividade recente" (`indicator_inicio_recente`, migration 019, PR B3) reads `supplier_registry.opening_date`, and the indicator "sócio ou dirigente comum" (`indicator_dirigente_comum`, migration 022, ADR-031) reads `supplier_registry` and `supplier_partner` (partner-to-partner matching only).

```sql
CREATE TABLE supplier_registry (              -- one row per supplier with a CNPJ found in the release
    supplier_id INTEGER PRIMARY KEY REFERENCES supplier(id) ON DELETE CASCADE,
    cnpj_basico CHAR(8) NOT NULL,             -- first 8 digits of the CNPJ
    legal_name TEXT NOT NULL,                 -- razao_social, with any CPF embedded by an MEI masked
    legal_nature_code CHAR(4), legal_nature TEXT,
    share_capital_brl NUMERIC(18,2),          -- capital_social
    company_size_code CHAR(2), company_size TEXT,                          -- porte
    is_headquarters BOOLEAN,                  -- identificador_matriz_filial = '1' (true) or '2' (false) on the supplier's own CNPJ
    registration_status_code CHAR(2), registration_status TEXT, registration_status_date DATE, -- from the supplier's own establishment
    opening_date DATE,                        -- data_inicio_atividade of the head office (the company's)
    cnae_main_code CHAR(7), cnae_main TEXT, cnae_secondary_codes TEXT[],
    uf CHAR(2), municipality_code TEXT, municipality TEXT,
    snapshot TEXT NOT NULL,                   -- 'YYYY-MM'
    source_row_hash CHAR(64) NOT NULL,
    loaded_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    CONSTRAINT ck_supplier_registry_basico CHECK (cnpj_basico ~ '^[0-9]{8}$')
);
CREATE INDEX idx_supplier_registry_basico ON supplier_registry (cnpj_basico);
CREATE INDEX idx_supplier_registry_opening_date ON supplier_registry (opening_date);

CREATE TABLE supplier_partner (               -- QSA, exactly as the Receita publishes it
    id SERIAL PRIMARY KEY,
    supplier_id INTEGER NOT NULL REFERENCES supplier(id) ON DELETE CASCADE,
    partner_kind TEXT NOT NULL,               -- 'legal_entity' | 'natural_person' | 'foreign' (identificador_de_socio 1/2/3)
    partner_name TEXT NOT NULL,               -- nome_socio, CPF runs masked
    partner_name_norm TEXT NOT NULL,          -- normalize_civil_name(); the matching key CC-4 will use, nothing matches on it yet
    partner_document TEXT,                    -- natural/foreign: the RFB mask '***123456**' verbatim; legal entity: CNPJ root (8) or CNPJ (14)
    qualification_code CHAR(2), qualification TEXT,
    entry_date DATE,
    snapshot TEXT NOT NULL,
    source_row_hash CHAR(64) NOT NULL,
    loaded_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    CONSTRAINT uq_supplier_partner_row_hash UNIQUE (source_row_hash),
    CONSTRAINT ck_supplier_partner_kind CHECK (partner_kind IN ('legal_entity', 'natural_person', 'foreign')),
    CONSTRAINT ck_supplier_partner_masked_document CHECK (
        partner_kind = 'legal_entity' OR partner_document IS NULL OR partner_document ~ '^\*\*\*[0-9]{6}\*\*$'),
    CONSTRAINT ck_supplier_partner_legal_document CHECK (
        partner_kind <> 'legal_entity' OR partner_document IS NULL OR partner_document ~ '^([0-9]{8}|[0-9]{14})$')
);
CREATE INDEX idx_supplier_partner_supplier ON supplier_partner (supplier_id);
CREATE INDEX idx_supplier_partner_name_norm ON supplier_partner (partner_name_norm);

CREATE TABLE registry_lookup (                -- the release's code tables
    snapshot TEXT NOT NULL, kind TEXT NOT NULL, code TEXT NOT NULL, label TEXT NOT NULL,
    PRIMARY KEY (snapshot, kind, code),
    CONSTRAINT ck_registry_lookup_kind CHECK (kind IN ('cnae', 'natureza', 'qualificacao', 'motivo', 'municipio'))
);
```

Not stored (data minimisation, ADR-028): the partners' legal representative, `faixa_etaria`, addresses, phones,
e-mail, trade name and the `Simples` file.

### Migration 021 — `person.cpf_mask_hash` (ADR-032)

One nullable, internal-only column on `person`: the 64-character lowercase hex HMAC-SHA256 digest of
`"cotagraph:cpf_mask:v1\x1f<middle6>\x1f<civil_name_norm>"` keyed by the local environment secret
`CPF_MASK_HMAC_KEY`. Populated by `camara_identity_loader` (NULL for Senado-only persons and runs
without a key), matched in Python (`pipelines/cpf_mask.py`) against `supplier_partner.partner_document`
(`***dddddd**`), and never exposed by the public API, read-model views, or Neo4j. Not `UNIQUE`
because two distinct people could theoretically share a civil name and the same six middle digits.
Downgrade drops the index, check constraint, and column.

```sql
ALTER TABLE person ADD COLUMN cpf_mask_hash CHAR(64);
ALTER TABLE person ADD CONSTRAINT ck_person_cpf_mask_hash CHECK (cpf_mask_hash ~ '^[0-9a-f]{64}$');
CREATE INDEX idx_person_cpf_mask_hash ON person (cpf_mask_hash) WHERE cpf_mask_hash IS NOT NULL;
```
