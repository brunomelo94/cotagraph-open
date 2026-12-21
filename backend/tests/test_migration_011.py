"""Migration 011 (data foundation v2, Phase 2): amendment tables, author person + house (ADR-021)."""
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError


async def _columns(session, table: str) -> set[str]:
    rows = await session.execute(text(
        "SELECT column_name FROM information_schema.columns WHERE table_schema = 'public' AND table_name = :t"
    ), {"t": table})
    return {r[0] for r in rows}


@pytest.mark.asyncio
async def test_new_tables_and_columns():
    from app.dependencies import async_session
    async with async_session() as s:
        for table in ("amendment", "amendment_payment"):
            assert (await s.execute(text(f"SELECT to_regclass('public.{table}')"))).scalar() is not None, table
        author = await _columns(s, "author")
        assert {"person_id", "house"} <= author and "mandate_id" not in author
        assert {"legal_nature", "uf", "municipality"} <= await _columns(s, "supplier")
        assert "display_name" in await _columns(s, "mandate")


@pytest.mark.asyncio
async def test_unknown_author_is_seeded():
    from app.dependencies import async_session
    async with async_session() as s:
        row = (await s.execute(text("SELECT kind, display_name, person_id, house FROM author WHERE siop_code = 'S/I'"))).one()
    assert tuple(row) == ("unknown", "SEM INFORMAÇÃO", None, None)


@pytest.mark.asyncio
async def test_person_kinds_need_person_and_matching_house():
    from app.dependencies import async_session
    async with async_session() as s:
        for kind, house in (("deputy", "camara"), ("senator", "camara"), ("bancada", "camara")):
            with pytest.raises(IntegrityError):
                await s.execute(text(
                    "INSERT INTO author (kind, siop_code, display_name, house) VALUES (:k, '999-ck', 'ZZTEST', :h)"
                ), {"k": kind, "h": house})
            await s.rollback()


@pytest.mark.asyncio
async def test_named_constraints_exist():
    from app.dependencies import async_session
    names = {"uq_amendment_code", "ck_amendment_type", "ck_amendment_year", "ck_amendment_synthetic_code",
             "uq_amendment_payment_row_hash", "ck_amendment_payment_type", "ck_amendment_payment_month",
             "ck_author_kind", "ck_author_person", "fk_author_person"}
    async with async_session() as s:
        found = {r[0] for r in await s.execute(text(
            "SELECT conname FROM pg_constraint WHERE conname = ANY(:n)"), {"n": list(names)})}
    assert found == names
