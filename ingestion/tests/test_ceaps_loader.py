import json
from datetime import date
from decimal import Decimal

from sqlalchemy import text

from tests.conftest import FIXTURES, make_sentinel_mandate, make_sentinel_person

RECORDS = json.loads((FIXTURES / "ceaps" / "despesas_2099.json").read_text(encoding="utf-8"))
SOURCE_FILE = "TEST-despesas_ceaps/2099"
AIRLINES = ((r"\bZZTESTAIR\b", "ZZTEST AIR"),)


def _mandates(engine):
    alfa = make_sentinel_person(engine, "ZZTEST ALFA")
    beta = make_sentinel_person(engine, "ZZTEST BETA")
    return {
        "alfa_old": make_sentinel_mandate(engine, alfa, house="senado", member_id="9990101", legislature=70,
                                          start_date=date(2075, 2, 1), end_date=date(2083, 1, 31)),
        "alfa_now": make_sentinel_mandate(engine, alfa, house="senado", member_id="9990101", legislature=74,
                                          start_date=date(2091, 2, 1)),
        "beta": make_sentinel_mandate(engine, beta, house="senado", member_id="9990102", legislature=74,
                                      start_date=date(2095, 2, 1), end_date=date(2098, 12, 31)),
    }


def _load(engine, records):
    from pipelines.ceaps_loader import load_ceaps_year
    return load_ceaps_year(engine, records, year=2099, source_file=SOURCE_FILE, partition_key="TEST-ceaps-2099", airlines=AIRLINES)


def test_pick_mandate_prefers_the_covering_period():
    from pipelines.identity_resolution import pick_mandate
    options = [(1, date(2075, 2, 1), date(2083, 1, 31)), (2, date(2091, 2, 1), None)]
    assert pick_mandate(options, date(2099, 5, 15)) == (2, True)
    assert pick_mandate([(3, date(2095, 2, 1), date(2098, 12, 31))], date(2099, 7, 15)) == (3, False)


def test_load_reconciles_and_attaches_mandates(v2_engine):
    m = _mandates(v2_engine)
    result = _load(v2_engine, RECORDS)
    assert result.ok, result.error
    assert (result.persisted_rows, result.persisted_sum) == (6, Decimal("1970.26"))
    assert (result.stats["mandate_period_fallback"], result.stats["invalid_dates"], result.stats["negative_rows"]) == (1, 1, 1)
    with v2_engine.connect() as conn:
        rows = {r.source_document_id: r for r in conn.execute(text(
            "SELECT q.*, s.natural_key, s.kind FROM quota_expense q JOIN supplier s ON s.id = q.supplier_id "
            "WHERE q.source_file = :f"), {"f": SOURCE_FILE})}
    assert {rows[i].mandate_id for i in ("99900001", "99900002", "99900003", "99900004", "99900005")} == {m["alfa_now"]}
    assert rows["99900006"].mandate_id == m["beta"]
    assert (rows["99900001"].house, rows["99900001"].gross_brl, rows["99900001"].net_brl) == ("senado", None, Decimal("1115.00"))
    assert rows["99900005"].expense_date is None and rows["99900005"].category is None
    assert rows["99900003"].natural_key == "airline:ZZTEST AIR"
    assert (rows["99900004"].natural_key, rows["99900004"].supplier_name) == (f"individual:mandate:{m['alfa_now']}", None)
    assert all(r.specification is None for r in rows.values())


def test_no_personal_data_is_stored(v2_engine):
    _mandates(v2_engine)
    assert _load(v2_engine, RECORDS).ok
    with v2_engine.connect() as conn:
        for needle in ("99900000088", "MARIA ZZTEST PESSOA", "ZZTEST ASSESSOR", "Passageiros"):
            assert conn.execute(text("SELECT count(*) FROM quota_expense q WHERE q.source_file = :f AND q::text LIKE :n"),
                                {"f": SOURCE_FILE, "n": f"%{needle}%"}).scalar_one() == 0, needle
            assert conn.execute(text(
                "SELECT count(*) FROM supplier s WHERE s::text LIKE :n "
                "AND s.id IN (SELECT supplier_id FROM quota_expense WHERE source_file = :f)"),
                {"f": SOURCE_FILE, "n": f"%{needle}%"}).scalar_one() == 0, needle


def test_reload_and_replace(v2_engine):
    _mandates(v2_engine)
    assert _load(v2_engine, RECORDS).ok
    again = _load(v2_engine, RECORDS)
    assert again.ok and again.stats["deleted_rows"] == 6 and again.persisted_rows == 6
    revised = _load(v2_engine, RECORDS[:3])
    assert revised.ok and (revised.persisted_rows, revised.persisted_sum) == (3, Decimal("1632.56"))


def test_unknown_senator_fails_and_keeps_previous_rows(v2_engine):
    _mandates(v2_engine)
    assert _load(v2_engine, RECORDS).ok
    stray = dict(RECORDS[0], id=99900099, codSenador=9990199)
    result = _load(v2_engine, RECORDS + [stray])
    assert result.status == "error" and "9990199" in result.error
    with v2_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM quota_expense WHERE source_file = :f"), {"f": SOURCE_FILE}).scalar_one() == 6


def test_raw_copy_is_redacted_and_still_classifies_individuals(tmp_path):
    import re
    from pipelines.ceaps_loader import parse_ceaps_records, write_redacted_copy
    records = [dict(r) for r in RECORDS]
    records[0]["fornecedor"] = "ZZTEST MEI 99900000077"
    records[3]["detalhamento"] = "Passageiro ZZTEST ASSESSOR CPF 99900000011"
    path = tmp_path / "ceaps" / "2099.json"
    write_redacted_copy(records, path)
    text_on_disk = path.read_text(encoding="utf-8")
    assert not re.search(r"\b\d{11}\b", text_on_disk) and "99900000088" not in text_on_disk
    assert "detalhamento" not in text_on_disk and "ZZTEST ASSESSOR" not in text_on_disk
    assert "cpfCnpj_hash" not in text_on_disk
    assert records[3]["detalhamento"] and records[3]["cpfCnpj"] == "999.000.000-88"  # input untouched
    assert "99900000077" not in text_on_disk and "ZZTEST MEI" in text_on_disk
    redacted = json.loads(text_on_disk)
    staged = parse_ceaps_records(redacted, SOURCE_FILE, AIRLINES)
    original = parse_ceaps_records(RECORDS, SOURCE_FILE, AIRLINES)
    assert staged.stats["supplier_individual_aggregate"] == original.stats["supplier_individual_aggregate"] >= 1
