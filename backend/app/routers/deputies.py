"""`/deputies` — Câmara compatibility aliases (ADR-022 §5, CC-1): the list is the Parlamentares
list in the deputy-list shape and a Câmara id resolves to its person (`queries/people.py`)."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db
from app.queries import amendments, people, quota
from app.queries.amendments import AmendmentType
from app.routers.params import IdPath, YearQuery

router = APIRouter(prefix="/deputies", tags=["deputies"])


@router.get("")
async def list_deputies(
    party: str | None = None,
    state: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    page = await people.list_people(db, party=party, uf=state, limit=limit, offset=offset)
    return people.as_deputy_page(page)


@router.get("/{camara_id}")
async def get_deputy(camara_id: IdPath, db: AsyncSession = Depends(get_db)):
    return await people.get_person(db, await people.resolve_camara_id(db, camara_id))


@router.get("/{camara_id}/amendments")
async def get_deputy_amendments(
    camara_id: IdPath,
    year: YearQuery = None,
    type: AmendmentType | None = Query(default=None, description="Amendment type slug"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    person_id = await people.resolve_camara_id(db, camara_id)
    return await amendments.list_amendments(
        db, person_id=person_id, year=year or None, type_=type, limit=limit, offset=offset
    )


@router.get("/{camara_id}/ceap")
async def get_deputy_ceap(camara_id: IdPath, year: YearQuery = None, db: AsyncSession = Depends(get_db)):
    return await quota.person_quota(db, await people.resolve_camara_id(db, camara_id), year or None)
