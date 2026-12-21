"""Migration 010: the SQL CPF mask matches the ETL mask. (The legacy name columns it cleaned were dropped in 014.)"""
import importlib.util
from pathlib import Path

import pytest
from sqlalchemy import text

MIGRATION = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "010_mask_cpf_in_names.py"


def _load_migration():
    spec = importlib.util.spec_from_file_location("migration_010", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.asyncio
@pytest.mark.parametrize("raw, expected", [
    ("ZZTEST FULANO 99900000011", "ZZTEST FULANO"),
    ("ZZTEST FULANO 999.000.000-11", "ZZTEST FULANO"),
    ("ZZTEST FULANO - 99900000011", "ZZTEST FULANO"),
    ("99900000011 ZZTEST FULANO", "ZZTEST FULANO"),
    ("ZZTEST A 99900000011 ME", "ZZTEST A ME"),
    ("ZZTEST FULANO 99900000011 - ZZTEST MEI", "ZZTEST FULANO - ZZTEST MEI"),
    ("ZZTEST LTDA 99900001000150", "ZZTEST LTDA 99900001000150"),
    ("ZZTEST 999000000112", "ZZTEST 999000000112"),
])
async def test_sql_mask_matches_the_etl_mask(raw, expected):
    from app.dependencies import async_session
    migration = _load_migration()
    async with async_session() as s:
        got = (await s.execute(text(
            f"SELECT {migration.mask_sql(':v')} WHERE :v ~ '{migration.CPF_PATTERN}'"
            f" UNION ALL SELECT :v WHERE :v !~ '{migration.CPF_PATTERN}'"
        ), {"v": raw})).scalar_one()
    assert got == expected
