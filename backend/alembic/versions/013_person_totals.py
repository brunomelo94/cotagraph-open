"""person_totals materialised view (P3-5 m2, ADR-022): one row per person with the signed amendment
money of the person's authors (both houses) and the quota money of the person's mandates (both houses,
líquido). It replaces the per-row laterals of the Parlamentares list, person profiles and people
search: on the 2020-2026 rehearsal load `/search?q=ma` computed totals for 445 name matches before the
LIMIT (~0.3 s). Refreshed with supplier_totals by `pipelines/v2_read_model.py`, which reconciles it.

Revision ID: 013
Revises: 012
Create Date: 2026-11-08
"""
from typing import Sequence, Union

from alembic import op

revision: str = "013"
down_revision: Union[str, None] = "012"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Every person gets a row (zeros when no money), so readers can inner-join it.
PERSON_TOTALS = """
CREATE MATERIALIZED VIEW person_totals AS
SELECT p.id AS person_id,
       coalesce(am.amendment_brl, 0)::numeric(18, 2) AS amendment_brl,
       coalesce(am.amendment_count, 0) AS amendment_count,
       coalesce(am.amendment_payment_count, 0) AS amendment_payment_count,
       coalesce(qt.quota_brl, 0)::numeric(18, 2) AS quota_brl,
       coalesce(qt.quota_camara_brl, 0)::numeric(18, 2) AS quota_camara_brl,
       coalesce(qt.quota_senado_brl, 0)::numeric(18, 2) AS quota_senado_brl,
       coalesce(qt.quota_expense_count, 0) AS quota_expense_count,
       (coalesce(am.amendment_brl, 0) + coalesce(qt.quota_brl, 0))::numeric(18, 2) AS total_brl
FROM person p
LEFT JOIN (
    SELECT au.person_id, sum(ap.value_brl) AS amendment_brl,
           count(DISTINCT ap.amendment_id) AS amendment_count, count(ap.id) AS amendment_payment_count
    FROM author au
    JOIN amendment a ON a.author_id = au.id
    JOIN amendment_payment ap ON ap.amendment_id = a.id
    WHERE au.person_id IS NOT NULL
    GROUP BY au.person_id
) am ON am.person_id = p.id
LEFT JOIN (
    SELECT m.person_id, sum(q.net_brl) AS quota_brl,
           sum(q.net_brl) FILTER (WHERE q.house = 'camara') AS quota_camara_brl,
           sum(q.net_brl) FILTER (WHERE q.house = 'senado') AS quota_senado_brl,
           count(q.id) AS quota_expense_count
    FROM mandate m
    JOIN quota_expense q ON q.mandate_id = m.id
    GROUP BY m.person_id
) qt ON qt.person_id = p.id
"""


def upgrade() -> None:
    op.execute(PERSON_TOTALS)
    op.execute("CREATE UNIQUE INDEX uq_person_totals_person ON person_totals (person_id)")


def downgrade() -> None:
    op.execute("DROP MATERIALIZED VIEW person_totals")
