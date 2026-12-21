"""Migration 014 (P3-7 legacy retirement): the legacy tables and company_totals are gone, and the drop
guard (`app.legacy_retirement`) refuses without a fresh matching backup or on a live-looking database.

Guard cases run on the real test database inside a transaction that is always rolled back: the legacy
relations they need are created inside it, so nothing persists (the database is at head, where they
do not exist)."""
import os
import time

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from app.legacy_retirement import (
    ENV_ALLOW_LIVE,
    ENV_BACKUP,
    ENV_SKIP_BACKUP,
    LEGACY_RELATIONS,
    LegacyDropRefused,
    authorize,
    backup_problems,
    current_counts,
    fingerprint_path,
)
from tests.conftest import _sync_db_url

NOT_LIVE = "a_database_name_no_stack_uses"


@pytest.fixture
def conn():
    engine = create_engine(_sync_db_url(), poolclass=NullPool)
    with engine.connect() as connection:
        tx = connection.begin()
        try:
            yield connection
        finally:
            tx.rollback()
    engine.dispose()


def _legacy_sync_logs(conn, rows: int) -> None:
    """A stand-in legacy relation inside the rolled-back transaction."""
    conn.execute(text("CREATE TABLE sync_logs (id serial PRIMARY KEY, pipeline_name text NOT NULL)"))
    for i in range(rows):
        conn.execute(text("INSERT INTO sync_logs (pipeline_name) VALUES (:p)"), {"p": f"ZZTEST-{i}"})


def _backup(tmp_path, conn, *, magic=b"PGDMP", rows_override=None, version=None):
    """A dump file plus the `make backup` fingerprint of the current state of `conn`."""
    dump = tmp_path / "cotagraph-20991231-000000.dump"
    dump.write_bytes(magic + b"\x01\x0e\x00 fake dump body")
    version = version or conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    names = ["person", "sync_logs"]
    counts = current_counts(conn, names) | (rows_override or {})
    lines = [f"alembic_version\t{version}", "rows\talembic_version\t1"]
    lines += [f"rows\t{n}\t{counts[n]}" for n in names]
    fingerprint_path(dump).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return dump


async def test_legacy_relations_are_dropped():
    from app.dependencies import async_session
    async with async_session() as s:
        for name, _ in LEGACY_RELATIONS:
            assert (await s.execute(text(f"SELECT to_regclass('public.{name}')"))).scalar() is None, name
        # the v2 model and the shared search function survive the drop
        for name in ("person", "supplier_totals", "person_totals", "amendment_payment", "quota_expense"):
            assert (await s.execute(text(f"SELECT to_regclass('public.{name}')"))).scalar() is not None, name
        assert (await s.execute(text("SELECT immutable_unaccent('Abílio')"))).scalar() == "Abilio"


def test_nothing_left_to_drop_at_head(conn):
    assert "nothing to drop" in authorize(conn, {}, live_database=NOT_LIVE)


def test_empty_legacy_relations_need_no_backup(conn):
    _legacy_sync_logs(conn, 0)
    report = authorize(conn, {}, live_database=NOT_LIVE)
    assert "sync_logs" in report and "no backup needed" in report


def test_data_without_a_backup_is_refused_and_says_what_it_would_drop(conn):
    _legacy_sync_logs(conn, 2)
    with pytest.raises(LegacyDropRefused) as refused:
        authorize(conn, {}, live_database=NOT_LIVE)
    message = str(refused.value)
    assert "will DROP" in message and "sync_logs" in message and "2 rows" in message
    assert f"{ENV_BACKUP} is not set" in message and "nothing was dropped" in message


def test_a_fresh_matching_custom_dump_authorizes_the_drop(conn, tmp_path):
    _legacy_sync_logs(conn, 2)
    dump = _backup(tmp_path, conn)
    report = authorize(conn, {ENV_BACKUP: str(dump)}, live_database=NOT_LIVE)
    assert "verified backup" in report


@pytest.mark.parametrize("case, expected", [
    ("missing", "does not exist"),
    ("not_custom", "not a PostgreSQL custom-format dump"),
    ("stale", "h old"),
    ("changed", "changed since the backup"),
    ("other_version", "schema version 012"),
    ("no_fingerprint", "fingerprint"),
])
def test_unusable_backups_are_refused(conn, tmp_path, case, expected):
    _legacy_sync_logs(conn, 2)
    dump = _backup(tmp_path, conn,
                   magic=b"--SQL" if case == "not_custom" else b"PGDMP",
                   rows_override={"sync_logs": 1} if case == "changed" else None,
                   version="012" if case == "other_version" else None)
    if case == "missing":
        dump = tmp_path / "nope.dump"
    if case == "stale":
        old = time.time() - 25 * 3600
        os.utime(dump, (old, old))
    if case == "no_fingerprint":
        fingerprint_path(dump).unlink()
    with pytest.raises(LegacyDropRefused, match=expected):
        authorize(conn, {ENV_BACKUP: str(dump)}, live_database=NOT_LIVE)


def test_backup_age_limit_is_configurable(tmp_path):
    dump = tmp_path / "x.dump"
    dump.write_bytes(b"PGDMP")
    fingerprint_path(dump).write_text("alembic_version\t013\n", encoding="utf-8")
    later = time.time() + 3 * 3600
    assert any("h old" in p for p in backup_problems(str(dump), version="013", counts_now=lambda n: {},
                                                      max_age_hours=2, now=later))
    assert backup_problems(str(dump), version="013", counts_now=lambda n: {}, max_age_hours=4, now=later) == []


def test_skip_backup_override(conn):
    _legacy_sync_logs(conn, 1)
    report = authorize(conn, {ENV_SKIP_BACKUP: "1"}, live_database=NOT_LIVE)
    assert "WITHOUT a verified backup" in report


def test_a_live_looking_database_is_refused_even_with_a_valid_backup(conn, tmp_path):
    """The owner's live app runs on the default database name with real data (inbox safety rule)."""
    _legacy_sync_logs(conn, 2)
    dump = _backup(tmp_path, conn)
    this_db = conn.execute(text("SELECT current_database()")).scalar_one()
    with pytest.raises(LegacyDropRefused, match="looks like the owner's live database"):
        authorize(conn, {ENV_BACKUP: str(dump)}, live_database=this_db)
    with pytest.raises(LegacyDropRefused, match="looks like the owner's live database"):
        authorize(conn, {ENV_SKIP_BACKUP: "1"}, live_database=this_db)
    report = authorize(conn, {ENV_BACKUP: str(dump), ENV_ALLOW_LIVE: "1"}, live_database=this_db)
    assert "live-looking" in report and "verified backup" in report
