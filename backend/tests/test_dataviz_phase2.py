"""Backend tests for Phase 2 editorial data-visualization endpoints (timeline & peer distribution).

Real PostgreSQL, no mocks (ADR-009, testing_strategy.md). Every assertion derives expected values
from the v2 sentinel world (or independent SQL over PostgreSQL) so tests pass on both an empty
migrated database and a populated real dataset.
"""
from __future__ import annotations

import pytest
from sqlalchemy import text

from app.dependencies import async_session
from app.queries.people import PeerDistribution
from app.queries.stats import StatsTimeline


async def _get(client, path: str, **params):
    response = await client.get(path, params=params)
    assert response.status_code == 200, response.text
    return response.json()


# --- GET /api/v1/stats/timeline --------------------------------------------------------------------

async def test_stats_timeline_contract_and_sentinel_year(v2_client, v2_world):
    timeline = StatsTimeline.model_validate(await _get(v2_client, "/api/v1/stats/timeline"))

    # Sentinel 2099 amendment payments: all types, estorno (-100) netted, unresolved + bancada included.
    y2099 = next(y for y in timeline.amendment_years if y.year == 2099)
    assert y2099.by_type.finalidade_definida == pytest.approx(1_030_000.0)
    assert y2099.by_type.transferencia_especial == pytest.approx(324_900.0)
    assert y2099.by_type.bancada == pytest.approx(500_000.0)
    assert y2099.by_type.comissao == pytest.approx(0.0)
    assert y2099.by_type.relator == pytest.approx(0.0)
    assert y2099.total_brl == pytest.approx(1_854_900.0)
    assert y2099.last_month == "2099-08-01"
    assert y2099.partial is True

    # Sentinel 2099 quota expenses: Câmara + Senado net of refunds (-50), including leadership row (+10).
    q2099 = next(y for y in timeline.quota_years if y.year == 2099)
    assert q2099.camara_brl == pytest.approx(260.0)
    assert q2099.senado_brl == pytest.approx(1_534.55)
    assert q2099.total_brl == pytest.approx(1_794.55)
    assert q2099.last_month == 3
    assert q2099.partial is True

    # Years are strictly ascending and non-latest years are never marked partial.
    am_years = [y.year for y in timeline.amendment_years]
    qt_years = [y.year for y in timeline.quota_years]
    assert am_years == sorted(am_years)
    assert qt_years == sorted(qt_years)
    assert all(not y.partial for y in timeline.amendment_years[:-1])
    assert all(not y.partial for y in timeline.quota_years[:-1])

    # Cross-check totals against independent SQL on the database.
    async with async_session() as s:
        am_sum = float((await s.execute(text("SELECT coalesce(sum(value_brl), 0) FROM amendment_payment"))).scalar_one())
        qt_sum = float((await s.execute(text("SELECT coalesce(sum(net_brl), 0) FROM quota_expense"))).scalar_one())
    assert sum(y.total_brl for y in timeline.amendment_years) == pytest.approx(am_sum)
    assert sum(y.total_brl for y in timeline.quota_years) == pytest.approx(qt_sum)


# --- GET /api/v1/people/{person_id}/peer-distribution ----------------------------------------------

@pytest.mark.parametrize("metric,col", [
    ("amendments", "amendment_brl"),
    ("quota", "quota_brl"),
    ("total", "total_brl"),
])
@pytest.mark.parametrize("period", ["all", "active"])
async def test_peer_distribution_matches_independent_sql(v2_client, v2_world, metric, col, period):
    pid = v2_world.persons["cross"]
    body = await _get(
        v2_client,
        f"/api/v1/people/{pid}/peer-distribution",
        metric=metric,
        period=period,
    )
    dist = PeerDistribution.model_validate(body)

    assert dist.person_id == pid
    assert dist.house == "senado"
    assert dist.metric == metric
    assert dist.period == period
    assert dist.person_is_active is True

    active_clause = "AND (c.end_date IS NULL OR c.end_date >= CURRENT_DATE)" if period == "active" else ""
    async with async_session() as s:
        rows = (await s.execute(text(f"""
            SELECT c.person_id, c.display_name, c.party, c.uf, pt.{col}::double precision AS brl
            FROM person_current_mandate c
            JOIN person_totals pt ON pt.person_id = c.person_id
            WHERE c.house = 'senado' {active_clause}
            ORDER BY pt.{col} ASC, c.person_id ASC
        """))).all()

    assert dist.scope_count == len(rows) == len(dist.peers)
    assert [p.person_id for p in dist.peers] == [r.person_id for r in rows]
    assert dist.min_brl <= dist.p25_brl <= dist.median_brl <= dist.p75_brl <= dist.p90_brl <= dist.max_brl
    assert 0.0 <= dist.percentile <= 100.0

    # Cross-house senator totals combine Câmara + Senado money.
    expected_person = {"amendments": 95_000.0, "quota": 299.99, "total": 95_299.99}[metric]
    assert dist.person_brl == pytest.approx(expected_person)
    if dist.median_brl > 0:
        assert dist.ratio_to_median == pytest.approx(round(dist.person_brl / dist.median_brl, 2))
    else:
        assert dist.ratio_to_median is None


async def test_peer_distribution_isolates_houses(v2_client, v2_world):
    dep_id = v2_world.persons["dep"]
    sen_id = v2_world.persons["sen"]
    cross_id = v2_world.persons["cross"]

    camara = PeerDistribution.model_validate(
        await _get(v2_client, f"/api/v1/people/{dep_id}/peer-distribution")
    )
    senado = PeerDistribution.model_validate(
        await _get(v2_client, f"/api/v1/people/{sen_id}/peer-distribution")
    )

    camara_ids = {p.person_id for p in camara.peers}
    senado_ids = {p.person_id for p in senado.peers}
    assert dep_id in camara_ids
    assert sen_id not in camara_ids
    assert cross_id not in camara_ids  # current mandate is Senado
    assert sen_id in senado_ids
    assert cross_id in senado_ids
    assert dep_id not in senado_ids


@pytest.mark.parametrize("path,params,status", [
    ("/api/v1/people/2147483000/peer-distribution", {}, 404),
    ("/api/v1/people/0/peer-distribution", {}, 422),
    ("/api/v1/people/99999999999/peer-distribution", {}, 422),
    ("/api/v1/people/1/peer-distribution", {"metric": "invalid"}, 422),
    ("/api/v1/people/1/peer-distribution", {"period": "invalid"}, 422),
])
async def test_peer_distribution_error_codes(v2_client, v2_world, path, params, status):
    response = await v2_client.get(path, params=params)
    assert response.status_code == status
