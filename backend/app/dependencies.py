import asyncio
import logging
import time
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager

import sqlalchemy
import sqlalchemy.exc
from asyncpg.exceptions import CannotConnectNowError
from neo4j import AsyncGraphDatabase
from neo4j.exceptions import DriverError, Neo4jError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings

engine = create_async_engine(settings.database_url, echo=False)
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

neo4j_driver = AsyncGraphDatabase.driver(
    settings.neo4j_uri,
    auth=(settings.neo4j_user, settings.neo4j_password),
)


async def get_db() -> AsyncGenerator[AsyncSession]:
    async with async_session() as session:
        yield session


async def get_neo4j():
    async with neo4j_driver.session() as session:
        yield session


logger = logging.getLogger("app.startup")


def is_transient_neo4j_error(exc: BaseException) -> bool:
    """Neo4j not accepting Bolt yet (ServiceUnavailable) or still starting its database (TransientError)."""
    return isinstance(exc, (DriverError, Neo4jError)) and exc.is_retryable()


def is_transient_postgres_error(exc: BaseException) -> bool:
    """PostgreSQL refusing connections or still starting up (57P03); auth and SQL errors are not transient."""
    transient = (OSError, CannotConnectNowError, sqlalchemy.exc.OperationalError, sqlalchemy.exc.InterfaceError)
    chain: list[BaseException] = []
    cause: BaseException | None = exc
    while cause is not None and all(cause is not c for c in chain):
        chain.append(cause)
        cause = getattr(cause, "orig", None) or cause.__cause__
    # When the server answered, its SQLSTATE decides: only "starting up" (57P03) and connection
    # exceptions (class 08) are transient. SQLAlchemy 2.1 wraps auth errors (28P01) in OperationalError too.
    for c in chain:
        sqlstate = getattr(c, "sqlstate", None)
        if isinstance(sqlstate, str):
            return sqlstate == "57P03" or sqlstate.startswith("08")
    return any(isinstance(c, transient) for c in chain)


async def wait_until_ready(
    name: str,
    check: Callable[[], Awaitable[object]],
    *,
    is_transient: Callable[[BaseException], bool],
    timeout: float,
    first_delay: float = 1.0,
    max_delay: float = 10.0,
    sleep: Callable[[float], Awaitable[object]] = asyncio.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """Run `check` until it succeeds, retrying transient errors with capped exponential backoff.

    A `timeout` <= 0 waits without a deadline; a positive one gives up (re-raising the last error)
    once that many seconds have passed. A non-transient error (bad password, bug) is raised at once.
    Logs one warning per failed attempt.
    """
    deadline = clock() + timeout if timeout > 0 else None
    delay = first_delay
    attempt = 0
    while True:
        attempt += 1
        try:
            await check()
        except Exception as exc:
            if not is_transient(exc):
                raise
            wait = min(delay, max_delay)
            if deadline is not None:
                remaining = deadline - clock()
                if remaining <= 0:
                    logger.error("%s still not ready after %d attempts (%.0fs); giving up", name, attempt, timeout)
                    raise
                wait = min(wait, remaining)
            logger.warning(
                "%s not ready (attempt %d: %s: %s); retrying in %.1fs",
                name, attempt, type(exc).__name__, exc, wait,
            )
            await sleep(wait)
            delay = min(delay * 2, max_delay)
        else:
            if attempt > 1:
                logger.warning("%s ready after %d attempts", name, attempt)
            return


async def _check_neo4j() -> None:
    async with neo4j_driver.session() as session:
        await session.run("RETURN 1")


async def _check_postgres() -> None:
    async with engine.begin() as conn:
        await conn.execute(sqlalchemy.text("SELECT 1"))


@asynccontextmanager
async def lifespan_connections():
    """Wait for both databases on startup (unbounded retry by default), close on shutdown.

    Compose `depends_on: service_healthy` orders a normal `docker compose up`, but after a host
    reboot Docker restarts containers without it, and the Neo4j healthcheck probes HTTP, not Bolt.
    """
    timeout = settings.startup_wait_seconds
    await wait_until_ready("Neo4j", _check_neo4j, is_transient=is_transient_neo4j_error, timeout=timeout)
    await wait_until_ready("PostgreSQL", _check_postgres, is_transient=is_transient_postgres_error, timeout=timeout)

    yield

    await neo4j_driver.close()
    await engine.dispose()
