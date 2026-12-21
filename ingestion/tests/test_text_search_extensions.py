"""The unaccent/pg_trgm extensions and immutable_unaccent() must exist: ADR-012 accent-insensitive
matching and the v2 search indexes (migration 012) use them."""
import os

import pytest
from sqlalchemy import create_engine, text

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://cotagraph:localdev_only@postgres:5432/cotagraph")


@pytest.fixture
def engine():
    e = create_engine(DATABASE_URL)
    yield e
    e.dispose()


def test_unaccent_extension_is_installed(engine):
    with engine.connect() as conn:
        result = conn.execute(text("SELECT unaccent('Abílio')")).scalar()
    assert result == "Abilio"


def test_pg_trgm_extension_is_installed(engine):
    with engine.connect() as conn:
        result = conn.execute(text("SELECT similarity('bacelar', 'bacelar')")).scalar()
    assert result == 1.0


# --- Migration 006: immutable_unaccent ---
#
# `unaccent()` is STABLE, so `CREATE INDEX ... (upper(unaccent(name)) gin_trgm_ops)` is rejected;
# migration 006 adds `immutable_unaccent(text)` (the dictionary pinned). The v2 search indexes on
# `person_current_mandate` and `supplier_totals` (migration 012) are built on it; the 006 indexes on
# the legacy tables went with them in migration 014.


def test_immutable_unaccent_matches_sql_unaccent(engine):
    samples = ["Abílio Santana", "João Conceição", "Núñez", "PLAIN NAME", ""]
    with engine.connect() as conn:
        for name in samples:
            expected = conn.execute(text("SELECT unaccent(:n)"), {"n": name}).scalar()
            got = conn.execute(text("SELECT immutable_unaccent(:n)"), {"n": name}).scalar()
            assert got == expected, f"immutable_unaccent diverges from unaccent for {name!r}"
