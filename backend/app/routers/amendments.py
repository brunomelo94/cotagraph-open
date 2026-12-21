"""`/amendments` — one amendment with its payments summary, convênios and official-portal links (ADR-023)."""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db
from app.queries import amendments
from app.queries.amendments import AmendmentDetail
from app.routers.params import AmendmentCodePath

router = APIRouter(prefix="/amendments", tags=["amendments"])


@router.get("/{code}", response_model=AmendmentDetail)
async def get_amendment(code: AmendmentCodePath, db: AsyncSession = Depends(get_db)):
    return await amendments.get_amendment(db, code)
