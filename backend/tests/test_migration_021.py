"""Migration 021 (ADR-032): person.cpf_mask_hash — keyed HMAC of legislators' 6 visible CPF digits + civil name."""
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

VALID_HASH = "a" * 64


@pytest.mark.asyncio
async def test_person_cpf_mask_hash_column_and_partial_index_exist():
    from app.dependencies import async_session

    async with async_session() as s:
        col = (await s.execute(text(
            "SELECT data_type, character_maximum_length, is_nullable "
            "FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = 'person' AND column_name = 'cpf_mask_hash'"
        ))).one()
        assert tuple(col) == ("character", 64, "YES")

        idx = (await s.execute(text(
            "SELECT indexdef FROM pg_indexes "
            "WHERE schemaname = 'public' AND tablename = 'person' AND indexname = 'idx_person_cpf_mask_hash'"
        ))).scalar_one()
        assert "cpf_mask_hash" in idx
        assert "WHERE (cpf_mask_hash IS NOT NULL)" in idx
        assert "UNIQUE" not in idx.upper()


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_value", [
    "123456",            # raw 6 middle digits — forbidden
    "***123456**",       # RFB mask — forbidden
    "99941827355",       # raw 11-digit CPF — forbidden
    "A" * 64,            # uppercase hex
    "a" * 63,            # too short
    "g" * 64,            # non-hex
])
async def test_check_constraint_rejects_raw_digits_and_malformed_hashes(bad_value):
    from app.dependencies import async_session

    async with async_session() as s:
        with pytest.raises(IntegrityError):
            await s.execute(text(
                "INSERT INTO person (civil_name, civil_name_norm, display_name, cpf_mask_hash) "
                "VALUES ('ZZTEST BAD HASH', 'ZZTEST BAD HASH', 'ZZTEST BAD HASH', :h)"
            ), {"h": bad_value})
        await s.rollback()


@pytest.mark.asyncio
async def test_column_accepts_valid_hex_and_allows_non_unique_values():
    from app.dependencies import async_session

    async with async_session() as s:
        try:
            await s.execute(text(
                "INSERT INTO person (civil_name, civil_name_norm, display_name, cpf_mask_hash) "
                "VALUES ('ZZTEST MASK ONE', 'ZZTEST MASK ONE', 'ZZTEST MASK ONE', :h), "
                "('ZZTEST MASK TWO', 'ZZTEST MASK TWO', 'ZZTEST MASK TWO', :h), "
                "('ZZTEST MASK NULL', 'ZZTEST MASK NULL', 'ZZTEST MASK NULL', NULL)"
            ), {"h": VALID_HASH})
            rows = (await s.execute(text(
                "SELECT civil_name_norm, cpf_mask_hash FROM person "
                "WHERE civil_name_norm LIKE 'ZZTEST MASK %' ORDER BY civil_name_norm"
            ))).all()
            assert rows == [
                ("ZZTEST MASK NULL", None),
                ("ZZTEST MASK ONE", VALID_HASH),
                ("ZZTEST MASK TWO", VALID_HASH),
            ]
        finally:
            await s.rollback()
