"""`/authors` — amendment author pages (ADR-021, ADR-022 CC-5)."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db
from app.queries import amendments, authors
from app.queries.amendments import AmendmentPage, AmendmentType
from app.queries.authors import AuthorDetail
from app.routers.params import IdPath, YearQuery

router = APIRouter(prefix="/authors", tags=["authors"])


@router.get("/{author_id}", response_model=AuthorDetail)
async def get_author(author_id: IdPath, db: AsyncSession = Depends(get_db)):
    return await authors.get_author(db, author_id)


@router.get("/{author_id}/amendments", response_model=AmendmentPage)
async def get_author_amendments(
    author_id: IdPath,
    year: YearQuery = None,
    type: AmendmentType | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    await authors.get_author(db, author_id)
    return await amendments.list_amendments(db, author_id=author_id, year=year or None, type_=type, limit=limit, offset=offset)
