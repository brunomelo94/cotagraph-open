import zipfile
from datetime import date
from decimal import Decimal

from sqlalchemy import text

from tests.conftest import FIXTURES, make_sentinel_mandate, make_sentinel_person

CSV = (FIXTURES / "ceap" / "Ano-2099.csv").read_text(encoding="utf-8")
SOURCE_FILE = "TEST-Ano-2099.csv.zip"
AIRLINES = ((r"\bZZTESTAIR\b", "ZZTEST AIR"),)


def _zip(tmp_path, csv_text: str):
    path = tmp_path / "Ano-2099.csv.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("Ano-2099.csv", csv_text.encode("utf-8-sig"))  # like the real files
    return path


def _mandates(engine):
    person = make_sentinel_person(engine, "ZZTEST ALFA")
    return {
        57: make_sentinel_mandate(engine, person, house="camara", member_id="9990001", legislature=57),
        56: make_sentinel_mandate(engine, person, house="camara", member_id="9990001", legislature=56),
    }


def _load(engine, path):
    from pipelines.ceap_v2_loader import load_ceap_year
    return load_ceap_year(engine, path, year=2099, source_file=SOURCE_FILE, partition_key="TEST-2099", airlines=AIRLINES)


def _rows(engine):
    with engine.connect() as conn:
        return conn.execute(text(
            "SELECT q.*, s.natural_key, s.kind FROM quota_expense q JOIN supplier s ON s.id = q.supplier_id "
            "WHERE q.source_file = :f ORDER BY q.document_number, q.source_row_hash"), {"f": SOURCE_FILE}).mappings().all()


def test_parse_keeps_every_row_signed(tmp_path):
    from pipelines.ceap_v2_loader import read_ceap_zip
    staged = read_ceap_zip(_zip(tmp_path, CSV), SOURCE_FILE, AIRLINES)
    assert (staged.source_rows, len(staged.rows), staged.source_sum) == (12, 12, Decimal("1326.25"))
    assert {k: staged.stats[k] for k in ("negative_rows", "rows_without_mandate", "duplicate_rows", "invalid_dates")} == {
        "negative_rows": 1, "rows_without_mandate": 1, "duplicate_rows": 1, "invalid_dates": 2}


def test_load_reconciles_every_source_row(v2_engine, tmp_path):
    m = _mandates(v2_engine)
    result = _load(v2_engine, _zip(tmp_path, CSV))
    assert result.ok, result.error
    assert (result.persisted_rows, result.persisted_sum) == (12, Decimal("1326.25"))
    rows = _rows(v2_engine)
    by_doc = {}
    for r in rows:
        by_doc.setdefault(r["document_number"], []).append(r)
    assert [r["net_brl"] for r in by_doc["TKT-1"]] in ([Decimal("750.77"), Decimal("61.00")], [Decimal("61.00"), Decimal("750.77")])
    assert by_doc["TKT-2"][0]["net_brl"] == Decimal("-811.77")                     # refund kept, signed
    assert len(by_doc["RAMAL-1"]) == len(by_doc["RAMAL-2"]) == 1                   # ideDocumento=0 lines kept
    assert {r["mandate_id"] for r in by_doc["NF-4"]} == {m[56]} and len(by_doc["NF-4"]) == 2
    assert all(r["expense_date"] is None for r in by_doc["NF-4"])
    nf6 = by_doc["NF-6"][0]
    assert (nf6["gross_brl"], nf6["glosa_brl"], nf6["net_brl"], nf6["refund_brl"]) == (
        Decimal("225.00"), Decimal("25.00"), Decimal("200.00"), Decimal("10.00"))
    assert (nf6["expense_date"], nf6["month"], nf6["year"], nf6["source_document_id"]) == (date(2099, 4, 20), 4, 2099, "7000008")
    lead = by_doc["NF-5"][0]
    assert (lead["mandate_id"], lead["holder_label"], lead["kind"]) == (None, "LID.ZZTEST", "public_entity")


def test_supplier_dimension(v2_engine, tmp_path):
    m = _mandates(v2_engine)
    assert _load(v2_engine, _zip(tmp_path, CSV)).ok
    with v2_engine.connect() as conn:
        suppliers = {r.natural_key: r for r in conn.execute(text(
            "SELECT DISTINCT s.natural_key, s.kind, s.canonical_name, s.aliases, s.mandate_id FROM supplier s "
            "JOIN quota_expense q ON q.supplier_id = s.id WHERE q.source_file = :f"), {"f": SOURCE_FILE})}
    paper = suppliers["cnpj:99900001000150"]
    assert (paper.kind, paper.canonical_name, paper.aliases) == ("company", "ZZTEST PAPELARIA LTDA", ["ZZTEST PAPELARIA LTDA", "ZZTEST PAPELARIA"])
    assert suppliers["airline:ZZTEST AIR"].kind == "airline_no_cnpj"
    individual = suppliers[f"individual:mandate:{m[57]}"]
    assert (individual.kind, individual.canonical_name, individual.mandate_id) == ("individual_aggregate", "PESSOAS FÍSICAS (AGREGADO)", m[57])
    assert set(suppliers) == {"cnpj:99900001000150", "cnpj:99900002000102", "cnpj:99900003000149",
                              "airline:ZZTEST AIR", "unidentified", f"individual:mandate:{m[57]}"}


def test_no_personal_data_is_stored(v2_engine, tmp_path):
    _mandates(v2_engine)
    assert _load(v2_engine, _zip(tmp_path, CSV)).ok
    with v2_engine.connect() as conn:
        for needle in ("99900000011", "99900000099", "ZZTEST PASSAGEIRO", "JOAO ZZTEST PESSOA", "BSB/RBR"):
            assert conn.execute(text("SELECT count(*) FROM quota_expense q WHERE q.source_file = :f AND q::text LIKE :n"),
                                {"f": SOURCE_FILE, "n": f"%{needle}%"}).scalar_one() == 0, needle
            assert conn.execute(text(
                "SELECT count(*) FROM supplier s WHERE s::text LIKE :n "
                "AND s.id IN (SELECT supplier_id FROM quota_expense WHERE source_file = :f)"),
                {"f": SOURCE_FILE, "n": f"%{needle}%"}).scalar_one() == 0, needle


def test_reload_is_idempotent(v2_engine, tmp_path):
    _mandates(v2_engine)
    path = _zip(tmp_path, CSV)
    assert _load(v2_engine, path).ok
    first = {r["source_row_hash"] for r in _rows(v2_engine)}
    second = _load(v2_engine, path)
    assert second.ok and second.stats["deleted_rows"] == 12
    assert {r["source_row_hash"] for r in _rows(v2_engine)} == first


def test_revised_file_replaces_the_partition(v2_engine, tmp_path):
    _mandates(v2_engine)
    assert _load(v2_engine, _zip(tmp_path, CSV)).ok
    lines = [l for l in CSV.splitlines() if ";NF-4;" not in l and ";NF-6;" not in l]
    revised = "\n".join(l.replace(";500.00;0;500.00;", ";450.00;0;450.00;") for l in lines) + "\n"
    result = _load(v2_engine, _zip(tmp_path, revised))
    assert result.ok and (result.persisted_rows, result.persisted_sum) == (9, Decimal("916.25"))
    assert {r["document_number"] for r in _rows(v2_engine)}.isdisjoint({"NF-4", "NF-6"})


def test_unknown_deputy_fails_and_keeps_previous_rows(v2_engine, tmp_path):
    _mandates(v2_engine)
    assert _load(v2_engine, _zip(tmp_path, CSV)).ok
    extra = next(l for l in CSV.splitlines() if ";NF-2;" in l).replace("9990001", "9990009").replace(";NF-2;", ";NF-9;")
    result = _load(v2_engine, _zip(tmp_path, CSV.rstrip("\n") + "\n" + extra + "\n"))
    assert result.status == "error" and "MissingMandateError" in result.error and "9990009" in result.error
    assert len(_rows(v2_engine)) == 12


def test_legislature_label_mismatch_falls_back_to_the_members_mandate(v2_engine, tmp_path):
    """Source labels near a legislature boundary can disagree with the mandate periods (2023 evidence)."""
    _mandates(v2_engine)
    a = make_sentinel_person(v2_engine, "ZZTEST BORDA")
    b = make_sentinel_person(v2_engine, "ZZTEST FIM")
    a56 = make_sentinel_mandate(v2_engine, a, house="camara", member_id="9990002", legislature=56,
                                start_date=date(2090, 2, 1), end_date=date(2095, 1, 31))
    a57 = make_sentinel_mandate(v2_engine, a, house="camara", member_id="9990002", legislature=57,
                                start_date=date(2095, 2, 1))
    b56 = make_sentinel_mandate(v2_engine, b, house="camara", member_id="9990003", legislature=56,
                                start_date=date(2090, 2, 1), end_date=date(2095, 1, 31))
    base = next(l for l in CSV.splitlines() if ";NF-2;" in l)
    covering = base.replace("9990001", "9990002").replace(";57;", ";55;").replace(";NF-2;", ";NF-C;")
    nearest = base.replace("9990001", "9990003").replace(";NF-2;", ";NF-N;")
    result = _load(v2_engine, _zip(tmp_path, CSV.rstrip("\n") + "\n" + covering + "\n" + nearest + "\n"))
    assert result.ok, result.error
    assert result.stats["mandate_legislature_fallback"] == 2
    rows = {r["document_number"]: r["mandate_id"] for r in _rows(v2_engine)}
    assert rows["NF-C"] == a57      # labelled 55 (no such mandate), but the 2099 competence month lies in the 57 mandate
    assert rows["NF-N"] == b56      # no covering mandate: nearest in time
    assert a56 != a57


def test_discard_zip_if_loaded_deletes_only_after_success(tmp_path):
    from decimal import Decimal
    from pipelines.ceap_v2_loader import discard_zip_if_loaded
    from pipelines.partition_load import PartitionResult
    ok = PartitionResult("ceap", "2099", "ok", 1, 1, Decimal("1"), Decimal("1"), {})
    bad = PartitionResult("ceap", "2099", "error", 0, 0, None, None, {}, "boom")
    zip_path = tmp_path / "Ano-2099.csv.zip"
    zip_path.write_bytes(b"PK")
    assert discard_zip_if_loaded(bad, zip_path) is False and zip_path.exists()
    assert discard_zip_if_loaded(ok, zip_path) is True and not zip_path.exists()
    assert discard_zip_if_loaded(ok, zip_path) is True  # already gone is fine
