import pytest
from httpx import ASGITransport, AsyncClient
from neo4j import GraphDatabase
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config import settings
from app.dependencies import get_db
from app.main import app

test_engine = create_async_engine(settings.database_url, poolclass=NullPool)
test_session_factory = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)

# Backend API tests seed the v2 sentinel world (tests/v2_sentinels.py: ids in the 9990600 range, names
# starting with ZZTEST) and guard the real rows around it. The legacy deputy-centric sentinels went with
# the legacy tables (P3-7, migration 014).


def _sync_db_url() -> str:
    url = settings.database_url
    for prefix in ("postgresql+asyncpg://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg2://" + url[len(prefix):]
    return url


@pytest.fixture(scope="session")
def v2_world():
    """Seed the v2 sentinel scenario (tests/v2_sentinels.py), refresh the read model, guard real v2 rows."""
    from tests.v2_sentinels import cleanup_v2_sentinels, refresh_read_model, seed_v2_world, snapshot_real_v2

    pg_engine = create_engine(_sync_db_url(), poolclass=NullPool)
    try:
        with pg_engine.begin() as conn:
            cleanup_v2_sentinels(conn)
            before = snapshot_real_v2(conn)
            world = seed_v2_world(conn)
            refresh_read_model(conn)
        yield world
    finally:
        with pg_engine.begin() as conn:
            cleanup_v2_sentinels(conn)
            refresh_read_model(conn)
            after = snapshot_real_v2(conn)
        pg_engine.dispose()
    assert after == before, f"REAL V2 DATA MUTATED by backend tests: {before} -> {after}"


@pytest.fixture(scope="session")
def v2_graph(v2_world):
    """Project the v2 sentinel world into the v2 Neo4j namespace; guard the real v2 graph."""
    from tests.v2_sentinels import cleanup_v2_graph, count_real_v2_graph, seed_v2_graph

    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_user, settings.neo4j_password))
    try:
        with driver.session() as s:
            cleanup_v2_graph(s)
            before = count_real_v2_graph(s)
            seed_v2_graph(s, v2_world)
        yield v2_world
    finally:
        with driver.session() as s:
            cleanup_v2_graph(s)
            after = count_real_v2_graph(s)
        driver.close()
    assert after == before, f"REAL V2 GRAPH MUTATED by backend tests: {before} -> {after}"


@pytest.fixture(scope="module")
def iw(v2_world):
    """The indicator sentinel world on top of the base world, views refreshed; removed afterwards."""
    from tests.indicator_world import cleanup_indicator_world, seed_indicator_world
    from tests.v2_sentinels import refresh_read_model

    engine = create_engine(_sync_db_url(), poolclass=NullPool)
    try:
        with engine.begin() as conn:
            cleanup_indicator_world(conn)
            world = seed_indicator_world(conn)
            refresh_read_model(conn)
        yield world
    finally:
        with engine.begin() as conn:
            cleanup_indicator_world(conn)
            refresh_read_model(conn)
        engine.dispose()


async def override_get_db():
    async with test_session_factory() as session:
        yield session


app.dependency_overrides[get_db] = override_get_db


@pytest.fixture
async def client():
    """HTTP client on the app; the data a test needs comes from `v2_world` / `v2_graph` (or `v2_client`)."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture
async def v2_client(v2_graph):
    """HTTP client with the v2 sentinel world seeded in PostgreSQL and projected into Neo4j."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
