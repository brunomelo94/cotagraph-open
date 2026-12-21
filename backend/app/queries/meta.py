"""Loading platform read model (ADR-019, ADR-022): which data this deployment holds.

The data profile tells the UI which amendment types and periods are loaded (never a hard-coded
year or type list) and the state of every source. Periods come from the facts themselves, via
skip scans on the (type, payment_month) and (house, year) indexes, so they stay exact and cheap
on the full load; the profile and source state come from dataset_partition. Read by
app/routers/meta.py (GET /meta/data-profile, v2 only; ADR-022 §2).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

AMENDMENT_SOURCE = "cgu_amendments"
GRAPH_SOURCE = "v2_graph"


@dataclass(frozen=True)
class AmendmentPeriod:
    type: str
    first_month: date
    last_month: date
    years: tuple[int, ...]


@dataclass(frozen=True)
class QuotaPeriod:
    house: str
    first_year: int
    last_year: int
    years: tuple[int, ...]


@dataclass(frozen=True)
class SourceState:
    source: str
    ok_partitions: tuple[str, ...]      # partitions whose data is live (an ok load exists)
    error_partitions: tuple[str, ...]   # partitions whose newest attempt failed (older data kept)
    profiles: tuple[str, ...]           # profiles of the live loads
    last_ok_at: datetime | None
    last_attempt_at: datetime
    last_status: str


@dataclass(frozen=True)
class DataProfile:
    profile: str | None                 # the amendment profile when every live partition agrees
    profiles: tuple[str, ...]
    amendment_types: tuple[str, ...]    # types with at least one payment row
    amendment_years: tuple[int, ...]
    amendment_periods: tuple[AmendmentPeriod, ...]
    quota_periods: tuple[QuotaPeriod, ...]
    sources: tuple[SourceState, ...]
    graph_profile: str | None = None    # the active v2 graph projection profile when published
    # Calendar years the published graph is limited to (profile graph.window, ADR-022 CC-6); None
    # when the graph holds every year or no windowed projection is published. Never limits any
    # PostgreSQL-backed page.
    graph_window_years: tuple[int, ...] | None = None


# Distinct (type, payment_month) pairs by repeated index descents on
# idx_amendment_payment_type_month: about 5 types x 84 months probes instead of a full scan.
_AMENDMENT_PERIODS = text("""
    WITH RECURSIVE pairs AS (
        (SELECT type, payment_month FROM amendment_payment ORDER BY type, payment_month LIMIT 1)
        UNION ALL
        SELECT n.type, n.payment_month
        FROM pairs p
        CROSS JOIN LATERAL (
            SELECT a.type, a.payment_month FROM amendment_payment a
            WHERE (a.type, a.payment_month) > (p.type, p.payment_month)
            ORDER BY a.type, a.payment_month LIMIT 1
        ) n
    )
    SELECT type, min(payment_month) AS first_month, max(payment_month) AS last_month,
           array_agg(DISTINCT extract(year FROM payment_month)::integer) AS years
    FROM pairs GROUP BY type ORDER BY type
""")

# Distinct (house, year) pairs on idx_quota_expense_house_year.
_QUOTA_PERIODS = text("""
    WITH RECURSIVE pairs AS (
        (SELECT house, year FROM quota_expense ORDER BY house, year LIMIT 1)
        UNION ALL
        SELECT n.house, n.year
        FROM pairs p
        CROSS JOIN LATERAL (
            SELECT q.house, q.year FROM quota_expense q
            WHERE (q.house, q.year) > (p.house, p.year)
            ORDER BY q.house, q.year LIMIT 1
        ) n
    )
    SELECT house, min(year) AS first_year, max(year) AS last_year, array_agg(year ORDER BY year) AS years
    FROM pairs GROUP BY house ORDER BY house
""")

# Per (source, partition): the newest attempt and the newest ok load (whose data is live, since a
# failed replace rolls back). idx_dataset_partition_key covers both DISTINCT ON scans.
_SOURCE_STATES = text("""
    WITH newest AS (
        SELECT DISTINCT ON (source, partition_key) id, source, partition_key, status, loaded_at
        FROM dataset_partition ORDER BY source, partition_key, loaded_at DESC, id DESC
    ), live AS (
        SELECT DISTINCT ON (source, partition_key) source, partition_key, profile, loaded_at
        FROM dataset_partition WHERE status = 'ok' ORDER BY source, partition_key, loaded_at DESC, id DESC
    ), last_attempt AS (
        SELECT DISTINCT ON (source) source, status, loaded_at
        FROM newest ORDER BY source, loaded_at DESC, id DESC
    )
    SELECT la.source,
           coalesce((SELECT array_agg(l.partition_key ORDER BY l.partition_key) FROM live l
                     WHERE l.source = la.source), '{}') AS ok_partitions,
           coalesce((SELECT array_agg(n.partition_key ORDER BY n.partition_key) FROM newest n
                     WHERE n.source = la.source AND n.status = 'error'), '{}') AS error_partitions,
           coalesce((SELECT array_agg(DISTINCT l.profile) FROM live l WHERE l.source = la.source), '{}')
               AS profiles,
           (SELECT max(l.loaded_at) FROM live l WHERE l.source = la.source) AS last_ok_at,
           la.loaded_at AS last_attempt_at,
           la.status AS last_status
    FROM last_attempt la
    ORDER BY la.source
""")


# The window of the newest live graph projection: v2_graph_loader stores it in the run's stats
# (production publishes the single partition key 'projection'); a failed attempt is never live.
_GRAPH_WINDOW_YEARS = text("""
    SELECT (stats -> 'window_years')::text AS window_years
    FROM dataset_partition
    WHERE source = 'v2_graph' AND status = 'ok'
    ORDER BY loaded_at DESC, id DESC
    LIMIT 1
""")


async def amendment_periods(session: AsyncSession) -> tuple[AmendmentPeriod, ...]:
    rows = (await session.execute(_AMENDMENT_PERIODS)).all()
    return tuple(AmendmentPeriod(r.type, r.first_month, r.last_month, tuple(sorted(r.years))) for r in rows)


async def quota_periods(session: AsyncSession) -> tuple[QuotaPeriod, ...]:
    rows = (await session.execute(_QUOTA_PERIODS)).all()
    return tuple(QuotaPeriod(r.house, r.first_year, r.last_year, tuple(r.years)) for r in rows)


async def source_states(session: AsyncSession) -> tuple[SourceState, ...]:
    rows = (await session.execute(_SOURCE_STATES)).all()
    return tuple(
        SourceState(r.source, tuple(r.ok_partitions), tuple(r.error_partitions), tuple(sorted(r.profiles)),
                    r.last_ok_at, r.last_attempt_at, r.last_status)
        for r in rows
    )


async def graph_window_years(session: AsyncSession) -> tuple[int, ...] | None:
    raw = (await session.execute(_GRAPH_WINDOW_YEARS)).scalar_one_or_none()
    years = json.loads(raw) if raw else None
    return tuple(sorted(int(y) for y in years)) if years else None


async def get_data_profile(session: AsyncSession) -> DataProfile:
    periods = await amendment_periods(session)
    sources = await source_states(session)
    amendment_source = next((s for s in sources if s.source == AMENDMENT_SOURCE), None)
    profiles = amendment_source.profiles if amendment_source else ()
    graph_source = next((s for s in sources if s.source == GRAPH_SOURCE), None)
    graph_profiles = graph_source.profiles if graph_source else ()
    return DataProfile(
        profile=profiles[0] if len(profiles) == 1 else None,
        profiles=profiles,
        amendment_types=tuple(p.type for p in periods),
        amendment_years=tuple(sorted({y for p in periods for y in p.years})),
        amendment_periods=periods,
        quota_periods=await quota_periods(session),
        sources=sources,
        graph_profile=graph_profiles[0] if len(graph_profiles) == 1 else None,
        graph_window_years=await graph_window_years(session),
    )
