"""drop the legacy deputy-centric tables and company_totals (P3-7 legacy retirement)

Revision ID: 014
Revises: 013
Create Date: 2026-11-09

ADR-022 §6 / CC-4 option B: legacy writes stopped at the P3-6 switch, the legacy tables and a backup
survived one verified v2 refresh, and this separate, final migration drops them: the `company_totals`
materialised view (legacy company aggregate) and the tables `amendments`, `ceap_expenses`,
`deputies`, `beneficiaries` and `sync_logs`. Nothing reads them since P3-7 removed the legacy read
path.

DESTRUCTIVE. `app.legacy_retirement.authorize` prints what will be dropped and refuses (nothing is
changed) unless the legacy relations are empty or a fresh `make backup` dump of exactly this database
state is given, and unless the target does not look like the owner's live database (or the explicit
overrides are set). Run it through `make retire-legacy` (runbook: docs/infrastructure/local_dev.md,
"Legacy retirement runbook (P3-7)"), never by hand on real data.

The downgrade recreates the EMPTY legacy structure (tables, keys, indexes and the view as of
migration 013) so the revision chain stays reversible; it cannot restore a single row. After this
migration, rollback is restore-from-backup into a new database: `make restore DUMP=<pre-drop dump>`.
"""
from typing import Sequence, Union

from alembic import op

from app.legacy_retirement import LEGACY_RELATIONS, authorize

revision: str = "014"
down_revision: Union[str, None] = "013"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    print(authorize(op.get_bind()), flush=True)
    for name, kind in LEGACY_RELATIONS:
        # No CASCADE: an unexpected dependant (a view someone added) makes the drop fail loudly.
        op.execute(f"DROP {kind.upper()} IF EXISTS {name}")


def downgrade() -> None:
    """Empty legacy structure only -- the data comes back only from a backup (`make restore`)."""
    op.execute("""
        CREATE TABLE deputies (
            id SERIAL PRIMARY KEY,
            camara_id integer NOT NULL UNIQUE,
            name varchar(255) NOT NULL,
            party varchar(20),
            state varchar(2),
            photo_url text,
            name_aliases varchar(255)[],
            created_at timestamptz DEFAULT now(),
            updated_at timestamptz DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX idx_deputies_party ON deputies (party)")
    op.execute("CREATE INDEX idx_deputies_state ON deputies (state)")
    op.execute("CREATE INDEX idx_deputies_name_unaccent_trgm ON deputies "
               "USING gin (upper(immutable_unaccent(name::text)) gin_trgm_ops)")
    op.execute("""
        CREATE TABLE beneficiaries (
            id SERIAL PRIMARY KEY,
            cnpj_cpf varchar(14) NOT NULL UNIQUE,
            name varchar(500) NOT NULL,
            legal_nature varchar(100),
            uf varchar(2),
            municipality varchar(255),
            created_at timestamptz DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX idx_beneficiaries_uf ON beneficiaries (uf)")
    op.execute("CREATE INDEX idx_beneficiaries_legal_nature ON beneficiaries (legal_nature)")
    op.execute("""
        CREATE TABLE amendments (
            id SERIAL PRIMARY KEY,
            deputy_camara_id integer NOT NULL REFERENCES deputies (camara_id),
            beneficiary_cnpj varchar(14) NOT NULL REFERENCES beneficiaries (cnpj_cpf),
            amendment_code varchar(30) NOT NULL,
            amendment_type varchar(150),
            amount_brl numeric(15, 2) NOT NULL,
            year integer NOT NULL,
            year_month integer,
            source_file varchar(255),
            CONSTRAINT uq_amendment_composite UNIQUE (deputy_camara_id, beneficiary_cnpj, amendment_code, year_month)
        )
    """)
    op.execute("CREATE INDEX idx_amendments_deputy ON amendments (deputy_camara_id)")
    op.execute("CREATE INDEX idx_amendments_beneficiary ON amendments (beneficiary_cnpj)")
    op.execute("CREATE INDEX idx_amendments_year ON amendments (year)")
    op.execute("""
        CREATE TABLE ceap_expenses (
            id SERIAL PRIMARY KEY,
            deputy_camara_id integer NOT NULL REFERENCES deputies (camara_id),
            expense_category varchar(150) NOT NULL,
            supplier_cnpj varchar(14),
            supplier_name varchar(500) NOT NULL,
            amount_brl numeric(15, 2) NOT NULL,
            year integer NOT NULL,
            month integer,
            expense_date varchar(10),
            camara_document_id varchar(40) NOT NULL,
            source varchar(10) NOT NULL,
            CONSTRAINT uq_ceap_document UNIQUE (deputy_camara_id, camara_document_id)
        )
    """)
    op.execute("CREATE INDEX idx_ceap_deputy ON ceap_expenses (deputy_camara_id)")
    op.execute("CREATE INDEX idx_ceap_supplier ON ceap_expenses (supplier_cnpj)")
    op.execute("CREATE INDEX idx_ceap_year ON ceap_expenses (year)")
    op.execute("CREATE INDEX idx_ceap_category ON ceap_expenses (expense_category)")
    op.execute("""
        CREATE TABLE sync_logs (
            id SERIAL PRIMARY KEY,
            pipeline_name varchar(100) NOT NULL,
            status varchar(20) NOT NULL,
            rows_read integer,
            rows_loaded integer,
            rows_skipped integer,
            rows_errored integer,
            nodes_created integer,
            edges_created integer,
            total_value_loaded numeric(18, 2),
            started_at timestamptz DEFAULT now(),
            finished_at timestamptz,
            error_message text
        )
    """)
    # company_totals exactly as migration 007 left it (C1 money-dominant name, C9 all-zeros CNPJ excluded).
    op.execute("""
        CREATE MATERIALIZED VIEW company_totals AS
        WITH amend AS (
            SELECT beneficiary_cnpj AS cnpj, sum(amount_brl) AS amendment_brl
            FROM amendments
            WHERE beneficiary_cnpj IS NOT NULL AND beneficiary_cnpj <> '00000000000000'
            GROUP BY beneficiary_cnpj
        ), ceap AS (
            SELECT supplier_cnpj AS cnpj, sum(amount_brl) AS ceap_brl
            FROM ceap_expenses
            WHERE supplier_cnpj IS NOT NULL AND supplier_cnpj <> '00000000000000'
            GROUP BY supplier_cnpj
        ), payers AS (
            SELECT u.cnpj, count(DISTINCT u.deputy_camara_id) AS payer_count
            FROM (
                SELECT beneficiary_cnpj AS cnpj, deputy_camara_id FROM amendments
                WHERE beneficiary_cnpj IS NOT NULL AND beneficiary_cnpj <> '00000000000000'
                UNION
                SELECT supplier_cnpj, deputy_camara_id FROM ceap_expenses
                WHERE supplier_cnpj IS NOT NULL AND supplier_cnpj <> '00000000000000'
            ) u
            GROUP BY u.cnpj
        ), bnames AS (
            SELECT cnpj_cpf AS cnpj, min(name::text) AS bname FROM beneficiaries GROUP BY cnpj_cpf
        ), cnames AS (
            SELECT supplier_cnpj AS cnpj, min(supplier_name::text) AS cname
            FROM ceap_expenses WHERE supplier_cnpj IS NOT NULL GROUP BY supplier_cnpj
        )
        SELECT p.cnpj,
               CASE WHEN coalesce(a.amendment_brl, 0) >= coalesce(c.ceap_brl, 0)
                    THEN coalesce(bn.bname, cn.cname) ELSE coalesce(cn.cname, bn.bname) END AS name,
               coalesce(a.amendment_brl, 0)::numeric(18, 2) AS amendment_brl,
               coalesce(c.ceap_brl, 0)::numeric(18, 2) AS ceap_brl,
               (coalesce(a.amendment_brl, 0) + coalesce(c.ceap_brl, 0))::numeric(18, 2) AS total_brl,
               p.payer_count,
               p.payer_count > 1 AS is_shared
        FROM payers p
        LEFT JOIN amend a ON a.cnpj = p.cnpj
        LEFT JOIN ceap c ON c.cnpj = p.cnpj
        LEFT JOIN bnames bn ON bn.cnpj = p.cnpj
        LEFT JOIN cnames cn ON cn.cnpj = p.cnpj
    """)
    op.execute("CREATE UNIQUE INDEX idx_company_totals_cnpj ON company_totals (cnpj)")
    op.execute("CREATE INDEX idx_company_totals_total ON company_totals (total_brl DESC)")
    op.execute("CREATE INDEX idx_company_totals_payers ON company_totals (payer_count DESC)")
    op.execute("CREATE INDEX idx_company_totals_name_trgm ON company_totals USING gin (name gin_trgm_ops)")
    op.execute("CREATE INDEX idx_company_totals_name_unaccent_trgm ON company_totals "
               "USING gin (upper(immutable_unaccent(name)) gin_trgm_ops)")
