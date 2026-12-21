"""`/search` — universal typed search (ADR-006, ADR-014): people, non-person authors and suppliers
(`queries/search.py`)."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db
from app.queries import search as search_queries

router = APIRouter(prefix="/search", tags=["search"])


@router.get("")
async def search(
    q: str = Query(min_length=1, max_length=200),
    limit: int = Query(default=20, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
):
    """Typed search, ordered by money within type."""
    return await search_queries.search(db, q, limit)
