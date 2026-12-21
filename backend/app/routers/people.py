"""`/people` — the Parlamentares list, person profiles, and same-house peer distribution (ADR-022 CC-1, M3)."""
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db
from app.queries import amendments, people, quota
from app.queries.amendments import AmendmentPage, AmendmentType
from app.queries.people import PeerDistribution, PeerMetric, PeerPeriod, PersonDetail, PersonPage
from app.queries.quota import QuotaBreakdown
from app.routers.params import IdPath, YearQuery

router = APIRouter(prefix="/people", tags=["people"])


@router.get("", response_model=PersonPage)
async def list_people(
    house: Literal["camara", "senado"] | None = None,
    party: str | None = None,
    uf: str | None = Query(default=None, min_length=2, max_length=2),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    return await people.list_people(db, house=house, party=party, uf=uf, limit=limit, offset=offset)


@router.get("/{person_id}", response_model=PersonDetail)
async def get_person(person_id: IdPath, db: AsyncSession = Depends(get_db)):
    return await people.get_person(db, person_id)


@router.get("/{person_id}/amendments", response_model=AmendmentPage)
async def get_person_amendments(
    person_id: IdPath,
    year: YearQuery = None,
    type: AmendmentType | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    await people.get_person(db, person_id)  # 404 for an unknown person
    return await amendments.list_amendments(db, person_id=person_id, year=year or None, type_=type, limit=limit, offset=offset)


@router.get("/{person_id}/quota", response_model=QuotaBreakdown)
async def get_person_quota(person_id: IdPath, year: YearQuery = None, db: AsyncSession = Depends(get_db)):
    await people.get_person(db, person_id)
    return await quota.person_quota(db, person_id, year or None)


@router.get("/{person_id}/peer-distribution", response_model=PeerDistribution)
async def get_person_peer_distribution(
    person_id: IdPath,
    metric: PeerMetric = "amendments",
    period: PeerPeriod = "all",
    db: AsyncSession = Depends(get_db),
):
    return await people.peer_distribution(db, person_id, metric=metric, period=period)
