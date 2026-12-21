"""company_totals materialised view

Revision ID: 004
Revises: 003
Create Date: 2026-08-09
"""
from typing import Sequence, Union

from alembic import op

revision: str = "004"
down_revision: Union[str, None] = "003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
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


def downgrade() -> None:
    op.execute("DROP MATERIALIZED VIEW IF EXISTS company_totals")
