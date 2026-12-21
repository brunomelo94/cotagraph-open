"""person_identity.photo_url: the official parliamentarian photo URL of each house identity (ADR-025)

Revision ID: 017
Revises: 016
Create Date: 2026-11-10

One nullable column on the source record, not on `person`: a person with a Câmara and a Senado
identity has one official photo per house, and each identity loader owns its own house's URL
(re-written on every load, cleared when the source drops it). The URL is hotlinked by the
frontend, never downloaded; the loaders keep only https URLs under `.leg.br`
(`normalize.normalize_photo_url`). No index: it is read through `person_identity.person_id`.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "017"
down_revision: Union[str, None] = "016"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("person_identity", sa.Column("photo_url", sa.Text))


def downgrade() -> None:
    op.drop_column("person_identity", "photo_url")
