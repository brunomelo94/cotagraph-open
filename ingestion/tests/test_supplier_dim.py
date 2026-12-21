import hashlib
from decimal import Decimal

from sqlalchemy import insert, text

from pipelines.v2_schema import quota_expense
from tests.conftest import make_sentinel_mandate, make_sentinel_person

AIRLINES = ((r"\bZZTESTAIR\b", "ZZTEST AIR"),)


def test_classify_valid_cnpj_company_and_glued_name():
    from pipelines.supplier_dim import classify_supplier
    key = classify_supplier("99.900.001/0001-50", "99900001000150ZZTEST PAPELARIA", "MANUTENÇÃO")
    assert (key.kind, key.natural_key, key.cnpj, key.name) == (
        "company", "cnpj:99900001000150", "99900001000150", "ZZTEST PAPELARIA")


def test_classify_public_entity_by_name_and_by_known_cnpj():
    from pipelines.supplier_dim import classify_supplier
    assert classify_supplier("99900002000102", "Prefeitura Municipal de Zztest", None).kind == "public_entity"
    bb = classify_supplier("00000000000191", "BANCO DO BRASIL SA", None)
    assert bb.kind == "public_entity" and "intermediário" in bb.note


def test_classify_cpf_is_an_anonymous_individual():
    from pipelines.supplier_dim import INDIVIDUAL, classify_supplier
    key = classify_supplier("999.000.000-99", "JOAO ZZTEST PESSOA", "MANUTENÇÃO")
    assert key == INDIVIDUAL and key.name is None and key.natural_key is None


def test_classify_airline_without_cnpj_only_for_passages():
    from pipelines.supplier_dim import UNIDENTIFIED, classify_supplier
    air = classify_supplier("", "ZZTESTAIR", "PASSAGEM AÉREA - SIGEPA", AIRLINES)
    assert (air.kind, air.natural_key, air.name) == ("airline_no_cnpj", "airline:ZZTEST AIR", "ZZTESTAIR")
    assert classify_supplier("", "ZZTESTAIR", "TELEFONIA", AIRLINES) == UNIDENTIFIED


def test_classify_default_airlines_cover_the_audit_names():
    from pipelines.supplier_dim import classify_supplier
    for name, key in (("TAM", "airline:LATAM"), ("Gol", "airline:GOL"), ("AZUL", "airline:AZUL")):
        assert classify_supplier("", name, "PASSAGEM AÉREA - SIGEPA").natural_key == key


def test_classify_placeholders_and_zero_cnpj_are_unidentified():
    from pipelines.supplier_dim import UNIDENTIFIED, classify_supplier
    assert classify_supplier("000.000.000/0000-1", "ZZTEST TELECOM", "TELEFONIA") == UNIDENTIFIED
    assert classify_supplier("00000000000000", "ZZTEST", None) == UNIDENTIFIED
    assert classify_supplier(None, None, None) == UNIDENTIFIED


def _quota_row(n, supplier_id, mandate_id, net, name):
    return {
        "house": "camara", "mandate_id": mandate_id, "holder_label": None, "year": 2099, "month": 1,
        "expense_date": None, "category": "ZZTEST", "specification": None, "supplier_id": supplier_id,
        "supplier_name": name, "document_number": None, "document_type": None, "installment": None,
        "source_document_id": None, "gross_brl": Decimal(net), "glosa_brl": None, "net_brl": Decimal(net),
        "refund_brl": None, "source_file": "TEST-suppliers.csv",
        "source_row_hash": hashlib.sha256(f"sup-{n}".encode()).hexdigest(),
    }


def test_assign_ids_upserts_and_aggregates_individuals_per_payer(v2_engine):
    from pipelines.supplier_dim import INDIVIDUAL, assign_supplier_ids, classify_supplier
    mandate_id = make_sentinel_mandate(
        v2_engine, make_sentinel_person(v2_engine), house="camara", member_id="9990001", legislature=57)
    rows = [
        {"_supplier": classify_supplier("99900001000150", "ZZTEST PAPELARIA", None), "mandate_id": mandate_id, "holder_label": None},
        {"_supplier": INDIVIDUAL, "mandate_id": mandate_id, "holder_label": None},
        {"_supplier": INDIVIDUAL, "mandate_id": mandate_id, "holder_label": None},
        {"_supplier": INDIVIDUAL, "mandate_id": None, "holder_label": "LID.ZZTEST"},
    ]
    with v2_engine.begin() as conn:
        assign_supplier_ids(conn, rows)
        again = [{"_supplier": classify_supplier("99900001000150", "OTHER", None), "mandate_id": None, "holder_label": "LID.ZZTEST"}]
        assign_supplier_ids(conn, again)
    assert rows[1]["supplier_id"] == rows[2]["supplier_id"] != rows[3]["supplier_id"]
    assert again[0]["supplier_id"] == rows[0]["supplier_id"]          # idempotent upsert by natural key
    assert [r["supplier_name"] for r in rows] == ["ZZTEST PAPELARIA", None, None, None]
    assert all("_supplier" not in r for r in rows)
    with v2_engine.connect() as conn:
        kinds = dict(conn.execute(text(
            "SELECT natural_key, kind FROM supplier WHERE id = ANY(:ids)"),
            {"ids": [r["supplier_id"] for r in rows]}).all())
    assert kinds == {
        "cnpj:99900001000150": "company",
        f"individual:mandate:{mandate_id}": "individual_aggregate",
        "individual:holder:LID.ZZTEST": "individual_aggregate",
    }


def test_payer_individual_key_raises_value_error_if_both_none():
    import pytest
    from pipelines.supplier_dim import payer_individual_key
    with pytest.raises(ValueError):
        payer_individual_key(None, None)


def test_refresh_names_picks_the_most_money_variant(v2_engine):
    from pipelines.supplier_dim import assign_supplier_ids, classify_supplier, refresh_supplier_names
    mandate_id = make_sentinel_mandate(
        v2_engine, make_sentinel_person(v2_engine), house="camara", member_id="9990001", legislature=57)
    rows = [{"_supplier": classify_supplier("99900001000150", "99900001000150ZZTEST PAPELARIA", None),
             "mandate_id": mandate_id, "holder_label": None}]
    with v2_engine.begin() as conn:
        assign_supplier_ids(conn, rows)
        sid = rows[0]["supplier_id"]
        conn.execute(insert(quota_expense),
                     [_quota_row(1, sid, mandate_id, "100.00", "ZZTEST PAPELARIA"),
                      _quota_row(2, sid, mandate_id, "500.00", "ZZTEST PAPELARIA LTDA"),
                      _quota_row(3, sid, mandate_id, "200.00", "ZZTEST PAPELARIA LTDA")])
        assert refresh_supplier_names(conn, house="camara", source_file="TEST-suppliers.csv") == 1
        name, aliases = conn.execute(text("SELECT canonical_name, aliases FROM supplier WHERE id = :i"), {"i": sid}).one()
    assert name == "ZZTEST PAPELARIA LTDA"
    assert aliases == ["ZZTEST PAPELARIA LTDA", "ZZTEST PAPELARIA"]


def test_classify_supplier_masks_cpf_embedded_in_the_name():
    from pipelines.supplier_dim import classify_supplier
    key = classify_supplier("99900001000150", "ZZTEST MEI 99900000011", "DIVULGACAO", ())
    assert key.kind == "company" and key.name == "ZZTEST MEI"


def test_match_convenente_is_name_only_and_unambiguous():
    from pipelines.supplier_dim import match_convenente
    beneficiaries = [(11, "ZZTEST CONSTRUTORA LTDA", []), (12, "MUNICÍPIO DE ZZTEST", ["PREFEITURA ZZTEST"])]
    assert match_convenente(beneficiaries, "ZZTEST CONSTRUTORA LTDA") == 11
    assert match_convenente(beneficiaries, "  zztest   construtora ltda ") == 11     # case and spacing
    assert match_convenente(beneficiaries, "MUNICIPIO DE ZZTEST") == 12             # accents folded
    assert match_convenente(beneficiaries, "PREFEITURA ZZTEST") == 12               # alias
    assert match_convenente(beneficiaries, "OUTRA ENTIDADE") is None
    assert match_convenente([], "ZZTEST CONSTRUTORA LTDA") is None
    assert match_convenente(beneficiaries, "") is None


def test_match_convenente_two_suppliers_with_the_same_name_stay_unmatched():
    from pipelines.supplier_dim import match_convenente
    twins = [(21, "FUNDO MUNICIPAL DE SAUDE", []), (22, "FUNDO MUNICIPAL DE SAUDE", [])]
    assert match_convenente(twins, "FUNDO MUNICIPAL DE SAUDE") is None
    assert match_convenente([(21, "A", ["B"]), (21, "A", ["B"])], "B") == 21          # same supplier twice
