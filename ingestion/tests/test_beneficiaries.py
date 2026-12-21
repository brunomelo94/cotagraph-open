"""Amendment beneficiaries in the supplier dimension (ADR-021, Controller ruling R2-3)."""
from datetime import date

from sqlalchemy import text

from tests.conftest import make_sentinel_author


def test_nature_kind_uses_the_public_administration_group():
    from pipelines.supplier_dim import nature_kind
    assert nature_kind("Município") == "public_entity"
    assert nature_kind("Fundo Público da Administração Direta Municipal") == "public_entity"
    assert nature_kind("Órgão Público do Poder Executivo Federal") == "public_entity"
    assert nature_kind("Consórcio Público de Direito Público (Associação Pública)") == "public_entity"
    assert nature_kind("Sociedade de Economia Mista") == "company"
    assert nature_kind("Associação Privada") == "company"
    assert nature_kind(None) is None and nature_kind("  ") is None


def test_masked_and_plain_cpfs_are_anonymous_individuals():
    from pipelines.supplier_dim import classify_beneficiary
    for code, kind in (("***.123.456-**", "Pessoa Fisica"), ("99900000099", None), ("-8", "Pessoa Fisica")):
        key = classify_beneficiary(code, "ZZTEST PESSOA FISICA", None, kind, "SP", "ZZTEST CITY")
        assert (key.kind, key.natural_key, key.name, key.cnpj, key.masked) == ("individual_aggregate", None, None, None, True)


def test_cnpj_kind_follows_the_legal_nature():
    from pipelines.supplier_dim import classify_beneficiary
    city = classify_beneficiary("99900002000102", "MUNICIPIO DE ZZTEST", "Município", "Pessoa Jurídica", "SP", "ZZTEST CITY")
    assert (city.kind, city.natural_key, city.name, city.legal_nature, city.uf, city.municipality) == (
        "public_entity", "cnpj:99900002000102", "MUNICIPIO DE ZZTEST", "Município", "SP", "ZZTEST CITY")
    private = classify_beneficiary("99900003000149", "SECRETARIA ZZTEST", "Associação Privada", "Pessoa Jurídica")
    assert (private.kind, private.legal_nature) == ("company", "Associação Privada")
    guessed = classify_beneficiary("99900003000149", "PREFEITURA MUNICIPAL DE ZZTEST", None, "Pessoa Jurídica")
    assert (guessed.kind, guessed.legal_nature) == ("public_entity", None)


def test_banco_do_brasil_is_a_flagged_payment_intermediary():
    from pipelines.supplier_dim import classify_beneficiary
    bb = classify_beneficiary("00000000000191", "BANCO DO BRASIL SA", "Sociedade de Economia Mista", "Pessoa Jurídica")
    assert bb.kind == "public_entity" and "intermediário de pagamento" in bb.note


def test_junk_codes_are_unidentified():
    from pipelines.supplier_dim import UNIDENTIFIED_KEY, classify_beneficiary
    for code, kind in (("RB0000050", "Inscrição Genérica"), ("-8", "Sem informação"), ("00000000000000", None),
                       ("12345", "Unidade Gestora"), ("", None)):
        key = classify_beneficiary(code, "ZZTEST", None, kind)
        assert (key.kind, key.natural_key, key.masked) == ("unidentified", UNIDENTIFIED_KEY, False)


def _row(key, author_id, month=date(2099, 1, 1)):
    return {"_beneficiary": key, "_author_id": author_id, "payment_month": month}


def _supplier(conn, natural_key):
    return conn.execute(text(
        "SELECT kind, canonical_name, aliases, legal_nature, uf, municipality, note, cnpj, mandate_id "
        "FROM supplier WHERE natural_key = :k"), {"k": natural_key}).one()


def test_assign_creates_suppliers_and_per_author_individual_aggregates(v2_engine):
    from pipelines.supplier_dim import INDIVIDUAL_NAME, classify_beneficiary, assign_beneficiary_ids
    author_id = make_sentinel_author(v2_engine, "9991")
    rows = [
        _row(classify_beneficiary("99900002000102", "MUNICIPIO DE ZZTEST", "Município", "Pessoa Jurídica", "SP", "ZZTEST CITY"), author_id),
        _row(classify_beneficiary("***.123.456-**", "ZZTEST PESSOA FISICA", None, "Pessoa Fisica", "SP", "ZZTEST CITY"), author_id),
        _row(classify_beneficiary("RB0000050", "ZZTEST GENERICA", None, "Inscrição Genérica"), author_id),
    ]
    with v2_engine.begin() as conn:
        assign_beneficiary_ids(conn, rows)
        city = _supplier(conn, "cnpj:99900002000102")
        person = _supplier(conn, f"individual:author:{author_id}")
        ids = dict(conn.execute(text(
            "SELECT natural_key, id FROM supplier WHERE natural_key IN "
            "('cnpj:99900002000102', 'unidentified', :ind)"), {"ind": f"individual:author:{author_id}"}).all())
    assert all(set(r) == {"payment_month", "beneficiary_supplier_id"} for r in rows)
    assert [r["beneficiary_supplier_id"] for r in rows] == [
        ids["cnpj:99900002000102"], ids[f"individual:author:{author_id}"], ids["unidentified"]]
    assert (city.kind, city.canonical_name, city.legal_nature, city.uf, city.municipality) == (
        "public_entity", "MUNICIPIO DE ZZTEST", "Município", "SP", "ZZTEST CITY")
    assert (person.kind, person.canonical_name, person.aliases, person.cnpj, person.uf, person.mandate_id) == (
        "individual_aggregate", INDIVIDUAL_NAME, [], None, None, None)


def test_legal_nature_overrides_a_ceap_kind_but_keeps_the_ceap_name(v2_engine):
    from pipelines.supplier_dim import classify_beneficiary, assign_beneficiary_ids
    author_id = make_sentinel_author(v2_engine, "9991")
    with v2_engine.begin() as conn:  # as the CEAP loader leaves it: kind by name heuristic, named by quota rows
        conn.execute(text(
            "INSERT INTO supplier (natural_key, cnpj, kind, canonical_name, aliases) VALUES "
            "('cnpj:99900003000149', '99900003000149', 'public_entity', 'SECRETARIA ZZTEST', '{SECRETARIA ZZTEST}')"))
    rows = [_row(classify_beneficiary("99900003000149", "ZZTEST ASSOCIACAO", "Associação Privada", "Pessoa Jurídica", "RJ", "ZZTEST RIO"), author_id)]
    with v2_engine.begin() as conn:
        assign_beneficiary_ids(conn, rows)
        s = _supplier(conn, "cnpj:99900003000149")
    assert (s.kind, s.canonical_name, s.legal_nature, s.uf, s.municipality) == (
        "company", "SECRETARIA ZZTEST", "Associação Privada", "RJ", "ZZTEST RIO")


def test_ceap_after_cgu_does_not_change_the_kind(v2_engine):
    from pipelines.supplier_dim import assign_supplier_ids, classify_beneficiary, assign_beneficiary_ids, classify_supplier
    author_id = make_sentinel_author(v2_engine, "9991")
    with v2_engine.begin() as conn:
        assign_beneficiary_ids(conn, [_row(classify_beneficiary(
            "99900003000149", "ZZTEST ASSOCIACAO", "Associação Privada", "Pessoa Jurídica"), author_id)])
        quota = [{"_supplier": classify_supplier("99900003000149", "SECRETARIA ZZTEST", "MANUTENÇÃO"),
                  "mandate_id": None, "holder_label": "ZZTEST"}]
        assert quota[0]["_supplier"].kind == "public_entity"
        assign_supplier_ids(conn, quota)
        assert _supplier(conn, "cnpj:99900003000149").kind == "company"


def test_without_a_legal_nature_the_existing_kind_stays_and_newest_month_wins(v2_engine):
    from pipelines.supplier_dim import classify_beneficiary, assign_beneficiary_ids
    author_id = make_sentinel_author(v2_engine, "9991")
    newer = classify_beneficiary("99900001000150", "ZZTEST CONSTRUTORA LTDA", "Sociedade Empresária Limitada", "Pessoa Jurídica", "RJ", "ZZTEST RIO")
    older = classify_beneficiary("99900001000150", "ZZTEST CONSTRUTORA", "Sociedade Empresária Limitada", "Pessoa Jurídica", "SP", "ZZTEST CITY")
    with v2_engine.begin() as conn:
        assign_beneficiary_ids(conn, [_row(newer, author_id, date(2099, 3, 1)), _row(older, author_id, date(2099, 1, 1))])
        s = _supplier(conn, "cnpj:99900001000150")
        assert (s.kind, s.canonical_name, s.uf) == ("company", "ZZTEST CONSTRUTORA LTDA", "RJ")
        no_nature = classify_beneficiary("99900001000150", "PREFEITURA MUNICIPAL DE ZZTEST", None, "Pessoa Jurídica")
        assert no_nature.kind == "public_entity"
        assign_beneficiary_ids(conn, [_row(no_nature, author_id, date(2099, 4, 1))])
        s = _supplier(conn, "cnpj:99900001000150")
    assert (s.kind, s.legal_nature, s.uf) == ("company", "Sociedade Empresária Limitada", "RJ")
