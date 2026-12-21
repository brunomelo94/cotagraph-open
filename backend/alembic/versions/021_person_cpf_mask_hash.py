"""person.cpf_mask_hash: keyed HMAC of legislators' 6 visible CPF digits + civil name (ADR-032)

Revision ID: 021
Revises: 019
Create Date: 2026-11-28

Stores a keyed HMAC-SHA256 digest (64 lowercase hex characters) of positions 4-9 of a
legislator's CPF and their normalised civil name (`normalize_civil_name`), keyed by the local
environment secret `CPF_MASK_HMAC_KEY`. Enables automated homonymy disambiguation against
`supplier_partner.partner_document` (`***dddddd**`, ADR-028) without storing raw CPF digits.

Nullable: Senado-only persons have no CPF in the Senado API, and runs without
`CPF_MASK_HMAC_KEY` leave the column NULL. Not UNIQUE: two distinct people could theoretically
share a civil name and the same six middle digits. Internal-only (never exposed by the public API
or read-model views).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "021"
# Numbered 021 to avoid colliding with parallel migration 020; rebasing after 020 lands sets down_revision = "020".
down_revision: Union[str, None] = "019"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("person", sa.Column("cpf_mask_hash", sa.CHAR(64), nullable=True))
    op.create_check_constraint(
        "ck_person_cpf_mask_hash",
        "person",
        "cpf_mask_hash ~ '^[0-9a-f]{64}$'",
    )
    op.create_index(
        "idx_person_cpf_mask_hash",
        "person",
        ["cpf_mask_hash"],
        postgresql_where=sa.text("cpf_mask_hash IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("idx_person_cpf_mask_hash", table_name="person")
    op.drop_constraint("ck_person_cpf_mask_hash", "person", type_="check")
    op.drop_column("person", "cpf_mask_hash")
