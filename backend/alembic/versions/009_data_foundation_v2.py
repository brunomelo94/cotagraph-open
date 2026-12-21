"""data foundation v2 (phase 1): person, person_identity, mandate, author, identity_review,
supplier, quota_expense, dataset_partition — new tables next to the old ones (spec 2026-10-07)

Revision ID: 009
Revises: 008
Create Date: 2026-10-07
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "009"
down_revision: Union[str, None] = "008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_NOW = sa.text("now()")


def _created_at() -> sa.Column:
    return sa.Column("created_at", sa.DateTime(timezone=True), server_default=_NOW, nullable=False)


def upgrade() -> None:
    op.create_table(
        "person",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("civil_name", sa.Text, nullable=False),
        sa.Column("civil_name_norm", sa.Text, nullable=False),
        sa.Column("display_name", sa.Text, nullable=False),
        sa.Column("birth_date", sa.Date),
        sa.Column("cpf_hash", sa.CHAR(64)),
        _created_at(),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=_NOW, nullable=False),
        sa.UniqueConstraint("cpf_hash", name="uq_person_cpf_hash"),
        sa.CheckConstraint("cpf_hash ~ '^[0-9a-f]{64}$'", name="ck_person_cpf_hash"),
    )
    op.create_index("idx_person_name_birth", "person", ["civil_name_norm", "birth_date"])
    op.create_index("idx_person_birth", "person", ["birth_date"])

    op.create_table(
        "person_identity",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("person_id", sa.Integer, sa.ForeignKey("person.id"), nullable=False),
        sa.Column("source", sa.Text, nullable=False),
        sa.Column("source_id", sa.Text, nullable=False),
        sa.Column("confidence", sa.Text, nullable=False),
        sa.Column("method", sa.Text, nullable=False),
        _created_at(),
        sa.UniqueConstraint("source", "source_id", name="uq_person_identity_source"),
        sa.CheckConstraint("source IN ('camara', 'senado', 'siop')", name="ck_person_identity_source"),
        sa.CheckConstraint("confidence IN ('exact', 'token', 'manual')", name="ck_person_identity_confidence"),
    )
    op.create_index("idx_person_identity_person", "person_identity", ["person_id"])

    op.create_table(
        "mandate",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("person_id", sa.Integer, sa.ForeignKey("person.id"), nullable=False),
        sa.Column("house", sa.Text, nullable=False),
        sa.Column("house_member_id", sa.Text, nullable=False),
        sa.Column("legislature", sa.Integer, nullable=False),
        sa.Column("start_date", sa.Date),
        sa.Column("end_date", sa.Date),
        sa.Column("party", sa.Text),
        sa.Column("uf", sa.CHAR(2)),
        sa.Column("source_mandate_id", sa.Text),
        sa.UniqueConstraint("house", "house_member_id", "legislature", name="uq_mandate_house_member_leg"),
        sa.CheckConstraint("house IN ('camara', 'senado')", name="ck_mandate_house"),
        sa.CheckConstraint(
            "end_date IS NULL OR start_date IS NULL OR end_date >= start_date", name="ck_mandate_period"
        ),
    )
    op.create_index("idx_mandate_person", "mandate", ["person_id"])
    op.create_index("idx_mandate_member", "mandate", ["house", "house_member_id"])

    op.create_table(
        "author",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("siop_code", sa.Text),
        sa.Column("mandate_id", sa.Integer, sa.ForeignKey("mandate.id")),
        sa.Column("display_name", sa.Text, nullable=False),
        sa.Column("uf", sa.CHAR(2)),
        sa.UniqueConstraint("siop_code", name="uq_author_siop_code"),
        sa.CheckConstraint(
            "kind IN ('deputy', 'senator', 'bancada', 'comissao', 'relator', 'unknown')", name="ck_author_kind"
        ),
        sa.CheckConstraint(
            "kind IN ('deputy', 'senator') OR mandate_id IS NULL", name="ck_author_collective_no_mandate"
        ),
    )
    op.create_index("idx_author_mandate", "author", ["mandate_id"])

    op.create_table(
        "identity_review",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("source", sa.Text, nullable=False),
        sa.Column("source_id", sa.Text, nullable=False),
        sa.Column("candidate_person_ids", postgresql.ARRAY(sa.Integer), nullable=False, server_default="{}"),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("status", sa.Text, nullable=False, server_default="open"),
        sa.Column("note", sa.Text),
        _created_at(),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("source IN ('camara', 'senado', 'siop')", name="ck_identity_review_source"),
        sa.CheckConstraint("status IN ('open', 'resolved')", name="ck_identity_review_status"),
    )
    op.create_index(
        "uq_identity_review_open", "identity_review", ["source", "source_id"],
        unique=True, postgresql_where=sa.text("status = 'open'"),
    )

    op.create_table(
        "supplier",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("natural_key", sa.Text, nullable=False),
        sa.Column("cnpj", sa.CHAR(14)),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("canonical_name", sa.Text, nullable=False),
        sa.Column("aliases", postgresql.ARRAY(sa.Text), nullable=False, server_default="{}"),
        sa.Column("mandate_id", sa.Integer, sa.ForeignKey("mandate.id")),
        sa.Column("note", sa.Text),
        _created_at(),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=_NOW, nullable=False),
        sa.UniqueConstraint("natural_key", name="uq_supplier_natural_key"),
        sa.UniqueConstraint("cnpj", name="uq_supplier_cnpj"),
        sa.CheckConstraint(
            "kind IN ('company', 'public_entity', 'airline_no_cnpj', 'individual_aggregate', 'unidentified')",
            name="ck_supplier_kind",
        ),
        sa.CheckConstraint("cnpj ~ '^[0-9]{14}$'", name="ck_supplier_cnpj_digits"),
        sa.CheckConstraint(
            "(cnpj IS NOT NULL) = (kind IN ('company', 'public_entity'))", name="ck_supplier_cnpj_kind"
        ),
    )
    op.create_index("idx_supplier_kind", "supplier", ["kind"])
    op.execute(
        "INSERT INTO supplier (natural_key, kind, canonical_name) "
        "VALUES ('unidentified', 'unidentified', 'SEM IDENTIFICAÇÃO')"
    )

    op.create_table(
        "quota_expense",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("house", sa.Text, nullable=False),
        sa.Column("mandate_id", sa.Integer, sa.ForeignKey("mandate.id")),
        sa.Column("holder_label", sa.Text),
        sa.Column("year", sa.Integer, nullable=False),
        sa.Column("month", sa.SmallInteger),
        sa.Column("expense_date", sa.Date),
        sa.Column("category", sa.Text),
        sa.Column("specification", sa.Text),
        sa.Column("supplier_id", sa.Integer, sa.ForeignKey("supplier.id"), nullable=False),
        sa.Column("supplier_name", sa.Text),
        sa.Column("document_number", sa.Text),
        sa.Column("document_type", sa.Text),
        sa.Column("installment", sa.Integer),
        sa.Column("source_document_id", sa.Text),
        sa.Column("gross_brl", sa.Numeric(14, 2)),
        sa.Column("glosa_brl", sa.Numeric(14, 2)),
        sa.Column("net_brl", sa.Numeric(14, 2), nullable=False),
        sa.Column("refund_brl", sa.Numeric(14, 2)),
        sa.Column("source_file", sa.Text, nullable=False),
        sa.Column("source_row_hash", sa.CHAR(64), nullable=False),
        sa.Column("loaded_at", sa.DateTime(timezone=True), server_default=_NOW, nullable=False),
        sa.UniqueConstraint("source_row_hash", name="uq_quota_expense_row_hash"),
        sa.CheckConstraint("house IN ('camara', 'senado')", name="ck_quota_expense_house"),
        sa.CheckConstraint("month IS NULL OR month BETWEEN 1 AND 12", name="ck_quota_expense_month"),
        sa.CheckConstraint(
            "mandate_id IS NOT NULL OR holder_label IS NOT NULL", name="ck_quota_expense_payer"
        ),
    )
    op.create_index("idx_quota_expense_partition", "quota_expense", ["house", "source_file"])
    op.create_index("idx_quota_expense_mandate_year", "quota_expense", ["mandate_id", "year"])
    op.create_index("idx_quota_expense_supplier_year", "quota_expense", ["supplier_id", "year"])
    op.create_index("idx_quota_expense_house_year", "quota_expense", ["house", "year"])

    op.create_table(
        "dataset_partition",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("source", sa.Text, nullable=False),
        sa.Column("partition_key", sa.Text, nullable=False),
        sa.Column("loaded_at", sa.DateTime(timezone=True), server_default=_NOW, nullable=False),
        sa.Column("source_rows", sa.Integer, nullable=False),
        sa.Column("persisted_rows", sa.Integer, nullable=False),
        sa.Column("source_sum_brl", sa.Numeric(18, 2)),
        sa.Column("persisted_sum_brl", sa.Numeric(18, 2)),
        sa.Column("profile", sa.Text, nullable=False, server_default="full"),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("stats", postgresql.JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("error", sa.Text),
        sa.CheckConstraint("status IN ('ok', 'error')", name="ck_dataset_partition_status"),
    )
    op.create_index(
        "idx_dataset_partition_key", "dataset_partition", ["source", "partition_key", "loaded_at"]
    )


def downgrade() -> None:
    op.drop_table("dataset_partition")
    op.drop_table("quota_expense")
    op.drop_table("supplier")
    op.drop_index("uq_identity_review_open", table_name="identity_review")
    op.drop_table("identity_review")
    op.drop_table("author")
    op.drop_table("mandate")
    op.drop_table("person_identity")
    op.drop_table("person")
