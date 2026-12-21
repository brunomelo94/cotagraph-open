"""CGU amendments loader (spec P2; ADR-019, ADR-021): authors, amendments, payments per year,
reconciliation per type, profiles, replace, privacy. Real PostgreSQL, sentinel data only."""
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text

from tests.cgu_fixtures import CONVENIOS_FIXTURE, fixture_text, make_cgu_zip, payments_without
from tests.siop_fixtures import SENTINEL_AUTHOR_RULES, make_fixture_people

SOURCE_FILE = "TEST-EmendasParlamentares_PorFavorecido.csv"
CONVENIOS_FILE = "TEST-EmendasParlamentares_Convenios.csv"
CONVENIOS_KEPT_TOTAL = Decimal("1456000.50")      # 7 of the 9 fixture rows have an amendment in the database
FULL_TOTAL = Decimal("6981589.09")
BY_TYPE = {
    "finalidade_definida": (8, Decimal("86088.59")),
    "transferencia_especial": (3, Decimal("1750500.50")),
    "bancada": (1, Decimal("2000000.00")),
    "comissao": (3, Decimal("145000.00")),
    "relator": (1, Decimal("3000000.00")),
}


def _load(engine, zip_path, profile="full", years=(2099,)):
    from pipelines.cgu_amendments_loader import load_cgu_amendments
    from pipelines.profiles import get_profile
    return load_cgu_amendments(engine, zip_path, years=years, profile=get_profile(profile),
                               source_file=SOURCE_FILE, convenios_file=CONVENIOS_FILE, key_prefix="TEST-",
                               rules=SENTINEL_AUTHOR_RULES, prune_year=2099)


def _payments(conn):
    return conn.execute(text(
        "SELECT p.*, a.code, s.natural_key, s.kind AS supplier_kind FROM amendment_payment p "
        "JOIN amendment a ON a.id = p.amendment_id JOIN supplier s ON s.id = p.beneficiary_supplier_id "
        "WHERE p.source_file = :f ORDER BY p.id"), {"f": SOURCE_FILE}).all()


def test_full_load_persists_every_row_and_reconciles_per_type(v2_engine, tmp_path):
    make_fixture_people(v2_engine)
    result = _load(v2_engine, make_cgu_zip(tmp_path))
    assert result.ok, (result.authors, result.amendments, result.payments)
    (year,) = result.payments
    assert (year.partition_key, year.source_rows, year.persisted_rows) == ("TEST-2099", 16, 16)
    assert year.source_sum == year.persisted_sum == FULL_TOTAL
    stats = year.stats
    for slug, (rows, total) in BY_TYPE.items():
        assert (stats[f"rows_{slug}"], Decimal(stats[f"sum_{slug}"])) == (rows, total)
        assert (stats[f"source_rows_{slug}"], Decimal(stats[f"source_sum_{slug}"])) == (rows, total)
    assert {k: stats[k] for k in ("negative_rows", "zero_rows", "duplicate_rows", "masked_beneficiary_rows",
                                  "synthetic_code_rows", "successor_rows", "successor_unresolved")} == {
        "negative_rows": 1, "zero_rows": 1, "duplicate_rows": 1, "masked_beneficiary_rows": 2,
        "synthetic_code_rows": 2, "successor_rows": 2, "successor_unresolved": 0}
    assert {k: stats[k] for k in stats if k.startswith("beneficiary_")} == {
        "beneficiary_company": 5, "beneficiary_public_entity": 7, "beneficiary_individual_aggregate": 2,
        "beneficiary_unidentified": 2}
    assert (result.authors.source_rows, result.amendments.source_rows) == (9, 11)
    with v2_engine.connect() as conn:
        logs = conn.execute(text("SELECT source, partition_key, status, profile FROM dataset_partition "
                                 "WHERE partition_key LIKE 'TEST-%' ORDER BY id")).all()
    assert [tuple(r) for r in logs] == [
        ("siop_authors", "TEST-EmendasParlamentares.zip", "ok", "full"),
        ("cgu_amendment_dim", "TEST-EmendasParlamentares.zip", "ok", "full"),
        ("cgu_amendments", "TEST-2099", "ok", "full"),
        ("cgu_convenios", "TEST-EmendasParlamentares.zip", "ok", "full")]


def test_amendments_carry_type_author_year_and_attributes(v2_engine, tmp_path):
    people = make_fixture_people(v2_engine)
    assert _load(v2_engine, make_cgu_zip(tmp_path)).ok
    with v2_engine.connect() as conn:
        rows = {r.code: r for r in conn.execute(text(
            "SELECT a.code, a.synthetic_code, a.type, a.year, a.number, a.function, a.subfunction, a.locality, "
            "au.siop_code, au.kind, au.person_id FROM amendment a JOIN author au ON au.id = a.author_id "
            "WHERE a.year = 2099"))}
    assert len(rows) == 11 and sum(r.synthetic_code for r in rows.values()) == 2
    pix = rows["209999910001"]
    assert (pix.type, pix.number, pix.function, pix.subfunction, pix.locality, pix.siop_code, pix.person_id) == (
        "transferencia_especial", "0001", "Saúde", "Assistência hospitalar e ambulatorial", "SAO PAULO (UF)",
        "9991", people["ALFA"])
    synthetic = {r.siop_code: r for r in rows.values() if r.synthetic_code}
    assert {c: (r.type, r.number, r.function, r.code[:3]) for c, r in synthetic.items()} == {
        "-999": ("comissao", None, None, "SI-"), "S/I": ("finalidade_definida", None, None, "SI-")}
    assert rows["209999912501"].kind == "bancada" and rows["209999930001"].kind == "person_unresolved"


def test_successor_rows_keep_who_indicated_the_money(v2_engine, tmp_path):
    people = make_fixture_people(v2_engine)
    assert _load(v2_engine, make_cgu_zip(tmp_path)).ok
    with v2_engine.connect() as conn:
        rows = [r for r in _payments(conn) if r.indicated_by_name]
        author = conn.execute(text("SELECT a.person_id FROM amendment am JOIN author a ON a.id = am.author_id "
                                   "WHERE am.code = '209999940001'")).scalar_one()
    assert [(r.code, r.indicated_by_name, r.indicated_by_person_id) for r in rows] == [
        ("209999940001", "ZZTEST ZETA", people["ZETA"]), ("209999940002", "ZZTEST ZETA", people["ZETA"])]
    assert author == people["EPSILON"]


def test_individuals_are_aggregated_per_author_without_names(v2_engine, tmp_path):
    make_fixture_people(v2_engine)
    assert _load(v2_engine, make_cgu_zip(tmp_path)).ok
    with v2_engine.connect() as conn:
        masked = [r for r in _payments(conn) if r.beneficiary_masked]
        alfa = conn.execute(text("SELECT id FROM author WHERE siop_code = '9991'")).scalar_one()
        leaks = conn.execute(text(
            "SELECT count(*) FROM supplier WHERE canonical_name LIKE '%PESSOA FISICA%' "
            "OR array_to_string(aliases, ' ') LIKE '%PESSOA FISICA%' OR natural_key LIKE '%***%'")).scalar_one()
        city = conn.execute(text("SELECT kind, legal_nature, uf, municipality FROM supplier "
                                 "WHERE natural_key = 'cnpj:99900002000102'")).one()
    assert [(r.natural_key, r.supplier_kind, r.value_brl) for r in masked] == [
        (f"individual:author:{alfa}", "individual_aggregate", Decimal("1200.00"))] * 2
    assert leaks == 0
    assert tuple(city) == ("public_entity", "Município", "SP", "ZZTEST CITY")


def test_reload_is_idempotent_and_replaces_a_changed_source(v2_engine, tmp_path):
    make_fixture_people(v2_engine)
    assert _load(v2_engine, make_cgu_zip(tmp_path)).ok
    with v2_engine.connect() as conn:
        first = [(r.source_row_hash, r.amendment_id, r.beneficiary_supplier_id) for r in _payments(conn)]
    again = _load(v2_engine, make_cgu_zip(tmp_path))
    assert again.ok and again.payments[0].stats["deleted_rows"] == 16
    with v2_engine.connect() as conn:
        assert [(r.source_row_hash, r.amendment_id, r.beneficiary_supplier_id) for r in _payments(conn)] == first
    revised = _load(v2_engine, make_cgu_zip(tmp_path, payments=payments_without(2)))
    assert revised.ok and revised.payments[0].persisted_rows == 15
    assert revised.payments[0].persisted_sum == FULL_TOTAL - Decimal("250000.50")


def test_profile_switch_replaces_the_year_and_prunes_amendments(v2_engine, tmp_path):
    make_fixture_people(v2_engine)
    zip_path = make_cgu_zip(tmp_path)
    assert _load(v2_engine, zip_path).ok
    pix = _load(v2_engine, zip_path, profile="pix")
    assert pix.ok and pix.pruned_amendments == 9
    (year,) = pix.payments
    assert (year.persisted_rows, year.persisted_sum) == (3, Decimal("1750500.50"))
    assert year.stats["skipped_profile_rows"] == 13 and year.stats["deleted_rows"] == 16
    assert year.stats["source_rows_bancada"] == 1 and "rows_bancada" not in year.stats
    with v2_engine.connect() as conn:
        codes = conn.execute(text("SELECT code FROM amendment WHERE year = 2099 ORDER BY code")).scalars().all()
        types = conn.execute(text("SELECT DISTINCT type FROM amendment_payment WHERE source_file = :f"),
                             {"f": SOURCE_FILE}).scalars().all()
        profile = conn.execute(text("SELECT profile FROM dataset_partition WHERE partition_key = 'TEST-2099' "
                                    "ORDER BY id DESC LIMIT 1")).scalar_one()
    assert codes == ["209999910001", "209999940002"] and types == ["transferencia_especial"] and profile == "pix"


def test_bad_source_value_fails_before_writing_and_keeps_previous_rows(v2_engine, tmp_path):
    make_fixture_people(v2_engine)
    assert _load(v2_engine, make_cgu_zip(tmp_path)).ok
    broken = fixture_text().replace('"2000000,00"', '"2000000.00"')
    with pytest.raises(ValueError):
        _load(v2_engine, make_cgu_zip(tmp_path, payments=broken))
    with v2_engine.connect() as conn:
        assert len(_payments(conn)) == 16


def test_synthetic_codes_are_stable_and_distinct():
    from pipelines.cgu_amendments_loader import synthetic_code
    a = synthetic_code("comissao", "-99", None, 2024)
    assert a == synthetic_code("comissao", "-99", None, 2024) and a.startswith("SI-") and len(a) == 11
    assert len({a, synthetic_code("comissao", "-99", None, 2025), synthetic_code("relator", "-99", None, 2024),
                synthetic_code("comissao", "S/I", None, 2024)}) == 4


def test_main_rejects_an_unknown_profile():
    from pipelines.cgu_amendments_loader import main
    from pipelines.profiles import ProfileError
    with pytest.raises(ProfileError):
        main(["--profile", "nope", "--zip", "/nonexistent.zip"])


def test_scan_counts_every_type_but_keeps_only_profile_rows(tmp_path):
    from pipelines.cgu_amendments_loader import scan_payments
    from pipelines.cgu_amendments_reader import iter_payment_rows
    from pipelines.profiles import get_profile
    dual = fixture_text().replace('"209999940002";"9994"', '"209999940001";"9994"')   # one code, two types
    scan = scan_payments(iter_payment_rows(make_cgu_zip(tmp_path, payments=dual), years={2099}),
                         profile=get_profile("full"))
    spec = scan.amendments["209999940001"]
    assert dict(spec.type_rows) == {"finalidade_definida": 2, "transferencia_especial": 1}
    assert spec.dominant_type() == "finalidade_definida"           # R$ 700 vs R$ 500
    assert scan.totals_for(2099)["bancada"] == (1, Decimal("2000000.00"))
    pix = scan_payments(iter_payment_rows(make_cgu_zip(tmp_path, payments=dual), years={2099}),
                        profile=get_profile("pix"))
    assert sorted(pix.authors) == ["9991", "9994"] and pix.totals_for(2099)["bancada"] == (1, Decimal("2000000.00"))


def test_failed_payment_year_does_not_prune_amendments(v2_engine, tmp_path):
    make_fixture_people(v2_engine)
    zip_path = make_cgu_zip(tmp_path)
    assert _load(v2_engine, zip_path, profile="full").ok
    # Requesting a non-existent year (2098) alongside 2099 makes 2098 fail with EmptyPartitionError
    res = _load(v2_engine, zip_path, years=[2098, 2099], profile="pix")
    assert not res.ok
    assert res.pruned_amendments == 0
    with v2_engine.connect() as conn:
        # All 11 amendments from the prior full load remain unpruned because the payment load was not all-ok
        count = conn.execute(text("SELECT count(*) FROM amendment WHERE year = 2099")).scalar_one()
    assert count == 11


def _convenios(conn):
    return conn.execute(text(
        "SELECT c.*, a.code, s.natural_key AS convenente_key FROM amendment_convenio c "
        "JOIN amendment a ON a.id = c.amendment_id LEFT JOIN supplier s ON s.id = c.convenente_supplier_id "
        "WHERE c.source_file = :f ORDER BY c.id"), {"f": CONVENIOS_FILE}).all()


def test_convenios_are_persisted_reconciled_and_counted(v2_engine, tmp_path):
    make_fixture_people(v2_engine)
    result = _load(v2_engine, make_cgu_zip(tmp_path))
    assert result.ok and result.convenios is not None
    conv = result.convenios
    assert (conv.source, conv.partition_key, conv.source_rows, conv.persisted_rows) == (
        "cgu_convenios", "TEST-EmendasParlamentares.zip", 7, 7)
    assert conv.source_sum == conv.persisted_sum == CONVENIOS_KEPT_TOTAL
    assert {k: conv.stats[k] for k in ("file_rows", "skipped_no_code", "skipped_no_amendment", "convenente_matched",
                                       "shared_convenios", "non_numeric_convenio", "duplicate_rows")} == {
        "file_rows": 9, "skipped_no_code": 1, "skipped_no_amendment": 1, "convenente_matched": 5,
        "shared_convenios": 1, "non_numeric_convenio": 2, "duplicate_rows": 1}
    with v2_engine.connect() as conn:
        rows = _convenios(conn)
    assert len(rows) == 7 and len({r.source_row_hash for r in rows}) == 7        # the duplicate line stays a row


def test_convenio_rows_keep_the_source_fields_and_never_become_payments(v2_engine, tmp_path):
    make_fixture_people(v2_engine)
    assert _load(v2_engine, make_cgu_zip(tmp_path)).ok
    with v2_engine.connect() as conn:
        rows = _convenios(conn)
        payments_total = conn.execute(text("SELECT sum(value_brl) FROM amendment_payment WHERE source_file = :f"),
                                      {"f": SOURCE_FILE}).scalar_one()
    first = rows[0]
    assert (first.code, first.convenio_number, first.type, first.convenente_name, first.object_description) == (
        "209999910002", "900001", "finalidade_definida", "ZZTEST CONSTRUTORA LTDA", "CONSTRUCAO DE ESCOLA ZZTEST")
    assert (first.function, first.subfunction, first.locality, first.published_date, first.value_brl) == (
        "Educação", "Ensino fundamental", "ZZTEST CITY - SP", date(2099, 3, 15), Decimal("100000.00"))
    assert first.source_file == CONVENIOS_FILE
    by_number = {r.convenio_number: r for r in rows}
    assert by_number["900002"].published_date is None and by_number["900002"].object_description is None
    assert [r.code for r in rows if r.convenio_number == "900001"] == ["209999910002", "209999930001"]   # shared
    assert payments_total == FULL_TOTAL                      # convênio values are not payments


def test_convenente_is_linked_only_among_the_same_amendments_beneficiaries(v2_engine, tmp_path):
    make_fixture_people(v2_engine)
    assert _load(v2_engine, make_cgu_zip(tmp_path)).ok
    with v2_engine.connect() as conn:
        rows = _convenios(conn)
    keys = [(r.code, r.convenio_number, r.convenente_key) for r in rows]
    builder, city = "cnpj:99900001000150", "cnpj:99900002000102"
    assert keys == [
        ("209999910002", "900001", builder), ("209999930001", "900001", builder),
        # the name equals a supplier paid by OTHER amendments only: never a global match
        ("209999920001", "900002", None),
        ("209999912501", "9A0003", builder), ("209999912501", "9A0003", builder),
        ("209999950501", "900005", city),
        # an individual aggregate is never a convenente
        ("209999910002", "900006", None)]


def test_convenio_reload_is_idempotent_and_replaces_a_changed_source(v2_engine, tmp_path):
    make_fixture_people(v2_engine)
    assert _load(v2_engine, make_cgu_zip(tmp_path)).ok
    with v2_engine.connect() as conn:
        first = [(r.source_row_hash, r.amendment_id, r.convenente_supplier_id) for r in _convenios(conn)]
    again = _load(v2_engine, make_cgu_zip(tmp_path))
    assert again.ok and again.convenios.stats["deleted_rows"] == 7
    with v2_engine.connect() as conn:
        assert [(r.source_row_hash, r.amendment_id, r.convenente_supplier_id) for r in _convenios(conn)] == first
    lines = fixture_text(CONVENIOS_FIXTURE).splitlines(keepends=True)
    revised = _load(v2_engine, make_cgu_zip(tmp_path, convenios="".join(lines[:3])))      # header + two rows
    assert revised.ok and revised.convenios.persisted_rows == 2
    assert revised.convenios.persisted_sum == Decimal("200000.00")
    assert revised.convenios.stats["skipped_no_amendment"] == 0


def test_profile_switch_prunes_amendments_with_their_convenios(v2_engine, tmp_path):
    make_fixture_people(v2_engine)
    zip_path = make_cgu_zip(tmp_path)
    assert _load(v2_engine, zip_path).ok
    pix = _load(v2_engine, zip_path, profile="pix")
    # no Pix convênio exists in the CGU file: the partition is empty by construction, and the
    # amendments the profile no longer loads are pruned together with their convênios
    assert pix.ok and pix.pruned_amendments == 9
    assert (pix.convenios.status, pix.convenios.persisted_rows, pix.convenios.stats["skipped_no_amendment"]) == ("ok", 0, 8)
    with v2_engine.connect() as conn:
        assert _convenios(conn) == []
        profile = conn.execute(text("SELECT profile FROM dataset_partition WHERE source = 'cgu_convenios' "
                                    "AND partition_key = 'TEST-EmendasParlamentares.zip' ORDER BY id DESC LIMIT 1")
                               ).scalar_one()
    assert profile == "pix"


def test_failed_payment_year_does_not_load_convenios(v2_engine, tmp_path):
    make_fixture_people(v2_engine)
    zip_path = make_cgu_zip(tmp_path)
    assert _load(v2_engine, zip_path).ok
    revised = make_cgu_zip(tmp_path, convenios="".join(fixture_text(CONVENIOS_FIXTURE).splitlines(keepends=True)[:2]))
    res = _load(v2_engine, revised, years=[2098, 2099], profile="full")
    assert not res.ok and res.convenios is None
    with v2_engine.connect() as conn:
        assert len(_convenios(conn)) == 7                    # previous snapshot untouched


def test_bad_convenio_source_keeps_the_previous_rows_and_fails_the_run(v2_engine, tmp_path):
    make_fixture_people(v2_engine)
    assert _load(v2_engine, make_cgu_zip(tmp_path)).ok
    broken = fixture_text(CONVENIOS_FIXTURE).replace('"100000,00"', '"100000.00"', 1)
    res = _load(v2_engine, make_cgu_zip(tmp_path, convenios=broken))
    assert res.payments[0].ok and res.convenios.status == "error" and not res.ok
    assert "not a decimal-comma" in res.convenios.error
    with v2_engine.connect() as conn:
        assert len(_convenios(conn)) == 7


def test_missing_convenios_member_is_an_error_partition_not_a_crash(v2_engine, tmp_path):
    import zipfile
    make_fixture_people(v2_engine)
    zip_path = make_cgu_zip(tmp_path)
    old = tmp_path / "old.zip"
    with zipfile.ZipFile(zip_path) as src, zipfile.ZipFile(old, "w") as dst:
        for info in src.infolist():
            if "Convenios" not in info.filename:
                dst.writestr(info.filename, src.read(info.filename))
    res = _load(v2_engine, old)
    assert res.payments[0].ok and res.convenios.status == "error" and not res.ok


def test_convenio_table_constraints(v2_engine):
    from sqlalchemy.exc import IntegrityError
    base = ("INSERT INTO amendment_convenio (amendment_id, convenio_number, type, convenente_name, value_brl, "
            "source_file, source_row_hash) SELECT id, '900001', :t, 'ZZTEST', 1, 'TEST-x', :h FROM amendment LIMIT 1")
    with v2_engine.begin() as conn:
        a = conn.execute(text("SELECT id FROM author LIMIT 1")).scalar_one()
        conn.execute(text("INSERT INTO amendment (code, synthetic_code, type, author_id, year) "
                          "VALUES ('209999999998', false, 'comissao', :a, 2099)"), {"a": a})
        conn.execute(text(base), {"t": "comissao", "h": "a" * 64})
    for params in ({"t": "nao_existe", "h": "b" * 64}, {"t": "comissao", "h": "a" * 64}):
        with pytest.raises(IntegrityError), v2_engine.begin() as conn:
            conn.execute(text(base), params)
