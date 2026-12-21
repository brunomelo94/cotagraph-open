"""company_totals: pick the displayed name from the money-dominant source,
and exclude the all-zeros CNPJ sentinel

Migrations 004/005's `names` CTE picked `min(name)` alphabetically across
`beneficiaries` (amendment-side names) and `ceap_expenses.supplier_name`
(CEAP-side names) — a decision with no relationship to which source
actually represents most of the money. Live proof: CNPJ 81648859000103 is
MUNICIPIO DE BITURUNA, receiving R$41,268,656 in amendments against R$150
in CEAP, but `company_totals` displayed "GREZELLE HOTEL" (the CEAP-side
name) purely because "G" sorts before "M". A full scan of real data found
45 companies (R$301,075,937 in amendments) mislabelled the same way — every
one of them amendment-dominant, all carrying the CEAP-side name instead.

This migration replaces the alphabetical rule with a money-dominant rule:
when `amendment_brl >= ceap_brl`, prefer the `beneficiaries` name (the
amendment-side source); otherwise prefer the CEAP-side
`ceap_expenses.supplier_name`. Either side falls back to whichever name
actually exists if its preferred source has none for that CNPJ.

Also excludes the all-zeros CNPJ (`00000000000000`) from every CTE. It
passes `validate_cnpj`'s checksum (a known false positive of the algorithm
itself, not a data bug) but is not a real company — on real data it
resolves to "Clara Morbach Gaby" with `payer_count: 2, is_shared: true`,
silently merging two unrelated private individuals' CEAP expenses into one
fake "shared supplier". Checked all ten repeated-digit 14-digit strings
(`00000000000000` through `99999999999999`) against `validate_cnpj`'s
checksum on real data: only the all-zeros one both passes the checksum and
appears in the source tables, so this migration excludes only that one
value rather than the whole repeated-digit family.

Migrations 004/005 have already run against real data, so this is a NEW
migration that drops and recreates the view, rather than an edit to either.
Dropping the materialized view drops every index defined on it, so this
migration recreates all five: the unique index on `cnpj` (required for
`REFRESH MATERIALIZED VIEW CONCURRENTLY`), the `total_brl`/`payer_count`
ranking indexes, and both trigram indexes on `name` (migration 005's plain
trigram index, and migration 006's accent-insensitive
`upper(immutable_unaccent(name))` index) — a recreated view missing any of
these silently breaks search and future concurrent refreshes rather than
raising an error.

Revision ID: 007
Revises: 006
Create Date: 2026-08-25
"""
from typing import Sequence, Union

from alembic import op

revision: str = "007"
down_revision: Union[str, None] = "006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ALL_ZEROS_CNPJ = "00000000000000"


def upgrade() -> None:
    op.execute("DROP MATERIALIZED VIEW IF EXISTS company_totals")
    op.execute(f"""
        CREATE MATERIALIZED VIEW company_totals AS
        WITH amend AS (
            SELECT beneficiary_cnpj AS cnpj, sum(amount_brl) AS amendment_brl
            FROM amendments
            WHERE beneficiary_cnpj IS NOT NULL
              AND beneficiary_cnpj <> '{ALL_ZEROS_CNPJ}'
            GROUP BY beneficiary_cnpj
        ),
        ceap AS (
            SELECT supplier_cnpj AS cnpj, sum(amount_brl) AS ceap_brl
            FROM ceap_expenses
            WHERE supplier_cnpj IS NOT NULL
              AND supplier_cnpj <> '{ALL_ZEROS_CNPJ}'
            GROUP BY supplier_cnpj
        ),
        payers AS (
            SELECT cnpj, count(DISTINCT deputy_camara_id) AS payer_count
            FROM (
                SELECT beneficiary_cnpj AS cnpj, deputy_camara_id
                FROM amendments
                WHERE beneficiary_cnpj IS NOT NULL
                  AND beneficiary_cnpj <> '{ALL_ZEROS_CNPJ}'
                UNION
                SELECT supplier_cnpj, deputy_camara_id
                FROM ceap_expenses
                WHERE supplier_cnpj IS NOT NULL
                  AND supplier_cnpj <> '{ALL_ZEROS_CNPJ}'
            ) u
            GROUP BY cnpj
        ),
        bnames AS (
            SELECT cnpj_cpf AS cnpj, min(name) AS bname
            FROM beneficiaries
            GROUP BY cnpj_cpf
        ),
        cnames AS (
            SELECT supplier_cnpj AS cnpj, min(supplier_name) AS cname
            FROM ceap_expenses
            WHERE supplier_cnpj IS NOT NULL
            GROUP BY supplier_cnpj
        )
        SELECT p.cnpj,
               CASE
                   WHEN COALESCE(a.amendment_brl, 0) >= COALESCE(c.ceap_brl, 0)
                       THEN COALESCE(bn.bname, cn.cname)
                   ELSE COALESCE(cn.cname, bn.bname)
               END AS name,
               COALESCE(a.amendment_brl, 0)::numeric(18,2) AS amendment_brl,
               COALESCE(c.ceap_brl, 0)::numeric(18,2)      AS ceap_brl,
               (COALESCE(a.amendment_brl, 0) + COALESCE(c.ceap_brl, 0))::numeric(18,2) AS total_brl,
               p.payer_count,
               (p.payer_count > 1) AS is_shared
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
    op.execute("""
        CREATE INDEX idx_company_totals_name_unaccent_trgm
        ON company_totals USING gin (upper(immutable_unaccent(name)) gin_trgm_ops)
    """)


def downgrade() -> None:
    op.execute("DROP MATERIALIZED VIEW IF EXISTS company_totals")
    op.execute("""
        CREATE MATERIALIZED VIEW company_totals AS
        WITH amend AS (
            SELECT beneficiary_cnpj AS cnpj, sum(amount_brl) AS amendment_brl
            FROM amendments
            WHERE beneficiary_cnpj IS NOT NULL
            GROUP BY beneficiary_cnpj
        ),
        ceap AS (
            SELECT supplier_cnpj AS cnpj, sum(amount_brl) AS ceap_brl
            FROM ceap_expenses
            WHERE supplier_cnpj IS NOT NULL
            GROUP BY supplier_cnpj
        ),
        payers AS (
            SELECT cnpj, count(DISTINCT deputy_camara_id) AS payer_count
            FROM (
                SELECT beneficiary_cnpj AS cnpj, deputy_camara_id
                FROM amendments WHERE beneficiary_cnpj IS NOT NULL
                UNION
                SELECT supplier_cnpj, deputy_camara_id
                FROM ceap_expenses WHERE supplier_cnpj IS NOT NULL
            ) u
            GROUP BY cnpj
        ),
        names AS (
            SELECT cnpj, min(name) AS name
            FROM (
                SELECT cnpj_cpf AS cnpj, name FROM beneficiaries
                UNION ALL
                SELECT supplier_cnpj AS cnpj, supplier_name AS name
                FROM ceap_expenses WHERE supplier_cnpj IS NOT NULL
            ) n
            GROUP BY cnpj
        )
        SELECT p.cnpj,
               nm.name,
               COALESCE(a.amendment_brl, 0)::numeric(18,2) AS amendment_brl,
               COALESCE(c.ceap_brl, 0)::numeric(18,2)      AS ceap_brl,
               (COALESCE(a.amendment_brl, 0) + COALESCE(c.ceap_brl, 0))::numeric(18,2) AS total_brl,
               p.payer_count,
               (p.payer_count > 1) AS is_shared
        FROM payers p
        LEFT JOIN amend a ON a.cnpj = p.cnpj
        LEFT JOIN ceap c ON c.cnpj = p.cnpj
        LEFT JOIN names nm ON nm.cnpj = p.cnpj
    """)
    op.execute("CREATE UNIQUE INDEX idx_company_totals_cnpj ON company_totals (cnpj)")
    op.execute("CREATE INDEX idx_company_totals_total ON company_totals (total_brl DESC)")
    op.execute("CREATE INDEX idx_company_totals_payers ON company_totals (payer_count DESC)")
    op.execute("CREATE INDEX idx_company_totals_name_trgm ON company_totals USING gin (name gin_trgm_ops)")
    op.execute("""
        CREATE INDEX idx_company_totals_name_unaccent_trgm
        ON company_totals USING gin (upper(immutable_unaccent(name)) gin_trgm_ops)
    """)
