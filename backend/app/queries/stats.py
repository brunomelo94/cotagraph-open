"""Dashboard numbers on v2 (ADR-022): headline totals and historical macro timeline.

Headline money comes from `supplier_totals`, whose sums the read-model refresh reconciles with the
facts on every v2 load. Macro timeline aggregates yearly amendment payments by type and net quota by
house directly from `amendment_payment` and `quota_expense`. Field names keep the legacy summary keys
(`total_deputies`, `total_beneficiaries`, `total_ceap_brl`) next to the v2 ones.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.queries.meta import amendment_periods


class StatsSummary(BaseModel):
    total_people: int                 # Parlamentares: every person with a mandate (CC-1)
    total_deputies: int               # people whose current mandate is in the Câmara
    total_senators: int               # people whose current mandate is in the Senado
    total_suppliers: int              # every supplier with v2 money
    total_beneficiaries: int          # suppliers that received amendment money (legacy meaning)
    total_amendments_brl: float
    total_quota_brl: float            # one Cota parlamentar total, líquido (CC-3)
    quota_camara_brl: float
    quota_senado_brl: float
    total_ceap_brl: float             # compatibility alias of total_quota_brl
    latest_amendment_year: int | None
    last_sync_at: datetime | None     # newest successful v2 partition load


_SUMMARY = text("""
    SELECT (SELECT count(*) FROM person_current_mandate) AS people,
           (SELECT count(*) FROM person_current_mandate WHERE house = 'camara') AS deputies,
           (SELECT count(*) FROM person_current_mandate WHERE house = 'senado') AS senators,
           count(*) AS suppliers,
           count(*) FILTER (WHERE amendment_payment_count > 0) AS beneficiaries,
           coalesce(sum(amendment_brl), 0) AS amendment_brl,
           coalesce(sum(quota_brl), 0) AS quota_brl,
           coalesce(sum(quota_camara_brl), 0) AS quota_camara_brl,
           coalesce(sum(quota_senado_brl), 0) AS quota_senado_brl,
           (SELECT max(loaded_at) FROM dataset_partition WHERE status = 'ok') AS last_sync_at
    FROM supplier_totals
""")


async def summary(session: AsyncSession) -> StatsSummary:
    r = (await session.execute(_SUMMARY)).one()
    years = [y for p in await amendment_periods(session) for y in p.years]
    quota = float(r.quota_brl)
    return StatsSummary(
        total_people=r.people,
        total_deputies=r.deputies,
        total_senators=r.senators,
        total_suppliers=r.suppliers,
        total_beneficiaries=r.beneficiaries,
        total_amendments_brl=float(r.amendment_brl),
        total_quota_brl=quota,
        quota_camara_brl=float(r.quota_camara_brl),
        quota_senado_brl=float(r.quota_senado_brl),
        total_ceap_brl=quota,
        latest_amendment_year=max(years) if years else None,
        last_sync_at=r.last_sync_at,
    )


class AmendmentTypesByYear(BaseModel):
    finalidade_definida: float = 0.0
    transferencia_especial: float = 0.0
    bancada: float = 0.0
    comissao: float = 0.0
    relator: float = 0.0


class TimelineAmendmentYear(BaseModel):
    year: int
    by_type: AmendmentTypesByYear
    total_brl: float
    last_month: str | None = None
    partial: bool = False


class TimelineQuotaYear(BaseModel):
    year: int
    camara_brl: float
    senado_brl: float
    total_brl: float
    last_month: int | None = None
    partial: bool = False


class StatsTimeline(BaseModel):
    amendment_years: list[TimelineAmendmentYear]
    quota_years: list[TimelineQuotaYear]


_AMENDMENT_TIMELINE = text("""
    SELECT extract(year FROM payment_month)::integer AS year,
           type,
           coalesce(sum(value_brl), 0) AS total_brl,
           max(payment_month) AS last_month
    FROM amendment_payment
    GROUP BY 1, 2
    ORDER BY 1, 2
""")

_QUOTA_TIMELINE = text("""
    SELECT year,
           house,
           coalesce(sum(net_brl), 0) AS total_brl,
           max(month) AS last_month
    FROM quota_expense
    GROUP BY 1, 2
    ORDER BY 1, 2
""")


async def timeline(session: AsyncSession) -> StatsTimeline:
    """Yearly amendment payments by type and yearly net quota by house (signed líquido BRL)."""
    am_rows = (await session.execute(_AMENDMENT_TIMELINE)).all()
    qt_rows = (await session.execute(_QUOTA_TIMELINE)).all()

    am_by_year: dict[int, dict[str, Decimal]] = defaultdict(dict)
    am_last_month: dict[int, date] = {}
    for r in am_rows:
        am_by_year[r.year][r.type] = Decimal(r.total_brl)
        if r.last_month is not None and (r.year not in am_last_month or r.last_month > am_last_month[r.year]):
            am_last_month[r.year] = r.last_month

    sorted_am_years = sorted(am_by_year)
    latest_am_year = sorted_am_years[-1] if sorted_am_years else None
    amendment_years = []
    for y in sorted_am_years:
        types = am_by_year[y]
        total = sum(types.values(), Decimal(0))
        last_m = am_last_month.get(y)
        amendment_years.append(
            TimelineAmendmentYear(
                year=y,
                by_type=AmendmentTypesByYear(**{k: float(v) for k, v in types.items()}),
                total_brl=float(total),
                last_month=last_m.isoformat() if last_m else None,
                partial=(y == latest_am_year and last_m is not None and last_m.month < 12),
            )
        )

    qt_by_year: dict[int, dict[str, Decimal]] = defaultdict(dict)
    qt_last_month: dict[int, int] = {}
    for r in qt_rows:
        qt_by_year[r.year][r.house] = Decimal(r.total_brl)
        if r.last_month is not None and (r.year not in qt_last_month or r.last_month > qt_last_month[r.year]):
            qt_last_month[r.year] = int(r.last_month)

    sorted_qt_years = sorted(qt_by_year)
    latest_qt_year = sorted_qt_years[-1] if sorted_qt_years else None
    quota_years = []
    for y in sorted_qt_years:
        houses = qt_by_year[y]
        camara = houses.get("camara", Decimal(0))
        senado = houses.get("senado", Decimal(0))
        last_m = qt_last_month.get(y)
        quota_years.append(
            TimelineQuotaYear(
                year=y,
                camara_brl=float(camara),
                senado_brl=float(senado),
                total_brl=float(camara + senado),
                last_month=last_m,
                partial=(y == latest_qt_year and last_m is not None and last_m < 12),
            )
        )

    return StatsTimeline(amendment_years=amendment_years, quota_years=quota_years)
