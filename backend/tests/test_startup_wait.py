"""Startup waits for the databases instead of dying on a boot race.

After a host reboot Docker restarts the containers by their restart policy and ignores compose
`depends_on`, and the Neo4j healthcheck probes HTTP (7474), which can answer before Bolt (7687)
accepts connections. `wait_until_ready` retries transient connection errors with a capped backoff,
without a deadline by default (`timeout` <= 0) or up to a positive `timeout`.
These tests drive it with a fake check and a fake clock: no database is involved (the retry
policy is what is under test, not a database).
"""

import logging

import pytest
import sqlalchemy
import sqlalchemy.exc
from asyncpg.exceptions import CannotConnectNowError, InvalidPasswordError
from neo4j.exceptions import AuthError, ServiceUnavailable
from sqlalchemy.ext.asyncio import create_async_engine

from app.config import Settings
from app.dependencies import is_transient_neo4j_error, is_transient_postgres_error, wait_until_ready


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def failing_then_ok(failures: list[BaseException]):
    calls = {"n": 0}

    async def check() -> None:
        calls["n"] += 1
        if failures:
            raise failures.pop(0)

    return check, calls


async def test_neo4j_unavailable_then_ready_retries_and_succeeds(caplog, monkeypatch):
    # Alembic's fileConfig (run in-process by the migration tests) disables loggers that already exist.
    monkeypatch.setattr(logging.getLogger("app.startup"), "disabled", False)
    clock = FakeClock()
    check, calls = failing_then_ok([ServiceUnavailable("refused"), ServiceUnavailable("refused")])

    with caplog.at_level(logging.WARNING, logger="app.startup"):
        await wait_until_ready(
            "Neo4j", check, is_transient=is_transient_neo4j_error,
            timeout=60, sleep=clock.sleep, clock=clock,
        )

    assert calls["n"] == 3
    assert clock.sleeps == [1.0, 2.0]  # exponential backoff
    retry_lines = [r.getMessage() for r in caplog.records if "not ready" in r.getMessage()]
    assert len(retry_lines) == 2  # one log line per failed attempt
    assert "Neo4j" in retry_lines[0] and "attempt 1" in retry_lines[0] and "ServiceUnavailable" in retry_lines[0]


async def test_backoff_is_capped():
    clock = FakeClock()
    check, _ = failing_then_ok([ServiceUnavailable("refused") for _ in range(6)])

    await wait_until_ready(
        "Neo4j", check, is_transient=is_transient_neo4j_error,
        timeout=600, max_delay=5.0, sleep=clock.sleep, clock=clock,
    )

    assert clock.sleeps == [1.0, 2.0, 4.0, 5.0, 5.0, 5.0]


async def test_gives_up_after_timeout_and_reraises():
    clock = FakeClock()
    check, calls = failing_then_ok([ServiceUnavailable("refused") for _ in range(100)])

    with pytest.raises(ServiceUnavailable):
        await wait_until_ready(
            "Neo4j", check, is_transient=is_transient_neo4j_error,
            timeout=10, sleep=clock.sleep, clock=clock,
        )

    assert sum(clock.sleeps) <= 10  # never waits past the deadline
    assert calls["n"] > 1


async def test_default_timeout_waits_without_deadline():
    clock = FakeClock()
    check, calls = failing_then_ok([ServiceUnavailable("refused") for _ in range(200)])

    await wait_until_ready(
        "Neo4j", check, is_transient=is_transient_neo4j_error,
        timeout=Settings.model_fields["startup_wait_seconds"].default, sleep=clock.sleep, clock=clock,
    )

    assert calls["n"] == 201
    assert sum(clock.sleeps) > 1800  # well past the old 300 s give-up
    assert max(clock.sleeps) == 10.0  # backoff stays capped


@pytest.mark.parametrize("timeout", [0, -1])
async def test_non_positive_timeout_is_unbounded(timeout):
    clock = FakeClock()
    check, calls = failing_then_ok([ServiceUnavailable("refused") for _ in range(50)])

    await wait_until_ready(
        "Neo4j", check, is_transient=is_transient_neo4j_error,
        timeout=timeout, sleep=clock.sleep, clock=clock,
    )

    assert calls["n"] == 51


async def test_unbounded_wait_still_fails_fast_on_non_transient_error():
    clock = FakeClock()
    check, calls = failing_then_ok([ServiceUnavailable("refused"), AuthError("bad password")])

    with pytest.raises(AuthError):
        await wait_until_ready(
            "Neo4j", check, is_transient=is_transient_neo4j_error,
            timeout=0, sleep=clock.sleep, clock=clock,
        )

    assert calls["n"] == 2


async def test_non_transient_error_fails_fast():
    clock = FakeClock()
    check, calls = failing_then_ok([AuthError("bad password")])

    with pytest.raises(AuthError):
        await wait_until_ready(
            "Neo4j", check, is_transient=is_transient_neo4j_error,
            timeout=60, sleep=clock.sleep, clock=clock,
        )

    assert calls["n"] == 1
    assert clock.sleeps == []


def test_transient_postgres_errors():
    assert is_transient_postgres_error(ConnectionRefusedError())
    assert is_transient_postgres_error(sqlalchemy.exc.OperationalError("SELECT 1", {}, Exception("starting up")))
    assert not is_transient_postgres_error(ValueError("bug"))


async def connect_error(exc: BaseException) -> BaseException:
    """What `SELECT 1` raises through a real asyncpg engine whose connect fails with `exc`."""

    async def creator():
        raise exc

    engine = create_async_engine("postgresql+asyncpg://", async_creator=creator)
    try:
        async with engine.begin() as conn:
            await conn.execute(sqlalchemy.text("SELECT 1"))
    except Exception as raised:
        return raised
    finally:
        await engine.dispose()
    raise AssertionError("connect did not fail")


async def test_postgres_starting_up_is_transient():
    raised = await connect_error(CannotConnectNowError("the database system is starting up"))
    assert isinstance(raised, sqlalchemy.exc.DBAPIError)
    assert is_transient_postgres_error(raised)


async def test_postgres_bad_password_is_not_transient():
    raised = await connect_error(InvalidPasswordError("password authentication failed"))
    assert not is_transient_postgres_error(raised)


async def test_postgres_starting_up_then_ready_retries():
    clock = FakeClock()
    starting = await connect_error(CannotConnectNowError("the database system is starting up"))
    check, calls = failing_then_ok([starting])

    await wait_until_ready(
        "PostgreSQL", check, is_transient=is_transient_postgres_error,
        timeout=0, sleep=clock.sleep, clock=clock,
    )

    assert calls["n"] == 2
