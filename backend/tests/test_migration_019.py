"""Migration 019 (journalism plan PR B3): the materialised view `indicator_inicio_recente` ("Fornecedor com
início de atividade recente", exploration signal S5) on the real opening dates of the Receita Federal registry
(migration 018). Real PostgreSQL; the sentinel world of tests/indicator_world.py (the `rc_*` suppliers, payments
in 2099-03 and a registry opening date 100 / 400 days before) is asserted on exact rows, never on real data.

The rule: a for-profit company (graph-eligible, in the registry with an opening date) whose first amendment or
quota payment month begins on or after the opening month and at most 365 days after the opening date, with at
least R$ 80,000 in payments whose month begins within 365 days of the opening date."""
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text

SENTINEL_SUPPLIERS = "SELECT id FROM supplier WHERE cnpj LIKE '999%' OR natural_key LIKE '%ZZTEST%'"


async def _all(sql: str, **params):
    from app.dependencies import async_session
    async with async_session() as s:
        return (await s.execute(text(sql), params)).mappings().all()


async def _rows() -> dict[int, dict]:
    rows = await _all(f"SELECT * FROM indicator_inicio_recente WHERE supplier_id IN ({SENTINEL_SUPPLIERS})")
    return {r["supplier_id"]: dict(r) for r in rows}


@pytest.mark.asyncio
async def test_the_view_is_a_materialised_view_with_a_unique_row_key_and_the_columns_of_the_indicator():
    kind = (await _all("SELECT relkind::text AS k FROM pg_class WHERE relname = 'indicator_inicio_recente'"))
    assert [r["k"] for r in kind] == ["m"]
    assert (await _all("SELECT 1 FROM pg_indexes WHERE indexname = 'uq_indicator_inicio_recente_row_key'"))
    cols = {r["c"] for r in await _all(
        "SELECT a.attname AS c FROM pg_attribute a WHERE a.attrelid = 'indicator_inicio_recente'::regclass "
        "AND a.attnum > 0 AND NOT a.attisdropped")}
    assert {"row_key", "rank", "supplier_id", "legal_nature_group", "supplier_uf", "opening_date",
            "first_payment_month", "days_to_first_payment", "amendment_brl", "quota_brl", "total_brl",
            "payer_count", "years"} <= cols


@pytest.mark.asyncio
async def test_lists_exactly_the_suppliers_that_open_close_to_their_first_payment(iw):
    assert set(await _rows()) == {iw.suppliers["rc_new"], iw.suppliers["rc_quota"], iw.suppliers["rc_mix"]}


@pytest.mark.asyncio
async def test_an_opening_date_100_days_before_the_first_payment_gives_a_row(iw):
    r = (await _rows())[iw.suppliers["rc_new"]]
    assert (r["opening_date"], r["first_payment_month"], r["days_to_first_payment"]) == (
        date(2098, 11, 21), date(2099, 3, 1), 100)
    assert r["row_key"] == f"supplier_{iw.suppliers['rc_new']}"
    assert (r["legal_nature_group"], r["supplier_uf"], list(r["years"])) == ("for_profit", "BA", [2099])


@pytest.mark.asyncio
async def test_an_opening_date_400_days_before_the_first_payment_gives_no_row(iw):
    assert iw.suppliers["rc_old"] not in await _rows()
    [old] = await _all("SELECT (DATE '2099-03-01' - opening_date) AS days FROM supplier_registry WHERE supplier_id = :s",
                       s=iw.suppliers["rc_old"])
    assert old["days"] == 400


@pytest.mark.asyncio
async def test_money_counts_only_payments_within_365_days_of_the_opening_date(iw):
    """rc_new: R$ 90,000 + 5,000 inside the window (opening 2098-11-21), the R$ 20,000 of 2099-12 outside it."""
    r = (await _rows())[iw.suppliers["rc_new"]]
    assert (r["amendment_brl"], r["quota_brl"], r["total_brl"], r["payer_count"]) == (
        Decimal("95000.00"), Decimal("0.00"), Decimal("95000.00"), 1)


@pytest.mark.asyncio
async def test_amendments_and_quota_add_up_and_leadership_labels_are_not_payers(iw):
    r = (await _rows())[iw.suppliers["rc_mix"]]
    assert (r["amendment_brl"], r["quota_brl"], r["total_brl"]) == (
        Decimal("50000.00"), Decimal("36000.00"), Decimal("86000.00"))
    assert r["payer_count"] == 1                    # the deputy; six leadership labels are not parliamentarians


@pytest.mark.asyncio
async def test_a_quota_only_supplier_takes_its_nature_and_uf_from_the_registry(iw):
    r = (await _rows())[iw.suppliers["rc_quota"]]
    assert (r["legal_nature_group"], r["supplier_uf"]) == ("for_profit", "BA")
    assert (r["amendment_brl"], r["quota_brl"], r["total_brl"], r["payer_count"]) == (
        Decimal("0.00"), Decimal("85000.00"), Decimal("85000.00"), 2)
    assert (r["days_to_first_payment"], list(r["years"])) == (100, [2099])


@pytest.mark.asyncio
async def test_the_80_thousand_threshold_the_nature_and_the_registry_are_required(iw):
    listed = set(await _rows())
    assert iw.suppliers["rc_small"] not in listed       # R$ 70,000 in the first 12 months
    assert iw.suppliers["rc_ngo"] not in listed         # nonprofit
    assert iw.suppliers["rc_noreg"] not in listed       # not in the Receita release
    assert iw.suppliers["rc_before"] not in listed      # paid before it was opened (unreliable opening date)


@pytest.mark.asyncio
async def test_ranked_by_money_in_the_window_and_row_keys_are_unique(iw):
    ranked = sorted((await _rows()).values(), key=lambda r: r["rank"])
    assert [r["supplier_id"] for r in ranked] == [iw.suppliers["rc_new"], iw.suppliers["rc_mix"],
                                                  iw.suppliers["rc_quota"]]
    n = (await _all("SELECT count(*) AS n, count(DISTINCT row_key) AS k, count(DISTINCT rank) AS r "
                    "FROM indicator_inicio_recente"))[0]
    assert n["n"] == n["k"] == n["r"]


@pytest.mark.asyncio
async def test_never_names_an_ineligible_supplier(iw):
    assert (await _all(
        "SELECT count(*) AS n FROM indicator_inicio_recente i JOIN supplier s ON s.id = i.supplier_id "
        "WHERE NOT supplier_graph_eligible(s.kind, s.cnpj)"))[0]["n"] == 0
