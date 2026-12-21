"""immutable_unaccent wrapper + accent-insensitive trigram search indexes

ADR-012 standardises deputy identity matching (and, by extension, Phase 1
search) on `upper(unaccent(name))`. `unaccent()` itself is declared STABLE
in PostgreSQL (its behaviour can depend on the search_path-resolved text
search dictionary), so `CREATE INDEX ... (upper(unaccent(name)) gin_trgm_ops)`
is rejected outright: "functions in index expression must be marked
IMMUTABLE". 7.6% of company names (company_totals) and 19.7% of deputy
names carry diacritics on real data, so without an index, an accent-
insensitive trigram search on either table falls back to a sequential scan.

This migration adds the standard `immutable_unaccent(text)` wrapper — pinning
the text search dictionary explicitly, fully schema-qualified
(`public.unaccent('public.unaccent'::regdictionary, $1)`) — so the
function's behaviour no longer depends on session state, which is what lets
it be declared IMMUTABLE safely. Both the function call and the
regdictionary literal must be schema-qualified: an unqualified
`'unaccent'::regdictionary` resolves fine when the function is called
directly, but fails with "text search dictionary unaccent does not exist"
specifically when PostgreSQL inlines the SQL function body during
`CREATE INDEX` planning (reproduced directly against PostgreSQL 17.9;
fully qualifying both the dictionary literal and the function call is the
documented workaround). This migration then builds a trigram index over
`upper(immutable_unaccent(name))` on both `company_totals.name` and
`deputies.name`, matching ADR-012's match-key expression exactly so the
planner can use the index for that expression.

The existing raw-name trigram index on `company_totals` (migration
004/005's `idx_company_totals_name_trgm`) is left in place — this migration
is additive, not a replacement.

Revision ID: 006
Revises: 005
Create Date: 2026-08-19
"""
from typing import Sequence, Union

from alembic import op

revision: str = "006"
down_revision: Union[str, None] = "005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        CREATE OR REPLACE FUNCTION immutable_unaccent(text)
        RETURNS text
        LANGUAGE sql
        IMMUTABLE
        PARALLEL SAFE
        STRICT
        AS $$
            SELECT public.unaccent('public.unaccent'::regdictionary, $1)
        $$
    """)
    op.execute("""
        CREATE INDEX idx_company_totals_name_unaccent_trgm
        ON company_totals USING gin (upper(immutable_unaccent(name)) gin_trgm_ops)
    """)
    op.execute("""
        CREATE INDEX idx_deputies_name_unaccent_trgm
        ON deputies USING gin (upper(immutable_unaccent(name)) gin_trgm_ops)
    """)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_deputies_name_unaccent_trgm")
    op.execute("DROP INDEX IF EXISTS idx_company_totals_name_unaccent_trgm")
    op.execute("DROP FUNCTION IF EXISTS immutable_unaccent(text)")
