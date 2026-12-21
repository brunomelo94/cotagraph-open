"""Advisory locks for long loads (Controller ruling R2-7): run-level lock and per-partition lock."""
import hashlib
from decimal import Decimal

import pytest
from sqlalchemy import and_, text

from pipelines.v2_schema import quota_expense
from tests.conftest import unidentified_supplier_id

SOURCE_FILE = "TEST-lock.csv"


def _row(n: int, supplier_id: int) -> dict:
    return {
        "house": "camara", "mandate_id": None, "holder_label": "ZZTEST HOLDER", "year": 2099, "month": 1,
        "expense_date": None, "category": "ZZTEST", "specification": None, "supplier_id": supplier_id,
        "supplier_name": None, "document_number": f"L-{n}", "document_type": None, "installment": None,
        "source_document_id": None, "gross_brl": Decimal("1.00"), "glosa_brl": None, "net_brl": Decimal("1.00"),
        "refund_brl": None, "source_file": SOURCE_FILE,
        "source_row_hash": hashlib.sha256(f"lock-{n}".encode()).hexdigest(),
    }


def _try_lock(conn, name: str) -> bool:
    return conn.execute(text("SELECT pg_try_advisory_lock(hashtextextended(:n, 0))"), {"n": name}).scalar_one()


def _unlock(conn, name: str) -> None:
    conn.execute(text("SELECT pg_advisory_unlock(hashtextextended(:n, 0))"), {"n": name})


def test_advisory_lock_is_exclusive_and_released(v2_engine):
    from pipelines.partition_load import LoadInProgressError, advisory_lock
    with advisory_lock(v2_engine, "TEST-lock-run"):
        with v2_engine.connect() as other:
            assert _try_lock(other, "TEST-lock-run") is False
        with pytest.raises(LoadInProgressError):
            with advisory_lock(v2_engine, "TEST-lock-run"):
                pass
    with v2_engine.connect() as other:
        assert _try_lock(other, "TEST-lock-run") is True
        _unlock(other, "TEST-lock-run")


def test_replace_partition_fails_fast_while_another_session_loads_it(v2_engine):
    from pipelines.partition_load import (
        Partition, StagedPartition, partition_lock_name, replace_partition,
    )
    partition = Partition("ceap", "TEST-lock", quota_expense,
                          and_(quota_expense.c.house == "camara", quota_expense.c.source_file == SOURCE_FILE))
    sid = unidentified_supplier_id(v2_engine)
    first = replace_partition(v2_engine, partition, lambda conn: StagedPartition([_row(1, sid)], 1, Decimal("1.00")))
    assert first.ok, first.error
    name = partition_lock_name("ceap", "TEST-lock")
    assert name == "partition:ceap:TEST-lock"
    with v2_engine.connect() as other:
        assert _try_lock(other, name)
        try:
            blocked = replace_partition(
                v2_engine, partition, lambda conn: StagedPartition([_row(2, sid), _row(3, sid)], 2, Decimal("2.00")))
        finally:
            _unlock(other, name)
    assert blocked.status == "error" and blocked.error.startswith("LoadInProgressError")
    with v2_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM quota_expense WHERE source_file = :f"),
                            {"f": SOURCE_FILE}).scalar_one() == 1
        status = conn.execute(text("SELECT status FROM dataset_partition WHERE partition_key = 'TEST-lock' "
                                   "ORDER BY id DESC LIMIT 1")).scalar_one()
    assert status == "error"
