import pytest
from sqlalchemy import text


@pytest.mark.asyncio
async def test_municipalities_table_dropped():
    from app.dependencies import async_session
    async with async_session() as s:
        result = await s.execute(text("SELECT to_regclass('public.municipalities')"))
        assert result.scalar() is None
