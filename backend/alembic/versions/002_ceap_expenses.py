"""CEAP expenses table

Revision ID: 002
Revises: 001
Create Date: 2026-06-18
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "002"
down_revision: Union[str, None] = "001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "ceap_expenses",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("deputy_camara_id", sa.Integer, sa.ForeignKey("deputies.camara_id"), nullable=False),
        sa.Column("expense_category", sa.String(150), nullable=False),
        sa.Column("supplier_cnpj", sa.String(14)),
        sa.Column("supplier_name", sa.String(500), nullable=False),
        sa.Column("amount_brl", sa.DECIMAL(15, 2), nullable=False),
        sa.Column("year", sa.Integer, nullable=False),
        sa.Column("month", sa.Integer),
        sa.Column("expense_date", sa.String(10)),
        sa.Column("camara_document_id", sa.String(40), nullable=False),
        sa.Column("source", sa.String(10), nullable=False),
        sa.UniqueConstraint("deputy_camara_id", "camara_document_id", name="uq_ceap_document"),
    )
    op.create_index("idx_ceap_deputy", "ceap_expenses", ["deputy_camara_id"])
    op.create_index("idx_ceap_supplier", "ceap_expenses", ["supplier_cnpj"])
    op.create_index("idx_ceap_year", "ceap_expenses", ["year"])
    op.create_index("idx_ceap_category", "ceap_expenses", ["expense_category"])


def downgrade() -> None:
    op.drop_index("idx_ceap_category", table_name="ceap_expenses")
    op.drop_index("idx_ceap_year", table_name="ceap_expenses")
    op.drop_index("idx_ceap_supplier", table_name="ceap_expenses")
    op.drop_index("idx_ceap_deputy", table_name="ceap_expenses")
    op.drop_table("ceap_expenses")
