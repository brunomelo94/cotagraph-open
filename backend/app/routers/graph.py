"""`/graph` — top spenders and bounded one-hop expansion over the v2 projection (`queries/graph.py`)."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db, get_neo4j
from app.queries import graph
from app.queries.entity_ids import parse_entity_id
from app.queries.graph import SpenderScope
from app.routers.params import YearQuery

router = APIRouter(prefix="/graph", tags=["graph"])


@router.get("/top-spenders")
async def top_spenders(
    year: YearQuery = None,
    limit: int = Query(default=20, ge=1, le=50),
    scope: SpenderScope = Query(default="people", description="people, or all graph payers"),
    db: AsyncSession = Depends(get_db),
    neo4j=Depends(get_neo4j),
):
    return await graph.top_spenders(db, neo4j, year=year or None, limit=limit, scope=scope)


@router.get("/expand/{entity_id}")
async def expand(
    entity_id: str,
    limit: int = Query(default=10, ge=1, le=50),
    edge_type: str = Query(default="all", pattern="^(amendment|quota|ceap|all)$"),
    max_payers: int | None = Query(default=None, ge=1),
    db: AsyncSession = Depends(get_db),
    neo4j=Depends(get_neo4j),
):
    """One hop from a centre, aggregated per neighbour, capped by value (`limit` = neighbours).
    `quota` and `ceap` are aliases (`ceap` is the deprecated name of the quota edge)."""
    ref = parse_entity_id(entity_id)
    edge = "quota" if edge_type == "ceap" else edge_type
    return await graph.expand(db, neo4j, ref, limit=limit, edge_type=edge, max_payers=max_payers)
