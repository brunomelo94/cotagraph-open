"""amendments v2 (data foundation v2, phase 2): author -> person + house (ADR-021), supplier
beneficiary attributes, amendment, amendment_payment; seeds the unknown ('S/I') author

Revision ID: 011
Revises: 010
Create Date: 2026-10-08
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "011"
down_revision: Union[str, None] = "010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_NOW = sa.text("now()")
AMENDMENT_TYPES = "('finalidade_definida', 'transferencia_especial', 'bancada', 'comissao', 'relator')"
AUTHOR_KINDS_009 = "('deputy', 'senator', 'bancada', 'comissao', 'relator', 'unknown')"
AUTHOR_KINDS = "('deputy', 'senator', 'person_unresolved', 'bancada', 'comissao', 'relator', 'unknown')"


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=_NOW, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=_NOW, nullable=False),
    ]


def upgrade() -> None:
    linked = op.get_bind().execute(sa.text("SELECT count(*) FROM author WHERE mandate_id IS NOT NULL")).scalar_one()
    if linked:
        raise RuntimeError(f"{linked} author rows reference a mandate; 011 expects Phase 1's empty author table")

    # author: person + house replace the single mandate (ADR-021)
    op.drop_constraint("ck_author_collective_no_mandate", "author", type_="check")
    op.drop_constraint("ck_author_kind", "author", type_="check")
    op.drop_index("idx_author_mandate", table_name="author")
    op.drop_constraint("author_mandate_id_fkey", "author", type_="foreignkey")
    op.drop_column("author", "mandate_id")
    op.add_column("author", sa.Column("person_id", sa.Integer))
    op.add_column("author", sa.Column("house", sa.Text))
    op.create_foreign_key("fk_author_person", "author", "person", ["person_id"], ["id"])
    op.create_check_constraint("ck_author_kind", "author", f"kind IN {AUTHOR_KINDS}")
    op.create_check_constraint(
        "ck_author_person", "author",
        "(kind = 'deputy' AND house = 'camara' AND person_id IS NOT NULL) OR "
        "(kind = 'senator' AND house = 'senado' AND person_id IS NOT NULL) OR "
        "(kind NOT IN ('deputy', 'senator') AND person_id IS NULL AND house IS NULL)",
    )
    op.create_index("idx_author_person", "author", ["person_id"])
    op.execute("INSERT INTO author (kind, siop_code, display_name) VALUES ('unknown', 'S/I', 'SEM INFORMAÇÃO')")

    # mandate: the parliamentary name used in that house/legislature (SIOP author names match it)
    op.add_column("mandate", sa.Column("display_name", sa.Text))

    # supplier: CGU favorecido attributes (legal nature is authoritative for kind, ADR-021)
    op.add_column("supplier", sa.Column("legal_nature", sa.Text))
    op.add_column("supplier", sa.Column("uf", sa.CHAR(2)))
    op.add_column("supplier", sa.Column("municipality", sa.Text))

    op.create_table(
        "amendment",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("code", sa.Text, nullable=False),
        sa.Column("synthetic_code", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("type", sa.Text, nullable=False),
        sa.Column("author_id", sa.Integer, sa.ForeignKey("author.id"), nullable=False),
        sa.Column("year", sa.Integer, nullable=False),
        sa.Column("number", sa.Text),
        sa.Column("function", sa.Text),
        sa.Column("subfunction", sa.Text),
        sa.Column("locality", sa.Text),
        *_timestamps(),
        sa.UniqueConstraint("code", name="uq_amendment_code"),
        sa.CheckConstraint(f"type IN {AMENDMENT_TYPES}", name="ck_amendment_type"),
        sa.CheckConstraint("year BETWEEN 2000 AND 2100", name="ck_amendment_year"),
        sa.CheckConstraint("synthetic_code = (code LIKE 'SI-%')", name="ck_amendment_synthetic_code"),
    )
    op.create_index("idx_amendment_author_year", "amendment", ["author_id", "year"])
    op.create_index("idx_amendment_type_year", "amendment", ["type", "year"])

    op.create_table(
        "amendment_payment",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("amendment_id", sa.Integer, sa.ForeignKey("amendment.id"), nullable=False),
        sa.Column("type", sa.Text, nullable=False),
        sa.Column("payment_month", sa.Date, nullable=False),
        sa.Column("beneficiary_supplier_id", sa.Integer, sa.ForeignKey("supplier.id"), nullable=False),
        sa.Column("beneficiary_masked", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("beneficiary_type", sa.Text),
        sa.Column("uf", sa.CHAR(2)),
        sa.Column("municipality", sa.Text),
        sa.Column("value_brl", sa.Numeric(16, 2), nullable=False),
        sa.Column("indicated_by_name", sa.Text),
        sa.Column("indicated_by_person_id", sa.Integer, sa.ForeignKey("person.id")),
        sa.Column("source_file", sa.Text, nullable=False),
        sa.Column("source_row_hash", sa.CHAR(64), nullable=False),
        sa.Column("loaded_at", sa.DateTime(timezone=True), server_default=_NOW, nullable=False),
        sa.UniqueConstraint("source_row_hash", name="uq_amendment_payment_row_hash"),
        sa.CheckConstraint(f"type IN {AMENDMENT_TYPES}", name="ck_amendment_payment_type"),
        sa.CheckConstraint("extract(day FROM payment_month) = 1", name="ck_amendment_payment_month"),
    )
    op.create_index("idx_amendment_payment_partition", "amendment_payment", ["source_file", "payment_month"])
    op.create_index("idx_amendment_payment_amendment", "amendment_payment", ["amendment_id"])
    op.create_index(
        "idx_amendment_payment_beneficiary_month", "amendment_payment", ["beneficiary_supplier_id", "payment_month"]
    )
    op.create_index("idx_amendment_payment_type_month", "amendment_payment", ["type", "payment_month"])


def downgrade() -> None:
    # Lossy by design: v2 authors and amendment facts are rebuilt by cgu_amendments_loader.
    op.drop_table("amendment_payment")
    op.drop_table("amendment")
    op.execute("DELETE FROM supplier WHERE natural_key LIKE 'individual:author:%'")
    op.drop_column("supplier", "municipality")
    op.drop_column("supplier", "uf")
    op.drop_column("supplier", "legal_nature")
    op.drop_column("mandate", "display_name")
    op.execute("DELETE FROM author")
    op.drop_index("idx_author_person", table_name="author")
    op.drop_constraint("ck_author_person", "author", type_="check")
    op.drop_constraint("ck_author_kind", "author", type_="check")
    op.drop_constraint("fk_author_person", "author", type_="foreignkey")
    op.drop_column("author", "house")
    op.drop_column("author", "person_id")
    op.add_column("author", sa.Column("mandate_id", sa.Integer))
    op.create_foreign_key("author_mandate_id_fkey", "author", "mandate", ["mandate_id"], ["id"])
    op.create_index("idx_author_mandate", "author", ["mandate_id"])
    op.create_check_constraint("ck_author_kind", "author", f"kind IN {AUTHOR_KINDS_009}")
    op.create_check_constraint(
        "ck_author_collective_no_mandate", "author", "kind IN ('deputy', 'senator') OR mandate_id IS NULL"
    )
