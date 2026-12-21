"""Replace-by-partition loading with reconciliation (ADR-019).

One transaction per partition: stage (parse + resolve FKs) -> validate -> delete the
partition -> insert -> optional after_insert hook -> reconcile persisted rows and BRL sum
against the source -> commit. Any exception rolls the whole partition back, so the
previous rows stay. Every attempt is logged in dataset_partition ('ok' or 'error').
Concurrency: replace_partition takes a transaction-level advisory lock per (source, partition_key)
and fails fast (LoadInProgressError, logged as 'error') if another session holds it;
advisory_lock() guards a whole multi-step loader run (e.g. the CGU amendments load).
"""
from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Callable

from sqlalchemy import Table, delete, func, insert, select, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.sql.elements import ColumnElement

from pipelines.v2_schema import dataset_partition

log = logging.getLogger("partition_load")
INSERT_CHUNK = 5000


class ReconciliationError(Exception):
    """Staged/persisted rows or sums differ from the source; the partition is rolled back."""


class EmptyPartitionError(Exception):
    """The stager yielded 0 rows, which is suspicious; use allow_empty=True if intended."""


class LoadInProgressError(Exception):
    """Another session holds the advisory lock of this load or partition."""


_TRY_XACT_LOCK = text("SELECT pg_try_advisory_xact_lock(hashtextextended(:name, 0))")
_TRY_LOCK = text("SELECT pg_try_advisory_lock(hashtextextended(:name, 0))")
_UNLOCK = text("SELECT pg_advisory_unlock(hashtextextended(:name, 0))")


def partition_lock_name(source: str, partition_key: str) -> str:
    return f"partition:{source}:{partition_key}"


@contextmanager
def advisory_lock(engine: Engine, name: str) -> Iterator[None]:
    """Session-level pg advisory lock held for a whole loader run; fails fast when taken."""
    with engine.connect() as conn:
        acquired = conn.execute(_TRY_LOCK, {"name": name}).scalar_one()
        conn.commit()
        if not acquired:
            raise LoadInProgressError(f"another session holds the advisory lock {name!r}")
        try:
            yield
        finally:
            conn.execute(_UNLOCK, {"name": name})
            conn.commit()


@dataclass(frozen=True)
class Partition:
    source: str
    partition_key: str
    table: Table
    predicate: ColumnElement[bool]
    value_column: str = "net_brl"


@dataclass
class StagedPartition:
    rows: list[dict]
    source_rows: int
    source_sum: Decimal | None
    stats: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class PartitionResult:
    source: str
    partition_key: str
    status: str
    source_rows: int
    persisted_rows: int
    source_sum: Decimal | None
    persisted_sum: Decimal | None
    stats: dict
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.status == "ok"


def _validate(staged: StagedPartition, allow_empty: bool) -> None:
    if not staged.rows and not allow_empty:
        raise EmptyPartitionError("stager yielded 0 rows and allow_empty is False")
    if len(staged.rows) != staged.source_rows:
        raise ReconciliationError(f"staged {len(staged.rows)} rows but the source has {staged.source_rows}")
    if staged.rows:
        private = sorted(k for k in staged.rows[0] if k.startswith("_"))
        if private:
            raise ReconciliationError(f"unresolved staging keys left in rows: {private}")
        if "source_row_hash" in staged.rows[0]:
            hashes = {r["source_row_hash"] for r in staged.rows}
            if len(hashes) != len(staged.rows):
                raise ReconciliationError(f"{len(staged.rows) - len(hashes)} duplicate source_row_hash values")


def _reconcile(staged: StagedPartition, persisted_rows: int, persisted_sum: Decimal | None) -> None:
    if persisted_rows != staged.source_rows:
        raise ReconciliationError(f"persisted {persisted_rows} rows, source has {staged.source_rows}")
    if staged.source_sum is not None and (persisted_sum or Decimal("0")) != staged.source_sum:
        raise ReconciliationError(f"persisted sum {persisted_sum} != source sum {staged.source_sum}")


def replace_partition(
    engine: Engine,
    partition: Partition,
    stage: Callable[[Connection], StagedPartition],
    *,
    after_insert: Callable[[Connection], None] | None = None,
    profile: str = "full",
    allow_empty: bool = False,
) -> PartitionResult:
    staged: StagedPartition | None = None
    try:
        with engine.begin() as conn:
            lock = partition_lock_name(partition.source, partition.partition_key)
            if not conn.execute(_TRY_XACT_LOCK, {"name": lock}).scalar_one():
                raise LoadInProgressError(f"another session is loading {lock!r}")
            staged = stage(conn)
            _validate(staged, allow_empty)
            deleted = conn.execute(delete(partition.table).where(partition.predicate)).rowcount
            for start in range(0, len(staged.rows), INSERT_CHUNK):
                conn.execute(insert(partition.table), staged.rows[start:start + INSERT_CHUNK])
            if after_insert is not None:
                after_insert(conn)
            value = partition.table.c[partition.value_column]
            persisted_rows, persisted_sum = conn.execute(
                select(func.count(), func.sum(value)).where(partition.predicate)
            ).one()
            _reconcile(staged, persisted_rows, persisted_sum)
        result = PartitionResult(
            partition.source, partition.partition_key, "ok", staged.source_rows, persisted_rows,
            staged.source_sum, persisted_sum if persisted_sum is not None else Decimal("0"),
            {**dict(staged.stats), "deleted_rows": deleted},
        )
    except Exception as exc:  # noqa: BLE001 - every failure becomes a logged 'error' partition
        log.exception("partition %s/%s failed; previous rows kept", partition.source, partition.partition_key)
        result = PartitionResult(
            partition.source, partition.partition_key, "error",
            staged.source_rows if staged else 0, 0, staged.source_sum if staged else None, None,
            dict(staged.stats) if staged else {}, f"{type(exc).__name__}: {exc}"[:2000],
        )
    log_partition(engine, result, profile=profile)
    return result


def log_partition(engine: Engine, result: PartitionResult, *, profile: str = "full") -> None:
    with engine.begin() as conn:
        conn.execute(insert(dataset_partition).values(
            source=result.source, partition_key=result.partition_key,
            source_rows=result.source_rows, persisted_rows=result.persisted_rows,
            source_sum_brl=result.source_sum, persisted_sum_brl=result.persisted_sum,
            profile=profile, status=result.status, stats=dict(result.stats), error=result.error,
        ))
