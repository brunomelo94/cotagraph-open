"""queries/meta.py — the data-profile read model (profile, loaded amendment types, amendment and
quota periods, source state). Real PostgreSQL; sentinel facts in 2099 and 'TEST-' partitions."""
from datetime import date, datetime, timezone

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from tests.conftest import _sync_db_url

_PARTITIONS = [
    # (source, key, profile, status, loaded_at)
    ("cgu_amendments", "TEST-2099", "pix", "ok", datetime(2099, 1, 2, tzinfo=timezone.utc)),
    ("cgu_amendments", "TEST-2098", "pix", "ok", datetime(2099, 1, 1, tzinfo=timezone.utc)),
    ("cgu_amendments", "TEST-2098", "full", "error", datetime(2099, 1, 3, tzinfo=timezone.utc)),
    ("ceaps", "TEST-2099", "full", "ok", datetime(2099, 1, 4, tzinfo=timezone.utc)),
    ("v2_graph", "TEST-projection-a", "free_tier", "ok", datetime(2099, 1, 5, tzinfo=timezone.utc)),
    ("v2_graph", "TEST-projection-b", "free_tier", "error", datetime(2099, 1, 5, tzinfo=timezone.utc)),
]


@pytest.fixture(scope="module")
def sentinel_partitions(v2_world):
    engine = create_engine(_sync_db_url(), poolclass=NullPool)
    with engine.begin() as conn:
        for source, key, profile, status, loaded_at in _PARTITIONS:
            conn.execute(text(
                "INSERT INTO dataset_partition (source, partition_key, loaded_at, source_rows, persisted_rows, "
                "profile, status) VALUES (:s, :k, :t, 1, :p, :prof, :st)"
            ), {"s": source, "k": key, "t": loaded_at, "p": 1 if status == "ok" else 0, "prof": profile, "st": status})
    try:
        yield
    finally:
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM dataset_partition WHERE partition_key LIKE 'TEST-%'"))
        engine.dispose()


async def _profile():
    from app.dependencies import async_session
    from app.queries.meta import get_data_profile
    async with async_session() as s:
        return await get_data_profile(s)


@pytest.mark.asyncio
async def test_amendment_types_and_periods_come_from_the_facts(v2_world):
    profile = await _profile()
    by_type = {p.type: p for p in profile.amendment_periods}
    assert {"bancada", "finalidade_definida", "transferencia_especial"} <= set(profile.amendment_types)
    assert profile.amendment_types == tuple(sorted(by_type))
    assert 2099 in profile.amendment_years
    especiais = by_type["transferencia_especial"]
    assert especiais.last_month >= date(2099, 7, 1) and 2099 in especiais.years
    assert by_type["bancada"].years[-1] == 2099
    for period in profile.amendment_periods:
        assert period.first_month <= period.last_month
        assert period.years == tuple(sorted(set(period.years)))
        assert period.years[0] == period.first_month.year and period.years[-1] == period.last_month.year


@pytest.mark.asyncio
async def test_quota_periods_by_house(v2_world):
    profile = await _profile()
    by_house = {p.house: p for p in profile.quota_periods}
    assert set(by_house) == {"camara", "senado"}
    for period in by_house.values():
        assert period.last_year == 2099 and period.years[-1] == 2099
        assert period.first_year == period.years[0]


@pytest.mark.asyncio
async def test_periods_match_a_plain_group_by(v2_world):
    """The skip-scan queries return exactly what a full GROUP BY returns."""
    from app.dependencies import async_session
    async with async_session() as s:
        types = (await s.execute(text(
            "SELECT type, min(payment_month), max(payment_month), "
            "array_agg(DISTINCT extract(year FROM payment_month)::int) FROM amendment_payment GROUP BY type"
        ))).all()
        houses = (await s.execute(text(
            "SELECT house, min(year), max(year), array_agg(DISTINCT year) FROM quota_expense GROUP BY house"
        ))).all()
    profile = await _profile()
    assert {(p.type, p.first_month, p.last_month, p.years) for p in profile.amendment_periods} == {
        (t, lo, hi, tuple(sorted(ys))) for t, lo, hi, ys in types}
    assert {(p.house, p.first_year, p.last_year, p.years) for p in profile.quota_periods} == {
        (h, lo, hi, tuple(sorted(ys))) for h, lo, hi, ys in houses}


@pytest.mark.asyncio
async def test_source_state_and_profile(sentinel_partitions):
    profile = await _profile()
    sources = {s.source: s for s in profile.sources}
    cgu = sources["cgu_amendments"]
    assert {"TEST-2099", "TEST-2098"} <= set(cgu.ok_partitions)        # 2098's last ok load is still live
    assert "TEST-2098" in cgu.error_partitions                           # but its newest attempt failed
    assert "pix" in cgu.profiles
    assert cgu.last_attempt_at >= datetime(2099, 1, 3, tzinfo=timezone.utc)
    assert cgu.last_ok_at >= datetime(2099, 1, 2, tzinfo=timezone.utc)
    assert "pix" in profile.profiles
    assert profile.profile == (profile.profiles[0] if len(profile.profiles) == 1 else None)
    ceaps = sources["ceaps"]
    assert "TEST-2099" in ceaps.ok_partitions and "TEST-2099" not in ceaps.error_partitions
    graph = sources["v2_graph"]
    assert "TEST-projection-a" in graph.ok_partitions and "TEST-projection-b" in graph.error_partitions
    # Equal loaded_at across partitions breaks ties deterministically by id DESC (latest row is 'error')
    assert graph.last_status == "error"
    assert "free_tier" in graph.profiles
    assert profile.graph_profile == (graph.profiles[0] if len(graph.profiles) == 1 else None)


@pytest.fixture
def windowed_graph_partitions(v2_world):
    """Two sentinel graph projections: an older windowed one and a newer unwindowed one."""
    engine = create_engine(_sync_db_url(), poolclass=NullPool)
    rows = [
        # (key, loaded_at, stats): a published v2 graph stores its window in stats.window_years
        ("TEST-projection-w1", datetime(2099, 6, 1, tzinfo=timezone.utc), '{"window_years": [2098, 2099]}'),
        ("TEST-projection-w2", datetime(2099, 6, 2, tzinfo=timezone.utc), '{"window_years": null}'),
    ]
    with engine.begin() as conn:
        for key, loaded_at, stats in rows:
            conn.execute(text(
                "INSERT INTO dataset_partition (source, partition_key, loaded_at, source_rows, persisted_rows, "
                "profile, status, stats) VALUES ('v2_graph', :k, :t, 1, 1, 'free_tier', 'ok', CAST(:st AS jsonb))"
            ), {"k": key, "t": loaded_at, "st": stats})
    try:
        yield engine
    finally:
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM dataset_partition WHERE partition_key LIKE 'TEST-%'"))
        engine.dispose()


@pytest.mark.asyncio
async def test_graph_window_years_come_from_the_newest_published_projection(windowed_graph_partitions):
    engine = windowed_graph_partitions
    # Newest ok projection has no window -> the graph shows every year.
    assert (await _profile()).graph_window_years is None
    # A newer windowed projection is the one the graph reflects.
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO dataset_partition (source, partition_key, loaded_at, source_rows, persisted_rows, "
            "profile, status, stats) VALUES ('v2_graph', 'TEST-projection-w3', :t, 1, 1, 'free_tier', 'ok', "
            "CAST('{\"window_years\": [2099]}' AS jsonb))"
        ), {"t": datetime(2099, 6, 3, tzinfo=timezone.utc)})
    assert (await _profile()).graph_window_years == (2099,)
    # A failed newer attempt does not change what is live.
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO dataset_partition (source, partition_key, loaded_at, source_rows, persisted_rows, "
            "profile, status, stats) VALUES ('v2_graph', 'TEST-projection-w4', :t, 1, 0, 'free_tier', 'error', "
            "CAST('{\"window_years\": [1999]}' AS jsonb))"
        ), {"t": datetime(2099, 6, 4, tzinfo=timezone.utc)})
    assert (await _profile()).graph_window_years == (2099,)
