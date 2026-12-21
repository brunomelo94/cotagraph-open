"""drop unused municipalities table

Revision ID: 008
Revises: 007
Create Date: 2026-10-06
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "008"
down_revision: Union[str, None] = "007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_table("municipalities")


def downgrade() -> None:
    op.create_table(
        "municipalities",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("ibge_code", sa.String(7), unique=True, nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("uf", sa.String(2), nullable=False),
    )
