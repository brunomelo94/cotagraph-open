"""mask CPFs embedded in legacy supplier/beneficiary names

MEI business names embed the owner's CPF ("NAME 12345678901" or "NAME 123.456.789-01").
The legacy loaders copied them verbatim into ceap_expenses.supplier_name. This migration
removes every standalone 11-digit run and every ###.###.###-## pattern (14-digit CNPJs and
other numbers are untouched), mirrors ingestion/pipelines/normalize.py::mask_cpf_runs, and
refreshes company_totals, whose displayed name can come from those columns.

Revision ID: 010
Revises: 009
Create Date: 2026-10-08
"""
from typing import Sequence, Union

from alembic import op

revision: str = "010"
down_revision: Union[str, None] = "009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CPF_PATTERN = r"(?<!\d)(\d{3}\.\d{3}\.\d{3}-\d{2}|\d{11})(?!\d)"


def mask_sql(column: str) -> str:
    """SQL expression equal to mask_cpf_runs(column) for rows that match CPF_PATTERN."""
    stripped = (
        f"regexp_replace(regexp_replace(regexp_replace({column}, '{CPF_PATTERN}', ' ', 'g'),"
        r" '\s+', ' ', 'g'), '(\s*-\s*){2,}', ' - ', 'g')"
    )
    return f"btrim({stripped}, ' -')"


def upgrade() -> None:
    for table, column in (("ceap_expenses", "supplier_name"), ("beneficiaries", "name")):
        op.execute(
            f"UPDATE {table} SET {column} = {mask_sql(column)} WHERE {column} ~ '{CPF_PATTERN}'"
        )
    op.execute("REFRESH MATERIALIZED VIEW company_totals")


def downgrade() -> None:
    # Intentionally a no-op: the masked CPF digits are gone and must never be restored.
    pass
