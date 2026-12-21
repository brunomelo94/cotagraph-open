"""`/meta/data-profile` — which data this deployment holds (ADR-019, ADR-022 §2)."""
from dataclasses import asdict

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db
from app.queries.meta import DataProfile, get_data_profile

router = APIRouter(prefix="/meta", tags=["meta"])


@router.get("/data-profile", response_model=DataProfile)
async def data_profile(db: AsyncSession = Depends(get_db)):
    return asdict(await get_data_profile(db))
