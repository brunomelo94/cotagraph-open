"""Migration 013 (P3-5 m2): person_totals, the one home of a person's signed amendment and quota money
(both houses), read by the Parlamentares list, person profiles and people search instead of
per-row laterals. Real PostgreSQL, sentinel scenario from tests/v2_sentinels.py."""
from decimal import Decimal

import pytest
from sqlalchemy import text


async def _all(sql: str, **params):
    from app.dependencies import async_session
    async with async_session() as s:
        return (await s.execute(text(sql), params)).mappings().all()


@pytest.mark.asyncio
async def test_person_totals_is_a_materialised_view_with_a_unique_key():
    rows = await _all("SELECT relkind::text AS k FROM pg_class WHERE relname = 'person_totals'")
    assert [r["k"] for r in rows] == ["m"]
    idx = await _all("SELECT indexname FROM pg_indexes WHERE tablename = 'person_totals'")
    assert "uq_person_totals_person" in {r["indexname"] for r in idx}


@pytest.mark.asyncio
async def test_person_totals_sentinel_values(v2_world):
    w = v2_world
    rows = {r["person_id"]: r for r in await _all(
        "SELECT * FROM person_totals WHERE person_id = ANY(:ids)", ids=list(w.persons.values()))}
    expected = {  # (amendment, amendments, payments, quota, camara, senado, expenses)
        "dep": (Decimal("1000000.00"), 1, 1, Decimal("250.00"), Decimal("250.00"), Decimal("0"), 2),
        "sen": (Decimal("249900.00"), 1, 2, Decimal("1234.56"), Decimal("0"), Decimal("1234.56"), 1),
        "cross": (Decimal("95000.00"), 2, 2, Decimal("299.99"), Decimal("0"), Decimal("299.99"), 2),
    }
    for key, (am, n_am, n_pay, q, qc, qs, n_q) in expected.items():
        r = rows[w.persons[key]]
        assert (r["amendment_brl"], r["amendment_count"], r["amendment_payment_count"]) == (am, n_am, n_pay)
        assert (r["quota_brl"], r["quota_camara_brl"], r["quota_senado_brl"], r["quota_expense_count"]) == (
            q, qc, qs, n_q)
        assert r["total_brl"] == am + q


@pytest.mark.asyncio
async def test_person_totals_reconcile_with_the_v2_facts(v2_world):
    """Every person has one row; the money equals the facts of person authors and mandates."""
    r = (await _all("""
        SELECT (SELECT count(*) FROM person_totals) AS rows, (SELECT count(*) FROM person) AS persons,
               (SELECT coalesce(sum(amendment_brl), 0) FROM person_totals) AS mv_amendment,
               (SELECT coalesce(sum(ap.value_brl), 0) FROM amendment_payment ap JOIN amendment a ON a.id = ap.amendment_id
                JOIN author au ON au.id = a.author_id WHERE au.person_id IS NOT NULL) AS facts_amendment,
               (SELECT coalesce(sum(quota_brl), 0) FROM person_totals) AS mv_quota,
               (SELECT coalesce(sum(net_brl), 0) FROM quota_expense WHERE mandate_id IS NOT NULL) AS facts_quota
    """))[0]
    assert r["rows"] == r["persons"]
    assert r["mv_amendment"] == r["facts_amendment"]
    assert r["mv_quota"] == r["facts_quota"]
