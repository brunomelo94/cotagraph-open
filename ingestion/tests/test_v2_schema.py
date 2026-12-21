"""The Core mirror in pipelines/v2_schema.py must match migration 009 exactly."""
from sqlalchemy import inspect, text

from tests.conftest import make_sentinel_mandate, make_sentinel_person


def test_core_tables_match_migration_009(v2_engine):
    from pipelines.v2_schema import V2_TABLES

    insp = inspect(v2_engine)
    for table in V2_TABLES:
        db_columns = {c["name"] for c in insp.get_columns(table.name)}
        assert db_columns == set(table.c.keys()), table.name


def test_harness_creates_and_cleans_sentinels(v2_engine):
    person_id = make_sentinel_person(v2_engine, "ZZTEST HARNESS")
    mandate_id = make_sentinel_mandate(
        v2_engine, person_id, house="camara", member_id="9990999", legislature=57
    )
    with v2_engine.connect() as conn:
        assert conn.execute(text("SELECT person_id FROM mandate WHERE id = :m"), {"m": mandate_id}).scalar_one() == person_id
    # v2_engine's teardown deletes both rows and asserts real data is unchanged.
