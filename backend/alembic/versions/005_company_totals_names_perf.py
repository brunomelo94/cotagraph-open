"""company_totals: replace the per-row correlated names subquery with a
pre-aggregated LEFT JOIN

Migration 004's `names` CTE resolved each output row's name via a
correlated subquery (`ORDER BY n.name LIMIT 1` re-evaluated once per row,
55,899 times on real data) that was fast only because `idx_ceap_supplier`
happens to exist from an earlier migration this one never created or
referenced. This migration replaces it with a single GROUP BY over the
UNION ALL of both name sources, aggregated once — exactly the same pattern
already used by the sibling `amend`/`ceap` CTEs — then LEFT JOINs it in.
Same result (min() is idempotent, so min-of-mins == min-of-everything), no
per-row lookup, no hidden index dependency.

Migration 004 has already run against real data, so this is a NEW
migration that drops and recreates the view, rather than an edit to 004.

Revision ID: 005
Revises: 004
Create Date: 2026-08-10
"""
from typing import Sequence, Union

from alembic import op

revision: str = "005"
down_revision: Union[str, None] = "004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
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
            SELECT cnpj_cpf AS cnpj, name FROM beneficiaries
            UNION
            SELECT supplier_cnpj, min(supplier_name)
            FROM ceap_expenses WHERE supplier_cnpj IS NOT NULL
            GROUP BY supplier_cnpj
        )
        SELECT p.cnpj,
               (SELECT n.name FROM names n WHERE n.cnpj = p.cnpj ORDER BY n.name LIMIT 1) AS name,
               COALESCE(a.amendment_brl, 0)::numeric(18,2) AS amendment_brl,
               COALESCE(c.ceap_brl, 0)::numeric(18,2)      AS ceap_brl,
               (COALESCE(a.amendment_brl, 0) + COALESCE(c.ceap_brl, 0))::numeric(18,2) AS total_brl,
               p.payer_count,
               (p.payer_count > 1) AS is_shared
        FROM payers p
        LEFT JOIN amend a ON a.cnpj = p.cnpj
        LEFT JOIN ceap c ON c.cnpj = p.cnpj
    """)
    op.execute("CREATE UNIQUE INDEX idx_company_totals_cnpj ON company_totals (cnpj)")
    op.execute("CREATE INDEX idx_company_totals_total ON company_totals (total_brl DESC)")
    op.execute("CREATE INDEX idx_company_totals_payers ON company_totals (payer_count DESC)")
    op.execute("CREATE INDEX idx_company_totals_name_trgm ON company_totals USING gin (name gin_trgm_ops)")
