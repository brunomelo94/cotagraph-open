"""Identity context reads (ADR-018, ADR-021, ADR-022 CC-1): the Parlamentares list, person profiles
and same-house peer spending distribution (M3).

A person is listed once across houses; the label, party and UF come from the person's current
mandate (`person_current_mandate`), never from a beneficiary. Unresolved SIOP authors have no
person, so they can never appear here (CC-5) — they are authors (`queries/authors.py`).

Shared rules defined here once and imported elsewhere (ADR-020 §3):
- `PERSON_TOTALS_JOIN`: a person's signed amendment and quota money (unified total, `person_totals`);
- `camara_id_sql`: the Câmara compatibility id of a person (latest Câmara identity);
- `photo_url_sql` / `photo_urls`: the person's official photo URL (ADR-025), one rule for every reader;
- `resolve_camara_id`: `/deputies/{camara_id}` and `deputy_{camara_id}` → person (ADR-022 §5).
"""
from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.queries.entity_ids import author_entity_id, person_entity_id
from app.queries.errors import NotFound

House = Literal["camara", "senado"]
Role = Literal["deputy", "senator"]

ROLE_BY_HOUSE: dict[str, Role] = {"camara": "deputy", "senado": "senator"}


def camara_id_sql(person_expr: str) -> str:
    """SQL scalar: latest (highest) numeric Câmara identity of a person, or NULL (never in the Câmara)."""
    return (
        "(SELECT max(cam_pi.source_id::integer) FROM person_identity cam_pi "
        f"WHERE cam_pi.person_id = {person_expr} AND cam_pi.source = 'camara' "
        "AND cam_pi.source_id ~ '^[0-9]{1,9}$')"
    )


def photo_url_sql(person_expr: str, house_expr: str) -> str:
    """SQL scalar: the person's official photo URL, or NULL. The photo of the identity in the house of the
    current mandate wins (a senator who was a deputy shows the Senado photo); else any house's photo,
    latest identity first. SIOP identities never carry one. Hotlinked by the frontend, never stored as a file."""
    return (
        "(SELECT ph.photo_url FROM person_identity ph "
        f"WHERE ph.person_id = {person_expr} AND ph.photo_url IS NOT NULL "
        f"ORDER BY (ph.source = {house_expr}) DESC, ph.id DESC LIMIT 1)"
    )


async def photo_urls(session: AsyncSession, person_ids: list[int]) -> dict[int, str]:
    """`photo_url_sql` for several people at once (the Neo4j-backed reads, which only know person ids)."""
    if not person_ids:
        return {}
    rows = (await session.execute(text(f"""
        SELECT p.person_id, {photo_url_sql('p.person_id', 'c.house')} AS photo_url
        FROM unnest(CAST(:ids AS integer[])) AS p(person_id)
        LEFT JOIN person_current_mandate c ON c.person_id = p.person_id
    """), {"ids": sorted(set(person_ids))})).all()
    return {r.person_id: r.photo_url for r in rows if r.photo_url}


# One person's signed money: amendments authored by any of the person's authors (both houses) and
# quota expenses of any of the person's mandates (both houses), precomputed in the `person_totals`
# materialised view (migration 013, refreshed and reconciled with the read model). `{p}` is the person
# id expression; the join exposes the alias `pt` (amendment_brl, amendment_count,
# amendment_payment_count, quota_brl, quota_camara_brl, quota_senado_brl, total_brl).
PERSON_TOTALS_JOIN = """
JOIN person_totals pt ON pt.person_id = {p}
"""


class PersonSummary(BaseModel):
    """One Parlamentares list row (CC-1): a person with the current mandate's role, party and UF."""

    person_id: int
    entity_id: str
    camara_id: int | None
    name: str
    role: Role
    house: House
    houses: list[House]
    party: str | None
    uf: str | None
    photo_url: str | None = None
    total_amendments_brl: float
    total_quota_brl: float


class PersonPage(BaseModel):
    total: int
    items: list[PersonSummary]


class DeputyListItem(PersonSummary):
    """`GET /deputies` compatibility row: the legacy `state` key carries the mandate UF."""

    state: str | None


class DeputyPage(BaseModel):
    total: int
    items: list[DeputyListItem]


class MandateOut(BaseModel):
    house: House
    role: Role
    legislature: int
    party: str | None
    uf: str | None
    start_date: date | None
    end_date: date | None
    display_name: str | None


class AuthorRef(BaseModel):
    author_id: int
    entity_id: str
    kind: str
    house: House | None
    siop_code: str | None


class PersonStats(BaseModel):
    total_amendments_brl: float
    amendment_count: int
    amendment_payment_count: int
    total_quota_brl: float
    quota_camara_brl: float
    quota_senado_brl: float
    total_ceap_brl: float  # compatibility alias of total_quota_brl (one Cota parlamentar total, CC-3)
    total_brl: float


class PersonDetail(BaseModel):
    person_id: int
    entity_id: str
    camara_id: int | None
    name: str
    role: Role
    house: House
    houses: list[House]
    party: str | None
    uf: str | None
    state: str | None  # compatibility alias of uf for the legacy deputy detail shape
    photo_url: str | None = None
    mandates: list[MandateOut]
    authors: list[AuthorRef]
    stats: PersonStats


def _summary(r) -> PersonSummary:
    return PersonSummary(
        person_id=r.person_id,
        entity_id=person_entity_id(r.person_id),
        camara_id=r.camara_id,
        name=r.display_name,
        role=ROLE_BY_HOUSE[r.house],
        house=r.house,
        houses=list(r.houses),
        party=r.party,
        uf=r.uf,
        photo_url=r.photo_url,
        total_amendments_brl=float(r.amendment_brl),
        total_quota_brl=float(r.quota_brl),
    )


async def list_people(
    session: AsyncSession,
    *,
    house: House | None = None,
    party: str | None = None,
    uf: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> PersonPage:
    """Parlamentares (deputies + senators), ordered by name then person id; filters on the current mandate."""
    where, params = [], {"limit": limit, "offset": offset}
    for column, value in (("house", house), ("party", party), ("uf", uf)):
        if value:
            where.append(f"c.{column} = :{column}")
            params[column] = value
    where_sql = f"WHERE {' AND '.join(where)}" if where else ""
    total = (await session.execute(
        text(f"SELECT count(*) FROM person_current_mandate c {where_sql}"), params
    )).scalar_one()
    rows = (await session.execute(text(f"""
        SELECT page.*, {camara_id_sql('page.person_id')} AS camara_id,
               {photo_url_sql('page.person_id', 'page.house')} AS photo_url,
               pt.amendment_brl, pt.quota_brl
        FROM (
            SELECT c.person_id, c.display_name, c.house, c.houses, c.party, c.uf
            FROM person_current_mandate c {where_sql}
            ORDER BY c.display_name, c.person_id
            LIMIT :limit OFFSET :offset
        ) page
        {PERSON_TOTALS_JOIN.format(p='page.person_id')}
        ORDER BY page.display_name, page.person_id
    """), params)).all()
    return PersonPage(total=total, items=[_summary(r) for r in rows])


async def resolve_camara_id(session: AsyncSession, camara_id: int) -> int:
    """Câmara compatibility id → person id (ADR-022 §5): a Câmara identity first, then the SIOP-space
    ids the retired pre-v2 deputy table kept for unmerged authors (an author code linked to a person)."""
    person_id = (await session.execute(text("""
        SELECT coalesce(
            (SELECT person_id FROM person_identity WHERE source = 'camara' AND source_id = :cid),
            (SELECT person_id FROM author WHERE siop_code = :cid AND person_id IS NOT NULL ORDER BY id LIMIT 1)
        )
    """), {"cid": str(camara_id)})).scalar_one()
    if person_id is None:
        raise NotFound(f"No deputy found with camara_id={camara_id}")
    return person_id


async def get_person(session: AsyncSession, person_id: int) -> PersonDetail:
    row = (await session.execute(text(f"""
        SELECT c.person_id, c.display_name, c.house, c.houses, c.party, c.uf,
               {camara_id_sql('c.person_id')} AS camara_id,
               {photo_url_sql('c.person_id', 'c.house')} AS photo_url,
               pt.amendment_brl, pt.amendment_count, pt.amendment_payment_count,
               pt.quota_brl, pt.quota_camara_brl, pt.quota_senado_brl
        FROM person_current_mandate c
        {PERSON_TOTALS_JOIN.format(p='c.person_id')}
        WHERE c.person_id = :pid
    """), {"pid": person_id})).first()
    if row is None:
        raise NotFound(f"No person found with person_id={person_id}")
    mandates = (await session.execute(text("""
        SELECT house, legislature, party, uf, start_date, end_date, display_name
        FROM mandate WHERE person_id = :pid
        ORDER BY start_date DESC NULLS LAST, legislature DESC, id DESC
    """), {"pid": person_id})).all()
    authors = (await session.execute(text("""
        SELECT id, kind, house, siop_code FROM author WHERE person_id = :pid ORDER BY house, id
    """), {"pid": person_id})).all()
    amendment_brl, quota_brl = float(row.amendment_brl), float(row.quota_brl)
    return PersonDetail(
        person_id=row.person_id,
        entity_id=person_entity_id(row.person_id),
        camara_id=row.camara_id,
        name=row.display_name,
        role=ROLE_BY_HOUSE[row.house],
        house=row.house,
        houses=list(row.houses),
        party=row.party,
        uf=row.uf,
        state=row.uf,
        photo_url=row.photo_url,
        mandates=[
            MandateOut(house=m.house, role=ROLE_BY_HOUSE[m.house], legislature=m.legislature, party=m.party,
                       uf=m.uf, start_date=m.start_date, end_date=m.end_date, display_name=m.display_name)
            for m in mandates
        ],
        authors=[
            AuthorRef(author_id=a.id, entity_id=author_entity_id(a.id), kind=a.kind, house=a.house,
                      siop_code=a.siop_code)
            for a in authors
        ],
        stats=PersonStats(
            total_amendments_brl=amendment_brl,
            amendment_count=row.amendment_count,
            amendment_payment_count=row.amendment_payment_count,
            total_quota_brl=quota_brl,
            quota_camara_brl=float(row.quota_camara_brl),
            quota_senado_brl=float(row.quota_senado_brl),
            total_ceap_brl=quota_brl,
            total_brl=float(row.amendment_brl + row.quota_brl),
        ),
    )


def as_deputy_page(page: PersonPage) -> DeputyPage:
    return DeputyPage(total=page.total, items=[DeputyListItem(**p.model_dump(), state=p.uf) for p in page.items])


PeerMetric = Literal["amendments", "quota", "total"]
PeerPeriod = Literal["all", "active"]

_PEER_METRIC_COL: dict[PeerMetric, str] = {
    "amendments": "pt.amendment_brl",
    "quota": "pt.quota_brl",
    "total": "pt.total_brl",
}


class PeerPoint(BaseModel):
    person_id: int
    name: str
    party: str | None
    uf: str | None
    brl: float


class PeerDistribution(BaseModel):
    person_id: int
    name: str
    house: House
    metric: PeerMetric
    period: PeerPeriod
    person_is_active: bool
    scope_count: int
    min_brl: float
    p25_brl: float
    median_brl: float
    p75_brl: float
    p90_brl: float
    max_brl: float
    person_brl: float
    percentile: float
    ratio_to_median: float | None
    peers: list[PeerPoint]


def _quantile(sorted_vals: list[float], q: float) -> float:
    """Linearly interpolated quantile matching PostgreSQL percentile_cont."""
    if not sorted_vals:
        return 0.0
    pos = (len(sorted_vals) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = pos - lo
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * frac


def _percentile_rank(sorted_vals: list[float], x: float) -> float:
    n = len(sorted_vals)
    if n == 0:
        return 0.0
    below = sum(1 for v in sorted_vals if v < x)
    equal = sum(1 for v in sorted_vals if v == x)
    return round(((below + 0.5 * equal) / n) * 100.0, 1)


async def peer_distribution(
    session: AsyncSession,
    person_id: int,
    *,
    metric: PeerMetric = "amendments",
    period: PeerPeriod = "all",
) -> PeerDistribution:
    """Same-house peer spending distribution from person_current_mandate + person_totals."""
    col = _PEER_METRIC_COL[metric]
    target = (await session.execute(text(f"""
        SELECT c.person_id, c.display_name, c.house,
               (c.end_date IS NULL OR c.end_date >= CURRENT_DATE) AS is_active,
               {col}::double precision AS brl
        FROM person_current_mandate c
        {PERSON_TOTALS_JOIN.format(p='c.person_id')}
        WHERE c.person_id = :pid
    """), {"pid": person_id})).first()
    if target is None:
        raise NotFound(f"No person found with person_id={person_id}")

    active_clause = "AND (c.end_date IS NULL OR c.end_date >= CURRENT_DATE)" if period == "active" else ""
    rows = (await session.execute(text(f"""
        SELECT c.person_id, c.display_name, c.party, c.uf,
               {col}::double precision AS brl
        FROM person_current_mandate c
        {PERSON_TOTALS_JOIN.format(p='c.person_id')}
        WHERE c.house = :house {active_clause}
        ORDER BY brl ASC, c.person_id ASC
    """), {"house": target.house})).all()

    peers = [
        PeerPoint(
            person_id=r.person_id,
            name=r.display_name,
            party=r.party,
            uf=r.uf,
            brl=float(r.brl),
        )
        for r in rows
    ]
    values = [p.brl for p in peers]
    person_brl = float(target.brl)
    median_brl = _quantile(values, 0.5)
    return PeerDistribution(
        person_id=target.person_id,
        name=target.display_name,
        house=target.house,
        metric=metric,
        period=period,
        person_is_active=bool(target.is_active),
        scope_count=len(peers),
        min_brl=values[0] if values else 0.0,
        p25_brl=_quantile(values, 0.25),
        median_brl=median_brl,
        p75_brl=_quantile(values, 0.75),
        p90_brl=_quantile(values, 0.9),
        max_brl=values[-1] if values else 0.0,
        person_brl=person_brl,
        percentile=_percentile_rank(values, person_brl),
        ratio_to_median=round(person_brl / median_brl, 2) if median_brl > 0 else None,
        peers=peers,
    )
