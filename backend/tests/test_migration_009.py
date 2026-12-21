"""Migration 009 (data foundation v2, Phase 1): the v2 tables exist (the old ones are gone since 014)."""
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

V2_TABLES = (
    "person", "person_identity", "mandate", "author", "identity_review",
    "supplier", "quota_expense", "dataset_partition",
)


@pytest.mark.asyncio
async def test_v2_tables_exist():
    from app.dependencies import async_session
    async with async_session() as s:
        for table in V2_TABLES:
            found = (await s.execute(text(f"SELECT to_regclass('public.{table}')"))).scalar()
            assert found is not None, table


@pytest.mark.asyncio
async def test_unidentified_supplier_bucket_is_seeded():
    from app.dependencies import async_session
    async with async_session() as s:
        row = (await s.execute(text(
            "SELECT kind, canonical_name, cnpj FROM supplier WHERE natural_key = 'unidentified'"
        ))).one()
    assert tuple(row) == ("unidentified", "SEM IDENTIFICAÇÃO", None)


@pytest.mark.asyncio
async def test_company_supplier_requires_cnpj():
    from app.dependencies import async_session
    async with async_session() as s:
        with pytest.raises(IntegrityError):
            await s.execute(text(
                "INSERT INTO supplier (natural_key, kind, canonical_name) "
                "VALUES ('ZZTEST-check', 'company', 'ZZTEST')"
            ))
        await s.rollback()
