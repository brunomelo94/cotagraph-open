"""amendment_convenio: the convênio rows of the CGU 'Emendas Parlamentares' ZIP (ADR-023)

Revision ID: 015
Revises: 014
Create Date: 2026-11-10

One row per line of EmendasParlamentares_Convenios.csv whose emenda code Cotagraph holds. The file
has no convenente CNPJ, only a name, so `convenente_supplier_id` is a conservative derived link
(ADR-023: exactly one beneficiary of the same amendment with an equal cleaned name, else NULL).
`value_brl` is the agreement value ("Valor Convênio"), a different money concept from a payment: it
repeats on every row of a convênio shared by several emendas and is never summed into amendment
money. Rows are replaced as one partition per CGU snapshot (source 'cgu_convenios').

`convenente_supplier_id` is ON DELETE SET NULL: the link is derived and a supplier pruned after a
payment reload must not block the prune (the next convênio load recomputes the link).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "015"
down_revision: Union[str, None] = "014"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

AMENDMENT_TYPES = "('finalidade_definida', 'transferencia_especial', 'bancada', 'comissao', 'relator')"


def upgrade() -> None:
    op.create_table(
        "amendment_convenio",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("amendment_id", sa.Integer, sa.ForeignKey("amendment.id"), nullable=False),
        sa.Column("convenio_number", sa.Text, nullable=False),
        sa.Column("type", sa.Text, nullable=False),
        sa.Column("convenente_name", sa.Text, nullable=False),
        sa.Column("convenente_supplier_id", sa.Integer, sa.ForeignKey("supplier.id", ondelete="SET NULL")),
        sa.Column("object_description", sa.Text),
        sa.Column("function", sa.Text),
        sa.Column("subfunction", sa.Text),
        sa.Column("locality", sa.Text),
        sa.Column("published_date", sa.Date),
        sa.Column("value_brl", sa.Numeric(16, 2), nullable=False),
        sa.Column("source_file", sa.Text, nullable=False),
        sa.Column("source_row_hash", sa.CHAR(64), nullable=False),
        sa.Column("loaded_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("source_row_hash", name="uq_amendment_convenio_row_hash"),
        sa.CheckConstraint(f"type IN {AMENDMENT_TYPES}", name="ck_amendment_convenio_type"),
    )
    op.create_index("idx_amendment_convenio_amendment", "amendment_convenio", ["amendment_id"])
    op.create_index("idx_amendment_convenio_number", "amendment_convenio", ["convenio_number"])
    op.create_index(
        "idx_amendment_convenio_convenente", "amendment_convenio", ["convenente_supplier_id"],
        postgresql_where=sa.text("convenente_supplier_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_table("amendment_convenio")
