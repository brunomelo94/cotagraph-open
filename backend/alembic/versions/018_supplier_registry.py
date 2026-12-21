"""supplier_registry, supplier_partner, registry_lookup: Receita Federal CNPJ registry and QSA (ADR-028)

Revision ID: 018
Revises: 017
Create Date: 2026-11-11

Enrichment of the suppliers that have a CNPJ with the Receita Federal's monthly open "Dados
Abertos do CNPJ" release, pre-filtered on stream to the supplier universe (ADR-028):

- `supplier_registry`: one row per supplier found in the release (registry card: opening date,
  share capital, size, CNAE, registration status, legal nature). It is read, never written back:
  `supplier.kind`, `canonical_name` and `legal_nature` stay the ADR-021 classifier's.
- `supplier_partner`: the QSA exactly as the Receita publishes it. A natural person's document is
  the Receita's own mask (`***123456**`), never a CPF; the CHECK constraints refuse anything else,
  and the loader gates the transaction on a defensive 11-digit scan of every stored text column.
  Representative, age bracket and the Simples file are not stored (data minimisation).
- `registry_lookup`: the release's code tables (cnae, natureza, qualificacao, motivo, municipio).

All three tables are replaced as one unit per release (`dataset_partition` source 'rfb_cnpj'), so
the supplier foreign keys are ON DELETE CASCADE: a supplier pruned after a fact reload takes its
derived registry rows with it, and the next load recomputes them. `snapshot` ('YYYY-MM') is the
release the rows came from; lookups carry it in their primary key.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "018"
down_revision: Union[str, None] = "017"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# The RFB mask of a natural person's CPF: three asterisks, the six middle digits, two asterisks.
CPF_MASK = r"^\*\*\*[0-9]{6}\*\*$"


def upgrade() -> None:
    op.create_table(
        "supplier_registry",
        sa.Column("supplier_id", sa.Integer, sa.ForeignKey("supplier.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("cnpj_basico", sa.CHAR(8), nullable=False),
        sa.Column("legal_name", sa.Text, nullable=False),
        sa.Column("legal_nature_code", sa.CHAR(4)),
        sa.Column("legal_nature", sa.Text),
        sa.Column("share_capital_brl", sa.Numeric(18, 2)),
        sa.Column("company_size_code", sa.CHAR(2)),
        sa.Column("company_size", sa.Text),
        sa.Column("is_headquarters", sa.Boolean),
        sa.Column("registration_status_code", sa.CHAR(2)),
        sa.Column("registration_status", sa.Text),
        sa.Column("registration_status_date", sa.Date),
        sa.Column("opening_date", sa.Date),
        sa.Column("cnae_main_code", sa.CHAR(7)),
        sa.Column("cnae_main", sa.Text),
        sa.Column("cnae_secondary_codes", sa.ARRAY(sa.Text)),
        sa.Column("uf", sa.CHAR(2)),
        sa.Column("municipality_code", sa.Text),
        sa.Column("municipality", sa.Text),
        sa.Column("snapshot", sa.Text, nullable=False),
        sa.Column("source_row_hash", sa.CHAR(64), nullable=False),
        sa.Column("loaded_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("cnpj_basico ~ '^[0-9]{8}$'", name="ck_supplier_registry_basico"),
    )
    op.create_index("idx_supplier_registry_basico", "supplier_registry", ["cnpj_basico"])
    op.create_index("idx_supplier_registry_opening_date", "supplier_registry", ["opening_date"])

    op.create_table(
        "supplier_partner",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("supplier_id", sa.Integer, sa.ForeignKey("supplier.id", ondelete="CASCADE"), nullable=False),
        sa.Column("partner_kind", sa.Text, nullable=False),
        sa.Column("partner_name", sa.Text, nullable=False),
        sa.Column("partner_name_norm", sa.Text, nullable=False),
        sa.Column("partner_document", sa.Text),
        sa.Column("qualification_code", sa.CHAR(2)),
        sa.Column("qualification", sa.Text),
        sa.Column("entry_date", sa.Date),
        sa.Column("snapshot", sa.Text, nullable=False),
        sa.Column("source_row_hash", sa.CHAR(64), nullable=False),
        sa.Column("loaded_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("source_row_hash", name="uq_supplier_partner_row_hash"),
        sa.CheckConstraint(
            "partner_kind IN ('legal_entity', 'natural_person', 'foreign')", name="ck_supplier_partner_kind"),
        # The RFB publishes a natural person's (and a foreign partner's) document masked; a complete CPF
        # can never be stored. A legal entity's document is its CNPJ root (8 digits) or a full CNPJ (14).
        sa.CheckConstraint(
            f"partner_kind = 'legal_entity' OR partner_document IS NULL OR partner_document ~ '{CPF_MASK}'",
            name="ck_supplier_partner_masked_document"),
        sa.CheckConstraint(
            "partner_kind <> 'legal_entity' OR partner_document IS NULL OR partner_document ~ '^([0-9]{8}|[0-9]{14})$'",
            name="ck_supplier_partner_legal_document"),
    )
    op.create_index("idx_supplier_partner_supplier", "supplier_partner", ["supplier_id"])
    op.create_index("idx_supplier_partner_name_norm", "supplier_partner", ["partner_name_norm"])

    op.create_table(
        "registry_lookup",
        sa.Column("snapshot", sa.Text, nullable=False),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("code", sa.Text, nullable=False),
        sa.Column("label", sa.Text, nullable=False),
        sa.PrimaryKeyConstraint("snapshot", "kind", "code", name="pk_registry_lookup"),
        sa.CheckConstraint(
            "kind IN ('cnae', 'natureza', 'qualificacao', 'motivo', 'municipio')", name="ck_registry_lookup_kind"),
    )


def downgrade() -> None:
    op.drop_table("registry_lookup")
    op.drop_table("supplier_partner")
    op.drop_table("supplier_registry")
