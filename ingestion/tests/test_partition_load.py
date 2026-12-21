import hashlib
from decimal import Decimal

from sqlalchemy import and_, text

from pipelines.v2_schema import quota_expense
from tests.conftest import unidentified_supplier_id

SOURCE_FILE = "TEST-partition.csv"


def _partition():
    from pipelines.partition_load import Partition
    return Partition(
        "ceap", "TEST-partition", quota_expense,
        and_(quota_expense.c.house == "camara", quota_expense.c.source_file == SOURCE_FILE),
    )


def _row(n: int, net: str, supplier_id: int) -> dict:
    value = Decimal(net)
    return {
        "house": "camara", "mandate_id": None, "holder_label": "ZZTEST HOLDER", "year": 2099, "month": 1,
        "expense_date": None, "category": "ZZTEST", "specification": None, "supplier_id": supplier_id,
        "supplier_name": None, "document_number": f"D-{n}", "document_type": None, "installment": None,
        "source_document_id": None, "gross_brl": value, "glosa_brl": None, "net_brl": value,
        "refund_brl": None, "source_file": SOURCE_FILE,
        "source_row_hash": hashlib.sha256(f"line-{n}".encode()).hexdigest(),
    }


def _stage(rows, source_sum=None, source_rows=None):
    from pipelines.partition_load import StagedPartition
    total = sum((r["net_brl"] for r in rows), Decimal("0")) if source_sum is None else Decimal(source_sum)
    return lambda conn: StagedPartition(rows, len(rows) if source_rows is None else source_rows, total, {"x": 1})


def _persisted(engine):
    with engine.connect() as conn:
        return tuple(conn.execute(text(
            "SELECT count(*), coalesce(sum(net_brl), 0) FROM quota_expense WHERE source_file = :f"
        ), {"f": SOURCE_FILE}).one())


def _last_log(engine):
    with engine.connect() as conn:
        return conn.execute(text(
            "SELECT status, source_rows, persisted_rows, source_sum_brl, persisted_sum_brl, stats, error "
            "FROM dataset_partition WHERE partition_key = 'TEST-partition' ORDER BY id DESC LIMIT 1"
        )).one()


def test_load_reconciles_and_logs(v2_engine):
    from pipelines.partition_load import replace_partition
    sid = unidentified_supplier_id(v2_engine)
    rows = [_row(1, "10.00", sid), _row(2, "-3.50", sid), _row(3, "0.00", sid)]
    result = replace_partition(v2_engine, _partition(), _stage(rows))
    assert result.ok, result.error
    assert (result.persisted_rows, result.persisted_sum) == (3, Decimal("6.50"))
    assert _persisted(v2_engine) == (3, Decimal("6.50"))
    log = _last_log(v2_engine)
    assert (log.status, log.source_rows, log.persisted_rows) == ("ok", 3, 3)
    assert log.source_sum_brl == log.persisted_sum_brl == Decimal("6.50")
    assert log.stats["x"] == 1 and log.stats["deleted_rows"] == 0


def test_reload_replaces_the_partition(v2_engine):
    from pipelines.partition_load import replace_partition
    sid = unidentified_supplier_id(v2_engine)
    replace_partition(v2_engine, _partition(), _stage([_row(1, "10.00", sid), _row(2, "5.00", sid), _row(3, "1.00", sid)]))
    result = replace_partition(v2_engine, _partition(), _stage([_row(2, "5.00", sid), _row(4, "7.00", sid)]))
    assert result.ok and result.stats["deleted_rows"] == 3
    assert _persisted(v2_engine) == (2, Decimal("12.00"))


def test_sum_mismatch_rolls_back_and_keeps_previous_rows(v2_engine):
    from pipelines.partition_load import replace_partition
    sid = unidentified_supplier_id(v2_engine)
    replace_partition(v2_engine, _partition(), _stage([_row(1, "10.00", sid)]))
    result = replace_partition(v2_engine, _partition(), _stage([_row(2, "5.00", sid)], source_sum="6.00"))
    assert result.status == "error" and "ReconciliationError" in result.error
    assert _persisted(v2_engine) == (1, Decimal("10.00"))
    assert _last_log(v2_engine).status == "error"


def test_row_count_mismatch_fails_before_delete(v2_engine):
    from pipelines.partition_load import replace_partition
    sid = unidentified_supplier_id(v2_engine)
    replace_partition(v2_engine, _partition(), _stage([_row(1, "10.00", sid)]))
    result = replace_partition(v2_engine, _partition(), _stage([_row(2, "5.00", sid)], source_rows=2))
    assert result.status == "error"
    assert _persisted(v2_engine) == (1, Decimal("10.00"))


def test_stage_exception_is_logged_as_error(v2_engine):
    from pipelines.partition_load import replace_partition

    def boom(conn):
        raise ValueError("bad source row 7")

    result = replace_partition(v2_engine, _partition(), boom)
    assert result.status == "error" and "bad source row 7" in result.error
    assert _last_log(v2_engine).error.startswith("ValueError")


def test_duplicate_hashes_are_rejected(v2_engine):
    from pipelines.partition_load import replace_partition
    sid = unidentified_supplier_id(v2_engine)
    row = _row(1, "10.00", sid)
    result = replace_partition(v2_engine, _partition(), _stage([row, dict(row)]))
    assert result.status == "error"
    assert _persisted(v2_engine) == (0, Decimal("0"))


def test_empty_partition_fails_and_keeps_previous_rows(v2_engine):
    from pipelines.partition_load import replace_partition
    sid = unidentified_supplier_id(v2_engine)
    replace_partition(v2_engine, _partition(), _stage([_row(1, "10.00", sid)]))

    result = replace_partition(v2_engine, _partition(), _stage([]))
    assert result.status == "error" and "EmptyPartitionError" in result.error
    assert _persisted(v2_engine) == (1, Decimal("10.00"))
    assert _last_log(v2_engine).status == "error"


def test_empty_partition_clears_if_allow_empty_is_true(v2_engine):
    from pipelines.partition_load import replace_partition
    sid = unidentified_supplier_id(v2_engine)
    replace_partition(v2_engine, _partition(), _stage([_row(1, "10.00", sid)]))

    result = replace_partition(v2_engine, _partition(), _stage([]), allow_empty=True)
    assert result.status == "ok"
    assert result.stats["deleted_rows"] == 1
    assert _persisted(v2_engine) == (0, Decimal("0"))
    assert _last_log(v2_engine).status == "ok"
