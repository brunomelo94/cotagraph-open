"""`/stats/summary` and `/stats/timeline` — dashboard headline and timeline numbers (`queries/stats.py`)."""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db
from app.queries import stats
from app.queries.stats import StatsSummary, StatsTimeline

router = APIRouter(prefix="/stats", tags=["stats"])


@router.get("/summary", response_model=StatsSummary)
async def stats_summary(db: AsyncSession = Depends(get_db)):
    return await stats.summary(db)


@router.get("/timeline", response_model=StatsTimeline)
async def stats_timeline(db: AsyncSession = Depends(get_db)):
    return await stats.timeline(db)
